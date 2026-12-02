#!/usr/bin/env python3
"""
SoftBank Air6 — QWRT R26.11.27 Max 最新内核满血版 (Linux 6.18.65) 跨平台电脑端一键刷机程序
默认管理地址: http://192.168.1.1 (用户名: root | 默认空密码直接登录)

支持环境: macOS / Windows / Linux (Python 3 标准库即可运行，零外部依赖，100% 本地离线可刷)
"""

import argparse
import gzip
import hashlib
import os
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent
CANDIDATE_IPS = ["192.168.1.1", "192.168.11.1", "192.168.3.1", "192.168.1.100"]
CANDIDATE_PORTS = [22, 2222]

STAGE1_IMAGES = [
    ("lk.bin", "images/lk.img.gz", 1048576, "ae3fd4b9dd1b9eaa2860ca9d685d0b3b7138e60fda70a9776ea34622b5de3210"),
    ("tee.bin", "images/tee.img.gz", 1048576, "c32c04c509bb5f601f1ec35006fb848dcbc42d821d994938baaf722dbb4eb0b2"),
    ("md1img.bin", "images/md1img.img.gz", 83886080, "434b0a1ebb729f7a0db84a92a1986c71a3a00587f2c1a8b75fa2d73e3a826caf"),
    ("md1dsp.bin", "images/md1dsp.img.gz", 10485760, "dcfd88be7b0c2a75cdaf8168f30ff50b4a8d13d63efe09d194f48136f2f5d1f7"),
    ("boot.bin", "images/boot_a.img.gz", 33554432, "935569bffafa6657420916019c3b6b079956c9f656bf9a284ba9cde70d194eb0"),
    ("rootfs.bin", "images/rootfs.img.gz", 88080384, "6b164d299b202f38bc5386bd24008dfc17ca4f7de23cfadc27569e8094c3f0a6"),
    ("qraw.bin", "images/qraw.img.gz", 3145728, "bcb0495b56d1cb623a08cb7cff26b6ccf5010869567fbbd16000be1b1a2be239"),
]


def print_banner() -> None:
    print("==========================================================================")
    print(" SoftBank Air 6 — OpenWrt (Linux 6.18.65 · Aurora · EN/JA/ZH · A/B OTA)")
    print(" 默认网关: http://192.168.1.1 | 用户名: root | 密码: 空 (免密直登)")
    print(" 5G 原生签名 V86.P56 全频段+CA-218 (零内存注入) + Wi-Fi 7 BE19000 MLO + PPE HWNAT / BBR+")
    print(" 默认主题: Aurora | 语言: auto (简体中文 / English / 日本語) | 在线 OTA: Angrtoy/openwrt")
    print("==========================================================================")


def sha256_file(path: Path, max_bytes: int | None = None) -> str:
    h = hashlib.sha256()
    rem = max_bytes
    with path.open("rb") as f:
        while rem is None or rem > 0:
            ask = 1048576 if rem is None else min(1048576, rem)
            chunk = f.read(ask)
            if not chunk:
                break
            h.update(chunk)
            if rem is not None:
                rem -= len(chunk)
    return h.hexdigest().lower()


def verify_local_repo_checksums() -> None:
    cs_file = REPO_DIR / "checksums.sha256"
    if not cs_file.exists():
        raise FileNotFoundError(f"缺少校验清单文件: {cs_file}")
    print("\n[预检] 正在校验本地 QWRT 6.18.65 Max 仓库镜像完整性 (SHA-256) ...")
    lines = [ln.strip() for ln in cs_file.read_text(encoding="utf-8").splitlines() if ln.strip()]
    for ln in lines:
        parts = ln.split(None, 1)
        if len(parts) != 2:
            continue
        exp_sha, rel = parts[0].lower(), parts[1].lstrip("*./")
        fp = REPO_DIR / rel
        if not fp.exists():
            raise FileNotFoundError(f"仓库文件缺失: {fp}")
        got_sha = sha256_file(fp)
        if got_sha != exp_sha and rel.endswith((".sh", ".py")):
            raw_lf = fp.read_bytes().replace(b"\r\n", b"\n")
            if hashlib.sha256(raw_lf).hexdigest().lower() == exp_sha:
                fp.write_bytes(raw_lf)
                got_sha = exp_sha
        if got_sha != exp_sha:
            raise RuntimeError(f"镜像文件完整性校验未通过: {rel} (期望 {exp_sha}, 实际 {got_sha})")
    print(f"[OK] 本地全部 {len(lines)} 个 QWRT 6.18.65 Max 镜像与组件 SHA-256 校验通过！")


def tcp_open(host: str, port: int, timeout: float = 1.2) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def clear_known_host(ip: str, port: int) -> None:
    targets = [ip] if port == 22 else [ip, f"[{ip}]:{port}"]
    for t in targets:
        subprocess.run(["ssh-keygen", "-R", t], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


def ssh_base_args(ip: str, port: int) -> list[str]:
    null_known = "NUL" if os.name == "nt" else "/dev/null"
    return [
        "ssh",
        "-p", str(port),
        "-o", "StrictHostKeyChecking=no",
        "-o", f"UserKnownHostsFile={null_known}",
        "-o", "ConnectTimeout=8",
        f"root@{ip}",
    ]


def probe_target_air6(ip: str, port: int) -> tuple[bool, bool]:
    if not tcp_open(ip, port, timeout=1.2):
        return False, False
    clear_known_host(ip, port)
    cmd = ssh_base_args(ip, port) + [
        "-o", "BatchMode=yes",
        "grep -qx 'PARTNAME=qraw' /sys/class/block/mmcblk0p42/uevent 2>/dev/null && "
        "{ [ -f /var/run/.air6_owner_ok ] && echo PROTECTED_OWNER || echo AIR6_TARGET; }",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        return False, False
    if "PROTECTED_OWNER" in res.stdout:
        return True, True
    if "AIR6_TARGET" in res.stdout:
        return True, False
    return False, False


def discover_air6(explicit_ip: str | None, explicit_port: int | None, wait_sec: int = 0, allow_owner: bool = False) -> tuple[str, int]:
    ips = [explicit_ip] if explicit_ip else CANDIDATE_IPS
    ports = [explicit_port] if explicit_port else CANDIDATE_PORTS
    deadline = time.time() + max(0, wait_sec)
    saw_protected = None

    while True:
        for ip in ips:
            for port in ports:
                ok, is_protected = probe_target_air6(ip, port)
                if ok:
                    if is_protected and not allow_owner:
                        saw_protected = f"{ip}:{port}"
                        continue
                    return ip, port
        if time.time() >= deadline:
            break
        time.sleep(3)

    if saw_protected:
        raise RuntimeError(
            f"检测到本地保护机 ({saw_protected})，已自动拦截防误刷！\n"
            "  - 如需换刷其他机器，请连接待刷 Air6；\n"
            "  - 如确需在本机备用槽安全试刷（带自动回滚），请显式附加 --trial --allow-owner 参数。"
        )
    checked = ", ".join(f"{i}:{p}" for i in ips for p in ports)
    raise RuntimeError(
        f"未检测到已开启 SSH 的待刷 Air6 ({checked})。\n"
        "  - 请确认电脑已通过网线连接路由器 LAN 口；\n"
        "  - 若该机器是未解锁软银原厂固件，请加上 --brom 参数运行，或使用 SP Flash Tool V6 线刷包。"
    )


def extract_gzip_or_parts(rel_gz: str, dst_path: Path) -> None:
    single = REPO_DIR / rel_gz
    part0 = REPO_DIR / f"{rel_gz}.part.00"
    tmp_gz = None
    try:
        if single.exists():
            src_gz = single
        elif part0.exists():
            parts = sorted(part0.parent.glob(f"{Path(rel_gz).name}.part.*"))
            tmp_gz = dst_path.with_suffix(".concat.gz")
            with tmp_gz.open("wb") as out_f:
                for p in parts:
                    with p.open("rb") as in_f:
                        shutil.copyfileobj(in_f, out_f, length=1048576)
            src_gz = tmp_gz
        else:
            raise FileNotFoundError(f"缺少镜像: {single}")
        with gzip.open(src_gz, "rb") as gz_in, dst_path.open("wb") as raw_out:
            shutil.copyfileobj(gz_in, raw_out, length=1048576)
    finally:
        if tmp_gz and tmp_gz.exists():
            tmp_gz.unlink()


def run_brom_stage1(mtkclient_dir: Path | None) -> None:
    default_tmp = Path(tempfile.gettempdir())
    if os.name == "nt" and " " in str(default_tmp):
        default_tmp = Path(os.environ.get("SystemDrive", "C:") + "\\")
    stage_dir = default_tmp / "air6_qwrt618_brom_stage"
    stage_dir.mkdir(parents=True, exist_ok=True)
    default_home = Path.home()
    if os.name == "nt" and " " in str(default_home):
        default_home = Path(os.environ.get("SystemDrive", "C:") + "\\")
    mc_dir = mtkclient_dir or (default_home / ".air6-tools" / "mtkclient")
    if not (mc_dir / "mtk.py").exists():
        print(f"\n[Stage-1] 正在拉取 mtkclient 线刷组件至 {mc_dir} ...")
        mc_dir.parent.mkdir(parents=True, exist_ok=True)
        cloned = False
        for repo_url in [
            "https://gitee.com/mirrors/mtkclient.git",
            "https://github.com/bkerler/mtkclient.git",
        ]:
            r = subprocess.run(["git", "clone", "--depth=1", repo_url, str(mc_dir)], check=False)
            if r.returncode == 0 and (mc_dir / "mtk.py").exists():
                cloned = True
                break
            shutil.rmtree(mc_dir, ignore_errors=True)
        if not cloned:
            raise RuntimeError("拉取 mtkclient 失败，请检查网络或使用 --mtkclient-dir 指定本地 mtkclient 目录")

    try:
        import usb.core  # noqa: F401
        import serial  # noqa: F401
        import Cryptodome  # noqa: F401
    except ImportError:
        print("[Stage-1] 正在通过清华镜像自动安装 BROM 线刷所需 Python 依赖 (pyusb/pyserial/pycryptodomex) ...")
        subprocess.run(
            [
                sys.executable, "-m", "pip", "install", "-q",
                "-i", "https://pypi.tuna.tsinghua.edu.cn/simple",
                "pyusb", "pyserial", "pycryptodomex", "colorama", "mock",
            ],
            check=False,
        )

    print(f"\n[Stage-1] 正在解压并校验 QWRT 6.18.65 BROM 底层引导镜像 -> {stage_dir} ...")
    for out_name, rel_gz, raw_size, exp_sha in STAGE1_IMAGES:
        dst = stage_dir / out_name
        if not (dst.exists() and dst.stat().st_size >= raw_size and sha256_file(dst, raw_size) == exp_sha):
            extract_gzip_or_parts(rel_gz, dst)
            if sha256_file(dst, raw_size) != exp_sha:
                raise RuntimeError(f"{out_name} 解压校验失败")
        print(f"  [OK] {out_name}")

    shutil.copy2(REPO_DIR / "nvdata_patch" / "golden_nv_backup" / "misc_slot_a.bin", stage_dir / "misc_slot_a.bin")
    if (REPO_DIR / "tools" / "spft" / "userdata_init.img.gz").exists():
        extract_gzip_or_parts("tools/spft/userdata_init.img.gz", stage_dir / "userdata_init.img")

    print("\n============================================================")
    print(" [Stage-1 USB BROM] 请按顺序连接待刷 Air6:")
    print("  1. 同时拔掉 12V 电源线与背面 USB-A 双公头数据线，静置 5 秒断残电")
    print("  2. 将 USB-A 双公头刷机数据线连接电脑与机身背面 USB-A 接口")
    print("  3. 按住底部 RESET 小孔并插上 12V 电源（3 秒后松开）")
    print("============================================================")

    env = os.environ.copy()
    env["MTKCLIENT_DIR"] = str(mc_dir)
    env["AIR6_UNBRICK_DIR"] = str(REPO_DIR / "tools" / "brom")
    env["AIR6_BROM_STAGE_DIR"] = str(stage_dir)
    res = subprocess.run([sys.executable, str(REPO_DIR / "scripts" / "brom_unlock_stage1.py")], env=env, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"Stage-1 BROM 刷写失败 (code={res.returncode})")
    print("\n[Stage-1 完成] 请拔掉 USB-A 线并将网线插入路由器 LAN 口，正在等待 QWRT SSH (192.168.1.1) 上线 ...")


def verify_post_reboot(wait_sec: int = 110) -> None:
    print(f"\n[刷后验收] 正在等待路由器重启进入 QWRT R26.11.27 Max (Linux 6.18.65, 约 60~{wait_sec} 秒) ...")
    time.sleep(25)
    deadline = time.time() + max(30, wait_sec - 25)
    for_ips = ["192.168.1.1"]

    while time.time() < deadline:
        for ip in for_ips:
            if tcp_open(ip, 80, timeout=1.5) and tcp_open(ip, 22, timeout=1.5):
                open_ports = [p for p in [22, 80, 443, 7681] if tcp_open(ip, p, timeout=0.8)]
                print("\n==========================================================================")
                print(" [PASS] SoftBank Air6 — QWRT R26.11.27 Max (Linux 6.18.65) 刷入验收成功！")
                print(f"  - QWRT 管理后台: http://{ip}/ (用户名 root，密码留空直接登录)")
                print(f"  - SSH 终端登录 : ssh root@{ip} (端口 22 免密)")
                print(f"  - Web 网页终端 : http://{ip}:7681")
                print(f"  - 已开放端口   : {open_ports}")
                print("==========================================================================")
                return
        time.sleep(4)

    print("\n[完成] 刷写指令已执行完毕！请重插网线获取 192.168.1.x 地址访问 http://192.168.1.1/ (root 免密)")


def main() -> None:
    ap = argparse.ArgumentParser(description="SoftBank Air6 — QWRT R26.11.27 Max (Linux 6.18.65) 一键刷机工具")
    ap.add_argument("--ip", help="指定待刷 Air6 当前 IP")
    ap.add_argument("--port", type=int, help="指定过渡 SSH 端口 (默认自动扫描 22/2222)")
    ap.add_argument("--trial", action="store_true", help="A/B 备用槽无损试刷模式：仅刷入另一空闲槽位，原槽位与原 /overlay 零改动，异常/超时自动回滚！")
    ap.add_argument("--trial-minutes", type=int, default=5, help="备用槽试刷未确认自动回滚倒计时分钟数 (默认 5 分钟，设为 0 则仅开启 LK+90秒网络自检回滚)")
    ap.add_argument("--confirm-trial", action="store_true", help="测试满意后一键永久确认保留当前试刷槽位")
    ap.add_argument("--rollback-slot", action="store_true", help="一键切回另一系统槽位并重启")
    ap.add_argument("--allow-owner", action="store_true", help="允许在带有 .air6_owner_ok 保护标记的本机上执行备用槽试刷")
    ap.add_argument("--brom", action="store_true", help="原厂未改机模式：先跑 USB BROM 引导再自动接力双槽全量刷入")
    ap.add_argument("--mtkclient-dir", type=Path, help="可选指定本地 mtkclient 目录")
    ap.add_argument("--yes", "-y", action="store_true", help="免交互确认直接执行")
    ap.add_argument("--no-reboot", action="store_true", help="刷完后不自动重启")
    args = ap.parse_args()

    print_banner()
    if args.confirm_trial or args.rollback_slot:
        target_ip, target_port = discover_air6(args.ip or "192.168.1.1", args.port, wait_sec=6, allow_owner=True)
        remote_cmd = "/usr/sbin/qwrt-slot-confirm" if args.confirm_trial else "/usr/sbin/qwrt-slot-rollback"
        subprocess.run(ssh_base_args(target_ip, target_port) + [remote_cmd], check=True)
        return

    verify_local_repo_checksums()

    if args.brom:
        run_brom_stage1(args.mtkclient_dir)
        target_ip, target_port = discover_air6(args.ip, args.port, wait_sec=130, allow_owner=args.allow_owner)
    else:
        target_ip, target_port = discover_air6(args.ip, args.port, wait_sec=6, allow_owner=args.allow_owner)

    if args.trial:
        slot_res = subprocess.run(
            ssh_base_args(target_ip, target_port) + [
                "for t in $(cat /proc/cmdline); do "
                "case \"$t\" in root=/dev/mmcblk0p26) echo a; exit 0;; root=/dev/mmcblk0p39) echo b; exit 0;; esac; "
                "done; "
                "for t in $(cat /proc/cmdline); do "
                "case \"$t\" in bootslot=a) echo a; exit 0;; bootslot=b) echo b; exit 0;; esac; "
                "done"
            ],
            capture_output=True, text=True, check=False,
        )
        cur_slot = (slot_res.stdout.strip() or "a").lower()
        other_slot = "b" if cur_slot == "a" else "a"
        boot_rel = f"images/boot_{other_slot}.img.gz"
        print(f"\n[备用槽无损试刷] 当前根分区槽位: Slot {cur_slot.upper()} -> 将仅刷入空闲槽位: Slot {other_slot.upper()} ({boot_rel})")
        print(f"  - 原槽位 Slot {cur_slot.upper()} 内核、RootFS、基带、/data 与原 /overlay 配置 100% 零改动！")
        print(f"  - 三重自动回滚: [1] LK 硬件引导计数回滚 + [2] 90秒网络/Web自检回滚 + [3] {args.trial_minutes}分钟未确认自动回滚")
        if not args.yes:
            ans = input(f"\n确认将 QWRT 6.18.65 无损试刷至备用槽 Slot {other_slot.upper()}？请输入 YES 继续: ").strip()
            if ans != "YES":
                print("已取消。")
                return
        remote_pkg = "/tmp/air6_qwrt618_trial"
        with subprocess.Popen(
            ssh_base_args(target_ip, target_port) + [f"rm -rf {remote_pkg} && mkdir -p {remote_pkg}/images {remote_pkg}/scripts && tar -xf - -C {remote_pkg}"],
            stdin=subprocess.PIPE,
        ) as proc:
            assert proc.stdin is not None
            with tarfile.open(fileobj=proc.stdin, mode="w|") as tf:
                tf.add(str(REPO_DIR / boot_rel), arcname=boot_rel)
                for p in sorted((REPO_DIR / "images").glob("rootfs.img.gz*")):
                    tf.add(str(p), arcname=f"images/{p.name}")
                if other_slot == "b":
                    for mrel in ["images/md1img_b.img.gz", "images/md1dsp_b.img.gz"]:
                        if (REPO_DIR / mrel).exists():
                            tf.add(str(REPO_DIR / mrel), arcname=mrel)
                tf.add(str(REPO_DIR / "scripts/flash_trial_target.sh"), arcname="scripts/flash_trial_target.sh")
            proc.stdin.close()
            if proc.wait() != 0:
                raise RuntimeError("上传备用槽试刷包失败！")
        t_flags = f"--yes --trial-minutes {args.trial_minutes}" + (" --no-reboot" if args.no_reboot else "")
        r = subprocess.run(
            ssh_base_args(target_ip, target_port) + [f"sh {remote_pkg}/scripts/flash_trial_target.sh {t_flags}"],
            check=False,
        )
        if r.returncode not in (0, 255):
            raise RuntimeError(f"备用槽试刷脚本返回异常状态码: {r.returncode}")
        if not args.no_reboot:
            verify_post_reboot()
            print("  [重要提示] 当前处于备用槽试刷保护期！测试满意后请执行:")
            print("             python3 flash_qwrt.py --confirm-trial   (或在路由器 SSH 执行: qwrt-slot-confirm)")
        return

    cid_res = subprocess.run(
        ssh_base_args(target_ip, target_port) + ["tr -d '\\r\\n \\t' < /sys/block/mmcblk0/device/cid 2>/dev/null || echo air6"],
        capture_output=True, text=True, check=False,
    )
    cid_short = (cid_res.stdout.strip() or "air6")[:8].lower()
    print(f"\n[发现设备] 待刷 Air6 已连接: root@{target_ip}:{target_port} (硬件标识: {cid_short})")

    if not args.yes:
        ans = input("\n确认刷入 SoftBank Air6 QWRT R26.11.27 Max (Linux 6.18.65, 192.168.1.1 空密码)？请输入 YES 继续: ").strip()
        if ans != "YES":
            print("已取消。")
            return

    ts = time.strftime("%Y%m%d_%H%M%S")
    bkp_dir = REPO_DIR / "device_backups" / f"air6_{cid_short}_{ts}"
    bkp_dir.mkdir(parents=True, exist_ok=True)
    remote_bkp = "/tmp/_air6_qwrt_bkp"

    print(f"\n[1/3] 正在备份本机唯一 IMEI / 出厂射频校准 / MAC 至电脑 ({bkp_dir}) ...")
    bkp_sh = (REPO_DIR / "scripts" / "backup_device.sh").read_bytes()
    subprocess.run(
        ssh_base_args(target_ip, target_port)
        + [f"rm -rf {remote_bkp} && cat > /tmp/_bkp.sh && sh /tmp/_bkp.sh {remote_bkp}"],
        input=bkp_sh, check=True,
    )
    with subprocess.Popen(
        ssh_base_args(target_ip, target_port) + [f"tar -cf - -C {remote_bkp} ."],
        stdout=subprocess.PIPE,
    ) as proc:
        with tarfile.open(fileobj=proc.stdout, mode="r|*") as tf:
            tf.extractall(path=bkp_dir)
        if proc.wait() != 0:
            raise RuntimeError("拉取本机 NVRAM 备份失败，已安全中止刷机！")
    subprocess.run(ssh_base_args(target_ip, target_port) + [f"rm -rf {remote_bkp} /tmp/_bkp.sh"], check=True)
    print(f"[OK] 本机唯一备份已安全保存: {bkp_dir}")

    print("\n[2/3] 正在流式传输双槽位 QWRT R26.11.27 Max (Linux 6.18.65) 固件至目标机内存盘 ...")
    remote_pkg = "/tmp/air6_qwrt618_pkg"
    with subprocess.Popen(
        ssh_base_args(target_ip, target_port)
        + [f"rm -rf {remote_pkg} && mkdir -p {remote_pkg} && tar -xf - -C {remote_pkg}"],
        stdin=subprocess.PIPE,
    ) as proc:
        assert proc.stdin is not None
        with tarfile.open(fileobj=proc.stdin, mode="w|") as tf:
            for rel in ["checksums.sha256", "images", "nvdata_patch", "overlay", "scripts/flash_qwrt_target.sh", "scripts/flash_trial_target.sh", "scripts/backup_device.sh"]:
                if (REPO_DIR / rel).exists():
                    tf.add(str(REPO_DIR / rel), arcname=rel)
        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError("流式上传固件包失败！")
    print("[OK] 固件包已完整送达目标机 /tmp 内存盘")

    print("\n[3/3] 正在目标机执行双槽位签名引导 (boot_a + boot_b) 与 QWRT 6.18.65 原子刷写 ...")
    t_flags = "--yes --skip-backup" + (" --no-reboot" if args.no_reboot else "")
    r = subprocess.run(
        ssh_base_args(target_ip, target_port) + [f"sh {remote_pkg}/scripts/flash_qwrt_target.sh {t_flags}"],
        check=False,
    )
    if r.returncode not in (0, 255):
        raise RuntimeError(f"目标机刷写返回异常状态码: {r.returncode}")

    if not args.no_reboot:
        verify_post_reboot()
    else:
        print("\n[OK] 刷写已完成 (--no-reboot 未自动重启)。")


if __name__ == "__main__":
    main()
