"""Compile the offline Windows launcher against the published, unchanged RC4 archive."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED

from build_air6_spft import EDITIONS, ASSETS, NAME, targets, geometry, digest, check

BASE = '2216d23838a30b5b5bd979d1e6209c592a35db9636e883357564b06d7787def4'
ORIGINAL = NAME + '/'
EXE = 'Air6-Auto.exe'
LABEL = 'Air6-RC4-Auto'
PROTECT = {'pgpt','sgpt','preloader','preloader_backup','qraw','raw1','raw2','nvdata',
           'nvram','nvcfg','protect1','protect2','seccfg','air6_b_data','air6_b_meta'}


def manifest(z):
    def read(key):
        return z.read(ORIGINAL+key)

    def checksum(parts):
        value = hashlib.sha256()
        for path in parts:
            with z.open(ORIGINAL+path) as src:
                for data in iter(lambda: src.read(1 << 20), b''):
                    value.update(data)
        return value.hexdigest()

    pack = lambda data: base64.b64encode(data).decode('ascii')
    tools = {k[len(ORIGINAL+'SPFlashTool/'):]: checksum([k[len(ORIGINAL):]])
             for k in z.namelist() if k.startswith(ORIGINAL+'SPFlashTool/') and k.endswith(('.exe','.dll'))}
    files = {k[len(ORIGINAL+'files/'):]: checksum([k[len(ORIGINAL):]]) for k in z.namelist()
             if k.startswith(ORIGINAL+'files/') and k.endswith(('.img','.xsd','DA_BR.bin')) and not k.endswith('/qraw.img')}
    options = read('SPFlashTool/option.ini')
    for key in (b'Download_Only=true', b'Firmware_Upgrade=false', b'Format_All_Download=false'):
        check(key in options.splitlines(), 'Unexpected download setting')
    result = dict(tools=tools, files=files, options=pack(options), layouts={})
    roots = {}
    for edition, (_, _, layer, _) in EDITIONS.items():
        xml = ET.fromstring(read('files/'+edition+'/scatter.in'))
        selected = targets(edition)
        del selected['qraw']
        check(not PROTECT.intersection(selected), 'Unexpected protected partition')
        nodes = xml.findall('.//partition_index')
        parts = geometry(edition)
        check(len(nodes) == len(parts), edition)
        table = []
        for node, (part, start, length) in zip(nodes, parts):
            check(node.findtext('partition_name') == part and
                  int(node.findtext('partition_size'), 0) == length and
                  all(int(node.findtext(k), 0) == start for k in ('physical_start_addr','linear_start_addr')), part)
            if part == 'qraw':
                for k, v in dict(file_name='NONE', is_download='false', is_upgradable='false',
                                 operation_type='PROTECTED').items():
                    node.find(k).text = v
            check(node.findtext('is_download') == str(part in selected).lower(), part)
            check(node.findtext('file_name') == selected.get(part,'NONE'), part)
            if part in selected:
                check(node.findtext('region')=='EMMC_USER' and node.findtext('operation_type')=='UPDATE', part)
                table.append([part,selected[part],str(length)])
        check(len(table) == (30 if edition=='Single' else 32), edition)
        if layer not in roots:
            roots[layer] = checksum(['files/system.bin','files/'+layer+'.bin'])
        result['layouts'][edition] = dict(layer=layer, root=roots[layer], table=table,
            flash=pack(read('files/'+edition+'/flash.in')),
            scatter=pack(ET.tostring(xml, encoding='utf-8', xml_declaration=True, short_empty_elements=False)))
    return result


def compile_launcher(zip_path, out):
    check(digest(zip_path) == BASE, 'Use the original GitHub RC4 ZIP')
    with ZipFile(zip_path) as z, tempfile.TemporaryDirectory() as tmp:
        config = Path(tmp)/'config.json'
        config.write_text(json.dumps(manifest(z)),encoding='ascii')
        framework = Path(os.environ['SystemRoot'])/'Microsoft.NET/Framework64/v4.0.30319'
        refs = ['System.Windows.Forms','System.Drawing','System.Web.Extensions','System.Management']
        args = [str(framework/'csc.exe'), '/nologo', '/target:winexe','/platform:anycpu','/optimize+',
                '/codepage:65001','/out:'+str(out/EXE), '/resource:'+str(config)+',config']
        args += ['/r:'+ref+'.dll' for ref in refs]
        args += ['/r:'+str(framework/'WPF'/(ref+'.dll')) for ref in
                 ('UIAutomationClient','UIAutomationTypes','WindowsBase')]
        subprocess.run(args+[str(ASSETS/'Auto.cs')],check=True)


def bundle(zip_path, out):
    check(digest(zip_path)==BASE, 'Use the original GitHub RC4 ZIP')
    with ZipFile(zip_path) as src:
        for kind in ('Launcher','Full'):
            path = out/(LABEL+'-'+kind+'.zip')
            with ZipFile(path,'w',compression=ZIP_DEFLATED) as dest:
                prefix = LABEL+'/' if kind=='Full' else ''
                dest.write(out/EXE,prefix+EXE)
                dest.writestr(prefix+'Auto-README.txt',(ASSETS/'Auto.txt').read_text(encoding='utf-8').replace('\n','\r\n').encode('utf-8-sig'))
                if kind=='Full':
                    for key in src.namelist():
                        rel=key[len(ORIGINAL):]
                        if rel.startswith(('files/','SPFlashTool/')) or rel in ('Components.txt','air6-health.sh'):
                            if rel.endswith(('/qraw.img','/scatter.in','/flash.in')):
                                continue
                            with src.open(key) as source, dest.open(prefix+rel,'w') as target:
                                shutil.copyfileobj(source,target,1<<20)
            with ZipFile(path) as archive:
                check(archive.testzip() is None, 'Bad ZIP CRC')
            print(digest(path)+'  '+path.name)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('zip',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--bundle-only',action='store_true')
    args = parser.parse_args()
    args.output.mkdir(exist_ok=True,parents=True)
    if not args.bundle_only:
        compile_launcher(args.zip,args.output)
    bundle(args.zip,args.output)
