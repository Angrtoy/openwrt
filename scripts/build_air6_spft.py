"""Build the Air6 Windows offline installer. No device or DA required."""
import argparse
import gzip
import hashlib
import json
import lzma
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / 'tools/air6-spft'
ROM_SHA = '6b164d299b202f38bc5386bd24008dfc17ca4f7de23cfadc27569e8094c3f0a6'
LAYOUT_SHA = '46adde541dca214637f322ff86b8755b45b22638016c771855859e84b2001a21'
ROM_SIZE = 84 << 20
SIZE = 512 << 20
NAME = 'Air6-r4-SPFT-RC5'
EPOCH = 1797120000


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def digest(path):
    sha = hashlib.sha256()
    with path.open('rb') as f:
        for buf in iter(lambda: f.read(1 << 20), b''):
            sha.update(buf)
    return sha.hexdigest()


MIB = 1 << 20
# Menu order is also the number printed on the case-selection card.
# project, root size (MiB), layer, layout
EDITIONS = {
    'Factory': ('fiberhome', 512, 'dual512', 'factory'),
    '39Wrt': ('softbank', 512, 'dual512', '39wrt'),
    'OpenWrt': ('evb6990_cpe_mt7990_emmc', 128, 'dual128', 'legacy'),
    'AirOS': ('evb6990_cpe_mt7990_emmc', 128, 'dual128', 'airos'),
    'Single': ('softbank', 512, 'single512', 'single'),
    'Stock43': ('fiberhome', 128, 'dual128', 'stock43'),
}
BOOT_HASH = {
    'a': '935569bffafa6657420916019c3b6b079956c9f656bf9a284ba9cde70d194eb0',
    'b': '6327fd035316be19dd6522e9f2c1a2a8770fd3d733075df605eb28e221c135bf',
}


def geometry(edition):
    _, mib, _, layout = EDITIONS[edition]
    if mib == 128:
        xml = ET.parse(ROOT / 'tools/spft/MT6990_AirOS_scatter.xml')
        parts = [(p.findtext('partition_name'), int(p.findtext('linear_start_addr'), 0),
                  int(p.findtext('partition_size'), 0)) for p in xml.findall('.//partition_index')]
        if layout in ('airos', 'stock43'):
            parts[:2] = [('preloader', 0, 0x40000), ('preloader_backup', 0, 0x40000)]
            parts[45] = ('user_data', 0x2cb08000, 0xbd4f0000 if layout == 'stock43' else 32*MIB)
    else:
        manifest = ASSETS/'layout.txt'
        check(digest(manifest) == LAYOUT_SHA, 'Inconsistent layout source')
        parts = [('preloader', 0, 0x40000), ('preloader_backup', 0, 0x40000), ('pgpt', 0, 0x8000)]
        for row in manifest.read_text().splitlines():
            number, name, start, length = row.split()
            check(int(number) == len(parts)-2, row)
            parts.append((name, int(start)*512, int(length)*512))
        if layout != 'single':
            parts[27:29] = [('boot_a', 0x11a08000, 32*MIB), ('rootfs_a', 0x13a08000, SIZE)]
        if layout == '39wrt':
            parts[45:47] = [('39wrt_info', 0x5cb08000, 8*MIB), ('user_data', 0x5d308000, 1536*MIB)]
        parts.append(('sgpt', 0xffff0000, 0x8000))
    check(len(parts) == (47 if mib == 128 else 48), 'Unexpected record count')
    for previous, current in zip(parts[2:-2], parts[3:-1]):
        check(previous[1]+previous[2] == current[1], current[0])
    return parts


FIRMWARE = json.loads((ASSETS/'firmware.json').read_text())
COMPANIONS = 'mcf1 mcf2 connsys_gnss md1img md1dsp spmfw pi_img dpm medmcu sspm mcupm lk tee'.split()


def targets(edition):
    images = {'misc': 'misc.img', 'qraw': 'qraw.img', 'user_data': 'user_data.img'}
    for slot in 'ab':
        for kind in COMPANIONS:
            suffix = '_b' if slot == 'b' and kind in ('md1img', 'md1dsp') else ''
            images[kind+'_'+slot] = kind+suffix+'.img'
        if slot == 'b' or edition != 'Single':
            images['boot_'+slot] = 'boot_'+slot+'.img'
            images['rootfs_'+slot] = 'rootfs.img'
    return images


def flash(edition):
    root = ET.parse(ASSETS/'flash.in').getroot()
    root.find('project').text = EDITIONS[edition][0]
    root.find('build_version').text = NAME+'-'+edition
    return ET.tostring(root, encoding='utf-8', xml_declaration=True)+b'\n'


def scatter(edition):
    project, _, _, _ = EDITIONS[edition]
    root = ET.parse(ROOT / 'tools/spft/MT6990_AirOS_scatter.xml').getroot()
    root.find('general/config_version/project').text = project
    common = root.find('common/version_info')
    common.find('check_plat').text = 'yes'
    common.find('max_set').text = '16'
    common.find('sw_version').text = NAME+'-'+edition
    common.find('modem_version').text = ''
    dev = root.find('storage_type')
    for part in dev.findall('partition_index'):
        dev.remove(part)
    images = targets(edition)
    for i, (name, start, size) in enumerate(geometry(edition)):
        node = ET.SubElement(dev, 'partition_index', name='SYS%d' % i)
        on = name in images
        op = 'BOOTLOADERS' if i < 2 else 'INVISIBLE'
        if name == 'sgpt':
            op = 'RESERVED'
        if name in ('fh_data', 'air6_b_data', 'air6_b_meta'):
            op = 'PROTECTED'
        fields = dict(partition_name=name, file_name=images.get(name, 'NONE'),
                      is_download=str(on).lower(), type='SV5_BL_BIN' if i < 2 else 'NORMAL_ROM',
                      linear_start_addr=hex(start), physical_start_addr=hex(start),
                      partition_size=hex(size), region=('EMMC_BOOT%d' % (i+1)) if i < 2 else 'EMMC_USER',
                      storage='HW_STORAGE_EMMC', operation_type='UPDATE' if on else op,
                      is_upgradable=str(on).lower(), empty_boot_needed='false', combo_partsize_check='false')
        if name.startswith('mcf') or name == 'user_data':
            fields['type'] = 'EXT4_IMG'
        for key, value in fields.items():
            ET.SubElement(node, key).text = value
    ET.indent(root)
    return ET.tostring(root, encoding='utf-8', xml_declaration=True, short_empty_elements=False)+b'\n'


def adapt_dual(upper, mib):
    # No single-system marker, data-volume mount or single-system delta client.
    for path in ('etc/air6-b-migration', 'etc/init.d/air6-b-data',
                 'usr/libexec/air6-fota', 'usr/libexec/air6-fota-apply', 'etc/air6-update.pub'):
        (upper/path).unlink()
    version = upper/'etc/air6-ota-version.json'
    meta = json.loads(version.read_text())
    meta.update(profile=f'air6-ab-{mib}', updateType='spft')
    for key in ('manifestUrl', 'mirrors'):
        meta.pop(key)
    version.write_text(json.dumps(meta, indent=2)+'\n')
    shutil.copyfile(ASSETS/'dual-firmware.js', upper/'www/luci-static/resources/view/air6/firmware.js')
    # Retain the status method only. The single-system catalog is not applicable here.
    rpc = upper/'usr/share/rpcd/ucode/luci.air6firmware'
    text = rpc.read_text()
    status = text[text.index('  status:'):text.index('  check:')].rstrip().rstrip(',')
    rpc.write_text(text[:text.index('function run(')] + "return { 'luci.air6firmware': {\n" + status + "\n}};\n")
    nr = upper/'usr/lib/air6-nr/start.sh'
    nr.write_text(nr.read_text().replace('profile=V86.P56', 'profile=native'))


def stage(top, layer):
    upper = top/'upper'
    (top/'work').mkdir(parents=True)
    (top/'.fs_state').symlink_to('2')
    for line in (ASSETS/'upper.txt').read_text().splitlines():
        sha, mode, path, dest = line.split()
        src = ROOT/path
        check(src.resolve().is_relative_to(ROOT) and not src.is_symlink() and digest(src) == sha, path)
        out = upper/dest
        check(out.resolve().is_relative_to(upper) and not out.exists(), dest)
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, out)
        out.chmod(int(mode, 8))
    if layer != 'single512':
        adapt_dual(upper, 128 if layer == 'dual128' else 512)
    links = upper/'etc/rc.d'
    links.mkdir()
    (links/'S95air6-first-radio').symlink_to('../init.d/air6-first-radio')
    for name, start, stop in [('b-data',96,9), ('sim-watch',96,13), ('netwatch',97,12), ('mlo-cac',98,11)]:
        if name == 'b-data' and layer != 'single512':
            continue
        for order in (f'S{start:02}', f'K{stop:02}'):
            link = links/(order+'air6-'+name)
            link.symlink_to('../init.d/air6-'+name)
            check(link.is_file(), str(link))
    for p in [top, *top.rglob('*')]:
        if p.is_dir():
            p.chmod(0o755)
        os.utime(p, (EPOCH, EPOCH), follow_symlinks=False)


def overlay(tmp, layer):
    size = 128*MIB if layer == "dual128" else SIZE
    top, fs = tmp/'stage', tmp/'overlay.ext4'
    stage(top, layer)
    env = dict(os.environ, E2FSPROGS_FAKE_TIME=str(EPOCH))
    run = lambda *args: subprocess.run(args, env=env, check=True, capture_output=True, text=True)
    run('mke2fs','-q','-F','-t','ext4','-b','4096','-I','256','-L','rootfs_data',
        '-U','d0e01bc7-4560-4730-b29b-6b990ffb0c51','-m','0','-O','^orphan_file',
        '-E','root_owner=0:0,lazy_itable_init=0,lazy_journal_init=0,hash_seed=1557bc48-0706-4326-b63a-25cf91f4358c',
        '-d',top,fs,str((size-ROM_SIZE)//4096))
    # mke2fs -d preserves the developer's UID/GID. Normalize all inodes.
    commands = tmp/'normalize'
    with commands.open('w') as f:
        for p in sorted(top.rglob('*')):
            path = '/'+p.relative_to(top).as_posix()
            for key, value in [('uid',0),('gid',0),('ctime',EPOCH),('atime',EPOCH),('mtime',EPOCH),('crtime',EPOCH)]:
                if key.endswith('time'):
                    value = '@'+str(value)
                print(f'set_inode_field {path} {key} {value}', file=f)
            if p.is_symlink():
                print(f'set_inode_field {path} mode 0120777', file=f)
    log = run('debugfs','-w','-f',commands,fs)
    check(len(log.stderr.splitlines()) <= 1, log.stderr[:500])
    run('e2fsck','-fn',fs)
    check(fs.stat().st_size == size-ROM_SIZE, 'Incorrect overlay length')
    restored = tmp/'restored'
    restored.mkdir()
    run('debugfs','-R',f'rdump / "{restored}"',fs)
    for p in top.rglob('*'):
        other = restored/p.relative_to(top)
        if p.is_symlink():
            check(os.readlink(other) == os.readlink(p), str(p))
        elif p.is_file():
            check(digest(other) == digest(p), str(p))
        else:
            check(other.is_dir(), str(p))
    return fs


LAYERS = {
    'dual128': '15d9ba021a326773b974ecb84fb09b29d1269c21a4becdaf7a9d8da2eeb8a5b4',
    'dual512': '07c39566752b2728e4f7a17c8fc1d9ffd4a48b32369a6d269709f85a89337db0',
    'single512': 'a347496d288c2cd321c9688f830e9112e978339cd436a4f9ac823b25c1230b08',
}


# The matching project ID comes from each donor flash.xml. Only use the
# vendor agent; never import configurations, logs or other device images.
RUNTIME = ASSETS/'runtime'
TOOL = 'SPFlashTool-V6.2124.zip'
TOOL_SHA = 'a63e9be6fb7263a67733f30f965b7a2a679792e49230be639a7ee36db88ac4da'
AGENTS = {
    'fiberhome': '5ad390fee9b0ecc9a25b71103cbdc1ef4d9e37ac083f880afc6cd9f44d7ff551',
    'softbank': '6a8457da65db561747476bb707eef4e5a42bafb4d8317c42508aca830b407c2b',
    'evb6990_cpe_mt7990_emmc': '7e1c23b4e5eb8cb91393ab9da2c891df84434078cccff4258f54d2c5b9a60ed8',
}


def windows_tools(package):
    check(digest(RUNTIME/TOOL) == TOOL_SHA, 'Wrong SP Flash Tool archive')
    destination = package/'SPFlashTool'
    with zipfile.ZipFile(RUNTIME/TOOL) as tools:
        for entry in tools.infolist():
            if entry.is_dir() or not entry.filename.lower().endswith(('.dll', '.exe')):
                continue
            path = destination/entry.filename
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(tools.read(entry))
        # Preserve the tool's connection and integrity settings. Do not offer
        # the two repartitioning modes in this fixed-layout installer.
        options = tools.read('option.ini').decode('ascii').splitlines()
        settings = dict(Format_All_Download='false', Firmware_Upgrade='false',
                        Download_Only='true', RiskReminder='true', Update='false')
        for i, line in enumerate(options):
            key = line.partition('=')[0]
            if key in settings:
                options[i] = key+'='+settings[key]
        (destination/'option.ini').write_bytes(('\r\n'.join(options)+'\r\n').encode('ascii'))
    for project, sha in AGENTS.items():
        check(digest(RUNTIME/(project+'.bin')) == sha, project)
    shutil.copyfile(ASSETS/'Components.txt', package/'Components.txt')


def firmware(data):
    common = data/'firmware'
    common.mkdir()
    for name, expected in FIRMWARE.items():
        if name.startswith('data'):
            path = data/name
            source = lzma.open(ASSETS/(name+'.xz'), 'rb')
        else:
            path = common/name
            source = gzip.open(ROOT/'images'/(name+'.gz'), 'rb')
        with source, path.open('wb') as dest:
            shutil.copyfileobj(source, dest, MIB)
            if name == 'md1dsp_b.img':
                # The public DSP stops at the last payload byte. Write its full
                # prototype partition so an older image cannot leave a tail.
                check(dest.tell() == 6507888, name)
                dest.write(bytes(10*MIB - dest.tell()))
        check(digest(path) == expected, name)
    for edition in EDITIONS:
        selected = targets(edition)
        for part, _, size in geometry(edition):
            if part not in selected or part.startswith(('boot_', 'rootfs_')):
                continue
            path = data/f'data{size//MIB}.img' if part == 'user_data' else common/selected[part]
            check(path.stat().st_size == size, f'{edition}: {part}')


def payload(tmp, data, cached):
    firmware(data)
    with (tmp/'base.gz').open('wb') as f:
        for i in range(3):
            with (ROOT/f'images/rootfs.img.gz.part.{i:02}').open('rb') as src:
                shutil.copyfileobj(src, f)
    for source, filename, sha in [(tmp/'base.gz', 'system.bin', ROM_SHA)] + [
            (ROOT/f'images/boot_{slot}.img.gz', f'boot_{slot}.img', sha) for slot, sha in BOOT_HASH.items()]:
        with gzip.open(source, 'rb') as src, (data/filename).open('wb') as dest:
            shutil.copyfileobj(src, dest)
        check(digest(data/filename) == sha, filename)
    for layer, sha in LAYERS.items():
        path = data/(layer+'.bin')
        if cached:
            cache = 'upper' if layer == 'single512' else layer
            with lzma.open(ASSETS/(cache+'.ext4.xz'), 'rb') as src, path.open('wb') as dest:
                shutil.copyfileobj(src, dest)
            check(digest(path) == sha, layer)
        else:
            work = tmp/layer
            work.mkdir()
            overlay(work, layer).replace(path)
        expected = (128 if layer == 'dual128' else 512)*MIB
        check(path.stat().st_size+ROM_SIZE == expected, layer)
    shutil.copyfile(ROOT/'tools/spft/flash.xsd', data/'flash.xsd')
    for edition in EDITIONS:
        directory = data/edition
        directory.mkdir()
        shutil.copyfile(RUNTIME/(EDITIONS[edition][0]+'.bin'), directory/'DA_BR.bin')
        (directory/'scatter.in').write_bytes(scatter(edition))
        (directory/'flash.in').write_bytes(flash(edition))
        if not cached:
            subprocess.run(['xmllint','--nonet','--noout','--schema',data/'flash.xsd',
                            directory/'flash.in'], check=True)


def build(out, cached=False):
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as work:
        tmp = Path(work)
        package = tmp/NAME
        data = package/'files'
        data.mkdir(parents=True)
        payload(tmp, data, cached)
        windows_tools(package)
        shutil.copyfile(ASSETS/'air6-health', package/'air6-health.sh')
        for name in ('Start.cmd', 'Match.ps1', 'README.txt'):
            text = (ASSETS/name).read_text(encoding='utf-8')
            if name == 'Start.cmd':
                text = text.replace('@FIRMWARE@', ' '.join(sorted(f for f in FIRMWARE if not f.startswith('data'))))
            (package/name).write_bytes(text.replace('\n','\r\n').encode('utf-8-sig' if name.endswith('.txt') else 'ascii'))
        # This table contains only geometry, never GPT GUIDs or device data.
        tables = {key: [[name, start//512, length//512] for name, start, length in geometry(key)[3:-1]]
                  for key in EDITIONS}
        template = (ASSETS/'Check.html').read_text(encoding='utf-8')
        (package/'Check.html').write_bytes(template.replace('/*TABLES*/', json.dumps(tables)).encode('utf-8'))
        archive = tmp/(NAME+'.zip')
        with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED) as z:
            for f in sorted(package.rglob('*'), key=lambda p: p.relative_to(package).as_posix().lower()):
                if f.is_file():
                    info = zipfile.ZipInfo(f.relative_to(tmp).as_posix(), (2026,12,13,0,0,0))
                    info.create_system = 0
                    info.external_attr = 32
                    info.compress_type = zipfile.ZIP_DEFLATED
                    info.file_size = f.stat().st_size
                    with z.open(info,'w') as target, f.open('rb') as source:
                        shutil.copyfileobj(source,target,1<<20)
        with zipfile.ZipFile(archive) as z:
            check(z.testzip() is None, 'ZIP CRC error')
        checksum = digest(archive)+'  '+archive.name+'\n'
        print(checksum)
        archive.replace(out/archive.name)
        (out/'SHA256SUMS.txt').write_bytes(checksum.encode('ascii'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('--from-cache', action='store_true', help='Use the packaged ext4 layers')
    args = parser.parse_args()
    build(args.output.resolve(), args.from_cache)
