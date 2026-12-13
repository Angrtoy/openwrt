<div align="center">

# SoftBank Air 6 — OpenWrt (Linux 6.18.65)

**Full-Featured OpenWrt Firmware for SoftBank Air Terminal 6 (MT6990 / MediaTek T830)**  
**Aurora · EN / JA / ZH · Signed updates · 5G SA · Wi-Fi 7 MLO**

[![简体中文](https://img.shields.io/badge/文档-简体中文-blue?style=flat-square)](README.md)
[![English](https://img.shields.io/badge/Docs-English-green?style=flat-square)](README_EN.md)
[![日本語](https://img.shields.io/badge/ドキュメント-日本語-red?style=flat-square)](README_JA.md)

**Language / 语言 / 言語:** [简体中文](README.md) | **English** | [日本語](README_JA.md)

</div>

The current development target is the prototype with a 512 MiB root filesystem, version 26.12.07-r4. Use **System → Air6 Firmware → Check for updates** on provisioned devices running build 2026121303. [Profile and update scope](docs/air6-profile.md). Do not use the earlier full images on this hardware layout.

## Windows maintenance package · RC1

For bootable, already migrated `air6-512-v1` devices only. **Reinstallation erases system settings and plugins.** Stock, dual-system, 39Wrt and unbootable units are excluded. Hardware download and cold boot on a Windows bench are pending.

Read the [compatibility checks](docs/air6-windows.md) and [package instructions](tools/air6-spft/README.txt). Run `Verify.cmd` first. With an authorized vendor DA, run `Prepare.cmd` against one device. Stop on any mismatch. Only rootfs_b may be selected in Download Only mode. Build from a complete checkout with Python 3.10+ using `python unpack_sp_flash.py`. The [legacy release](https://github.com/Angrtoy/openwrt/tree/v26.12.07) uses an incompatible layout.
