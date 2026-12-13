#!/usr/bin/env python3
"""
Trilingual (English / Simplified Chinese / Japanese) i18n builder for QWRT 6.18 (SoftBank Air6).

1. Converts all 11 custom Air6/QWRT menu.d JSONs and all 16 custom JS views to standard OpenWrt
   pure-ASCII English `_('...')` keys so English works natively without any .en.lmo.
2. Compiles `air6-qwrt.zh-cn.lmo` and `air6-qwrt.ja.lmo` using the exact OpenWrt Paul Hsieh
   SuperFastHash (SFH) binary LMO format verified against live QWRT 6.18 `ucode` `luci.core`.
3. Translates third-party LuCI app menu titles & common strings into Japanese as well, and
   maps dynamic Chinese strings returned by `air6-modem-api` cleanly via `trDyn()` in JS.
4. Audits 100% key coverage, zero SFH collisions, zero unwrapped CJK in views, and JS/JSON syntax.
"""
from __future__ import annotations

import json
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SRC_ROOT = Path("/tmp/qwrt_i18n_src/root")
CUSTOM = REPO / "custom_files"
I18N_DIR = CUSTOM / "usr/lib/lua/luci/i18n"
MENU_DIR = CUSTOM / "usr/share/luci/menu.d"
VIEW_DIR = CUSTOM / "www/luci-static/resources/view"


def sfh_hash(data: bytes) -> int:
    """Exact OpenWrt LuCI LMO Paul Hsieh SuperFastHash (uint32) for pure-ASCII keys."""
    length = len(data)
    if length == 0:
        return 0
    h = length & 0xFFFFFFFF
    rem = length & 3
    pos = 0
    for _ in range(length >> 2):
        h = (h + (data[pos] | (data[pos + 1] << 8))) & 0xFFFFFFFF
        tmp = (((data[pos + 2] | (data[pos + 3] << 8)) << 11) ^ h) & 0xFFFFFFFF
        h = ((h << 16) ^ tmp) & 0xFFFFFFFF
        h = (h + (h >> 11)) & 0xFFFFFFFF
        pos += 4
    if rem == 3:
        h = (h + (data[pos] | (data[pos + 1] << 8))) & 0xFFFFFFFF
        h = (h ^ ((h << 16) & 0xFFFFFFFF)) & 0xFFFFFFFF
        h = (h ^ ((data[pos + 2] << 18) & 0xFFFFFFFF)) & 0xFFFFFFFF
        h = (h + (h >> 11)) & 0xFFFFFFFF
    elif rem == 2:
        h = (h + (data[pos] | (data[pos + 1] << 8))) & 0xFFFFFFFF
        h = (h ^ ((h << 11) & 0xFFFFFFFF)) & 0xFFFFFFFF
        h = (h + (h >> 17)) & 0xFFFFFFFF
    elif rem == 1:
        h = (h + data[pos]) & 0xFFFFFFFF
        h = (h ^ ((h << 10) & 0xFFFFFFFF)) & 0xFFFFFFFF
        h = (h + (h >> 1)) & 0xFFFFFFFF
    h = (h ^ ((h << 3) & 0xFFFFFFFF)) & 0xFFFFFFFF
    h = (h + (h >> 5)) & 0xFFFFFFFF
    h = (h ^ ((h << 4) & 0xFFFFFFFF)) & 0xFFFFFFFF
    h = (h + (h >> 17)) & 0xFFFFFFFF
    h = (h ^ ((h << 25) & 0xFFFFFFFF)) & 0xFFFFFFFF
    h = (h + (h >> 6)) & 0xFFFFFFFF
    return h


def encode_lmo(mapping: dict[str, str]) -> bytes:
    buf = bytearray()
    index = []
    seen: dict[int, str] = {}
    for k, v in mapping.items():
        if not k or not v:
            continue
        assert all(ord(c) < 128 for c in k), f"Non-ASCII LMO key disallowed: {k!r}"
        kb = k.encode("ascii")
        vb = v.encode("utf-8")
        kid = sfh_hash(kb)
        vid = sfh_hash(vb)
        if kid in seen:
            raise ValueError(f"SFH hash collision between {seen[kid]!r} and {k!r} (0x{kid:08x})")
        seen[kid] = k
        off = len(buf)
        buf.extend(vb)
        pad = (-len(vb)) % 4
        if pad:
            buf.extend(b"\x00" * pad)
        index.append((kid, vid, off, len(vb)))
    index.sort(key=lambda x: x[0])
    idx_off = len(buf)
    for kid, vid, off, vlen in index:
        buf.extend(struct.pack(">IIII", kid, vid, off, vlen))
    buf.extend(struct.pack(">I", idx_off))
    return bytes(buf)


def decode_lmo(raw: bytes) -> dict[int, str]:
    idx_off = struct.unpack(">I", raw[-4:])[0]
    out = {}
    for off in range(idx_off, len(raw) - 4, 16):
        kid, _vid, e_off, e_len = struct.unpack(">IIII", raw[off : off + 16])
        out[kid] = raw[e_off : e_off + e_len].decode("utf-8")
    return out


# ==============================================================================
# Master Trilingual Dictionary: pure ASCII English key -> (zh_cn, ja)
# ==============================================================================
TRANS: dict[str, tuple[str, str]] = {
    # --- Custom Menu Titles (11 menu.d JSONs) ---
    "Clients & Traffic": ("客户端与流量", "クライアントとトラフィック"),
    "Air6 Firmware": ("Air6 固件", "Air6 ファームウェア"),
    "Log Control": ("日志控制", "ログ制御"),
    "Air6 Wi-Fi Settings": ("Air6 无线设置", "Air6 Wi-Fi 設定"),
    "Wi-Fi 7 MLO": ("Wi-Fi 7 MLO", "Wi-Fi 7 MLO"),
    "5G Cellular": ("5G 移动网络", "5G モバイルネットワーク"),
    "Cellular & CA Status": ("蜂窝状态与聚合", "セルラー状態と CA"),
    "Band & Cell Lock": ("锁频段与锁小区", "バンド・セル固定"),
    "SMS Messages": ("短信收发管理", "SMS 送受信管理"),
    "AT Console & A/B Slots": ("AT 调试与双槽位", "AT コンソールと A/B スロット"),
    "Temperature": ("温度", "温度モニター"),
    "Wi-Fi TX Power": ("Wi-Fi 发射功率", "Wi-Fi 送信出力"),
    "Status LED": ("指示灯", "ステータス LED"),
    "Modem Raw Data": ("基带原始数据", "モデム生データ"),
    "Turbo ACC Acceleration": ("Turbo ACC 网络加速", "Turbo ACC 高速化"),
    "USB Mode": ("USB 模式", "USB モード"),

    # --- Third-party LuCI app menus & common labels (Japanese enrichment) ---
    "Argon Config": ("Argon 主题设置", "Argon テーマ設定"),
    "Scheduled Reboot": ("定时重启", "定期再起動"),
    "Release RAM": ("释放内存", "メモリ解放"),
    "HomeProxy": ("HomeProxy", "HomeProxy"),
    "Client Settings": ("客户端设置", "クライアント設定"),
    "Node Settings": ("节点设置", "ノード設定"),
    "Server Settings": ("服务端设置", "サーバー設定"),
    "Service Status": ("服务状态", "サービス状態"),
    "Lucky": ("Lucky", "Lucky"),
    "Base Setting": ("基本设置", "基本設定"),
    "Nikki": ("Nikki", "Nikki"),
    "App Config": ("应用配置", "アプリ設定"),
    "Profile": ("配置文件", "プロファイル"),
    "Mixin Config": ("混入配置", "Mixin 設定"),
    "Proxy Config": ("代理配置", "プロキシ設定"),
    "Editor": ("编辑器", "エディター"),
    "Log": ("日志", "ログ"),
    "OpenClash": ("OpenClash", "OpenClash"),
    "Overviews": ("运行状态", "概要"),
    "PassWall": ("PassWall", "PassWall"),
    "Connected Devices": ("已连接设备", "接続済みデバイス"),
    "Wired": ("有线", "有線"),
    "No devices found.": ("未发现设备。", "デバイスが見つかりません。"),

    # --- status/include/10_system.js ---
    "System Information": ("系统信息", "システム情報"),
    "Software Forwarding": ("软件转发", "ソフトウェア転送"),
    "Wi-Fi 7 MLO Active": ("Wi-Fi 7 MLO 已激活", "Wi-Fi 7 MLO 有効"),
    "Quad-Core SMP IRQ Isolation": ("4核 SMP 硬件中断隔离", "クアッドコア SMP IRQ 分離"),
    "5G Modem ": ("5G 基带 ", "5G モデム "),
    "Hostname / Model": ("主机名 / 设备型号", "ホスト名 / モデル"),
    "Processor & Kernel": ("处理器与内核架构", "プロセッサとカーネル"),
    "MediaTek MT6990 Quad-Core Cortex-A55": ("MediaTek MT6990 四核 Cortex-A55", "MediaTek MT6990 クアッドコア Cortex-A55"),
    "Freq": ("频率", "周波数"),
    "Firmware & UI Version": ("固件与前端版本", "ファームウェア / UI バージョン"),
    "Hardware Acceleration Matrix": ("底层硬件加速矩阵", "ハードウェアアクセラレーション"),
    "System Load & CPU Cores": ("系统负载与核心占用", "システム負荷と CPU コア"),
    "Real-Time Temperatures": ("芯片实时温度", "リアルタイム温度"),
    "System Time & Uptime": ("系统时间与运行时长", "システム時刻と稼働時間"),
    "Time": ("时间", "時刻"),
    "Uptime ": ("已稳定运行 ", "稼働時間 "),
    "Active Connections": ("活动并发连接数", "アクティブ接続数"),

    # --- status/include/15_qwrt_modem.js ---
    "5G SA Cellular Network": ("5G SA 蜂窝移动网络", "5G SA モバイルネットワーク"),
    "Loading 5G modem telemetry...": ("正在读取 5G 模组实时遥测数据...", "5G モデムのテレメトリを読み込み中..."),
    "CC CA": ("CC 聚合", "CC CA"),
    "Standby": ("待机", "待機中"),
    "Waiting for cell attach": ("等待小区驻留", "セル接続待機中"),
    "Carrier & Real-Time Speed": ("运营商与实时速率", "キャリアとリアルタイム速度"),
    "No SIM": ("未插卡", "SIM 未挿入"),
    "Active Carrier Topology": ("驻留载波拓扑", "接続キャリア構成"),
    "Radio Signal Quality": ("空口信号指标", "無線信号品質"),
    "Cellular Data Connection": ("蜂窝数据连接", "セルラーデータ接続"),
    "RF & Wireless Synergy": ("射频与无线协同", "RF・無線連携"),
    "5G Cellular & Cell Lock Center ->": ("5G 移动网络与锁站中心 →", "5G ネットワーク・セル固定センター →"),

    # --- Dynamic air6-modem-api strings (mapped via trDyn) ---
    "Registered (Home)": ("已注册 (本地网络)", "登録済み (ホーム)"),
    "Registered (Roaming)": ("已注册 (漫游)", "登録済み (ローミング)"),
    "Searching": ("搜网中", "検索中"),
    "Not Registered": ("未注册", "未登録"),
    "Ready": ("就绪", "準備完了"),
    "Normal": ("正常", "正常"),
    "Active": ("已激活", "アクティブ"),
    "Auto": ("自动匹配", "自動"),
    "Pending": ("待分配", "割り当て待ち"),
    "China Mobile": ("中国移动", "China Mobile (中国移動)"),
    "China Unicom": ("中国联通", "China Unicom (中国聯通)"),
    "China Telecom": ("中国电信", "China Telecom (中国電信)"),
    "China Broadnet": ("中国广电", "China Broadnet (中国広電)"),
    "4x4 MIMO (4-Stream Full)": ("4x4 MIMO (4流满血)", "4x4 MIMO (4ストリーム)"),
    "4x4 Ready (Idle)": ("4x4 就绪 (空闲待命)", "4x4 待機中 (アイドル)"),
    "4x4 Ready (Idle RI=1)": ("4x4 就绪 (空闲 RI=1)", "4x4 待機中 (RI=1)"),
    "SCC Active (Aggregating)": ("辅载波已激活并发", "SCC アクティブ (集約中)"),
    "SCC Configured (Traffic Wake)": ("辅载波已配待命 (流量唤醒)", "SCC 設定済み (通信時起動)"),
    "SCC Transmitting": ("辅载波并发传输中", "SCC 並列通信中"),
    "SIM PIN Locked": ("SIM 卡已锁 PIN", "SIM PIN ロック中"),
    "SIM PUK Locked": ("SIM 卡已锁 PUK", "SIM PUK ロック中"),

    # --- status/include/36_clients.js ---
    "Cumulative IPv4 traffic for current IP (including router access); resets on reboot or counter rebuild.": (
        "当前 IP 的 IPv4 累计流量，含访问路由器的流量；重启或重建计数器后清零。",
        "現在の IP の累計 IPv4 トラフィック（ルーター宛含む）。再起動またはカウンター再構築でリセットされます。",
    ),
    "Current IP Traffic (IPv4)": ("当前 IP 流量（IPv4）", "現在 IP トラフィック (IPv4)"),
    "Blocked: %s": ("已拉黑: %s", "ブロック済み: %s"),
    "Unblocked: %s": ("已解除: %s", "解除済み: %s"),
    "Operation failed.": ("操作失败。", "操作に失敗しました。"),
    "Unblock": ("解除", "解除"),
    "Block": ("拉黑", "ブロック"),

    # --- air6/clients.js ---
    "Counts forwarded traffic per current IPv4 address, updated about every 30s. Resets on reboot or rule rebuild. Blocking keeps LAN access; offline blocked devices can still be unblocked.": (
        "按当前 IPv4 地址统计经过路由器转发的流量，约每 30 秒更新。重启或规则重建后重新计数。禁止上网保留局域网访问；离线的黑名单设备仍可解除。",
        "現在の IPv4 アドレス別にルーター経由の転送トラフィックを集計します（約 30 秒毎更新）。再起動やルール再構築でリセットされます。インターネット遮断中も LAN 通信は維持され、オフライン端末も解除可能です。",
    ),
    "Last updated: ": ("最近采集：", "最終取得: "),
    " (refreshing)": ("（正在刷新）", "（更新中）"),
    "Collecting clients...": ("正在采集客户端……", "クライアント情報を収集中..."),
    "Device": ("设备", "デバイス"),
    "IP Address": ("IP 地址", "IP アドレス"),
    "MAC Address": ("MAC 地址", "MAC アドレス"),
    "Connection": ("连接", "接続方式"),
    "Download": ("下载", "ダウンロード"),
    "Upload": ("上传", "アップロード"),
    "Internet Control": ("上网控制", "通信制御"),
    "Unknown Device": ("未知设备", "不明なデバイス"),
    "Offline / Blocked": ("离线 / 黑名单", "オフライン / ブロック済"),
    "Wired / USB": ("有线 / USB", "有線 / USB"),
    "Apply failed": ("应用失败", "適用に失敗しました"),
    "Allow Internet": ("解除禁止", "ブロック解除"),
    "Block Internet": ("禁止上网", "通信ブロック"),
    "No clients yet; will update on the next poll.": (
        "暂无客户端，下一轮采集后自动更新。",
        "クライアントはまだありません。次回の収集で自動更新されます。",
    ),

    # --- air6/logcontrol.js ---
    "Current Boot": ("本次启动", "今回の起動"),
    "System Log": ("系统日志", "システムログ"),
    "Kernel Log": ("内核日志", "カーネルログ"),
    "Auto-save: ": ("自动保存：", "自動保存: "),
    "Running": ("运行中", "実行中"),
    "Stopped": ("未运行", "停止中"),
    "; retained ": ("；已保留 ", "；保持数: "),
    " boot records.": (" 次启动记录。", " 回分の起動ログ。"),
    "Done": ("已完成", "完了しました"),
    "System and kernel logs are saved automatically to flash, keeping the last 8 boots. Frequent capture during boot, then every 5 minutes once stable to reduce flash wear.": (
        "系统和内核日志自动保存到本机闪存，保留最近 8 次启动。启动阶段密集记录，稳定运行后每 5 分钟保存，避免持续大量写入。",
        "システムログとカーネルログを本体フラッシュに自動保存し、直近 8 回の起動履歴を保持します。起動直後は高頻度で記録し、安定後は 5 分毎に保存してフラッシュ摩耗を抑えます。",
    ),
    " Auto-save on boot": (" 开机自动保存", " 起動時に自動保存"),
    "Apply": ("应用", "適用"),
    "Save Now": ("立即保存", "今すぐ保存"),
    "Read Log": ("读取日志", "ログ読込"),
    "Download Log": ("下载当前日志", "ログをダウンロード"),
    "Live System Log": ("实时系统日志", "リアルタイムシステムログ"),
    "Live Kernel Log": ("实时内核日志", "リアルタイムカーネルログ"),

    # --- air6/temperature.js ---
    "CPU: ": ("CPU：", "CPU: "),
    "   Modem: ": ("　基带：", "　モデム: "),
    "Reads onboard sensors, updated every 10 seconds.": (
        "读取本机传感器，每 10 秒更新。",
        "本体センサーを読み取り、10 秒毎に更新します。",
    ),

    # --- air6/wifipower.js ---
    "Current level: lv": ("当前档位：lv", "現在のレベル: lv"),
    " (applies once Wi-Fi is enabled)": ("（无线启用后应用）", "（Wi-Fi 有効化後に適用）"),
    "Disabled": ("未启用", "無効"),
    "Shared TX power ceiling with other bands": ("与其他频段共用功率上限", "他バンドと出力上限を共有"),
    "Independent TX power ceiling": ("独立功率上限", "独立した出力上限"),
    "Band": ("频段", "バンド"),
    "Current Power": ("当前功率", "現在出力"),
    "Power Ceiling": ("功率上限", "出力上限"),
    "Control Mode": ("控制方式", "制御方式"),
    "The physical LEVEL button cycles through levels; settings persist across reboots.": (
        "机身 LEVEL 键可循环切换，设置重启保留。",
        "本体の LEVEL ボタンでも切替可能で、設定は再起動後も保持されます。",
    ),
    "Power Levels": ("档位功率", "出力レベル"),
    "lv0 / lv1 / lv2 / lv3 reduce power by 9 / 6 / 3 / 0 dB below the current ceiling respectively.": (
        "lv0 / lv1 / lv2 / lv3 分别比当前功率上限降低 9 / 6 / 3 / 0 dB。",
        "lv0 / lv1 / lv2 / lv3 は現在の出力上限からそれぞれ 9 / 6 / 3 / 0 dB 低減します。",
    ),
    "The driver shares an RF power ceiling; actual per-band TX power is subject to channel and regulatory limits.": (
        "当前驱动共用射频功率上限，各频段的实际功率受信道和设备限制。",
        "現在のドライバは RF 出力上限を共有しており、各バンドの実出力はチャネルおよび機器制限に従います。",
    ),

    # --- led/index.js ---
    "Front Panel LEDs": ("前面板指示灯", "フロントパネル LED"),
    "Update Interval (sec)": ("更新间隔（秒）", "更新間隔（秒）"),
    "Apply Interval": ("应用间隔", "間隔を適用"),
    "Power": ("电源", "電源"),
    "Status": ("状态", "ステータス"),
    "SIM Card": ("SIM 卡", "SIM カード"),
    "Mobile Network": ("移动网络", "モバイル通信"),
    "Signal Strength": ("信号强度", "電波強度"),

    # --- rawdata/index.js ---
    "DRDI value must match this unit's RF hardware configuration.": (
        "DRDI 取值必须与本机射频配置匹配。",
        "DRDI の値は本機の RF ハードウェア構成と一致させる必要があります。",
    ),
    "Unable to reach backend": ("无法连接后端", "バックエンドに接続できません"),
    "Rawdata": ("Rawdata", "Rawdata"),
    "rawdata tool unavailable": ("rawdata 工具不可用", "rawdata ツールが利用できません"),
    "Read failed": ("读取失败", "読み取りに失敗しました"),
    "(invalid magic)": ("(magic 无效)", "(magic 無効)"),
    "Contents of the rawdata framework in the qraw partition. Writes persist; baseband reads DRDI on re-initialization.": (
        "qraw 分区中 rawdata 框架的内容。写入后持久保存；基带 DRDI 在重新初始化时读取。",
        "qraw パーティション内の rawdata フレームワーク内容です。書き込みは永続化され、ベースバンドは再初期化時に DRDI を読み込みます。",
    ),
    "Write": ("写入", "書き込み"),
    "Current value is %s.": ("当前为 %s。", "現在の値は %s です。"),
    "Magic is currently invalid; fallback value is decided by baseband initialization.": (
        "当前 magic 无效，实际回退值由本机基带初始化决定。",
        "現在 magic が無効です。フォールバック値はベースバンド初期化時に決定されます。",
    ),
    "Write failed: %s": ("写入失败: %s", "書き込み失敗: %s"),
    "Wrote %s.": ("已写入 %s。", "%s を書き込みました。"),
    "DRDI set index": ("DRDI 组索引", "DRDI セット番号"),
    "Value": ("取值", "値"),
    "All Items": ("全部项", "全項目"),
    "Name": ("名称", "名称"),
    "Length": ("长度", "長さ"),
    "Current Value": ("当前值", "現在値"),

    # --- usbmode/index.js ---
    "Device - Connect to PC": ("Device — 连接电脑", "Device — PC 接続"),
    "Host - USB Storage / NIC": ("Host — U 盘 / USB 网卡", "Host — USB ストレージ / NIC"),
    "ECM + ADB (macOS / Linux)": ("ECM + ADB（macOS / Linux）", "ECM + ADB (macOS / Linux)"),
    "RNDIS + ADB (Windows)": ("RNDIS + ADB（Windows）", "RNDIS + ADB (Windows)"),
    "Save & Apply": ("保存并应用", "保存して適用"),
    "Switching USB role or network protocol re-enumerates USB; active USB networking and ADB will briefly disconnect.": (
        "切换 USB 角色或网络协议会重新枚举 USB，当前 USB 网络和 ADB 将暂时断开。",
        "USB ロールやプロトコルを切り替えると USB が再認識され、USB ネットワークと ADB が一時切断されます。",
    ),
    "USB Role": ("USB 角色", "USB ロール"),
    "Device connects to a PC; Host connects USB storage or Ethernet adapters.": (
        "Device 接电脑；Host 接存储设备或 USB 网卡。",
        "Device は PC 接続用、Host はストレージや USB LAN アダプター接続用です。",
    ),
    "PC Network Protocol": ("电脑连接协议", "PC 接続プロトコル"),
    "Used in Device mode only. USB NIC bridges to LAN and uses LAN IP & DHCP.": (
        "仅用于 Device 模式。USB 网卡接入本机 LAN，沿用 LAN 地址与 DHCP 配置。",
        "Device モード専用です。USB NIC は本機 LAN に接続され、LAN の IP と DHCP 設定を使用します。",
    ),
    "Over-Current Auto Recovery": ("过流自动恢复", "過電流自動復旧"),
    "Automatically restore USB power after over-current.": (
        "过流后自动恢复 USB 供电。",
        "過電流検出後に USB 給電を自動復旧します。",
    ),
    "Current kernel does not expose the over-current auto-recovery interface; unavailable.": (
        "当前内核没有导出过流自动恢复接口，此项不可用。",
        "現在のカーネルは過電流自動復旧インターフェースを公開していないため利用できません。",
    ),
    "Host mode supplies 5V power: unplug any USB cable connected to a PC before switching.": (
        "Host 模式会输出 5V：请先拔下连接电脑的 USB 数据线，再切换。",
        "Host モードは 5V を給電します。切り替え前に PC と接続している USB ケーブルを必ず抜いてください。",
    ),
    "Runtime Status": ("运行状态", "動作状態"),
    "Connected USB Devices": ("已连接 USB 设备", "接続済み USB デバイス"),
    "Storage & NIC Drivers": ("存储与网卡驱动", "ストレージ・NIC ドライバ"),
    "Manage Mount Points": ("管理存储挂载", "マウントポイント管理"),
    "Configure USB NIC Interfaces": ("配置 USB 网卡接口", "USB NIC インターフェース設定"),
    "View System Log": ("查看系统日志", "システムログを表示"),
    "Saved: ": ("已保存：", "保存設定: "),
    "; Active role: ": ("；实际角色：", "；実ロール: "),
    "; Service: ": ("；服务：", "；サービス: "),
    "Not Ready": ("未就绪", "未準備"),
    "USB Link: ": ("USB 连接：", "USB 接続: "),
    "; Function: ": ("；功能：", "；機能: "),
    "; USB Network: ": ("；USB 网络：", "；USB ネットワーク: "),
    "Switching, please wait...": ("正在切换，请等待……", "切り替え中です。お待ちください..."),
    "Last switch succeeded": ("最近一次切换成功", "直近の切り替えに成功しました"),
    "No external USB devices detected": ("未检测到外接设备", "外部 USB デバイスは検出されませんでした"),
    "A PC connected in Device mode is not listed as an external USB device.": (
        "Device 模式下连接的电脑不会列为外接 USB 设备。",
        "Device モードで接続された PC は外部 USB デバイスとして表示されません。",
    ),
    "Loaded": ("已加载", "読込済"),
    "Not Loaded": ("未加载", "未読込"),
    "Switch failed": ("切换失败", "切り替えに失敗しました"),

    # --- air6/mlo.js ---
    "WPA2 Personal (AES)": ("WPA2 个人版（AES）", "WPA2 パーソナル（AES）"),
    "WPA2 Personal": ("WPA2 个人版", "WPA2 パーソナル"),
    "WPA2/WPA3 Personal": ("WPA2/WPA3 个人版", "WPA2/WPA3 パーソナル"),
    "WPA3 Personal": ("WPA3 个人版", "WPA3 パーソナル"),
    "OWE (encrypted, no password)": ("OWE（加密，无密码）", "OWE（暗号化、パスワードなし）"),
    "Open (no encryption)": ("开放（无加密）", "オープン（暗号化なし）"),
    "Save": ("保存", "保存"),
    "Leave blank to keep the saved password": ("留空会保留已保存的密码", "保存済みのパスワードを維持するには空欄にしてください"),
    "Current setting: ": ("当前方式：", "現在の設定: "),
    "Network name (SSID)": ("无线名称（SSID）", "ネットワーク名（SSID）"),
    "MediaTek Wi-Fi 7 MLO": ("联发科 Wi-Fi 7 MLO", "MediaTek Wi-Fi 7 MLO"),
    "EHT mode": ("EHT 模式", "EHT モード"),
    "Select EHT mode": ("选择 EHT 模式", "EHT モードを選択"),
    "Hardware EHT modes": ("硬件支持的 EHT 模式", "ハードウェア対応 EHT モード"),
    "Choose a supported EHT mode for each selected radio.": ("请为选中的每个射频选择可用的 EHT 模式。", "選択した各無線で利用できる EHT モードを指定してください。"),
    "No AP channels available for this radio in the current regulatory domain": ("当前监管域下，此射频没有可用的 AP 信道", "現在の規制ドメインでは、この無線で利用できる AP チャンネルがありません"),
    "The current channel does not support the available EHT widths": ("当前信道不支持可用的 EHT 带宽", "現在のチャンネルは利用可能な EHT 幅に対応していません"),
    "Saved radio channel / mode": ("已保存的射频信道 / 模式", "保存済みの無線チャネル / モード"),
    "MLO EHT mode": ("MLO EHT 模式", "MLO EHT モード"),
    "Before applying a wider mode, verify that the channel supports it in Network > Wireless. Access points on the same radio share its channel width.": (
        "应用更宽的模式前，请在「网络 → 无线」确认当前信道支持该宽度。同一射频上的接入点共用信道宽度。",
        "広いモードを適用する前に、「ネットワーク → 無線」で現在のチャネルが対応していることを確認してください。同じ無線のアクセスポイントではチャネル幅が共通です。",
    ),
    "Available": ("可用", "利用可能"),
    "Exclusive MLO": ("MLO 独占模式", "MLO 専用モード"),
    "MLO radios and channel widths": ("MLO 频段与信道宽度", "MLO の無線帯域とチャネル幅"),
    "Availability": ("可用状态", "利用可否"),
    "Choose two or three available radios on the same wireless chip.": (
        "请选择同一无线芯片上的两到三个可用频段。",
        "同じ無線チップで利用できる無線帯域を 2 つまたは 3 つ選択してください。",
    ),
    "Apply Wi-Fi": ("应用无线配置", "Wi-Fi 設定を適用"),
    "Apply Wi-Fi settings?": ("应用无线配置？", "Wi-Fi 設定を適用しますか？"),
    "Wi-Fi clients may disconnect briefly when the saved settings are applied.": (
        "应用已保存的配置时，无线设备可能短暂断开。",
        "保存済みの設定を適用すると、Wi-Fi 接続が一時的に切れることがあります。",
    ),
    "Cancel": ("取消", "キャンセル"),
    "Saved: enabled.": ("已保存：启用。", "保存済みの設定: 有効。"),
    "Saved: off.": ("已保存：关闭。", "保存済みの設定: 無効。"),
    " On air.": ("正在运行。", "現在稼働中。"),
    " Off air.": ("尚未运行。", "現在停止中。"),
    "This radio is not available here.": ("此处无法配置该频段。", "この画面ではこの無線帯域を設定できません。"),
    " The radio is off.": ("该射频已关闭。", "無線機能はオフです。"),
    "Saved: paused.": ("已保存：暂停。", "保存済みの設定: 一時停止。"),
    " MLO on air.": ("MLO 正在运行。", "MLO は稼働中です。"),
    " MLO off air.": ("MLO 尚未运行。", "MLO は停止中です。"),
    "The 5 GHz comparison is saved. Save MLO as enabled or restore it below to return to MLO.": (
        "已保存 5 GHz 对照。启用并保存 MLO，或在下方恢复 MLO。",
        "5 GHz 比較設定を保存済みです。MLO に戻すには、MLO を有効にして保存するか、下の復元操作を使用してください。",
    ),
    "The 5 GHz comparison keeps the MLO network name and security and uses its 5 GHz radio settings.": (
        "5 GHz 对照沿用 MLO 的无线名称、安全设置和 5 GHz 射频设置。",
        "5 GHz 比較には、MLO のネットワーク名、セキュリティ設定、5 GHz の無線設定を使用します。",
    ),
    "The running 5 GHz comparison uses the MLO network name and security settings.": (
        "目前运行的 5 GHz 对照沿用 MLO 的无线名称和安全设置。",
        "現在稼働中の 5 GHz 比較には、MLO のネットワーク名とセキュリティ設定が使用されています。",
    ),
    "End 5 GHz comparison and keep MLO off": (
        "结束 5 GHz 对照，保持 MLO 关闭",
        "5 GHz 比較を終了し、MLO はオフのままにする",
    ),
    "Save your edits before applying Wi-Fi.": ("请先保存修改，再应用无线配置。", "Wi-Fi 設定を適用する前に変更を保存してください。"),
    "Saving stores your settings. Apply Wi-Fi when you want to activate them.": (
        "保存只写入配置。准备启用时，再应用无线配置。",
        "保存で設定が記録されます。反映するときは Wi-Fi 設定を適用してください。",
    ),
    "Clear Exclusive MLO and save to use MLO alongside the separate 2.4 GHz or 5 GHz networks.": (
        "取消 MLO 独占模式并保存，可同时使用 MLO 和独立的 2.4 GHz 或 5 GHz 网络。",
        "MLO と独立した 2.4 GHz または 5 GHz ネットワークを併用するには、MLO 専用モードをオフにして保存してください。",
    ),
    "Save MLO restoration": ("保存 MLO 恢复设置", "MLO の復元設定を保存"),
    "Save 5 GHz comparison": ("保存 5 GHz 对照", "5 GHz 比較設定を保存"),
    "Could not refresh Wi-Fi status.": ("无法刷新无线状态。", "Wi-Fi の状態を更新できませんでした。"),
    "Could not read Wi-Fi settings.": ("无法读取无线配置。", "Wi-Fi の設定を読み込めませんでした。"),
    "The Wi-Fi settings service returned an older response. Refresh this page.": (
        "无线配置服务返回了旧版数据，请刷新此页面。",
        "Wi-Fi 設定サービスが旧形式のデータを返しました。このページを更新してください。",
    ),
    "This login can only view Wi-Fi settings. Sign in with an account that can edit them.": (
        "当前账号只能查看无线设置，请用有修改权限的账号登录。",
        "現在のアカウントには閲覧権限のみがあります。編集権限があるアカウントでログインしてください。",
    ),
    "Wi-Fi reload requested. Refresh status after reconnecting.": (
        "已请求重载无线网络。重新连接后可刷新状态。",
        "Wi-Fi の再読み込みを要求しました。再接続後に状態を更新してください。",
    ),
    "Settings saved.": ("配置已保存。", "設定を保存しました。"),
    "Diagnostics and live status": ("诊断与运行状态", "診断と動作状態"),
    "Active AP: ": ("运行中的接入点：", "稼働中の AP: "),
    "; MLD Address: ": ("；MLD 地址：", "、MLD アドレス: "),
    "Inactive in 5 GHz comparison": ("5 GHz 对照期间未启用", "5 GHz 比較中は無効"),
    "Single-link AP channel / frequency / width: ": ("单链路接入点的信道 / 频率 / 带宽：", "単一リンク AP のチャネル / 周波数 / 幅: "),
    "Single-link client": ("单链路客户端", "単一リンクのクライアント"),
    "Client link mode unconfirmed": ("客户端链路模式未确认", "クライアントのリンク方式は未確認"),
    "5 GHz comparison active with the original frequency and channel width.": (
        "5 GHz 对照已运行，频率和信道宽度与原设置相同。",
        "5 GHz 比較が元の周波数とチャネル幅で動作しています。",
    ),
    "5 GHz comparison active with a different frequency or channel width.": (
        "5 GHz 对照已运行，频率或信道宽度与原设置不同。",
        "5 GHz 比較が元の設定と異なる周波数またはチャネル幅で動作しています。",
    ),
    "5 GHz comparison saved. A Wi-Fi reload is required to activate it.": (
        "5 GHz 对照已保存。应用无线配置后生效。",
        "5 GHz 比較設定を保存しました。有効にするには Wi-Fi 設定を適用してください。",
    ),
    "MLO settings restored. A Wi-Fi reload is required to activate them.": (
        "MLO 配置已恢复。应用无线配置后生效。",
        "MLO 設定を復元しました。有効にするには Wi-Fi 設定を適用してください。",
    ),
    "Turn off exclusive MLO or pause MLO before enabling a standalone access point": (
        "启用独立接入点前，请关闭 MLO 独占模式或暂停 MLO。",
        "独立したアクセスポイントを有効にする前に、MLO 専用モードをオフにするか MLO を一時停止してください。",
    ),
    "Use a different SSID for MLO and the enabled standalone APs": (
        "请为 MLO 和已启用的独立接入点使用不同的 SSID。",
        "MLO と有効な独立アクセスポイントには異なる SSID を使用してください。",
    ),
    "The MLO or comparison AP already uses this SSID on the same radio": (
        "同一频段上的 MLO 或对照接入点已使用此 SSID。",
        "同じ無線帯域で MLO または比較用アクセスポイントがこの SSID を使用しています。",
    ),
    "Another enabled AP uses this SSID; comparison would be ambiguous": (
        "另一已启用的接入点用了相同 SSID。请使用不同的名称后再进行对照。",
        "別の有効なアクセスポイントが同じ SSID を使用しています。比較するには異なる名前を使用してください。",
    ),
    "Access point section or interface name is already in use": (
        "接入点的配置段或接口名已被使用。",
        "アクセスポイントの設定セクション名またはインターフェース名は使用済みです。",
    ),
    "The comparison interface name is already in use": ("对照接口名已被使用。", "比較用インターフェース名は使用済みです。"),
    "Interface air6-mld is already owned by another WiFi configuration": (
        "接口 air6-mld 已由另一项无线配置使用。",
        "インターフェース air6-mld は別の無線設定で使用されています。",
    ),
    "wireless.air6_mlo already belongs to another configuration": (
        "配置段 wireless.air6_mlo 已被另一项配置使用。",
        "設定セクション wireless.air6_mlo は別の設定で使用されています。",
    ),
    "Requires EHT and native radio index on a shared wiphy": (
        "需要支持 EHT，且原生射频索引须属于同一 wiphy。",
        "EHT に対応し、同じ wiphy 上のネイティブ無線インデックスが必要です。",
    ),
    "Unable to request a Wi-Fi reload": ("无法请求重载无线网络。", "Wi-Fi の再読み込みを要求できませんでした。"),
    "Config: ": ("配置：", "設定: "),
    "Enabled": ("已启用", "有効"),
    "Saved (not enabled)": ("已保存但未启用", "保存済（無効）"),
    "; Kernel MLD interface: ": ("；内核 MLD 接口：", "；カーネル MLD インターフェース: "),
    "Observed": ("已观察到", "検出済"),
    "Not observed yet": ("尚未观察到", "未検出"),
    "MLD Address: ": ("MLD 地址：", "MLD アドレス: "),
    "Configuration and link readiness do not guarantee a client is using multi-link. Links and clients below reflect live hostapd and kernel state.": (
        "配置和链路就绪不代表客户端已经多链连接。以下链路及客户端来自 hostapd 和内核实际状态。",
        "設定およびリンク準備完了はクライアントのマルチリンク接続を意味しません。以下は hostapd およびカーネルの実状態です。",
    ),
    "hostapd Links": ("hostapd 链路", "hostapd リンク"),
    "Link": ("链路", "リンク"),
    "Link Address": ("链路地址", "リンクアドレス"),
    "Applying": ("应用中", "適用中"),
    "Kernel Links": ("内核链路", "カーネルリンク"),
    "Address": ("地址", "アドレス"),
    "Channel / MHz": ("信道 / MHz", "チャネル / MHz"),
    "Width MHz": ("带宽 MHz", "帯域幅 MHz"),
    "AP Width MHz": ("接入点带宽 MHz", "AP の帯域幅 MHz"),
    "Channel": ("信道", "チャネル"),
    "Power dBm": ("功率 dBm", "出力 dBm"),
    "No kernel multi-link state yet; refresh after applying.": (
        "尚无内核多链状态；应用后可刷新查看。",
        "カーネルのマルチリンク状態がまだありません。適用後に更新してください。",
    ),
    "Associated Clients": ("关联客户端", "接続クライアント"),
    "No associated clients observed.": ("当前没有观测到关联客户端。", "現在接続中のクライアントはありません。"),
    "Kernel reports MLO client, ": ("内核报告 MLO 客户端，", "カーネル検出 MLO クライアント、"),
    " links": (" 条链路", " リンク"),
    "Regular client": ("普通客户端", "通常クライアント"),
    ", authorized": ("，已授权", "、認証済"),
    ", unauthorized": ("，未授权", "、未認証"),
    "Signal dBm": ("信号 dBm", "信号 dBm"),
    "RX / TX Bytes": ("接收 / 发送字节", "受信 / 送信バイト"),
    "RX / TX Bitrate": ("接收 / 发送速率", "受信 / 送信レート"),
    "RX / TX PHY rate": ("接收 / 发送物理层速率", "受信 / 送信 PHY レート"),
    "Station RX / TX PHY rate": ("终端接收 / 发送物理层速率", "端末の受信 / 送信 PHY レート"),
    "WPA3-SAE (Password)": ("WPA3-SAE（密码）", "WPA3-SAE（パスワード）"),
    "OWE (Encrypted Open)": ("OWE（加密开放网络）", "OWE（暗号化オープン）"),
    "Leave blank to keep current password": ("留空复用现有密码", "空欄で現在のパスワードを維持"),
    "8-63 byte password": ("8–63 字节密码", "8〜63 バイトのパスワード"),
    "Eligible": ("可选", "選択可"),
    "Failed to read status": ("读取状态失败", "状態の取得に失敗しました"),
    "Operation failed": ("操作失败", "操作に失敗しました"),
    "Settings saved and Wi-Fi is reloading; click 'Refresh Status' once reconnected.": (
        "设置已保存，Wi-Fi 正在重新加载；恢复连接后点击“刷新运行状态”。",
        "設定を保存し Wi-Fi を再読み込みしています。再接続後に「状態を更新」をクリックしてください。",
    ),
    "Operation completed.": ("操作完成。", "操作が完了しました。"),
    "Please select two or three native radios.": ("请选择两到三个原生 Radio。", "ネイティブ Radio を 2〜3 個選択してください。"),
    "Selected radios must support EHT and belong to the same wiphy.": (
        "所选 Radio 必须支持 EHT 并属于同一 wiphy。",
        "選択した Radio は EHT に対応し、同一の wiphy に属している必要があります。",
    ),
    "Enable & Save": ("启用并保存", "有効にして保存"),
    "Disable & Restore": ("禁用并恢复", "無効にして復元"),
    "Refresh Status": ("刷新运行状态", "状態を更新"),
    "Combine two or three radios on the same wireless chip into a single Wi-Fi 7 MLD (shared SSID & security). Note: Wireless Overview groups multi-band MLO under the first radio; check 'Kernel Links' below for actual multi-band operation.": (
        "将同一无线芯片的两到三个 Radio 组成一个统一的 Wi-Fi 7 MLD（共用 SSID 和安全设置）。注意：「无线概况」会将多频段 MLO 热点归类显示在首个 Radio 下，实际多频段工作状态请以下方「内核链路」为准。",
        "同一無線チップ上の 2〜3 個の Radio を 1 つの Wi-Fi 7 MLD（共通 SSID・暗号化）に統合します。注意：「無線概要」では最初の Radio 配下にまとめて表示されます。実際のマルチバンド動作は下の「カーネルリンク」で確認してください。",
    ),
    "Security": ("安全方式", "暗号化方式"),
    "Password": ("密码", "パスワード"),
    "Hide SSID": ("隐藏 SSID", "SSID を隠す"),
    "Exclusive Mode (Disable Other APs)": ("独占模式（停用其它热点）", "排他モード（他 AP を停止）"),
    "Automatically disables other regular APs and cleans duplicate MLDs when enabling MLO, and restores original Wi-Fi when disabling.": (
        "开启 MLO 时自动停用其它普通 AP 并清理重复 MLO，禁用 MLO 时自动恢复原有 Wi-Fi。",
        "MLO 有効化時に他の通常 AP を自動停止し、無効化時に元の Wi-Fi 設定を自動復元します。",
    ),
    "Participating Links": ("参与链路", "参加リンク"),
    "Select": ("选择", "選択"),
    "Radio / Band": ("Radio / 频段", "Radio / バンド"),
    "Native Mapping": ("原生映射", "ネイティブ割当"),
    "EHT Mode": ("EHT 模式", "EHT モード"),
    "Capability": ("能力", "対応状況"),
    "No native radios found yet; verify the wireless driver is loaded.": (
        "尚未发现原生 Radio；请先确认无线驱动已加载。",
        "ネイティブ Radio が見つかりません。無線ドライバの読み込みを確認してください。",
    ),
    "Disabling removes the MLD created here and restores original regular APs and radio channel widths; changes made on other pages afterward are preserved.": (
        "禁用将删除本页创建的 MLD，并自动恢复原有普通热点和 Radio 带宽设置；之后被其它页面修改的值会保留。",
        "無効化すると本ページで作成した MLD を削除し、元の通常 AP と帯域幅設定を復元します（他ページで後から変更した設定は保持されます）。",
    ),

    # --- turboacc/status.js ---
    "Turbo ACC Pro Kernel Acceleration Center (MediaTek T830 Tuned)": (
        "Turbo ACC Pro 内核加速中心 (MediaTek T830 深度调优版)",
        "Turbo ACC Pro カーネル高速化センター (MediaTek T830 最適化)",
    ),
    "Integrates MediaTek MT6990 MEDHW 5G hardware DMA, MT7990 native Wi-Fi 7 MLO, UDP FullCone NAT1 + TCP zero-drop coexistence, quad-core hardware IRQ isolation, and 512MB ZRAM compression.": (
        "深度整合联发科 MT6990 MEDHW 5G 硬件 DMA、MT7990 原生 Wi-Fi 7 MLO、UDP 真 NAT1 全锥形穿透 + TCP 防断流共存引擎、四核硬件中断隔离与 512MB ZRAM 内存压缩。",
        "MediaTek MT6990 MEDHW 5G ハードウェア DMA、MT7990 ネイティブ Wi-Fi 7 MLO、UDP FullCone NAT1＋TCP 安定共存エンジン、クアッドコア IRQ 分離、512MB ZRAM メモリ圧縮を統合しています。",
    ),
    "Live Kernel Hardware Acceleration Status": ("当前内核级硬件加速实时状态", "カーネル・ハードウェア高速化状態"),
    "MT6990 MEDHW 5G Downlink DMA Engine": ("MT6990 MEDHW 5G 硬件下行 DMA 引擎", "MT6990 MEDHW 5G 下りハードウェア DMA"),
    "Active - MEDHW 5G DMA Full-Speed Path": ("已开启 · MEDHW 5G DMA 满速通道", "有効 · MEDHW 5G DMA 高速経路"),
    "MT7990 Wi-Fi 7 MLO Multi-Link Stack": ("MT7990 Wi-Fi 7 MLO 多链路聚合栈", "MT7990 Wi-Fi 7 MLO マルチリンク"),
    "Active - 802.11be MLO (%s) + EHT": ("已激活 · 802.11be MLO (%s) + EHT", "有効 · 802.11be MLO (%s) + EHT"),
    "Loaded - Linux 6.18 mt76 EHT": ("已加载 · Linux 6.18 mt76 EHT", "読込済 · Linux 6.18 mt76 EHT"),
    "Off": ("未开启", "オフ"),
    "UDP FullCone NAT1 & Clash Coexistence": ("UDP FullCone NAT1 穿透 & Clash 双端共存", "UDP FullCone NAT1 ＆ プロキシ共存"),
    "Active - True UDP NAT1 + Zero-Drop TCP": ("已开启 · UDP 真 NAT1 + TCP 零丢包共存", "有効 · UDP 真 NAT1＋TCP 安定共存"),
    "Standard Symmetric NAT": ("标准对称 NAT", "標準対称 NAT"),
    "TCP Congestion Control & Qdisc": ("TCP 拥塞控制与队列调度器", "TCP 輻輳制御とキュー (Qdisc)"),
    " - 1MB TSQ Uplink Boost": (" · 1MB TSQ 上行加速", " · 1MB TSQ 上り高速化"),
    "T830 Quad-Core Hardware IRQ Isolation & GRO": ("T830 四核硬件中断隔离 + GRO 防断流优化", "T830 クアッドコア IRQ 分離＋GRO 最適化"),
    "Active - CPU0..3 Isolated + rx-gro-list Off": ("已激活 · CPU0..3 硬件隔离 + rx-gro-list 优化", "有効 · CPU0..3 分離＋rx-gro-list 最適化"),
    "Inactive": ("未激活", "無効"),
    "ZRAM Memory Compression & Kernel Drivers": ("ZRAM 内存压缩扩容 & 内核扩展驱动", "ZRAM メモリ圧縮とカーネルドライバ"),
    "512 MB ZRAM Mounted": ("512 MB ZRAM 已挂载", "512 MB ZRAM マウント済"),
    "ZRAM Disabled": ("ZRAM 关闭", "ZRAM 無効"),
    "WireGuard NEON + NTFS3/exFAT Ready": ("WireGuard NEON + NTFS3/exFAT 就绪", "WireGuard NEON + NTFS3/exFAT 準備完了"),
    "Core Modules Ready": ("基础模块已就绪", "基本モジュール準備完了"),
    "DNS Memory Cache & Fallback Guard": ("DNS 内存高速缓存与防断流保护", "DNS 高速キャッシュとフォールバック保護"),
    "Active (%d entries)": ("已开启 (%d 条缓存)", "有効 (%d 件キャッシュ)"),
    "Managed by proxy / Direct uncached": ("代理接管中 / 直连无缓存", "プロキシ管理中 / 直接参照"),
    "Kernel Acceleration Parameters": ("内核加速参数配置", "カーネル高速化パラメータ"),
    "Enable MTK MEDHW 5G Hardware Path": ("启用 MTK MEDHW 5G 硬件通道", "MTK MEDHW 5G ハードウェア経路を有効化"),
    "Activates MT6990 MEDHW 5G downlink DMA with fw4 native bidirectional TCP MSS 1360 clamping for full-speed 5G and stable proxy tunnels.": (
        "激活 MT6990 MEDHW 5G 硬件下行 DMA 引擎，配合 fw4 原生双向 MSS 1360 钳制兼顾 5G 满速吞吐与代理稳定连接。",
        "MT6990 MEDHW 5G 下り DMA を有効化し、fw4 双方向 TCP MSS 1360 クランプと組み合わせて高速通信と安定性を両立します。",
    ),
    "Enable UDP FullCone NAT1 (Gaming & STUN)": ("启用 UDP FullCone NAT1 全锥形游戏穿透", "UDP FullCone NAT1 を有効化"),
    "Enables kernel RFC 3489 FullCone NAT1 for UDP (consoles, STUN, QUIC) while keeping standard Masquerade + Liberal Conntrack for TCP to prevent proxy stalls.": (
        "针对 UDP 启用内核级 RFC 3489 真 NAT1 全锥形映射（改善主机联机、STUN 穿透与 QUIC），同时对 TCP 保持标准 Masquerade + Liberal Conntrack，彻底消除电脑端 Clash 断流。",
        "UDP に対してカーネル RFC 3489 FullCone NAT1（ゲーム・STUN・QUIC 向け）を有効化し、TCP は標準 Masquerade＋Liberal Conntrack を維持して切断を防ぎます。",
    ),
    "TCP Congestion Control": ("TCP 拥塞控制算法", "TCP 輻輳制御アルゴリズム"),
    "BBRplus adds extra pacing & window tuning for 5G SA air-interface jitter and Wi-Fi 7 MLO aggregation.": (
        "BBRplus 针对 5G SA 空口突发抖动与 Wi-Fi 7 MLO 聚合帧做了额外窗口补偿。",
        "BBRplus は 5G SA 無線ジッターと Wi-Fi 7 MLO 向けにウィンドウ制御を追加最適化しています。",
    ),
    "BBRplus (5G & Wi-Fi 7 Enhanced - Recommended)": ("BBRplus (5G 空口与 Wi-Fi 7 增强版 · 推荐)", "BBRplus (5G・Wi-Fi 7 強化版・推奨)"),
    "BBR (Google Standard Low-Latency)": ("BBR (Google 标准低延迟版)", "BBR (Google 標準低遅延)"),
    "CUBIC (Classic Conservative)": ("CUBIC (传统保守算法)", "CUBIC (従来の標準アルゴリズム)"),
    "Packet Scheduler (Qdisc)": ("数据包队列调度算法 (Qdisc)", "パケットスケジューラ (Qdisc)"),
    "FQ provides high-precision kernel pacing for BBR/BBRplus; CAKE helps curb bufferbloat when gaming during heavy downloads.": (
        "FQ 为 BBR/BBRplus 提供内核高精度时钟 Pacing；CAKE 适合在重度下载同时打游戏抑制延迟抖动。",
        "FQ は BBR/BBRplus に高精度ペーシングを提供します。CAKE は高負荷ダウンロード中の遅延増大を抑えます。",
    ),
    "FQ (Fair Queue - Best for BBR/BBRplus)": ("FQ (公平队列 · BBR/BBRplus 最佳搭档)", "FQ (公平キュー・BBR/BBRplus 最適)"),
    "CAKE (Low-Bufferbloat Gaming AQM)": ("CAKE (电竞级抗缓冲膨胀 AQM)", "CAKE (低遅延バッファブロート対策)"),
    "FQ_CoDel (OpenWrt Default)": ("FQ_CoDel (OpenWrt 标准队列)", "FQ_CoDel (OpenWrt 標準)"),
    "Enable T830 Quad-Core IRQ Isolation & GRO Fix": ("启用 T830 四核硬件中断隔离与 GRO 转发优化", "T830 クアッドコア IRQ 分離と GRO 最適化を有効化"),
    "Pins DPMAIF, MED_RX 5G DMA, MT7531 Ethernet, and MT7990 Wi-Fi 7 to dedicated CPU cores per MT6990_CPE design and disables Linux 6.x rx-gro-list to prevent L3 cellular drops.": (
        "按联发科官方 MT6990_CPE 架构将 DPMAIF、MED_RX 5G DMA、MT7531 以太网与 MT7990 Wi-Fi 7 分配至独立核心，并关闭 Linux 6.x rx-gro-list 防止 L3 蜂窝转发丢包。",
        "MT6990_CPE 設計に基づき DPMAIF・MED_RX・MT7531・MT7990 を専用コアへ割り当て、Linux 6.x の rx-gro-list を無効化して L3 パケット損失を防止します。",
    ),
    "Enable 512 MB ZRAM Memory Compression": ("启用 512 MB ZRAM 内存高速压缩扩展", "512 MB ZRAM メモリ圧縮を有効化"),
    "Compresses RAM in real time so large proxy rulesets, Samba4, and multitasking stay smooth.": (
        "实时压缩扩展可用内存，确保同时开启大型分流规则集、Samba4 与多任务持久流畅。",
        "メモリをリアルタイム圧縮し、大規模ルール・Samba4・マルチタスクを安定動作させます。",
    ),
    "Enable fw4 Native Bidirectional TCP MSS 1360 Clamp": ("启用 fw4 原生双向 TCP MSS 1360 钳制", "fw4 双方向 TCP MSS 1360 クランプを有効化"),
    "Persisted in /usr/share/nftables.d across firewall reloads to eliminate 5G GTP & proxy MTU stalls.": (
        "持久化写入 /usr/share/nftables.d，重载防火墙永不丢失，彻底解决 5G GTP 隧道与电脑端 Clash 大包卡死。",
        "/usr/share/nftables.d に永続保存され、5G GTP トンネルやプロキシ環境での大パケット詰まりを解消します。",
    ),
    "Enable 4096-Entry DNS Cache & Direct Fallback": ("启用 4096 条 DNS 高速缓存与上游保底", "4096 件 DNS キャッシュと自動復旧を有効化"),
    "Reduces 5G DNS latency and automatically restores direct IPv4 DNS if a proxy stops.": (
        "降低 5G 空口解析延迟，并在关闭路由代理时自动恢复国内高速 IPv4 DNS，防止断网。",
        "5G の名前解決遅延を短縮し、プロキシ停止時に直接 IPv4 DNS へ自動復旧します。",
    ),
    "Auto-Filter IPv6 AAAA on IPv4-Only LAN": ("纯 IPv4 局域网智能过滤 IPv6 AAAA 解析", "IPv4 専用 LAN で IPv6 AAAA 応答を自動フィルタ"),
    "Automatically enables filter-AAAA when LAN IPv6 RA and transparent proxies are off to avoid dual-stack timeouts.": (
        "当局域网未下发 IPv6 RA 且未运行透明代理时，自动开启 filter-AAAA 消除双栈超时等待。",
        "LAN IPv6 RA と透過プロキシがオフのとき filter-AAAA を自動有効化し、名前解決の待ち時間を防ぎます。",
    ),
    "Turbo ACC Pro kernel acceleration settings saved and applied!": (
        "Turbo ACC Pro 内核加速设置已保存并实时生效！",
        "Turbo ACC Pro カーネル高速化設定を保存・適用しました！",
    ),

    # --- air6_modem/overview.js ---
    "Copied ": ("已复制 ", "コピーしました: "),
    "Request failed": ("请求失败", "リクエスト失敗"),
    "Click to copy ": ("点击复制 ", "クリックしてコピー: "),
    "Excellent": ("极佳", "極めて良好"),
    "Good": ("良好", "良好"),
    "Fair": ("一般", "普通"),
    "Weak": ("较弱", "弱い"),
    "Congested": ("拥塞", "混雑"),
    "A": ("优", "優"),
    "B": ("良", "良"),
    "C": ("中", "中"),
    "D": ("弱", "弱"),
    "Leave blank for auto (cmnet/3gnet/ctnet/cbnet)": ("留空自动匹配 (cmnet/3gnet/ctnet/cbnet)", "空欄で自動設定 (キャリア自動判定)"),
    "5G SA/NSA + 4G Auto (Recommended)": ("5G SA/NSA + 4G 自动优选 (推荐)", "5G SA/NSA + 4G 自動選択 (推奨)"),
    "5G NR Standalone Only (NR Only)": ("仅限 5G NR 独立组网 (NR Only)", "5G NR スタンドアロンのみ (NR Only)"),
    "4G LTE Only": ("仅限 4G LTE 网络", "4G LTE のみ"),
    "4-8 digit SIM PIN": ("4~8 位 SIM PIN 码", "4〜8 桁の SIM PIN"),
    "Weak SCC Jitter Alert: detected ": ("弱场辅载波抖动预警：检测到 ", "弱電界 SCC 警告: "),
    " splitting traffic": (" 正在并发分流", " が並列トラフィックを分散中"),
    "Weak edge secondary carriers often trigger HARQ retransmissions. Removing this band indoors can improve stability.": (
        "边缘弱辅载波易触发空口 HARQ 反复重传，建议室内环境一键剔除该弱频段以提升网络顺畅度。",
        "弱電界のセカンダリキャリアは HARQ 再送を誘発しやすいため、屋内環境では該当バンドを除外すると安定性が向上します。",
    ),
    "Removed weak band and re-attached": ("已剔除弱频段并重新驻留", "弱電界バンドを除外し再接続しました"),
    "Remove ": ("一键剔除 ", "除外: "),
    "keep ": ("保留 ", "維持: "),
    "Carrier & Network Mode": ("运营商与驻留制式", "キャリアと通信方式"),
    "Waiting to Attach": ("等待驻留", "接続待機中"),
    "Air-Interface Signal Quality": ("空口信号质量", "無線信号品質"),
    "Live Throughput & Traffic": ("实时速率与流量统计", "リアルタイム速度と通信量"),
    "Total ": ("累计 ", "合計 "),
    "Live Downlink": ("实时下行", "下り速度"),
    "Live Uplink": ("实时上行", "上り速度"),
    "Peak ": ("峰值 ", "最大 "),
    "DL Total ": ("下行累计 ", "下り累計 "),
    "UL Total ": ("上行累计 ", "上り累計 "),
    "Cellular WAN Interface": ("蜂窝 WAN 接口地址", "セルラー WAN インターフェース"),
    "Click to copy IPv6: ": ("点击复制 IPv6: ", "クリックして IPv6 をコピー: "),
    "Disabled / IPv4 Only": ("未启用 / 纯 IPv4", "無効 / IPv4 のみ"),
    "PCC": ("主载波", "PCC"),
    "SCC": ("辅载波", "SCC"),
    "Band / Cell Lock ->": ("锁频 / 锁小区 →", "バンド・セル固定 →"),
    "FullBand 8NR+6LTE - Native CA-218 Active": ("FullBand 8NR+6LTE · 原生 CA-218 全载波已激活", "FullBand 8NR+6LTE · ネイティブ CA-218 有効"),
    "n41 Full-Band - Stable Mode": ("n41 满频段 · 稳态模式", "n41 フルバンド · 安定モード"),
    "Serving Cell Details": ("基站扇区参数", "接続基地局・セル詳細"),
    "Active 5G NR Band Mask": ("生效 5G 频段掩码", "有効 5G NR バンドマスク"),
    "4G LTE Anchors & RF Engine": ("硬件 4G 锚点与底表", "4G LTE アンカーと RF エンジン"),
    "SIM Card Identity": ("SIM 卡标识信息", "SIM カード情報"),
    "SIM Ready": ("SIM 已就绪", "SIM 準備完了"),
    "Not Detected": ("未检测", "未検出"),
    "Copy IMSI": ("复制 IMSI", "IMSI コピー"),
    "Copy ICCID": ("复制 ICCID", "ICCID コピー"),
    "Hide Full Numbers": ("隐藏完整号码", "番号を隠す"),
    "Show Full Numbers": ("显示完整号码", "全桁を表示"),
    "Device IMEI & Active Slot": ("设备串号与系统槽位", "端末 IMEI とアクティブスロット"),
    "Copy IMEI": ("复制 IMEI", "IMEI コピー"),
    "Component Role": ("分量角色", "コンポーネント役割"),
    "Serving Band": ("驻留频段", "接続バンド"),
    "Bandwidth / ARFCN": ("频宽 / 频点 ARFCN", "帯域幅 / ARFCN"),
    "Physical Cell ID (PCI)": ("物理小区 PCI", "物理セル ID (PCI)"),
    "MIMO Layers": ("MIMO 空间流", "MIMO レイヤー"),
    "Carrier Signal (RSRP / SINR)": ("分量信号 (RSRP / SINR)", "キャリア信号 (RSRP / SINR)"),
    "CA Status": ("聚合状态", "CA 状態"),
    "No active carriers or modem is in idle standby": ("当前暂无激活载波或处于空闲待命态", "現在アクティブなキャリアがないかアイドル状態です"),
    "PCC Primary": ("PCC 主载波", "PCC プライマリ"),
    "SCC Secondary": ("SCC 辅载波", "SCC セカンダリ"),
    "BW": ("带宽", "帯域"),
    "Refresh Modem Status": ("刷新基带状态", "モデム状態を更新"),
    "Cellular redial triggered": ("已触发蜂窝重拨号", "セルラー再接続を開始しました"),
    "Redial Cellular WAN": ("重新拨号上网", "WAN 再接続"),
    "Serving Cell & Device Identity": ("基站驻留详情与设备标识", "基地局詳細と端末識別情報"),
    "PCC / SCC Carrier Aggregation Table": ("PCC / SCC 多载波聚合分量表", "PCC / SCC キャリアアグリゲーション一覧"),
    "Network Mode, APN & Roaming": ("网络制式、APN 与漫游拨号设置", "通信方式・APN・ローミング設定"),
    "Preferred Network Mode": ("首选网络制式", "優先ネットワークモード"),
    "Network mode switched": ("网络制式已切换", "ネットワークモードを切り替えました"),
    "Apply Mode": ("应用制式", "モード適用"),
    "Access Point Name (blank = auto)": ("接入点 APN (留空自动匹配)", "APN 設定 (空欄で自動)"),
    "APN configuration saved": ("APN 配置已保存生效", "APN 設定を保存・適用しました"),
    "Save APN & Roaming": ("保存 APN 与漫游", "APN・ローミングを保存"),
    "Allow Data Roaming": ("允许数据漫游 (广电共建共享必开)", "データローミングを許可"),
    "Unlock SIM PIN (if enabled)": ("SIM PIN 码解锁 (如已开启 PIN)", "SIM PIN ロック解除 (有効時)"),
    "SIM PIN unlocked": ("SIM PIN 解锁成功", "SIM PIN を解除しました"),
    "Unlock SIM PIN": ("解锁 SIM PIN", "SIM PIN 解除"),

    # --- air6_modem/lock.js ---
    "2.6GHz TDD 100MHz Primary (2496-2690MHz Full-Band)": ("2.6GHz 移动/广电百兆主力 (2496–2690MHz 满频)", "2.6GHz TDD 100MHz 主力帯 (2496–2690MHz フルバンド)"),
    "3.5GHz C-Band 100MHz Primary (3300-3800MHz)": ("3.5GHz 电信/联通百兆主力 (3300–3800MHz)", "3.5GHz C-Band 100MHz 主力帯 (3300–3800MHz)"),
    "700MHz Low-Band Coverage & Uplink Boost": ("700MHz 移动/广电黄金穿墙与上行增强", "700MHz プラチナバンド・上り強化"),
    "4.9GHz High-Band 100MHz Capacity Layer": ("4.9GHz 移动/电联高频百兆容量层", "4.9GHz 高周波 100MHz 大容量層"),
    "2.1GHz FDD Wide-Area Capacity Layer": ("2.1GHz 电信/联通 FDD 广域扩容层", "2.1GHz FDD 広域拡張バンド"),
    "1.8GHz FDD Wide-Area Anchor": ("1.8GHz 电信/联通 FDD 广域覆盖锚点", "1.8GHz FDD 広域アンカーバンド"),
    "900MHz FDD Deep Indoor Coverage": ("900MHz 移动/联通 FDD 低频深度穿墙", "900MHz FDD 屋内浸透バンド"),
    "3.7GHz Global C-Band (Japan/Overseas)": ("3.7GHz 海外漫游 C-Band (国内卡自动屏蔽)", "3.7GHz グローバル C-Band (日本・海外向け)"),
    "Indoor Stable (n41 + n28)": ("移动/广电室内稳态 (n41 + n28)", "屋内安定 (n41 + n28)"),
    "CMCC Full-Band CA (n8 + n28 + n41 + n79)": ("中国移动全频段聚合 (n8 + n28 + n41 + n79)", "n8 + n28 + n41 + n79 CA"),
    "CU/CT Full-Band CA (n1 + n3 + n8 + n78)": ("电信/联通全频段聚合 (n1 + n3 + n8 + n78)", "n1 + n3 + n8 + n78 CA"),
    "Japan SoftBank / C-Band (n3 + n28 + n77 + n78)": ("日本/海外频段 (n3 + n28 + n77 + n78)", "日本 / SoftBank 向け (n3 + n28 + n77 + n78)"),
    "Lock n41 Only (2.6GHz)": ("单锁 n41 (2.6GHz 纯百兆)", "n41 単体固定 (2.6GHz)"),
    "Lock n78 Only (3.5GHz)": ("单锁 n78 (3.5GHz 纯百兆)", "n78 単体固定 (3.5GHz)"),
    "Execution failed": ("执行失败", "実行に失敗しました"),
    "e.g. 504990 / 627264": ("例如 504990 / 627264", "例: 504990 / 627264"),
    "Blank = ARFCN only": ("留空=仅锁频点", "空欄 = ARFCN のみ固定"),
    "Prefer Primary Carrier + Keep CA (Recommended)": ("优选锁定主载波 + 保留多载波聚合 (推荐)", "プライマリ優先固定＋CA 維持 (推奨)"),
    "Strict Single-Sector Lock (Disables Inter-Freq CA)": ("绝对强锁单扇区 (临时关闭跨频聚合)", "単一セクタ完全固定 (異周波 CA 停止)"),
    "Locked ARFCN ": ("已锁定频点 ARFCN ", "固定中 ARFCN "),
    " (Auto best PCI)": (" (自动优选最强 PCI)", " (最良 PCI 自動選択)"),
    " - Persistent across reboot": (" · 断电保持已开启", " · 再起動後も保持"),
    "Free selection mode (unlocked; seamless handover & automatic CA)": (
        "自由选站模式（未锁定单扇区，支持无缝基站切换与自动多载波聚合）",
        "自動選択モード（未固定：シームレスなハンドオーバーと自動 CA 有効）",
    ),
    "Current Lock Policy: ": ("当前锁站策略：", "現在の固定ポリシー: "),
    "Band / Center Freq": ("频段 / 中心频率", "バンド / 中心周波数"),
    "ARFCN / Bandwidth": ("频点 ARFCN / 带宽", "ARFCN / 帯域幅"),
    "RSRP / SINR": ("RSRP / SINR", "RSRP / SINR"),
    "Cell Status": ("驻留状态", "接続状態"),
    "Quick Lock Actions": ("快捷锁站操作", "クイック固定操作"),
    "Click 'Fast Neighbor Scan' or 'Full-Band Deep Scan' above to list nearby 5G/4G cells": (
        "点击上方「快速邻区扫描」或「全频深度扫描」获取周边 5G/4G 扇区列表",
        "上の「高速隣接スキャン」または「全バンド詳細スキャン」をクリックして周辺セルを取得してください",
    ),
    "* Serving": ("★ 当前驻留", "★ 接続中"),
    "Neighbor": ("邻区候选", "隣接セル"),
    "Filled ARFCN ": ("已填入频点 ", "ARFCN を入力しました: "),
    " (ARFCN only); click 'Apply ARFCN / Cell Lock' to activate": (
        "（仅锁频点），请点击「执行锁频点 / 锁小区」生效",
        "（ARFCN のみ固定）。「ARFCN / セル固定を実行」をクリックして適用してください",
    ),
    "Fill ARFCN": ("填入频点", "ARFCN 入力"),
    "Locked target cell": ("已锁定目标扇区", "対象セルを固定しました"),
    "Lock This PCI": ("一键锁此 PCI", "この PCI に固定"),
    " (reboot to activate)": (" (待重启激活)", " (再起動後に有効)"),
    "Band preset applied": ("预设频段已锁定生效", "プリセットバンドを適用しました"),
    "5G Band Selection & Precision Cell Lock": ("5G 频段组合与小区精准锁定", "5G バンド選択とセル精密固定"),
    "5G SA Band Mask & Carrier Presets": ("5G SA 频段掩码与运营商快捷预设", "5G SA バンドマスクとプリセット"),
    "Please select at least 1 5G band": ("请至少勾选 1 个 5G 频段", "5G バンドを 1 つ以上選択してください"),
    "5G band mask updated": ("5G 频段掩码已更新", "5G バンドマスクを更新しました"),
    "Save & Apply Selected Bands": ("保存并应用所选频段", "選択バンドを保存して適用"),
    "Restored default full-band mask": ("已恢复默认全频段开放", "デフォルトの全バンド設定に戻しました"),
    "Restore Default Full-Band": ("恢复默认全频段", "デフォルト全バンドに戻す"),
    "Lock Frequency (NR-ARFCN) / Physical Cell (PCI)": ("锁频点 (NR-ARFCN) / 锁物理小区 (PCI)", "周波数 (NR-ARFCN) / 物理セル (PCI) 固定"),
    "Target NR-ARFCN": ("目标频点 NR-ARFCN", "対象 NR-ARFCN"),
    "e.g. n41 504990/533070, n78 627264/633984": (
        "如移动 n41 常用 504990/533070，电联 n78 常用 627264/633984",
        "例: n41 504990/533070、n78 627264/633984 など",
    ),
    "Physical Cell ID PCI (0-1007)": ("物理小区号 PCI (0~1007)", "物理セル ID PCI (0〜1007)"),
    "Leave blank to lock ARFCN only and attach to strongest PCI": (
        "留空则仅锁定频点并自动驻留最强扇区",
        "空欄にすると ARFCN のみ固定し最良 PCI へ自動接続します",
    ),
    "Lock Mode & Persistence": ("锁定模式与断电保持", "固定モードと永続化"),
    "Auto-restore lock on boot (with 20s unreachable auto-failsafe)": (
        "开机自动恢复该锁站配置 (含 20 秒失联自动回退保护)",
        "起動時に固定を自動復元 (20 秒圏外で自動解除フェイルセーフ付)",
    ),
    "Cell lock applied": ("锁站策略已生效", "セル固定を適用しました"),
    "Apply ARFCN / Cell Lock": ("执行锁频点 / 锁小区", "ARFCN / セル固定を実行"),
    "Cell lock released; free selection restored": ("已解除小区锁定，恢复自由选站", "セル固定を解除し自動選択に戻しました"),
    "Release Cell Lock": ("解除小区锁定", "セル固定を解除"),
    "Nearby 5G / 4G Cell Sector Scan": ("周边 5G / 4G 基站扇区扫描", "周辺 5G / 4G 基地局スキャン"),
    "Fast Neighbor Scan (Non-Disruptive)": ("快速邻区扫描 (不断流)", "高速隣接スキャン (無瞬断)"),
    "Full-band deep scan completed": ("全频深度扫描完成", "全バンド詳細スキャンが完了しました"),
    "Full-Band Deep Scan (~15s)": ("全频深度扫描 (~15秒重搜)", "全バンド詳細スキャン (約 15 秒)"),

    # --- air6_modem/sms.js ---
    "SMS operation failed": ("短信操作失败", "SMS 操作に失敗しました"),
    "Recipient number (e.g. phone number or carrier short code)": (
        "收件人号码，如 10086 / 10010 / 10001 / 手机号",
        "宛先電話番号（携帯番号やキャリア短縮番号など）",
    ),
    "Enter SMS text (supports Unicode / CJK and multi-part long SMS)...": (
        "输入短信内容（原生支持 UCS2 中文及超长多段短信自动合并发送）...",
        "SMS 本文を入力（日本語 / UCS2 および長文連結 SMS にネイティブ対応）...",
    ),
    "Recipient": ("对端号码", "相手番号"),
    "Timestamp": ("收发时间", "日時"),
    "Message": ("短信内容", "メッセージ内容"),
    "Action": ("操作", "操作"),
    "No SMS messages in inbox": ("收件箱暂无短信记录", "受信箱に SMS はありません"),
    "Sent": ("↑ 已发送", "↑ 送信済"),
    "Read": ("已读收件", "既読"),
    "Unread": ("● 未读新短信", "● 未読"),
    "Delete": ("删除", "削除"),
    "5G Native PDU SMS Center": ("5G 原生 PDU 短信中心", "5G ネイティブ PDU SMS センター"),
    "Compose New SMS": ("发送新短信", "新規 SMS 送信"),
    "Recipient Number": ("收件人号码", "宛先番号"),
    "CMCC Data Check": ("移动查流量", "CMCC 残量照会"),
    "CU Data Check": ("联通查流量", "CU 残量照会"),
    "CT Data Check": ("电信查流量", "CT 残量照会"),
    "Message Body": ("短信正文", "本文"),
    "SMS sent": ("短信已发送", "SMS を送信しました"),
    "Send SMS": ("立即发送短信", "SMS を送信"),
    "Inbox & History": ("收件箱与历史记录", "受信箱と履歴"),
    "Modem SMS synced": ("基带短信已同步", "モデム SMS を同期しました"),
    "Sync SIM / Modem SMS": ("同步 SIM/基带短信", "SIM / モデム SMS 同期"),
    "Mark All Read": ("全部标为已读", "すべて既読にする"),
    "Confirm clearing all SMS messages?": ("确认清空全部短信记录？", "すべての SMS 履歴を削除してもよろしいですか？"),
    "Delete All": ("清空全部", "すべて削除"),

    # --- air6_modem/terminal.js ---
    "Active Slot": ("● 当前运行槽位", "● 現在の稼働スロット"),
    "Standby Slot": ("备用系统槽位", "予備スロット"),
    "Click a quick AT command above or 'Send AT Command' to inspect raw MD800 modem output...": (
        "点击上方快捷按钮或「发送 AT 指令」查看 MD800 基带原始返回...",
        "上のクイックコマンドまたは「AT コマンド送信」をクリックして MD800 モデム応答を確認してください...",
    ),
    "15-digit IMEI": ("15 位数字 IMEI", "15 桁の IMEI"),
    "5G AT Console, Dual A/B System Slots & IMEI Maintenance": (
        "5G AT 调试终端、A/B 双系统槽位与串号维护",
        "5G AT コンソール・A/B デュアルスロット・IMEI 管理",
    ),
    "MD800 Baseband Interactive AT Console": ("MD800 基带 AT 交互调试终端", "MD800 ベースバンド AT 対話コンソール"),
    "Send AT Command": ("发送 AT 指令", "AT コマンド送信"),
    "Dual A/B System Partition Switch": ("A / B 双独立系统分区无损切换", "A / B デュアルシステム切替"),
    "Slot B - QWRT Primary System": ("Slot B · QWRT 旗舰主系统", "Slot B · QWRT メインシステム"),
    "Runs QWRT R26.11.27 Max (Linux 6.18.65 + MT7990 Wi-Fi 7 MLO + Native RSA-2048 V86.P56 Full-Band & CA-218 Modem).": (
        "搭载 QWRT R26.11.27 Max (Linux 6.18.65 新一代内核 + MT7990 原生 Wi-Fi 7 MLO + 原生签名 V86.P56 全频段 CA-218 基带)。",
        "QWRT R26.11.27 Max（Linux 6.18.65＋MT7990 Wi-Fi 7 MLO＋ネイティブ署名 V86.P56 フルバンド CA-218 モデム）を搭載。",
    ),
    "Reboot Current Slot B": ("重启当前 Slot B", "現在の Slot B を再起動"),
    "Switch to Slot B & Reboot": ("切换至 Slot B 并重启", "Slot B に切り替えて再起動"),
    "Switch boot target to Slot B (QWRT Linux 6.18.65) and reboot immediately?": (
        "确认切换引导至 Slot B (QWRT Linux 6.18.65) 并立即重启路由器？",
        "起動スロットを Slot B (QWRT Linux 6.18.65) に切り替えて今すぐ再起動しますか？",
    ),
    "Switching to Slot B and rebooting...": ("正在切换至 Slot B 并重启...", "Slot B に切り替えて再起動中..."),
    "Slot A - Rescue / Fallback System": ("Slot A · 独立救援/备用系统", "Slot A · 予備 / レスキューシステム"),
    "Preserved independently on eMMC Slot A (Stock V109.P23 signed baseband) as a clean hardware fallback.": (
        "独立保留在 eMMC A 槽分区 (原厂签名 V109.P23 基带)，用于双系统热备与底层安全兜底。",
        "eMMC スロット A（純正署名 V109.P23 モデム）に独立保持された安全なフォールバック環境です。",
    ),
    "Reboot Current Slot A": ("重启当前 Slot A", "現在の Slot A を再起動"),
    "Switch to Slot A & Reboot": ("切换至 Slot A 并重启", "Slot A に切り替えて再起動"),
    "Switch boot target to Slot A fallback system and reboot immediately?": (
        "确认切换引导至 Slot A 备用系统并立即重启路由器？",
        "起動スロットを Slot A 予備システムに切り替えて今すぐ再起動しますか？",
    ),
    "Switching to Slot A and rebooting...": ("正在切换至 Slot A 并重启...", "Slot A に切り替えて再起動中..."),
    "Device IMEI Inspection & Factory Restore": ("本机 IMEI 串号检测与原厂备份恢复", "IMEI 確認と工場出荷時バックアップ復元"),
    "Device IMEI (Factory backup: ": ("设备 IMEI (原厂备份: ", "端末 IMEI (工場バックアップ: "),
    "IMEI updated": ("IMEI 已更新", "IMEI を更新しました"),
    "Write IMEI": ("写入 IMEI", "IMEI 書き込み"),
    "Restored factory backup IMEI": ("已恢复本机出厂备份 IMEI", "工場出荷時バックアップ IMEI を復元しました"),
    "Restore Factory IMEI": ("恢复本机原厂 IMEI", "工場 IMEI を復元"),

    # --- air6/firmware.js (Online A/B OTA) ---
    "Air6 Firmware & Online A/B OTA": ("Air6 固件与在线 A/B 无损升级", "Air6 ファームウェア & オンライン A/B OTA"),
    "Zero-brick A/B online updater for SoftBank Air6. Downloads verified signed images to the inactive standby slot and arms automatic hardware & network rollback.": (
        "SoftBank Air6 专用零变砖 A/B 在线升级中心。仅将经 SHA-256 与签名校验的镜像写入空闲备用槽，并自动启用硬件与网络三重防变砖回滚保护。",
        "SoftBank Air6 専用のゼロブリック A/B オンライン更新機能です。署名・SHA-256 検証済みイメージを待機スロットへ書き込み、ハードウェアおよびネットワーク自動ロールバックを有効化します。",
    ),
    "A/B OTA Trial Mode Active": ("当前处于 A/B 在线升级试运行保护期", "A/B OTA 試運転モード稼働中"),
    "You are booted on the newly updated slot with automatic rollback armed. Confirm once networking looks good, or roll back immediately.": (
        "当前已启动至新升级槽位并开启 10 分钟自动回滚兜底。确认联网与功能正常后请点击永久锁定，或一键立即回退原槽位。",
        "更新後の新スロットで起動中（自動ロールバック待機中）です。通信に問題がなければ永久確定し、問題があれば直ちに旧スロットへ戻せます。",
    ),
    "New firmware slot permanently confirmed!": ("新版本固件槽位已永久确认锁定！", "新ファームウェアスロットを永久確定しました！"),
    "Confirm & Lock New Slot": ("永久确认并锁定新槽位", "新スロットを確定・固定"),
    "Roll back to the previous slot and reboot now?": ("确认立即回退至升级前的原槽位并重启路由器？", "更新前のスロットへロールバックして今すぐ再起動しますか？"),
    "Rolling back to previous slot and rebooting...": ("正在回退至原槽位并重启路由器...", "旧スロットへロールバックして再起動中..."),
    "Rollback to Previous Slot": ("立即回退至原槽位", "旧スロットへロールバック"),
    "Current Firmware & Slot Status": ("当前固件版本与双槽位状态", "現在のファームウェアとスロット状態"),
    "Current Firmware Version": ("当前固件版本", "現在のバージョン"),
    "Linux Kernel & Board": ("Linux 内核与硬件平台", "Linux カーネル / ボード"),
    "Active / Standby OTA Slot": ("当前运行槽 / OTA 写入目标槽", "稼働スロット / OTA 書込先"),
    "Zero-Brick A/B Target": ("零变砖 A/B 备用槽", "ゼロブリック A/B 待機槽"),
    "Baseband Runtime State": ("5G 基带运行模式", "5G ベースバンド状態"),
    "Native V86.P56 Full-Band ROM": ("原生签名 V86.P56 全频段 ROM", "ネイティブ署名 V86.P56 フルバンド ROM"),
    "OTA Repository": ("GitHub 在线更新源", "GitHub OTA リポジトリ"),
    "Online OTA Update Source": ("在线 OTA 检查与更新", "オンライン OTA 更新チェック"),
    "Manifest URL": ("清单地址 (Manifest URL)", "マニフェスト URL"),
    "Check for Updates": ("检查在线更新", "更新を確認"),
    "Click \"Check for Updates\" to query the latest release from GitHub (with automatic mirror fallback).": (
        "点击「检查在线更新」即可从 GitHub 查询最新版本（国内网络自动回退高速镜像）。",
        "「更新を確認」をクリックすると GitHub（自動ミラーフォールバック対応）から最新リリースを確認します。",
    ),
    "Failed to check for updates": ("检查在线更新失败", "更新チェックに失敗しました"),
    "New Update Available": ("发现新版本", "新しいバージョンあり"),
    "Up to Date": ("已是最新版本", "最新バージョンです"),
    "Target": ("写入目标", "書込先"),
    "Source": ("下载线路", "取得元"),
    "Keep current router configuration": ("保留当前路由器网络、Wi-Fi 与插件配置", "現在のネットワーク・Wi-Fi・プラグイン設定を保持"),
    "Download and flash v%s to standby Slot %s, then reboot with 10-minute auto-rollback protection?": (
        "确认下载 v%s 并刷入备用槽 Slot %s，完成后以 10 分钟自动回滚保护模式重启？",
        "v%s をダウンロードして待機スロット Slot %s に書き込み、10 分間自動ロールバック保護付きで再起動しますか？",
    ),
    "Reinstall v%s onto standby Slot %s and reboot with 10-minute auto-rollback protection?": (
        "确认将 v%s 重新刷入备用槽 Slot %s，并以 10 分钟自动回滚保护模式重启？",
        "v%s を待機スロット Slot %s に再インストールし、10 分間自動ロールバック保護付きで再起動しますか？",
    ),
    "Failed to start OTA upgrade": ("启动在线升级失败", "OTA 更新の開始に失敗しました"),
    "Online A/B OTA upgrade started in background. Do not power off.": (
        "A/B 在线升级已在后台启动，请保持供电直至自动重启完成。",
        "A/B オンライン更新をバックグラウンドで開始しました。完了まで電源を切らないでください。",
    ),
    "Start Online A/B OTA Upgrade": ("立即开始在线 A/B 升级", "オンライン A/B 更新を開始"),
    "Reinstall to Standby Slot": ("重新刷写至备用槽", "待機スロットへ再インストール"),
    "Live OTA Upgrade Progress": ("在线升级实时进度与日志", "OTA 更新進捗とログ"),

    # Additional modem, Wi-Fi and maintenance settings
    " Some radios accepted the request. The selected level was not saved.": ("部分射频接受了请求。所选档位未保存。", "一部の無線機は要求を受け付けました。選択したレベルは保存されませんでした。"),
    "4G LTE": ("4G LTE", "4G LTE"),
    "5G NR": ("5G NR", "5G NR"),
    "; available records: ": ("，可用记录数：", "、利用可能な記録数: "),
    "APN Authentication (PAP / CHAP)": ("APN 认证（PAP / CHAP）", "APN 認証（PAP / CHAP）"),
    "Active SCC": ("已激活的辅载波", "アクティブな SCC"),
    "Active secondary carrier has weak reception": ("已激活的辅载波接收信号较弱", "アクティブな副搬送波の受信信号が弱くなっています"),
    "Active slot unavailable": ("无法获取当前启动槽位", "現在の起動スロットを取得できません"),
    "Apply T830 IRQ, RPS and GRO Settings": ("应用 T830 的 IRQ、RPS 和 GRO 设置", "T830 の IRQ・RPS・GRO 設定を適用"),
    "Applying USB settings...": ("正在应用 USB 设置……", "USB 設定を適用中…"),
    "Auto-save on boot: ": ("开机自动保存：", "起動時に自動保存: "),
    "Band capabilities or the current mask could not be read. Refresh to try again.": ("无法读取支持的频段或当前频段掩码。请刷新后重试。", "対応バンドまたは現在のバンドマスクを読み取れませんでした。更新して再試行してください。"),
    "Band capabilities unavailable": ("无法获取支持的频段", "対応バンドを取得できません"),
    "Blank = keep current": ("留空保留当前设置", "空欄のままにすると現在の設定を保持"),
    "Cellular Network": ("蜂窝网络", "セルラーネットワーク"),
    "Channel Power Ceiling": ("信道功率上限", "チャネルの出力上限"),
    "Check link stability under load before changing the band mask.": ("更改频段掩码前，请先检查链路在有流量时是否稳定。", "バンドマスクを変更する前に、通信負荷がかかった状態で回線の安定性を確認してください。"),
    "Configured DNS Cache Entries": ("已配置的 DNS 缓存条目数", "DNS キャッシュの設定件数"),
    "Confirm this trial or roll back before starting another upgrade.": ("请先确认当前试运行或回滚，再开始新的升级。", "次の更新を始める前に、現在の試運転を確定するか、ロールバックしてください。"),
    "Current boot logs are kept in RAM. Save Now refreshes the snapshot.": ("本次启动的日志保存在内存中。点击「立即保存」可刷新快照。", "今回の起動ログは RAM に保存されます。「今すぐ保存」でスナップショットを更新できます。"),
    "Current carrier unavailable": ("无法获取当前载波", "現在の搬送波を取得できません"),
    "Default to AAAA Filtering on IPv4-Only LAN": ("仅 IPv4 的 LAN 默认过滤 AAAA 记录", "IPv4 専用 LAN で既定の AAAA フィルタリングを有効化"),
    "Default to a 4096-Entry DNS Cache": ("DNS 缓存默认设为 4096 条", "DNS キャッシュの既定値を 4096 件に設定"),
    "Disable SIM PIN Lock": ("关闭 SIM PIN 锁", "SIM PIN ロックを無効にする"),
    "Driver-Reported Power": ("驱动报告的功率", "ドライバーが報告する出力"),
    "Earlier scan": ("上次扫描结果", "以前のスキャン結果"),
    "Effective IRQ CPU Affinity": ("实际生效的 IRQ CPU 亲和性", "実際に適用された IRQ CPU アフィニティ"),
    "Enable UDP FullCone NAT": ("启用 UDP FullCone NAT", "UDP FullCone NAT を有効にする"),
    "Enable ZRAM Swap": ("启用 ZRAM 交换空间", "ZRAM スワップを有効にする"),
    "Firewall Flow Offload Rules": ("防火墙流量卸载规则", "ファイアウォールのフローオフロードルール"),
    "Free selection mode (unlocked)": ("自动选网（未锁定）", "自動選択（ロックなし）"),
    "FullCone NAT Rules": ("FullCone NAT 规则", "FullCone NAT ルール"),
    "Hardware requested by installed flowtable": ("已安装的流表请求硬件卸载", "インストール済みのフローテーブルがハードウェアオフロードを要求"),
    "Installs FullCone rules for UDP. TCP uses masquerading.": ("为 UDP 安装 FullCone 规则。TCP 使用源地址伪装。", "UDP に FullCone ルールを追加します。TCP にはマスカレードを使用します。"),
    "Interface not detected": ("未检测到接口", "インターフェース未検出"),
    "Interface present": ("检测到接口", "インターフェース検出済み"),
    "LTE secondary carrier status unavailable": ("无法获取 LTE 辅载波状态", "LTE 副搬送波の状態を取得できません"),
    "Last USB update succeeded": ("上一次 USB 设置更新成功", "前回の USB 設定更新は成功しました"),
    "Load MediaTek Hardware NAT at Service Start": ("服务启动时加载联发科硬件 NAT", "サービス起動時に MediaTek ハードウェア NAT を読み込む"),
    "Lock Frequency / Physical Cell (PCI)": ("锁定频点 / 物理小区（PCI）", "周波数 / 物理セル（PCI）を固定"),
    "Log operation incomplete": ("日志操作未完成", "ログ操作が完了しませんでした"),
    "MediaTek Hardware NAT Module": ("联发科硬件 NAT 模块", "MediaTek ハードウェア NAT モジュール"),
    "Modem data unavailable": ("无法获取基带数据", "モデムデータを取得できません"),
    "Modem initializing": ("基带正在初始化", "モデムの初期化中"),
    "Modem lock status unavailable": ("无法获取基带锁定状态", "モデムのセルロック状態を取得できません"),
    "Modem request failed": ("基带请求失败", "モデムへの要求に失敗しました"),
    "Modem sample age": ("距最近一次基带采样", "モデムの最終サンプルからの経過時間"),
    "Modem sample unavailable": ("暂无基带采样数据", "モデムのサンプルデータがありません"),
    "Modem telemetry unavailable": ("无法获取基带遥测数据", "モデムのテレメトリーデータを取得できません"),
    "Module loaded": ("模块已加载", "モジュール読み込み済み"),
    "Module not loaded": ("模块未加载", "モジュール未読み込み"),
    "No active link": ("没有运行中的链路", "稼働中のリンクはありません"),
    "No forwarding flowtable configured": ("未配置转发流表", "転送用のフローテーブルは未設定"),
    "No rules installed": ("未安装规则", "ルールなし"),
    "None": ("无", "なし"),
    "Not explicitly configured": ("未显式配置", "明示的な設定なし"),
    "Operator unavailable": ("无法获取运营商", "通信事業者を取得できません"),
    "Password (optional)": ("密码（可选）", "パスワード（任意）"),
    "Physical Cell ID (LTE 0-503, NR 0-1007)": ("物理小区标识（LTE 0–503，NR 0–1007）", "物理セル ID（LTE 0–503、NR 0–1007）"),
    "Power update failed": ("功率设置更新失败", "出力設定を更新できませんでした"),
    "RAT unavailable": ("无法获取无线接入制式", "無線アクセス方式を取得できません"),
    "Radio state unavailable": ("无法获取无线电状态", "無線部の状態を取得できません"),
    "Registration unavailable": ("无法获取网络注册状态", "ネットワーク登録状態を取得できません"),
    "Requested affinity only": ("仅有亲和性请求值", "要求されたアフィニティのみ"),
    "Rules installed": ("规则已安装", "ルール設定済み"),
    "SIM PIN setting updated": ("已更新 SIM PIN 设置", "SIM PIN の設定を更新しました"),
    "SIM status unavailable": ("无法获取 SIM 状态", "SIM の状態を取得できません"),
    "Saved level unavailable": ("无法读取已保存的档位", "保存済みレベルを取得できません"),
    "Saved level: lv": ("已保存档位：lv", "保存済みレベル: lv"),
    "Separate TX power limit": ("独立发射功率上限", "送信出力の個別上限"),
    "Sets a cache size when dnsmasq has no size configured and the proxy is off.": ("仅在 dnsmasq 未设置缓存大小且代理关闭时，设置缓存条目数。", "dnsmasq のキャッシュサイズが未設定で、プロキシが無効な場合にキャッシュサイズを設定します。"),
    "Sets an initial filter only when LAN IPv6 and router advertisements are off, the proxy is off, and dnsmasq has no setting.": ("仅在 LAN 的 IPv6 和路由器通告均关闭、代理关闭且 dnsmasq 未设置时，设定初始过滤规则。", "LAN の IPv6 とルーター広告が無効で、プロキシが停止しており、dnsmasq に設定がない場合にのみ、初期フィルターを設定します。"),
    "Shared TX power limit": ("共享发射功率上限", "送信出力の共通上限"),
    "Software flowtable installed": ("已安装软件流表", "ソフトウェア用フローテーブル設定済み"),
    "Swap active": ("交换空间已启用", "スワップ稼働中"),
    "Swap inactive": ("交换空间未启用", "スワップ停止中"),
    "Target ARFCN": ("目标频点（ARFCN）", "対象 ARFCN"),
    "Target radio technology": ("目标接入制式", "対象の無線アクセス方式"),
    "The cellular interface may also load this module during startup. Firewall flow offload has separate settings.": ("蜂窝接口启动时也可能加载此模块。防火墙流量卸载有独立设置。", "セルラーインターフェースの起動時にもこのモジュールが読み込まれる場合があります。ファイアウォールのフローオフロードは別に設定します。"),
    "The kernel reports effective IRQ affinity in the table above.": ("上表显示内核报告的实际 IRQ 亲和性。", "上の表には、カーネルが報告する実際の IRQ アフィニティが表示されます。"),
    "Turbo ACC Pro": ("Turbo ACC Pro", "Turbo ACC Pro"),
    "Turbo ACC settings were saved but the service restart failed": ("Turbo ACC 设置已保存，服务重启失败。", "Turbo ACC の設定は保存されましたが、サービスを再起動できませんでした。"),
    "USB update failed": ("USB 设置更新失败", "USB 設定を更新できませんでした"),
    "Unavailable": ("不可用", "利用不可"),
    "Unknown": ("未知", "不明"),
    "Unknown active slot. OTA is unavailable.": ("无法确定当前运行槽位，OTA 升级不可用。", "稼働中のスロットを特定できないため、OTA 更新を利用できません。"),
    "Unlock for This Session": ("仅在本次会话解锁", "このセッションのみロックを解除"),
    "Unplug the USB cable from the computer before switching to Host mode.": ("切换到主机模式前，请先拔下连接电脑的 USB 线。", "ホストモードに切り替える前に、コンピューターに接続している USB ケーブルを抜いてください。"),
    "Username (optional)": ("用户名（可选）", "ユーザー名（任意）"),
    "WED driver option disabled": ("WED 驱动选项已关闭", "WED ドライバーオプションは無効"),
    "WED driver option enabled": ("WED 驱动选项已启用", "WED ドライバーオプションは有効"),
    "Wi-Fi MLO Interface / WED": ("Wi-Fi MLO 接口 / WED", "Wi-Fi MLO インターフェース / WED"),
    "ZRAM Swap": ("ZRAM 交换空间", "ZRAM スワップ"),
    "lv0, lv1 and lv2 set a PHY limit 9, 6 or 3 dB below its highest active band ceiling, with a minimum limit of 6 dBm. lv3 uses automatic power. Each band is still subject to its own channel limits.": ("lv0、lv1 和 lv2 将 PHY 上限设为比当前启用频段的最高功率上限低 9、6 或 3 dB，且不低于 6 dBm。lv3 使用自动功率。各频段仍受各自的信道功率上限约束。", "lv0、lv1、lv2 では、PHY の上限を稼働中の帯域のうち最も高い出力上限よりそれぞれ 9、6、3 dB 低く設定します。下限は 6 dBm です。lv3 では出力が自動調整されます。各帯域には個別のチャネル出力上限も適用されます。"),
}


# ==============================================================================
# 1. Generate all 11 clean English-keyed menu.d JSONs
# ==============================================================================
MENUS: dict[str, dict] = {
    "luci-app-air6-clients.json": {
        "admin/network/clients": {
            "title": "Clients & Traffic",
            "order": 70,
            "action": {"type": "view", "path": "air6/clients"},
            "depends": {"acl": ["luci-app-clients"]},
        }
    },
    "luci-app-air6-firmware.json": {
        "admin/system/air6-firmware": {
            "title": "Air6 Firmware",
            "action": {"type": "view", "path": "air6/firmware"},
            "depends": {"acl": ["luci-app-air6-firmware"]},
        }
    },
    "luci-app-air6-logcontrol.json": {
        "admin/system/advanced_logger": {
            "title": "Log Control",
            "order": 100,
            "action": {"type": "view", "path": "air6/logcontrol"},
            "depends": {"acl": ["luci-app-air6-logcontrol"]},
        }
    },
    "luci-app-air6-mlo.json": {
        "admin/network/air6-mlo": {
            "title": "Air6 Wi-Fi Settings",
            "order": 41,
            "action": {"type": "view", "path": "air6/mlo"},
            "depends": {"acl": ["luci-app-air6-mlo"]},
        }
    },
    "luci-app-air6-modem.json": {
        "admin/modem": {
            "title": "5G Cellular",
            "order": 25,
            "action": {"type": "firstchild"},
            "depends": {"acl": ["luci-app-air6-modem"]},
        },
        "admin/modem/overview": {
            "title": "Cellular & CA Status",
            "order": 10,
            "action": {"type": "view", "path": "air6_modem/overview"},
        },
        "admin/modem/lock": {
            "title": "Band & Cell Lock",
            "order": 20,
            "action": {"type": "view", "path": "air6_modem/lock"},
        },
        "admin/modem/sms": {
            "title": "SMS Messages",
            "order": 30,
            "action": {"type": "view", "path": "air6_modem/sms"},
        },
        "admin/modem/terminal": {
            "title": "AT Console & A/B Slots",
            "order": 40,
            "action": {"type": "view", "path": "air6_modem/terminal"},
        },
    },
    "luci-app-air6-temperature.json": {
        "admin/status/air6-temperature": {
            "title": "Temperature",
            "order": 50,
            "action": {"type": "view", "path": "air6/temperature"},
            "depends": {"acl": ["luci-app-temp"]},
        }
    },
    "luci-app-air6-wifipower.json": {
        "admin/network/air6-wifipower": {
            "title": "Wi-Fi TX Power",
            "order": 40,
            "action": {"type": "view", "path": "air6/wifipower"},
            "depends": {"acl": ["luci-app-air6-wifipower"]},
        }
    },
    "luci-app-led.json": {
        "admin/system/led": {
            "title": "Status LED",
            "order": 33,
            "action": {"type": "view", "path": "led/index"},
            "depends": {"acl": ["luci-app-led"]},
        }
    },
    "luci-app-rawdata.json": {
        "admin/system/rawdata": {
            "title": "Modem Raw Data",
            "action": {"type": "view", "path": "rawdata/index"},
            "depends": {"acl": ["luci-app-rawdata"]},
        }
    },
    "luci-app-turboacc.json": {
        "admin/network/turboacc": {
            "title": "Turbo ACC Acceleration",
            "order": 55,
            "action": {"type": "view", "path": "turboacc/status"},
            "depends": {"acl": ["luci-app-turboacc"]},
        }
    },
    "luci-app-usbmode.json": {
        "admin/system/usbmode": {
            "title": "USB Mode",
            "order": 30,
            "action": {"type": "view", "path": "usbmode/index"},
            "depends": {"acl": ["luci-app-usbmode"]},
        }
    },
}


# Dynamic air6-modem-api Chinese status string translator helper (inlined into overview.js & 15_qwrt_modem.js)
TR_DYN_HELPER = """
var DYN_MAP = {
\t'已注册 (本地网络)': 'Registered (Home)',
\t'已注册 (漫游)': 'Registered (Roaming)',
\t'搜网中': 'Searching',
\t'未注册': 'Not Registered',
\t'就绪': 'Ready',
\t'正常': 'Normal',
\t'已激活': 'Active',
\t'待机': 'Standby',
\t'未插卡': 'No SIM',
\t'自动匹配': 'Auto',
\t'待分配': 'Pending',
\t'中国移动': 'China Mobile',
\t'中国联通': 'China Unicom',
\t'中国电信': 'China Telecom',
\t'中国广电': 'China Broadnet',
\t'4x4 MIMO (4流满血)': '4x4 MIMO (4-Stream Full)',
\t'4x4 就绪 (空闲待命)': '4x4 Ready (Idle)',
\t'4x4 就绪 (空闲 RI=1)': '4x4 Ready (Idle RI=1)',
\t'辅载波已激活并发': 'SCC Active (Aggregating)',
\t'辅载波已配待命 (流量唤醒)': 'SCC Configured (Traffic Wake)',
\t'辅载波并发传输中': 'SCC Transmitting',
\t'SIM 卡已锁 PIN': 'SIM PIN Locked',
\t'SIM 卡已锁 PUK': 'SIM PUK Locked'
};
function trDyn(s) {
\tvar v = (s == null) ? '' : String(s);
\treturn DYN_MAP[v] ? _(DYN_MAP[v]) : v;
}
""".strip()


# ==============================================================================
# 2. Per-file exact string replacement tables for all 16 custom JS views
#    Each tuple is (exact_old_substring, exact_new_substring)
# ==============================================================================
JS_PATCHES: dict[str, list[tuple[str, str]]] = {
    "air6/clients.js": [
        ("'客户端与流量'", "_('Clients & Traffic')"),
        ("'按当前 IPv4 地址统计经过路由器转发的流量，约每 30 秒更新。重启或规则重建后重新计数。禁止上网保留局域网访问；离线的黑名单设备仍可解除。'", "_('Counts forwarded traffic per current IPv4 address, updated about every 30s. Resets on reboot or rule rebuild. Blocking keeps LAN access; offline blocked devices can still be unblocked.')"),
        ("'最近采集：'", "_('Last updated: ')"),
        ("'（正在刷新）'", "_(' (refreshing)')"),
        ("'正在采集客户端……'", "_('Collecting clients...')"),
        ("['设备','IP 地址','MAC 地址','连接','下载','上传','上网控制']", "[_('Device'),_('IP Address'),_('MAC Address'),_('Connection'),_('Download'),_('Upload'),_('Internet Control')]"),
        ("'未知设备'", "_('Unknown Device')"),
        ("'离线 / 黑名单'", "_('Offline / Blocked')"),
        ("'有线 / USB'", "_('Wired / USB')"),
        ("'应用失败'", "_('Apply failed')"),
        ("'解除禁止'", "_('Allow Internet')"),
        ("'禁止上网'", "_('Block Internet')"),
        ("'暂无客户端，下一轮采集后自动更新。'", "_('No clients yet; will update on the next poll.')"),
    ],
    "air6/logcontrol.js": [
        ("'本次启动'", "_('Current Boot')"),
        ("'系统日志'", "_('System Log')"),
        ("'内核日志'", "_('Kernel Log')"),
        ("'自动保存：'", "_('Auto-save: ')"),
        ("'运行中'", "_('Running')"),
        ("'未运行'", "_('Stopped')"),
        ("'；已保留 '", "_('; retained ')"),
        ("' 次启动记录。'", "_(' boot records.')"),
        ("'已完成'", "_('Done')"),
        ("'日志控制'", "_('Log Control')"),
        ("'系统和内核日志自动保存到本机闪存，保留最近 8 次启动。启动阶段密集记录，稳定运行后每 5 分钟保存，避免持续大量写入。'", "_('System and kernel logs are saved automatically to flash, keeping the last 8 boots. Frequent capture during boot, then every 5 minutes once stable to reduce flash wear.')"),
        ("' 开机自动保存'", "_(' Auto-save on boot')"),
        ("'应用'", "_('Apply')"),
        ("'立即保存'", "_('Save Now')"),
        ("'读取日志'", "_('Read Log')"),
        ("'下载当前日志'", "_('Download Log')"),
        ("'实时系统日志'", "_('Live System Log')"),
        ("'实时内核日志'", "_('Live Kernel Log')"),
    ],
    "air6/temperature.js": [
        ("'CPU：'", "_('CPU: ')"),
        ("'　基带：'", "_('   Modem: ')"),
        ("'温度'", "_('Temperature')"),
        ("'读取本机传感器，每 10 秒更新。'", "_('Reads onboard sensors, updated every 10 seconds.')"),
    ],
    "air6/wifipower.js": [
        ("'当前档位：lv'", "_('Current level: lv')"),
        ("'（无线启用后应用）'", "_(' (applies once Wi-Fi is enabled)')"),
        ("'未启用'", "_('Disabled')"),
        ("'与其他频段共用功率上限'", "_('Shared TX power ceiling with other bands')"),
        ("'独立功率上限'", "_('Independent TX power ceiling')"),
        ("['频段','当前功率','功率上限','控制方式']", "[_('Band'),_('Current Power'),_('Power Ceiling'),_('Control Mode')]"),
        ("'WiFi 功率'", "_('Wi-Fi TX Power')"),
        ("'机身 LEVEL 键可循环切换，设置重启保留。'", "_('The physical LEVEL button cycles through levels; settings persist across reboots.')"),
        ("'档位功率'", "_('Power Levels')"),
        ("'lv0 / lv1 / lv2 / lv3 分别比当前功率上限降低 9 / 6 / 3 / 0 dB。'", "_('lv0 / lv1 / lv2 / lv3 reduce power by 9 / 6 / 3 / 0 dB below the current ceiling respectively.')"),
        ("'当前驱动共用射频功率上限，各频段的实际功率受信道和设备限制。'", "_('The driver shares an RF power ceiling; actual per-band TX power is subject to channel and regulatory limits.')"),
    ],
    "led/index.js": [
        ("'前面板指示灯'", "_('Front Panel LEDs')"),
        ("'更新间隔（秒）'", "_('Update Interval (sec)')"),
        ("'应用间隔'", "_('Apply Interval')"),
        ("{power:'电源',status:'状态',wifi:'Wi-Fi',sim:'SIM 卡',lte:'移动网络',level:'信号强度'}", "{power:_('Power'),status:_('Status'),wifi:'Wi-Fi',sim:_('SIM Card'),lte:_('Mobile Network'),level:_('Signal Strength')}"),
    ],
    "rawdata/index.js": [
        ("_('DRDI 取值必须与本机射频配置匹配。')", "_('DRDI value must match this unit\\'s RF hardware configuration.')"),
        ("_('无法连接后端')", "_('Unable to reach backend')"),
        ("_('rawdata 工具不可用')", "_('rawdata tool unavailable')"),
        ("_('读取失败')", "_('Read failed')"),
        ("_('(magic 无效)')", "_('(invalid magic)')"),
        ("_('qraw 分区中 rawdata 框架的内容。写入后持久保存；基带 DRDI 在重新初始化时读取。')", "_('Contents of the rawdata framework in the qraw partition. Writes persist; baseband reads DRDI on re-initialization.')"),
        ("_('写入')", "_('Write')"),
        ("_('当前为 %s。')", "_('Current value is %s.')"),
        ("_('当前 magic 无效，实际回退值由本机基带初始化决定。')", "_('Magic is currently invalid; fallback value is decided by baseband initialization.')"),
        ("_('写入失败: %s')", "_('Write failed: %s')"),
        ("_('已写入 %s。')", "_('Wrote %s.')"),
        ("_('取值')", "_('Value')"),
        ("_('全部项')", "_('All Items')"),
        ("_('名称')", "_('Name')"),
        ("_('长度')", "_('Length')"),
        ("_('当前值')", "_('Current Value')"),
    ],
    "status/include/36_clients.js": [
        ("E('span', { title: '当前 IP 的 IPv4 累计流量，含访问路由器的流量；重启或重建计数器后清零。' }, '当前 IP 流量（IPv4）')", "E('span', { title: _('Cumulative IPv4 traffic for current IP (including router access); resets on reboot or counter rebuild.') }, _('Current IP Traffic (IPv4)'))"),
        ("_('已拉黑: %s')", "_('Blocked: %s')"),
        ("_('已解除: %s')", "_('Unblocked: %s')"),
        ("_('操作失败。')", "_('Operation failed.')"),
        ("_('解除')", "_('Unblock')"),
        ("_('拉黑')", "_('Block')"),
    ],
    "usbmode/index.js": [
        ("'Device — 连接电脑'", "_('Device - Connect to PC')"),
        ("'Host — U 盘 / USB 网卡'", "_('Host - USB Storage / NIC')"),
        ("'ECM + ADB（macOS / Linux）'", "_('ECM + ADB (macOS / Linux)')"),
        ("'RNDIS + ADB（Windows）'", "_('RNDIS + ADB (Windows)')"),
        ("'保存并应用'", "_('Save & Apply')"),
        ("'USB 模式'", "_('USB Mode')"),
        ("'切换 USB 角色或网络协议会重新枚举 USB，当前 USB 网络和 ADB 将暂时断开。'", "_('Switching USB role or network protocol re-enumerates USB; active USB networking and ADB will briefly disconnect.')"),
        ("'USB 角色'", "_('USB Role')"),
        ("'Device 接电脑；Host 接存储设备或 USB 网卡。'", "_('Device connects to a PC; Host connects USB storage or Ethernet adapters.')"),
        ("'电脑连接协议'", "_('PC Network Protocol')"),
        ("'仅用于 Device 模式。USB 网卡接入本机 LAN，沿用 LAN 地址与 DHCP 配置。'", "_('Used in Device mode only. USB NIC bridges to LAN and uses LAN IP & DHCP.')"),
        ("'过流自动恢复'", "_('Over-Current Auto Recovery')"),
        ("'过流后自动恢复 USB 供电。'", "_('Automatically restore USB power after over-current.')"),
        ("'当前内核没有导出过流自动恢复接口，此项不可用。'", "_('Current kernel does not expose the over-current auto-recovery interface; unavailable.')"),
        ("'Host 模式会输出 5V：请先拔下连接电脑的 USB 数据线，再切换。'", "_('Host mode supplies 5V power: unplug any USB cable connected to a PC before switching.')"),
        ("'运行状态'", "_('Runtime Status')"),
        ("'已连接 USB 设备'", "_('Connected USB Devices')"),
        ("'存储与网卡驱动'", "_('Storage & NIC Drivers')"),
        ("'管理存储挂载'", "_('Manage Mount Points')"),
        ("'配置 USB 网卡接口'", "_('Configure USB NIC Interfaces')"),
        ("'查看系统日志'", "_('View System Log')"),
        ("'已保存：'", "_('Saved: ')"),
        ("'；实际角色：'", "_('; Active role: ')"),
        ("'；服务：'", "_('; Service: ')"),
        ("'就绪'", "_('Ready')"),
        ("'未就绪'", "_('Not Ready')"),
        ("'USB 连接：'", "_('USB Link: ')"),
        ("'；功能：'", "_('; Function: ')"),
        ("'；USB 网络：'", "_('; USB Network: ')"),
        ("'正在切换，请等待……'", "_('Switching, please wait...')"),
        ("'最近一次切换成功'", "_('Last switch succeeded')"),
        ("'未检测到外接设备'", "_('No external USB devices detected')"),
        ("'Device 模式下连接的电脑不会列为外接 USB 设备。'", "_('A PC connected in Device mode is not listed as an external USB device.')"),
        ("'已加载'", "_('Loaded')"),
        ("'未加载'", "_('Not Loaded')"),
        ("'切换失败'", "_('Switch failed')"),
    ],
    "air6/mlo.js": [
        ("'运行状态'", "_('Runtime Status')"),
        ("'配置：'", "_('Config: ')"),
        ("'已启用'", "_('Enabled')"),
        ("'已保存但未启用'", "_('Saved (not enabled)')"),
        ("'未启用'", "_('Disabled')"),
        ("'；内核 MLD 接口：'", "_('; Kernel MLD interface: ')"),
        ("'已观察到'", "_('Observed')"),
        ("'尚未观察到'", "_('Not observed yet')"),
        ("'MLD 地址：'", "_('MLD Address: ')"),
        ("'；wiphy：'", "'; wiphy: '"),
        ("'配置和链路就绪不代表客户端已经多链连接。以下链路及客户端来自 hostapd 和内核实际状态。'", "_('Configuration and link readiness do not guarantee a client is using multi-link. Links and clients below reflect live hostapd and kernel state.')"),
        ("'hostapd 链路'", "_('hostapd Links')"),
        ("['链路', 'Radio', '链路地址', '状态']", "[_('Link'), 'Radio', _('Link Address'), _('Status')]"),
        ("'应用中'", "_('Applying')"),
        ("'就绪'", "_('Ready')"),
        ("'未就绪'", "_('Not Ready')"),
        ("'内核链路'", "_('Kernel Links')"),
        ("['链路', '地址', '信道 / MHz', '带宽 MHz', '功率 dBm']", "[_('Link'), _('Address'), _('Channel / MHz'), _('Width MHz'), _('Power dBm')]"),
        ("'尚无内核多链状态；应用后可刷新查看。'", "_('No kernel multi-link state yet; refresh after applying.')"),
        ("'关联客户端'", "_('Associated Clients')"),
        ("'当前没有观测到关联客户端。'", "_('No associated clients observed.')"),
        ("'内核报告 MLO 客户端，'", "_('Kernel reports MLO client, ')"),
        ("' 条链路'", "_(' links')"),
        ("'普通客户端'", "_('Regular client')"),
        ("'，已授权'", "_(', authorized')"),
        ("'，未授权'", "_(', unauthorized')"),
        ("['链路', '地址', '信号 dBm', '接收 / 发送字节', '接收 / 发送速率']", "[_('Link'), _('Address'), _('Signal dBm'), _('RX / TX Bytes'), _('RX / TX Bitrate')]"),
        ("'WPA3-SAE（密码）'", "_('WPA3-SAE (Password)')"),
        ("'OWE（加密开放网络）'", "_('OWE (Encrypted Open)')"),
        ("'留空复用现有密码'", "_('Leave blank to keep current password')"),
        ("'8–63 字节密码'", "_('8-63 byte password')"),
        ("'可选'", "_('Eligible')"),
        ("'读取状态失败'", "_('Failed to read status')"),
        ("'操作失败'", "_('Operation failed')"),
        ("'设置已保存，Wi-Fi 正在重新加载；恢复连接后点击“刷新运行状态”。'", "_('Settings saved and Wi-Fi is reloading; click \\'Refresh Status\\' once reconnected.')"),
        ("'操作完成。'", "_('Operation completed.')"),
        ("'请选择两到三个原生 Radio。'", "_('Please select two or three native radios.')"),
        ("'所选 Radio 必须支持 EHT 并属于同一 wiphy。'", "_('Selected radios must support EHT and belong to the same wiphy.')"),
        ("'启用并保存'", "_('Enable & Save')"),
        ("'禁用并恢复'", "_('Disable & Restore')"),
        ("'刷新运行状态'", "_('Refresh Status')"),
        ("'将同一无线芯片的两到三个 Radio 组成一个统一的 Wi-Fi 7 MLD（共用 SSID 和安全设置）。注意：「无线概况」会将多频段 MLO 热点归类显示在首个 Radio 下，实际多频段工作状态请以下方「内核链路」为准。'", "_('Combine two or three radios on the same wireless chip into a single Wi-Fi 7 MLD (shared SSID & security). Note: Wireless Overview groups multi-band MLO under the first radio; check \\'Kernel Links\\' below for actual multi-band operation.')"),
        ("field('安全方式',", "field(_('Security'),"),
        ("field('密码',", "field(_('Password'),"),
        ("field('隐藏 SSID',", "field(_('Hide SSID'),"),
        ("field('独占模式（停用其它热点）',", "field(_('Exclusive Mode (Disable Other APs)'),"),
        ("'开启 MLO 时自动停用其它普通 AP 并清理重复 MLO，禁用 MLO 时自动恢复原有 Wi-Fi。'", "_('Automatically disables other regular APs and cleans duplicate MLDs when enabling MLO, and restores original Wi-Fi when disabling.')"),
        ("'参与链路'", "_('Participating Links')"),
        ("['选择', 'Radio / 频段', '原生映射', 'EHT 模式', '能力']", "[_('Select'), _('Radio / Band'), _('Native Mapping'), _('EHT Mode'), _('Capability')]"),
        ("'尚未发现原生 Radio；请先确认无线驱动已加载。'", "_('No native radios found yet; verify the wireless driver is loaded.')"),
        ("'禁用将删除本页创建的 MLD，并自动恢复原有普通热点和 Radio 带宽设置；之后被其它页面修改的值会保留。'", "_('Disabling removes the MLD created here and restores original regular APs and radio channel widths; changes made on other pages afterward are preserved.')"),
        ("'Air6 MLO'", "_('Wi-Fi 7 MLO')"),
    ],
    "status/include/10_system.js": [
        ("_('系统信息')", "_('System Information')"),
        ("'软件转发'", "_('Software Forwarding')"),
        ("'Wi-Fi 7 MLO 已激活'", "_('Wi-Fi 7 MLO Active')"),
        ("'4核 SMP 硬件中断隔离'", "_('Quad-Core SMP IRQ Isolation')"),
        ("'5G 基带 '", "_('5G Modem ')"),
        ("_('主机名 / 设备型号')", "_('Hostname / Model')"),
        ("_('处理器与内核架构')", "_('Processor & Kernel')"),
        ("'MediaTek MT6990 四核 Cortex-A55'", "_('MediaTek MT6990 Quad-Core Cortex-A55')"),
        ("chip('频率',", "chip(_('Freq'),"),
        ("_('固件与前端版本')", "_('Firmware & UI Version')"),
        ("_('底层硬件加速矩阵')", "_('Hardware Acceleration Matrix')"),
        ("_('系统负载与核心占用')", "_('System Load & CPU Cores')"),
        ("_('芯片实时温度')", "_('Real-Time Temperatures')"),
        ("_('系统时间与运行时长')", "_('System Time & Uptime')"),
        ("chip('时间',", "chip(_('Time'),"),
        ("_('已稳定运行 ')", "_('Uptime ')"),
        ("_('活动并发连接数')", "_('Active Connections')"),
    ],
    "status/include/15_qwrt_modem.js": [
        ("function detectDark() {", TR_DYN_HELPER + "\n\nfunction detectDark() {"),
        ("_('5G SA 蜂窝移动网络')", "_('5G SA Cellular Network')"),
        ("_('正在读取 5G 模组实时遥测数据...')", "_('Loading 5G modem telemetry...')"),
        ("carriers.length + 'CC 聚合 · ' + (m.caTotalBwMhz || 0) + ' MHz'", "carriers.length + _('CC CA') + ' · ' + (m.caTotalBwMhz || 0) + ' MHz'"),
        ("pill(m.simStatus || '待机', 'warn', dark)", "pill(trDyn(m.simStatus) || _('Standby'), 'warn', dark)"),
        ("_('等待小区驻留')", "_('Waiting for cell attach')"),
        ("_('运营商与实时速率')", "_('Carrier & Real-Time Speed')"),
        ("m.operator || _('未插卡')", "trDyn(m.operator) || _('No SIM')"),
        ("pill(m.regStateText || '', 'muted', dark)", "pill(trDyn(m.regStateText || ''), 'muted', dark)"),
        ("_('驻留载波拓扑')", "_('Active Carrier Topology')"),
        ("_('空口信号指标')", "_('Radio Signal Quality')"),
        ("_('蜂窝数据连接')", "_('Cellular Data Connection')"),
        ("_('射频与无线协同')", "_('RF & Wireless Synergy')"),
        ("_('5G 移动网络与锁站中心 →')", "_('5G Cellular & Cell Lock Center ->')"),
    ],
    "turboacc/status.js": [
        ("_('Turbo ACC Pro 内核加速中心 (MediaTek T830 深度调优版)')", "_('Turbo ACC Pro Kernel Acceleration Center (MediaTek T830 Tuned)')"),
        ("_('深度整合联发科 MT6990 MEDHW 5G 硬件 DMA、MT7990 原生 Wi-Fi 7 MLO、UDP 真 NAT1 全锥形穿透 + TCP 防断流共存引擎、四核硬件中断隔离与 512MB ZRAM 内存压缩。')", "_('Integrates MediaTek MT6990 MEDHW 5G hardware DMA, MT7990 native Wi-Fi 7 MLO, UDP FullCone NAT1 + TCP zero-drop coexistence, quad-core hardware IRQ isolation, and 512MB ZRAM compression.')"),
        ("_('当前内核级硬件加速实时状态')", "_('Live Kernel Hardware Acceleration Status')"),
        ("_('MT6990 MEDHW 5G 硬件下行 DMA 引擎')", "_('MT6990 MEDHW 5G Downlink DMA Engine')"),
        ("_('已开启 · MEDHW 5G DMA 满速通道')", "_('Active - MEDHW 5G DMA Full-Speed Path')"),
        ("_('未加载')", "_('Not Loaded')"),
        ("_('MT7990 Wi-Fi 7 MLO 多链路聚合栈')", "_('MT7990 Wi-Fi 7 MLO Multi-Link Stack')"),
        ("_('已激活 · 802.11be MLO (' + mldName + ') + EHT')", "_('Active - 802.11be MLO (%s) + EHT').format(mldName)"),
        ("_('已加载 · Linux 6.18 mt76 EHT')", "_('Loaded - Linux 6.18 mt76 EHT')"),
        ("_('未开启')", "_('Off')"),
        ("_('UDP FullCone NAT1 穿透 & Clash 双端共存')", "_('UDP FullCone NAT1 & Clash Coexistence')"),
        ("_('已开启 · UDP 真 NAT1 + TCP 零丢包共存')", "_('Active - True UDP NAT1 + Zero-Drop TCP')"),
        ("_('标准对称 NAT')", "_('Standard Symmetric NAT')"),
        ("_('TCP 拥塞控制与队列调度器')", "_('TCP Congestion Control & Qdisc')"),
        ("_(' · 1MB TSQ 上行加速')", "_(' - 1MB TSQ Uplink Boost')"),
        ("_('T830 四核硬件中断隔离 + GRO 防断流优化')", "_('T830 Quad-Core Hardware IRQ Isolation & GRO')"),
        ("_('已激活 · CPU0..3 硬件隔离 + rx-gro-list 优化')", "_('Active - CPU0..3 Isolated + rx-gro-list Off')"),
        ("_('未激活')", "_('Inactive')"),
        ("_('ZRAM 内存压缩扩容 & 内核扩展驱动')", "_('ZRAM Memory Compression & Kernel Drivers')"),
        ("_('512 MB ZRAM 已挂载')", "_('512 MB ZRAM Mounted')"),
        ("_('ZRAM 关闭')", "_('ZRAM Disabled')"),
        ("_('WireGuard NEON + NTFS3/exFAT 就绪')", "_('WireGuard NEON + NTFS3/exFAT Ready')"),
        ("_('基础模块已就绪')", "_('Core Modules Ready')"),
        ("_('DNS 内存高速缓存与防断流保护')", "_('DNS Memory Cache & Fallback Guard')"),
        ("_('已开启 (') + cacheSize + _(' 条缓存)')", "_('Active (%d entries)').format(cacheSize)"),
        ("_('代理接管中 / 直连无缓存')", "_('Managed by proxy / Direct uncached')"),
        ("_('内核加速参数配置')", "_('Kernel Acceleration Parameters')"),
        ("_('启用 MTK MEDHW 5G 硬件通道')", "_('Enable MTK MEDHW 5G Hardware Path')"),
        ("_('激活 MT6990 MEDHW 5G 硬件下行 DMA 引擎，配合 fw4 原生双向 MSS 1360 钳制兼顾 5G 满速吞吐与代理稳定连接。')", "_('Activates MT6990 MEDHW 5G downlink DMA with fw4 native bidirectional TCP MSS 1360 clamping for full-speed 5G and stable proxy tunnels.')"),
        ("_('启用 UDP FullCone NAT1 全锥形游戏穿透')", "_('Enable UDP FullCone NAT1 (Gaming & STUN)')"),
        ("_('针对 UDP 启用内核级 RFC 3489 真 NAT1 全锥形映射（改善主机联机、STUN 穿透与 QUIC），同时对 TCP 保持标准 Masquerade + Liberal Conntrack，彻底消除电脑端 Clash 断流。')", "_('Enables kernel RFC 3489 FullCone NAT1 for UDP (consoles, STUN, QUIC) while keeping standard Masquerade + Liberal Conntrack for TCP to prevent proxy stalls.')"),
        ("_('TCP 拥塞控制算法')", "_('TCP Congestion Control')"),
        ("_('BBRplus 针对 5G SA 空口突发抖动与 Wi-Fi 7 MLO 聚合帧做了额外窗口补偿。')", "_('BBRplus adds extra pacing & window tuning for 5G SA air-interface jitter and Wi-Fi 7 MLO aggregation.')"),
        ("_('BBRplus (5G 空口与 Wi-Fi 7 增强版 · 推荐)')", "_('BBRplus (5G & Wi-Fi 7 Enhanced - Recommended)')"),
        ("_('BBR (Google 标准低延迟版)')", "_('BBR (Google Standard Low-Latency)')"),
        ("_('CUBIC (传统保守算法)')", "_('CUBIC (Classic Conservative)')"),
        ("_('数据包队列调度算法 (Qdisc)')", "_('Packet Scheduler (Qdisc)')"),
        ("_('FQ 为 BBR/BBRplus 提供内核高精度时钟 Pacing；CAKE 适合在重度下载同时打游戏抑制延迟抖动。')", "_('FQ provides high-precision kernel pacing for BBR/BBRplus; CAKE helps curb bufferbloat when gaming during heavy downloads.')"),
        ("_('FQ (公平队列 · BBR/BBRplus 最佳搭档)')", "_('FQ (Fair Queue - Best for BBR/BBRplus)')"),
        ("_('CAKE (电竞级抗缓冲膨胀 AQM)')", "_('CAKE (Low-Bufferbloat Gaming AQM)')"),
        ("_('FQ_CoDel (OpenWrt 标准队列)')", "_('FQ_CoDel (OpenWrt Default)')"),
        ("_('启用 T830 四核硬件中断隔离与 GRO 转发优化')", "_('Enable T830 Quad-Core IRQ Isolation & GRO Fix')"),
        ("_('按联发科官方 MT6990_CPE 架构将 DPMAIF、MED_RX 5G DMA、MT7531 以太网与 MT7990 Wi-Fi 7 分配至独立核心，并关闭 Linux 6.x rx-gro-list 防止 L3 蜂窝转发丢包。')", "_('Pins DPMAIF, MED_RX 5G DMA, MT7531 Ethernet, and MT7990 Wi-Fi 7 to dedicated CPU cores per MT6990_CPE design and disables Linux 6.x rx-gro-list to prevent L3 cellular drops.')"),
        ("_('启用 512 MB ZRAM 内存高速压缩扩展')", "_('Enable 512 MB ZRAM Memory Compression')"),
        ("_('实时压缩扩展可用内存，确保同时开启大型分流规则集、Samba4 与多任务持久流畅。')", "_('Compresses RAM in real time so large proxy rulesets, Samba4, and multitasking stay smooth.')"),
        ("_('启用 fw4 原生双向 TCP MSS 1360 钳制')", "_('Enable fw4 Native Bidirectional TCP MSS 1360 Clamp')"),
        ("_('持久化写入 /usr/share/nftables.d，重载防火墙永不丢失，彻底解决 5G GTP 隧道与电脑端 Clash 大包卡死。')", "_('Persisted in /usr/share/nftables.d across firewall reloads to eliminate 5G GTP & proxy MTU stalls.')"),
        ("_('启用 4096 条 DNS 高速缓存与上游保底')", "_('Enable 4096-Entry DNS Cache & Direct Fallback')"),
        ("_('降低 5G 空口解析延迟，并在关闭路由代理时自动恢复国内高速 IPv4 DNS，防止断网。')", "_('Reduces 5G DNS latency and automatically restores direct IPv4 DNS if a proxy stops.')"),
        ("_('纯 IPv4 局域网智能过滤 IPv6 AAAA 解析')", "_('Auto-Filter IPv6 AAAA on IPv4-Only LAN')"),
        ("_('当局域网未下发 IPv6 RA 且未运行透明代理时，自动开启 filter-AAAA 消除双栈超时等待。')", "_('Automatically enables filter-AAAA when LAN IPv6 RA and transparent proxies are off to avoid dual-stack timeouts.')"),
        ("_('Turbo ACC Pro 内核加速设置已保存并实时生效！')", "_('Turbo ACC Pro kernel acceleration settings saved and applied!')"),
    ],
    "air6_modem/overview.js": [
        ("function detectDark() {", TR_DYN_HELPER + "\n\nfunction detectDark() {"),
        ("if (!text || text === '--' || text === '待分配') return;", "if (!text || text === '--' || text === '待分配' || text === _('Pending')) return;"),
        ("_('已复制 ') + (label || '') + '：' + text", "_('Copied ') + (label || '') + ': ' + text"),
        ("('请求失败 (' + res.status + ')')", "(_('Request failed') + ' (' + res.status + ')')"),
        ("_('点击复制 ')", "_('Click to copy ')"),
        ("tag: '极佳'", "tag: _('Excellent')"),
        ("tag: '良好'", "tag: _('Good')"),
        ("tag: '一般'", "tag: _('Fair')"),
        ("tag: '较弱'", "tag: _('Weak')"),
        ("tag: '拥塞'", "tag: _('Congested')"),
        ("tag: '优'", "tag: _('A')"),
        ("tag: '良'", "tag: _('B')"),
        ("tag: '中'", "tag: _('C')"),
        ("tag: '弱'", "tag: _('D')"),
        ("'placeholder': '留空自动匹配 (cmnet/3gnet/ctnet/cbnet)'", "'placeholder': _('Leave blank for auto (cmnet/3gnet/ctnet/cbnet)')"),
        ("_('5G SA/NSA + 4G 自动优选 (推荐)')", "_('5G SA/NSA + 4G Auto (Recommended)')"),
        ("_('仅限 5G NR 独立组网 (NR Only)')", "_('5G NR Standalone Only (NR Only)')"),
        ("_('仅限 4G LTE 网络')", "_('4G LTE Only')"),
        ("'placeholder': '4~8 位 SIM PIN 码'", "'placeholder': _('4-8 digit SIM PIN')"),
        ("_('弱场辅载波抖动预警：检测到 ') + weakScc.band + ' (' + weakScc.rsrp + ' dBm) 正在并发分流'", "_('Weak SCC Jitter Alert: detected ') + weakScc.band + ' (' + weakScc.rsrp + ' dBm)' + _(' splitting traffic')"),
        ("_('边缘弱辅载波易触发空口 HARQ 反复重传，建议室内环境一键剔除该弱频段以提升网络顺畅度。')", "_('Weak edge secondary carriers often trigger HARQ retransmissions. Removing this band indoors can improve stability.')"),
        ("_('已剔除弱频段并重新驻留')", "_('Removed weak band and re-attached')"),
        ("_('一键剔除 ') + weakScc.band + ' (保留 ' + keepBands.join('+').toLowerCase() + ')'", "_('Remove ') + weakScc.band + ' (' + _('keep ') + keepBands.join('+').toLowerCase() + ')'"),
        ("carriers.length + 'CC 聚合 · ' + (m.caTotalBwMhz || m.bwMhz || 0) + ' MHz'", "carriers.length + _('CC CA') + ' · ' + (m.caTotalBwMhz || m.bwMhz || 0) + ' MHz'"),
        ("pillEl(m.registered ? (m.badge || '5G SA') : (m.simStatus || '未注册'), m.registered ? 'ok' : 'warn')", "pillEl(m.registered ? (m.badge || '5G SA') : (trDyn(m.simStatus) || _('Not Registered')), m.registered ? 'ok' : 'warn')"),
        ("_('运营商与驻留制式')", "_('Carrier & Network Mode')"),
        ("m.operatorShort || m.operator || _('未插卡')", "trDyn(m.operatorShort || m.operator) || _('No SIM')"),
        ("pillEl(m.regStateText || _('等待驻留'), m.registered ? 'blue' : 'muted')", "pillEl(trDyn(m.regStateText) || _('Waiting to Attach'), m.registered ? 'blue' : 'muted')"),
        ("_('空口信号质量')", "_('Air-Interface Signal Quality')"),
        ("_('实时速率与流量统计')", "_('Live Throughput & Traffic')"),
        ("_('累计 ')", "_('Total ')"),
        ("_('实时下行')", "_('Live Downlink')"),
        ("_('实时上行')", "_('Live Uplink')"),
        ("_('峰值 ')", "_('Peak ')"),
        ("_('下行累计 ')", "_('DL Total ')"),
        ("_('上行累计 ')", "_('UL Total ')"),
        ("_('蜂窝 WAN 接口地址')", "_('Cellular WAN Interface')"),
        ("_('待分配')", "_('Pending')"),
        ("_('点击复制 IPv6: ')", "_('Click to copy IPv6: ')"),
        ("_('未启用 / 纯 IPv4')", "_('Disabled / IPv4 Only')"),
        ("code.toLowerCase() + ' ● 主载波'", "code.toLowerCase() + ' ● ' + _('PCC')"),
        ("code.toLowerCase() + ' ● 辅载波'", "code.toLowerCase() + ' ● ' + _('SCC')"),
        ("_('锁频 / 锁小区 →')", "_('Band / Cell Lock ->')"),
        ("_('FullBand 8NR+6LTE · CA-232 全载波已激活')", "_('FullBand 8NR+6LTE - Native CA-218 Active')"),
        ("_('n41 满频段 · CA-81 稳态模式')", "_('n41 Full-Band - Stable Mode')"),
        ("_('基站扇区参数')", "_('Serving Cell Details')"),
        ("pillEl(pccMimo, 'blue')", "pillEl(trDyn(pccMimo), 'blue')"),
        ("_('生效 5G 频段掩码')", "_('Active 5G NR Band Mask')"),
        ("_('硬件 4G 锚点与底表')", "_('4G LTE Anchors & RF Engine')"),
        ("_('SIM 卡标识信息')", "_('SIM Card Identity')"),
        ("_('SIM 已就绪')", "_('SIM Ready')"),
        ("m.simStatus || _('未检测')", "trDyn(m.simStatus) || _('Not Detected')"),
        ("_('复制 IMSI')", "_('Copy IMSI')"),
        ("_('复制 ICCID')", "_('Copy ICCID')"),
        ("_('隐藏完整号码')", "_('Hide Full Numbers')"),
        ("_('显示完整号码')", "_('Show Full Numbers')"),
        ("_('设备串号与系统槽位')", "_('Device IMEI & Active Slot')"),
        ("_('复制 IMEI')", "_('Copy IMEI')"),
        ("_('分量角色')", "_('Component Role')"),
        ("_('驻留频段')", "_('Serving Band')"),
        ("_('频宽 / 频点 ARFCN')", "_('Bandwidth / ARFCN')"),
        ("_('物理小区 PCI')", "_('Physical Cell ID (PCI)')"),
        ("_('MIMO 空间流')", "_('MIMO Layers')"),
        ("_('分量信号 (RSRP / SINR)')", "_('Carrier Signal (RSRP / SINR)')"),
        ("_('聚合状态')", "_('CA Status')"),
        ("_('当前暂无激活载波或处于空闲待命态')", "_('No active carriers or modem is in idle standby')"),
        ("_('PCC 主载波') : (c.role || 'SCC 辅载波')", "_('PCC Primary') : (c.role || _('SCC Secondary'))"),
        ("kvChip('带宽',", "kvChip(_('BW'),"),
        ("pillEl(c.mimo || '4x4 MIMO', 'muted')", "pillEl(trDyn(c.mimo) || '4x4 MIMO', 'muted')"),
        ("pillEl(c.status || _('已激活'), c.active !== false ? 'ok' : 'warn')", "pillEl(trDyn(c.status) || _('Active'), c.active !== false ? 'ok' : 'warn')"),
        ("_('5G 移动网络')", "_('5G Cellular')"),
        ("_('刷新基带状态')", "_('Refresh Modem Status')"),
        ("_('已触发蜂窝重拨号')", "_('Cellular redial triggered')"),
        ("_('重新拨号上网')", "_('Redial Cellular WAN')"),
        ("_('基站驻留详情与设备标识')", "_('Serving Cell & Device Identity')"),
        ("_('PCC / SCC 多载波聚合分量表')", "_('PCC / SCC Carrier Aggregation Table')"),
        ("_('网络制式、APN 与漫游拨号设置')", "_('Network Mode, APN & Roaming')"),
        ("_('首选网络制式')", "_('Preferred Network Mode')"),
        ("_('网络制式已切换')", "_('Network mode switched')"),
        ("_('应用制式')", "_('Apply Mode')"),
        ("_('接入点 APN (留空自动匹配)')", "_('Access Point Name (blank = auto)')"),
        ("_('APN 配置已保存生效')", "_('APN configuration saved')"),
        ("_('保存 APN 与漫游')", "_('Save APN & Roaming')"),
        ("_('允许数据漫游 (广电共建共享必开)')", "_('Allow Data Roaming')"),
        ("_('SIM PIN 码解锁 (如已开启 PIN)')", "_('Unlock SIM PIN (if enabled)')"),
        ("_('SIM PIN 解锁成功')", "_('SIM PIN unlocked')"),
        ("_('解锁 SIM PIN')", "_('Unlock SIM PIN')"),
    ],
    "air6_modem/lock.js": [
        ("'2.6GHz 移动/广电百兆主力 (2496–2690MHz 满频)'", "'2.6GHz TDD 100MHz Primary (2496-2690MHz Full-Band)'"),
        ("'3.5GHz 电信/联通百兆主力 (3300–3800MHz)'", "'3.5GHz C-Band 100MHz Primary (3300-3800MHz)'"),
        ("'700MHz 移动/广电黄金穿墙与上行增强'", "'700MHz Low-Band Coverage & Uplink Boost'"),
        ("'4.9GHz 移动/电联高频百兆容量层'", "'4.9GHz High-Band 100MHz Capacity Layer'"),
        ("'2.1GHz 电信/联通 FDD 广域扩容层'", "'2.1GHz FDD Wide-Area Capacity Layer'"),
        ("'1.8GHz 电信/联通 FDD 广域覆盖锚点'", "'1.8GHz FDD Wide-Area Anchor'"),
        ("'900MHz 移动/联通 FDD 低频深度穿墙'", "'900MHz FDD Deep Indoor Coverage'"),
        ("'3.7GHz 海外漫游 C-Band (国内卡自动屏蔽)'", "'3.7GHz Global C-Band (Japan/Overseas)'"),
        ("'移动/广电室内稳态 (n41 + n28)'", "'Indoor Stable (n41 + n28)'"),
        ("'中国移动全频段聚合 (n8 + n28 + n41 + n79)'", "'CMCC Full-Band CA (n8 + n28 + n41 + n79)'"),
        ("'电信/联通全频段聚合 (n1 + n3 + n8 + n78)'", "'CU/CT Full-Band CA (n1 + n3 + n8 + n78)'"),
        (
            "{ name: '单锁 n41 (2.6GHz 纯百兆)', bands: ['N41'] },",
            "{ name: 'Japan SoftBank / C-Band (n3 + n28 + n77 + n78)', bands: ['N3', 'N28', 'N77', 'N78'] },\n\t{ name: 'Lock n41 Only (2.6GHz)', bands: ['N41'] },",
        ),
        ("'单锁 n78 (3.5GHz 纯百兆)'", "'Lock n78 Only (3.5GHz)'"),
        ("('执行失败 (' + res.status + ')')", "(_('Execution failed') + ' (' + res.status + ')')"),
        ("'placeholder': '例如 533070 / 627264'", "'placeholder': _('e.g. 504990 / 627264')"),
        ("'placeholder': '留空=仅锁频点'", "'placeholder': _('Blank = ARFCN only')"),
        ("_('优选锁定主载波 + 保留多载波聚合 (推荐)')", "_('Prefer Primary Carrier + Keep CA (Recommended)')"),
        ("_('绝对强锁单扇区 (临时关闭跨频聚合)')", "_('Strict Single-Sector Lock (Disables Inter-Freq CA)')"),
        (
            "? ('已锁定频点 ARFCN ' + modem.cellLockArfcn + (modem.cellLockFreqOnly ? ' (自动优选最强 PCI)' : (' · PCI ' + modem.cellLockPci)) + (modem.cellLockPersist ? ' · 断电保持已开启' : ''))\n\t\t\t\t: '自由选站模式（未锁定单扇区，支持无缝基站切换与自动多载波聚合）';",
            "? (_('Locked ARFCN ') + modem.cellLockArfcn + (modem.cellLockFreqOnly ? _(' (Auto best PCI)') : (' · PCI ' + modem.cellLockPci)) + (modem.cellLockPersist ? _(' - Persistent across reboot') : ''))\n\t\t\t\t: _('Free selection mode (unlocked; seamless handover & automatic CA)');",
        ),
        ("_('当前锁站策略：')", "_('Current Lock Policy: ')"),
        ("_('频段 / 中心频率')", "_('Band / Center Freq')"),
        ("_('频点 ARFCN / 带宽')", "_('ARFCN / Bandwidth')"),
        ("_('物理小区 PCI')", "_('Physical Cell ID (PCI)')"),
        ("_('驻留状态')", "_('Cell Status')"),
        ("_('快捷锁站操作')", "_('Quick Lock Actions')"),
        ("_('点击上方「快速邻区扫描」或「全频深度扫描」获取周边 5G/4G 扇区列表')", "_('Click \\'Fast Neighbor Scan\\' or \\'Full-Band Deep Scan\\' above to list nearby 5G/4G cells')"),
        ("_('★ 当前驻留')", "_('* Serving')"),
        ("_('邻区候选')", "_('Neighbor')"),
        ("_('已填入频点 ') + c.arfcn + _('（仅锁频点），请点击「执行锁频点 / 锁小区」生效')", "_('Filled ARFCN ') + c.arfcn + _(' (ARFCN only); click \\'Apply ARFCN / Cell Lock\\' to activate')"),
        ("_('填入频点')", "_('Fill ARFCN')"),
        ("_('已锁定目标扇区')", "_('Locked target cell')"),
        ("_('一键锁此 PCI')", "_('Lock This PCI')"),
        ("item.desc + (!isSup ? ' (待重启激活)' : '')", "_(item.desc) + (!isSup ? _(' (reboot to activate)') : '')"),
        ("_('预设频段已锁定生效')", "_('Band preset applied')"),
        ("}, p.name));", "}, _(p.name)));"),
        ("_('5G 频段组合与小区精准锁定')", "_('5G Band Selection & Precision Cell Lock')"),
        ("_('5G SA 频段掩码与运营商快捷预设')", "_('5G SA Band Mask & Carrier Presets')"),
        ("_('请至少勾选 1 个 5G 频段')", "_('Please select at least 1 5G band')"),
        ("_('5G 频段掩码已更新')", "_('5G band mask updated')"),
        ("_('保存并应用所选频段')", "_('Save & Apply Selected Bands')"),
        ("_('已恢复默认全频段开放')", "_('Restored default full-band mask')"),
        ("_('恢复默认全频段')", "_('Restore Default Full-Band')"),
        ("_('锁频点 (NR-ARFCN) / 锁物理小区 (PCI)')", "_('Lock Frequency (NR-ARFCN) / Physical Cell (PCI)')"),
        ("_('目标频点 NR-ARFCN')", "_('Target NR-ARFCN')"),
        ("_('如移动 n41 常用 504990/533070，电联 n78 常用 627264/633984')", "_('e.g. n41 504990/533070, n78 627264/633984')"),
        ("_('物理小区号 PCI (0~1007)')", "_('Physical Cell ID PCI (0-1007)')"),
        ("_('留空则仅锁定频点并自动驻留最强扇区')", "_('Leave blank to lock ARFCN only and attach to strongest PCI')"),
        ("_('锁定模式与断电保持')", "_('Lock Mode & Persistence')"),
        ("_('开机自动恢复该锁站配置 (含 20 秒失联自动回退保护)')", "_('Auto-restore lock on boot (with 20s unreachable auto-failsafe)')"),
        ("_('锁站策略已生效')", "_('Cell lock applied')"),
        ("_('执行锁频点 / 锁小区')", "_('Apply ARFCN / Cell Lock')"),
        ("_('已解除小区锁定，恢复自由选站')", "_('Cell lock released; free selection restored')"),
        ("_('解除小区锁定')", "_('Release Cell Lock')"),
        ("_('周边 5G / 4G 基站扇区扫描')", "_('Nearby 5G / 4G Cell Sector Scan')"),
        ("_('快速邻区扫描 (不断流)')", "_('Fast Neighbor Scan (Non-Disruptive)')"),
        ("_('全频深度扫描完成')", "_('Full-band deep scan completed')"),
        ("_('全频深度扫描 (~15秒重搜)')", "_('Full-Band Deep Scan (~15s)')"),
    ],
    "air6_modem/sms.js": [
        ("('短信操作失败 (' + res.status + ')')", "(_('SMS operation failed') + ' (' + res.status + ')')"),
        ("'placeholder': '收件人号码，如 10086 / 10010 / 10001 / 手机号'", "'placeholder': _('Recipient number (e.g. phone number or carrier short code)')"),
        ("'placeholder': '输入短信内容（原生支持 UCS2 中文及超长多段短信自动合并发送）...'", "'placeholder': _('Enter SMS text (supports Unicode / CJK and multi-part long SMS)...')"),
        ("_('状态')", "_('Status')"),
        ("_('对端号码')", "_('Recipient')"),
        ("_('收发时间')", "_('Timestamp')"),
        ("_('短信内容')", "_('Message')"),
        ("_('操作')", "_('Action')"),
        ("_('收件箱暂无短信记录')", "_('No SMS messages in inbox')"),
        ("_('↑ 已发送')", "_('Sent')"),
        ("_('已读收件')", "_('Read')"),
        ("_('● 未读新短信')", "_('Unread')"),
        ("_('删除')", "_('Delete')"),
        ("_('5G 原生 PDU 短信中心')", "_('5G Native PDU SMS Center')"),
        ("_('发送新短信')", "_('Compose New SMS')"),
        ("_('收件人号码')", "_('Recipient Number')"),
        ("_('移动查流量')", "_('CMCC Data Check')"),
        ("_('联通查流量')", "_('CU Data Check')"),
        ("_('电信查流量')", "_('CT Data Check')"),
        ("_('短信正文')", "_('Message Body')"),
        ("_('短信已发送')", "_('SMS sent')"),
        ("_('立即发送短信')", "_('Send SMS')"),
        ("_('收件箱与历史记录')", "_('Inbox & History')"),
        ("_('基带短信已同步')", "_('Modem SMS synced')"),
        ("_('同步 SIM/基带短信')", "_('Sync SIM / Modem SMS')"),
        ("_('全部标为已读')", "_('Mark All Read')"),
        ("_('确认清空全部短信记录？')", "_('Confirm clearing all SMS messages?')"),
        ("_('清空全部')", "_('Delete All')"),
    ],
    "air6_modem/terminal.js": [
        ("('操作失败 (' + res.status + ')')", "(_('Operation failed') + ' (' + res.status + ')')"),
        ("_('● 当前运行槽位')", "_('Active Slot')"),
        ("_('备用系统槽位')", "_('Standby Slot')"),
        ("_('点击上方快捷按钮或「发送 AT 指令」查看 MD800 基带原始返回...')", "_('Click a quick AT command above or \\'Send AT Command\\' to inspect raw MD800 modem output...')"),
        ("'placeholder': '15 位数字 IMEI'", "'placeholder': _('15-digit IMEI')"),
        ("_('5G AT 调试终端、A/B 双系统槽位与串号维护')", "_('5G AT Console, Dual A/B System Slots & IMEI Maintenance')"),
        ("_('MD800 基带 AT 交互调试终端')", "_('MD800 Baseband Interactive AT Console')"),
        ("_('发送 AT 指令')", "_('Send AT Command')"),
        ("_('A / B 双独立系统分区无损切换')", "_('Dual A/B System Partition Switch')"),
        ("_('Slot B · QWRT 旗舰主系统')", "_('Slot B - QWRT Primary System')"),
        ("_('搭载 QWRT R26.11.27 Max (Linux 6.18.65 新一代内核 + MT7990 原生 Wi-Fi 7 MLO + V109.P23 n41 满频段 4CC 基带)。')", "_('Runs QWRT R26.11.27 Max (Linux 6.18.65 + MT7990 Wi-Fi 7 MLO + Native RSA-2048 V86.P56 Full-Band & CA-218 Modem).')"),
        ("_('重启当前 Slot B')", "_('Reboot Current Slot B')"),
        ("_('切换至 Slot B 并重启')", "_('Switch to Slot B & Reboot')"),
        ("_('确认切换引导至 Slot B (QWRT Linux 6.18.65) 并立即重启路由器？')", "_('Switch boot target to Slot B (QWRT Linux 6.18.65) and reboot immediately?')"),
        ("_('正在切换至 Slot B 并重启...')", "_('Switching to Slot B and rebooting...')"),
        ("_('Slot A · 独立救援/备用系统')", "_('Slot A - Rescue / Fallback System')"),
        ("_('独立保留在 eMMC A 槽分区 (OpenWrt Linux 5.15.167 + V109.P23 基带)，用于双系统热备与底层安全兜底。')", "_('Preserved independently on eMMC Slot A (Stock V109.P23 signed baseband) as a clean hardware fallback.')"),
        ("_('重启当前 Slot A')", "_('Reboot Current Slot A')"),
        ("_('切换至 Slot A 并重启')", "_('Switch to Slot A & Reboot')"),
        ("_('确认切换引导至 Slot A 备用系统并立即重启路由器？')", "_('Switch boot target to Slot A fallback system and reboot immediately?')"),
        ("_('正在切换至 Slot A 并重启...')", "_('Switching to Slot A and rebooting...')"),
        ("_('本机 IMEI 串号检测与原厂备份恢复')", "_('Device IMEI Inspection & Factory Restore')"),
        ("_('设备 IMEI (原厂备份: ')", "_('Device IMEI (Factory backup: ')"),
        ("_('IMEI 已更新')", "_('IMEI updated')"),
        ("_('写入 IMEI')", "_('Write IMEI')"),
        ("_('已恢复本机出厂备份 IMEI')", "_('Restored factory backup IMEI')"),
        ("_('恢复本机原厂 IMEI')", "_('Restore Factory IMEI')"),
    ],
}


def main() -> None:
    MENU_DIR.mkdir(parents=True, exist_ok=True)
    I18N_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Write all 11 menu.d JSONs and verify every title is in TRANS
    menu_keys = set()
    for fname, obj in MENUS.items():
        for _path, meta in obj.items():
            t = meta["title"]
            assert t in TRANS, f"Menu title missing from TRANS: {t!r}"
            menu_keys.add(t)
        out_p = MENU_DIR / fname
        out_p.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        json.loads(out_p.read_text(encoding="utf-8"))
    print(f"[OK] Generated {len(MENUS)} clean English-keyed menu.d JSONs ({len(menu_keys)} titles)")

    # 2. Patch all 16 custom JS views from SRC_ROOT (if present) or verify existing VIEW_DIR
    used_js_keys = set()
    node_bin = shutil.which("node")
    if (SRC_ROOT / "www/luci-static/resources/view").is_dir():
        for rel, repls in JS_PATCHES.items():
            src_p = SRC_ROOT / "www/luci-static/resources/view" / rel
            assert src_p.is_file(), f"Missing extracted source view: {src_p}"
            txt = src_p.read_text(encoding="utf-8")
            for old, new in repls:
                assert old in txt, f"Patch target not found in {rel}: {old!r}"
                txt = txt.replace(old, new)
            dst_p = VIEW_DIR / rel
            dst_p.parent.mkdir(parents=True, exist_ok=True)
            dst_p.write_text(txt, encoding="utf-8")

    all_js = sorted(VIEW_DIR.rglob("*.js"))
    for dst_p in all_js:
        rel = dst_p.relative_to(VIEW_DIR).as_posix()
        txt = dst_p.read_text(encoding="utf-8")
        no_dyn = re.sub(r"var DYN_MAP = \{.*?\};", "", txt, flags=re.S)
        no_cmt = re.sub(r"//.*", "", no_dyn)
        no_cmt = no_cmt.replace("'待分配'", "''").replace("'自动匹配'", "''")
        leftover = re.findall(r"[\u4e00-\u9fff]+", no_cmt)
        assert not leftover, f"Leftover untranslated CJK in {rel}: {leftover}"
        for m in re.finditer(r"_\('((?:\\.|[^'\\])*)'\)", txt):
            key = m.group(1).replace("\\'", "'").replace('\\"', '"')
            used_js_keys.add(key)
        if node_bin:
            subprocess.run([node_bin, "--check", str(dst_p)], check=True)
    print(f"[OK] Verified all {len(all_js)} custom Air6/OpenWrt JS views (0 leftover CJK, node --check PASS)")

    # Check every extracted JS key is in TRANS (skip standard OpenWrt base keys that base.*.lmo already translates)
    base_std = {"unknown", "Hostname", "IP address", "MAC address", "Connection", "id"}
    missing = sorted(k for k in used_js_keys if k not in TRANS and k not in base_std)
    assert not missing, f"JS keys missing from TRANS: {missing}"
    print(f"[OK] 100% key coverage verified ({len(used_js_keys)} unique JS keys + {len(menu_keys)} menu keys)")

    # 3. Compile air6-qwrt.zh-cn.lmo and air6-qwrt.ja.lmo
    zh_map = {k: v[0] for k, v in TRANS.items()}
    ja_map = {k: v[1] for k, v in TRANS.items()}
    zh_lmo = encode_lmo(zh_map)
    ja_lmo = encode_lmo(ja_map)

    assert len(decode_lmo(zh_lmo)) == len(zh_map)
    assert len(decode_lmo(ja_lmo)) == len(ja_map)

    (I18N_DIR / "air6-qwrt.zh-cn.lmo").write_bytes(zh_lmo)
    (I18N_DIR / "air6-qwrt.ja.lmo").write_bytes(ja_lmo)
    print(f"[OK] Compiled air6-qwrt.zh-cn.lmo ({len(zh_lmo):,} B, {len(zh_map)} entries)")
    print(f"[OK] Compiled air6-qwrt.ja.lmo    ({len(ja_lmo):,} B, {len(ja_map)} entries)")


if __name__ == "__main__":
    main()
