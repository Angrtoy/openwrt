<div align="center">

# SoftBank Air 6 — OpenWrt (Linux 6.18.65)

**专为 SoftBank Air ターミナル 6（MT6990 / MediaTek T830）打造的 OpenWrt 满血固件**  
**Aurora · 简体中文 / English / 日本語 · 签名差分更新 · 5G SA · Wi-Fi 7 MLO**

[![中文文档](https://img.shields.io/badge/文档-简体中文-blue?style=flat-square)](README.md)
[![English Docs](https://img.shields.io/badge/Docs-English-green?style=flat-square)](README_EN.md)
[![日本語ドキュメント](https://img.shields.io/badge/ドキュメント-日本語-red?style=flat-square)](README_JA.md)

**语言 / Language / 言語:** **简体中文** | [English](README_EN.md) | [日本語](README_JA.md)

</div>

当前开发基线为 512 MiB 根分区原型机，版本 26.12.07-r4。已适配设备进入 **系统 → Air6 固件 → 检查更新**。仅从 2026121303 安装此差分，保留配置。请先阅读[适用范围与更新说明](docs/air6-profile.md)。旧版完整镜像不适用于这台原型机。

## Windows 维护包 · RC1

仅适用于能正常开机且已经迁移到 `air6-512-v1` 的设备。**重装将清除系统配置和插件。** 仅写入 rootfs_b。原厂机、双系统、39Wrt 和无法开机的设备请勿使用。当前仍需实体 Windows 下载和冷启动验收。

- [适用范围、备份与预检](docs/air6-windows.md) · [包内说明](tools/air6-spft/README.txt)
- 成品解压后先运行 `Verify.cmd`。确认有相符的厂商代理和合法授权，再用 `Prepare.cmd` 对接入的唯一设备做只读检查。检查失败必须停止。
- 源码构建需要 Python 3.10+。运行 `python unpack_sp_flash.py` 将 ZIP 输出到 `release_out`。

## 原型机验证范围

r4 在线更新后在原型机上完成三次软件重启，验证 5G 恢复与 MLO 终端联网。模拟 SIM 移除后完成重拨。实体卡座插拔和新装镜像冷启动仍待验收。历史版本资料保留在 [旧版仓库快照](https://github.com/Angrtoy/openwrt/tree/v26.12.07)，其线刷目录与本版不兼容。
