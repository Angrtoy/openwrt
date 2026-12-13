<div align="center">

# SoftBank Air 6 — OpenWrt (Linux 6.18.65)

**专为 SoftBank Air ターミナル 6（MT6990 / MediaTek T830）打造的 OpenWrt 满血固件**  
**Aurora · 简体中文 / English / 日本語 · 签名差分更新 · 5G SA · Wi-Fi 7 MLO**

[![中文文档](https://img.shields.io/badge/文档-简体中文-blue?style=flat-square)](README.md)
[![English Docs](https://img.shields.io/badge/Docs-English-green?style=flat-square)](README_EN.md)
[![日本語ドキュメント](https://img.shields.io/badge/ドキュメント-日本語-red?style=flat-square)](README_JA.md)

**语言 / Language / 言語:** **简体中文** | [English](README_EN.md) | [日本語](README_JA.md)

</div>

## Windows 线刷包 · 公开测试 RC2

[下载 Windows 刷机包](https://github.com/Angrtoy/openwrt/releases/download/v26.12.07-r4-spft-rc2/Air6-r4-SPFT-RC2.zip) · [分区选择和安装说明](docs/air6-windows.md) · [Windows 测试记录](https://github.com/Angrtoy/openwrt/actions/runs/49103741821)

解压后双击 **Start.cmd**，按当前布局选一次数字，或把之前使用的 scatter XML 拖到它上面。支持原厂 512 MiB、39Wrt、旧版 OpenWrt、AirOS 和已合并的单系统。无需提前开机、ADB、Python 或输入哈希。

**先备份到电脑。** 双系统重装两套 boot 和 rootfs，单系统重装一套。保留现有分区表、基带和校准。需要自备 SP Flash Tool V6、签名驱动和配套授权 DA_BR.bin。Windows 文件准备与自动匹配测试已通过，实体 USB 写入和冷启动仍待验证。

## 在线更新

已迁移的单系统 r3 可进入 **系统 → Air6 固件 → 检查更新**，通过[签名差分](docs/air6-profile.md)升级到 r4。双系统使用对应布局的完整线刷包。完整源码可运行 `python unpack_sp_flash.py` 生成 Windows ZIP。
