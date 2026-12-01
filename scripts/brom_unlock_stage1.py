#!/usr/bin/env python3
"""
SoftBank Air6 (MediaTek T830 / MT6990) — Stage-1 BROM 硬件引导刷写工具

功能:
  - 修复 mtkclient XML writeflash 多批次上传尾包多余 OK\0 导致的挂起问题。
  - 一次性刷入 Slot A 基础引导链 + OpenWrt 过渡系统 + qraw (DRDI Set 8，杜绝 DASAN A775
    首次引导落入 Set 4 产生 UL1 NVRAM 缓存不一致) + misc，并自动重启进入 OpenWrt。
"""
import os
import sys
from pathlib import Path

MTKCLIENT_DIR = Path(os.environ.get(
    "MTKCLIENT_DIR",
    str(Path.home() / ".air6-tools" / "mtkclient"),
))
TOOL_DIR = Path(os.environ.get(
    "AIR6_UNBRICK_DIR",
    str(Path(__file__).resolve().parent.parent / "tools" / "brom"),
))
DA_LOADER = TOOL_DIR / "DA_BR_patched.bin"
PRELOADER_BIN = TOOL_DIR / "preloader.bin"
STAGE_DIR = Path(os.environ.get("AIR6_BROM_STAGE_DIR", "/tmp/air6_brom_stage"))

for s in [MTKCLIENT_DIR / ".state", TOOL_DIR / ".state", Path("/tmp/.state")]:
    if s.exists():
        s.unlink()

os.chdir(MTKCLIENT_DIR)
sys.path.insert(0, str(MTKCLIENT_DIR))

from mtkclient.Library.DA.xmlflash.xml_lib import DAXML, DwnFile, FileSysOp
from mtkclient.Library.gui_utils import progress


def fixed_writeflash(self, addr, length, filename, offset=0, parttype=None, wdata=None, display=True):
    fh = None
    if filename != "":
        if os.path.exists(filename):
            fsize = os.stat(filename).st_size
            length = min(fsize, length)
            if length % 512 != 0:
                length += 512 - (length % 512)
            fh = open(filename, "rb")
            fh.seek(offset)
        else:
            self.error(f"Filename doesn't exist: {filename}, aborting flash write.")
            return False
    partinfo = self.daconfig.storage.get_storage(parttype, length)
    if not partinfo:
        self.error(f"WRITE-FLASH storage lookup failed: parttype={parttype!r}, length={length}")
        if fh:
            fh.close()
        return False
    storage, parttype, rlength = partinfo

    sent = self.send_command(self.cmd.cmd_write_flash(partition=parttype, offset=addr, mem_length=length), noack=True)
    if sent is not True:
        self.error(f"WRITE-FLASH send_command failed: {sent!r}")
        if fh:
            fh.close()
        return False

    cmd, fileopresult = self.get_command_result()
    if type(fileopresult) is not FileSysOp or fileopresult.key != "FILE-SIZE":
        self.error(f"WRITE-FLASH expected FILE-SIZE, got cmd={cmd!r}, res={fileopresult!r}")
        if fh:
            fh.close()
        return False

    self.ack_value(length)
    if fh:
        data = fh.read(length)
        fh.close()
    else:
        data = wdata
    if len(data) % 512 != 0:
        data += b"\x00" * (512 - (len(data) % 512))

    sent_offset = 0
    pg = progress(total=len(data), prefix="Upload:", guiprogress=self.mtk.config.guiprogress)
    while True:
        cmd, result = self.get_command_result()
        if type(result) is DwnFile:
            packet_length = result.packet_length
            if ":" in result.source_file:
                tmp = result.source_file.split(":")[2]
                batch_len = min(int(tmp[2:], 16), len(data) - sent_offset)
            else:
                batch_len = len(data) - sent_offset
            self.ack_value(batch_len)
            resp = self.get_response()
            if resp != "OK":
                self.error(f"Error on batch ACK at {hex(sent_offset)}: {resp!r}")
                return False
            rem = batch_len
            while rem > 0:
                self.ack_value(0)
                resp = self.get_response()
                if "OK" not in resp:
                    self.error(f"Error on chunk ACK0 at {hex(sent_offset)}: {resp!r}")
                    return False
                chunk = data[sent_offset:sent_offset + min(packet_length, rem)]
                self.xsend(data=chunk)
                resp = self.get_response()
                if "OK" not in resp:
                    self.error(f"Error on chunk write at {hex(sent_offset)}: {resp!r}")
                    return False
                sent_offset += len(chunk)
                rem -= len(chunk)
                if display:
                    pg.update(len(chunk))
        elif cmd == "CMD:END":
            self.ack()
            if display:
                pg.done()
            scmd, _ = self.get_command_result()
            if result == "OK" and scmd == "CMD:START":
                return True
            self.error(f"WRITE-FLASH ended with result={result!r}, next={scmd!r}")
            return False
        else:
            self.error(f"WRITE-FLASH unexpected cmd={cmd!r}, result={result!r}")
            return False


DAXML.writeflash = fixed_writeflash

script_file = STAGE_DIR / "brom_cmds.txt"
cmds = [
    f"w lk_a {STAGE_DIR / 'lk.bin'}",
    f"w tee_a {STAGE_DIR / 'tee.bin'}",
    f"w md1img_a {STAGE_DIR / 'md1img.bin'}",
    f"w md1dsp_a {STAGE_DIR / 'md1dsp.bin'}",
    f"w boot_a {STAGE_DIR / 'boot.bin'}",
    f"w rootfs_a {STAGE_DIR / 'rootfs.bin'}",
    f"w qraw {STAGE_DIR / 'qraw.bin'}",
    f"w misc {STAGE_DIR / 'misc_slot_a.bin'}",
    *([f"w user_data {STAGE_DIR / 'userdata_init.img'}"] if (STAGE_DIR / "userdata_init.img").exists() else []),
    "reset",
]
script_file.write_text("\n".join(cmds) + "\n", encoding="utf-8")

print("[*] Starting mtkclient Slot-A + qraw write listener (fixed XML writeflash) now...", flush=True)

sys.argv = [
    str(MTKCLIENT_DIR / "mtk.py"),
    "--stock",
    "--loader", str(DA_LOADER),
    "--preloader", str(PRELOADER_BIN),
    "script", str(script_file),
]

import runpy
runpy.run_path(str(MTKCLIENT_DIR / "mtk.py"), run_name="__main__")
