"""Build the provisioned Air6 r4 root-only package. No device or DA required."""
import argparse
import gzip
import hashlib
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
NAME = 'Air6-r4-SPFT-RC1'
SCATTER = 'MT6990_openwrt_scatter.xml'
IMAGE = 'rootfs_b.img'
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


def geometry():
    manifest = ASSETS / 'layout.txt'
    check(digest(manifest) == LAYOUT_SHA, 'Unexpected layout')
    parts = [('preloader', 0, 0x40000), ('preloader_backup', 0, 0x40000),
             ('pgpt', 0, 0x8000)]
    end = 0x8000
    for line in manifest.read_text().splitlines():
        number, name, start, count = line.split()
        offset, length = int(start)*512, int(count)*512
        check(int(number) == len(parts)-2 and end == offset and length > 0, line)
        parts.append((name, offset, length))
        end += length
    check(len(parts) == 47 and end < (7634944-33)*512, 'Bad eMMC end')
    check(parts[41] == ('rootfs_b', 0x3c408000, SIZE), 'Unexpected target')
    return parts + [('sgpt', 0xffff0000, 0x8000)]


def scatter():
    # Keep the V2.1 field order and names used by SP Flash Tool V6.
    tree = ET.parse(ROOT / 'tools/spft/MT6990_AirOS_scatter.xml')
    root = tree.getroot()
    root.find('general/config_version/project').text = 'softbank'
    common = root.find('common/version_info')
    for key, value in dict(check_plat='yes', max_set='16', sw_version=NAME,
                           modem_version='MOLY.NR16.R2.MD800.MP.V86.P56').items():
        common.find(key).text = value
    dev = root.find('storage_type')
    for part in dev.findall('partition_index'):
        dev.remove(part)
    for i, (name, start, size) in enumerate(geometry()):
        node = ET.SubElement(dev, 'partition_index', name='SYS%d' % i)
        on = name == 'rootfs_b'
        op = 'BOOTLOADERS' if i < 2 else 'INVISIBLE'
        if name == 'sgpt':
            op = 'RESERVED'
        if name == 'fh_data':
            op = 'PROTECTED'
        fields = dict(partition_name=name, file_name=IMAGE if on else 'NONE',
                      is_download=str(on).lower(), type='SV5_BL_BIN' if i < 2 else 'NORMAL_ROM',
                      linear_start_addr=hex(start), physical_start_addr=hex(start),
                      partition_size=hex(size), region=('EMMC_BOOT%d' % (i+1)) if i < 2 else 'EMMC_USER',
                      storage='HW_STORAGE_EMMC', operation_type='UPDATE' if on else op,
                      is_upgradable=str(on).lower(), empty_boot_needed='false', combo_partsize_check='false')
        for key, value in fields.items():
            ET.SubElement(node, key).text = value
    ET.indent(tree)
    return ET.tostring(root, encoding='utf-8', xml_declaration=True) + b'\n'


def verify_scatter(xml):
    parts = ET.fromstring(xml).findall('.//partition_index')
    check(len(parts) == 48, 'Missing or duplicate scatter record')
    for i, (part, (name, start, size)) in enumerate(zip(parts, geometry())):
        check(part.get('name') == f'SYS{i}' and part.findtext('partition_name') == name, name)
        for key in ('linear_start_addr', 'physical_start_addr'):
            check(int(part.findtext(key), 0) == start, name)
        check(int(part.findtext('partition_size'), 0) == size, name)
        active = name == 'rootfs_b'
        for key in ('is_upgradable', 'is_download'):
            check(part.findtext(key) == str(active).lower(), name)
        check(part.findtext('file_name') == (IMAGE if active else 'NONE'), name)
    check(xml == scatter(), 'Unexpected scatter metadata')


def stage(top):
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
    links = upper/'etc/rc.d'
    links.mkdir()
    for name, start, stop in [('b-data',96,9), ('sim-watch',96,13), ('netwatch',97,12), ('mlo-cac',98,11)]:
        for order in (f'S{start:02}', f'K{stop:02}'):
            link = links/(order+'air6-'+name)
            link.symlink_to('../init.d/air6-'+name)
            check(link.is_file(), str(link))
    for p in [top, *top.rglob('*')]:
        if p.is_dir():
            p.chmod(0o755)
        os.utime(p, (EPOCH, EPOCH), follow_symlinks=False)


def overlay(tmp):
    top, fs = tmp/'stage', tmp/'overlay.ext4'
    stage(top)
    env = dict(os.environ, E2FSPROGS_FAKE_TIME=str(EPOCH))
    run = lambda *args: subprocess.run(args, env=env, check=True, capture_output=True, text=True)
    run('mke2fs','-q','-F','-t','ext4','-b','4096','-I','256','-L','rootfs_data',
        '-U','d0e01bc7-4560-4730-b29b-6b990ffb0c51','-m','0','-O','^orphan_file',
        '-E','root_owner=0:0,lazy_itable_init=0,lazy_journal_init=0,hash_seed=1557bc48-0706-4326-b63a-25cf91f4358c',
        '-d',top,fs,str((SIZE-ROM_SIZE)//4096))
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
    check(fs.stat().st_size == SIZE-ROM_SIZE, 'Incorrect overlay length')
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


def build(out, cached=False):
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as work:
        tmp = Path(work)
        package = tmp/NAME
        data = package/'payload'
        data.mkdir(parents=True)
        with (tmp/'base.gz').open('wb') as f:
            for i in range(3):
                with (ROOT/f'images/rootfs.img.gz.part.{i:02}').open('rb') as src:
                    shutil.copyfileobj(src, f)
        image = data/IMAGE
        with gzip.open(tmp/'base.gz','rb') as source, image.open('wb') as f:
            shutil.copyfileobj(source, f)
        check(image.stat().st_size == ROM_SIZE and digest(image) == ROM_SHA, 'Incorrect immutable image')
        if cached:
            layer = lzma.open(ASSETS/'upper.ext4.xz', 'rb')
        else:
            layer = overlay(tmp).open('rb')
        with layer as source, image.open('ab') as f:
            shutil.copyfileobj(source, f)
        check(image.stat().st_size == SIZE, 'Image must fill exactly p39')
        xml = scatter()
        verify_scatter(xml)
        (data/'scatter.in').write_bytes(xml)
        shutil.copyfile(ROOT/'tools/spft/flash.xsd',data/'flash.xsd')
        shutil.copyfile(ASSETS/'flash.in',data/'flash.in')
        if not cached:
            subprocess.run(['xmllint','--nonet','--noout','--schema',data/'flash.xsd',data/'flash.in'],check=True)
        for name in ('probe.sh','layout.txt'):
            shutil.copyfile(ASSETS/name,data/name)
        for name in ('Prepare.cmd','Verify.cmd','README.txt'):
            text = (ASSETS/name).read_text(encoding='utf-8')
            (package/name).write_bytes(text.replace('\n','\r\n').encode('utf-8-sig' if name.endswith('.txt') else 'ascii'))
        hashes = '\n'.join(f"    '{p.name}' = '{digest(p)}'" for p in sorted(data.iterdir()))
        script = (ASSETS/'Prepare.ps1').read_text().replace('# FILE_HASHES',hashes)
        (package/'Prepare.ps1').write_bytes(script.replace('\n','\r\n').encode('ascii'))
        if cached:
            reference = (ASSETS/'rc1.sha256').read_text().splitlines()
            check(len(reference) == len([p for p in package.rglob('*') if p.is_file()]), 'Unexpected files')
            for line in reference:
                expected, path = line.split()
                check(digest(package/path) == expected, 'RC1 mismatch: '+path)
        archive = tmp/(NAME+'.zip')
        with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
            for f in sorted(package.rglob('*'), key=lambda p: p.relative_to(package).as_posix().lower()):
                if f.is_file():
                    info = zipfile.ZipInfo(f.relative_to(tmp).as_posix(), (2026,12,13,0,0,0))
                    info.create_system = 0
                    info.external_attr = 32
                    info.compress_type = zipfile.ZIP_DEFLATED
                    with z.open(info,'w') as target, f.open('rb') as source:
                        shutil.copyfileobj(source,target,1<<20)
        with zipfile.ZipFile(archive) as z:
            check(z.testzip() is None, 'ZIP CRC error')
        checksum = digest(archive)+'  '+archive.name+'\n'
        print(checksum, 'rootfs_b', digest(image))
        archive.replace(out/archive.name)
        (out/'SHA256SUMS.txt').write_text(checksum)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('--from-cache', action='store_true',
                        help='Use the frozen r4 overlay and verify every release file (Windows)')
    args = parser.parse_args()
    build(args.output.resolve(), args.from_cache)
