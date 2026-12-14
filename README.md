<div align="center">

# SoftBank Air 6 — OpenWrt (Linux 6.18.65)

**专为 SoftBank Air ターミナル 6（MT6990 / MediaTek T830）打造的 OpenWrt 满血固件**  
**Aurora · 简体中文 / English / 日本語 · 签名差分更新 · 5G SA · Wi-Fi 7 MLO**

[![中文文档](https://img.shields.io/badge/文档-简体中文-blue?style=flat-square)](README.md)
[![English Docs](https://img.shields.io/badge/Docs-English-green?style=flat-square)](README_EN.md)
[![日本語ドキュメント](https://img.shields.io/badge/ドキュメント-日本語-red?style=flat-square)](README_JA.md)

**语言 / Language / 言語:** **简体中文** | [English](README_EN.md) | [日本語](README_JA.md)

</div>

## Windows 线刷 · RC5 公开测试

[RC5 Auto Full](https://github.com/Angrtoy/openwrt/releases/download/v26.12.07-r4-spft-rc5/Air6-RC5-Auto-Full.zip) · [RC5 SPFT](https://github.com/Angrtoy/openwrt/releases/download/v26.12.07-r4-spft-rc5/Air6-r4-SPFT-RC5.zip) · [SHA-256](https://github.com/Angrtoy/openwrt/releases/download/v26.12.07-r4-spft-rc5/SHA256SUMS.txt) · [六种分区布局与使用说明](docs/air6-windows.md)

**先备份。两版都会覆盖 qraw、引导固件及系统，清空 user_data，保留本机 NV 和校准分区。** 选 Auto Full 可同时获得自动助手和手动版，含 SP Flash Tool V6.2124、驱动、VC++ 和配套 DA。无需另装 Python。

先用包内 Check.html 核对本机 GPT 备份。新增 6 Stock43 对应已测 A775 的 43 项分区布局，每槽 128 MiB，user_data 长度 0xBD4F0000。不能按“原厂”统一选 1 或 6。B 启动使用原型机 V86.P56 基带与 DSP。出现 Security deny 请停止，保留日志，不要格式化或跳过分区。尚未完成实体 USB 写入、冷启动及联网验证。

## 在线更新

已迁移的单系统 r3 可进入 **系统 → Air6 固件 → 检查更新**，通过[签名差分](docs/air6-profile.md)升级到 r4。双系统使用对应布局的完整线刷包。完整源码可运行 `python unpack_sp_flash.py` 生成 Windows ZIP。
