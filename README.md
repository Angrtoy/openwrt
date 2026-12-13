<div align="center">

# SoftBank Air 6 — OpenWrt (Linux 6.18.65)

**专为 SoftBank Air ターミナル 6（MT6990 / MediaTek T830）打造的 OpenWrt 满血固件**  
**Aurora · 简体中文 / English / 日本語 · 签名差分更新 · 5G SA · Wi-Fi 7 MLO**

[![中文文档](https://img.shields.io/badge/文档-简体中文-blue?style=flat-square)](README.md)
[![English Docs](https://img.shields.io/badge/Docs-English-green?style=flat-square)](README_EN.md)
[![日本語ドキュメント](https://img.shields.io/badge/ドキュメント-日本語-red?style=flat-square)](README_JA.md)

**语言 / Language / 言語:** **简体中文** | [English](README_EN.md) | [日本語](README_JA.md)

</div>

## 自动线刷测试版

[RC4 Auto Full](https://github.com/Angrtoy/openwrt/releases/download/v26.12.07-r4-spft-rc4/Air6-RC4-Auto-Full.zip) · [RC4 Auto Launcher](https://github.com/Angrtoy/openwrt/releases/download/v26.12.07-r4-spft-rc4/Air6-RC4-Auto-Launcher.zip) · [Windows CI](https://github.com/Angrtoy/openwrt/actions/runs/49126768057)

运行 **Air6-Auto.exe**，按当前布局选择并确认。自动版保留 qraw 和 NV，清空 user_data。首次写入前请备份。

## Windows 一体刷机包 · 公开测试 RC4

[下载 Windows 刷机包](https://github.com/Angrtoy/openwrt/releases/download/v26.12.07-r4-spft-rc4/Air6-r4-SPFT-RC4.zip) · [分区选择和安装说明](docs/air6-windows.md) · [Windows 测试记录](https://github.com/Angrtoy/openwrt/actions/runs/49117448614)

**已包含 SP Flash Tool V6.2124、MediaTek USB 驱动、VC++ 运行库和三套 DA。** 解压后双击 **Start.cmd**。电脑首次使用需要装驱动时按 **D**，已有驱动直接选当前分区布局，也可以拖入之前使用的 scatter XML。菜单会自动复制对应 DA 并打开刷机工具。缺少 VC++ 运行库时按 **R**。

支持原厂 512 MiB、39Wrt、旧版 OpenWrt、AirOS 和已合并的单系统。无需提前开机、ADB、Python 或输入哈希。

**先备份到电脑。** 双系统重装两套 boot 和 rootfs，单系统重装一套。RC4 会写入基带、DSP、MCF、LK、TEE 等配套固件，设置为 B 启动并清空 user_data。保留 GPT、preloader、NV 和校准分区。请核对 **Download Only** 和写入列表。实体驱动安装、设备授权、USB 写入和冷启动仍待验证。

## 在线更新

已迁移的单系统 r3 可进入 **系统 → Air6 固件 → 检查更新**，通过[签名差分](docs/air6-profile.md)升级到 r4。双系统使用对应布局的完整线刷包。完整源码可运行 `python unpack_sp_flash.py` 生成 Windows ZIP。
