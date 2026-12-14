<div align="center">

# SoftBank Air 6 — OpenWrt (Linux 6.18.65)

**Full-Featured OpenWrt Firmware for SoftBank Air Terminal 6 (MT6990 / MediaTek T830)**  
**Aurora · EN / JA / ZH · Signed updates · 5G SA · Wi-Fi 7 MLO**

[![简体中文](https://img.shields.io/badge/文档-简体中文-blue?style=flat-square)](README.md)
[![English](https://img.shields.io/badge/Docs-English-green?style=flat-square)](README_EN.md)
[![日本語](https://img.shields.io/badge/ドキュメント-日本語-red?style=flat-square)](README_JA.md)

**Language / 语言 / 言語:** [简体中文](README.md) | **English** | [日本語](README_JA.md)

</div>

## Windows · RC5 hardware testing pending

[RC5 Auto Full](https://github.com/Angrtoy/openwrt/releases/download/v26.12.07-r4-spft-rc5/Air6-RC5-Auto-Full.zip) · [RC5 SPFT](https://github.com/Angrtoy/openwrt/releases/download/v26.12.07-r4-spft-rc5/Air6-r4-SPFT-RC5.zip) · [SHA-256](https://github.com/Angrtoy/openwrt/releases/download/v26.12.07-r4-spft-rc5/SHA256SUMS.txt) · [Layout guide](docs/air6-windows.md)

**Back up first. Both editions replace qraw, firmware, boot images and user_data.** They preserve the unit's NV and calibration partitions. Auto Full includes the manual launcher, SP Flash Tool V6.2124, driver setup, VC++ and download agents. Extract to a short local path and check an existing primary GPT backup in Check.html. Use Air6-Auto.exe or Start.cmd. Do not mix RC4 and RC5.

Option 6 Stock43 matches a measured A775 with 43 GPT entries, 128 MiB root partitions and a 0xBD4F0000-byte user_data partition. Stock devices vary. Choose by the complete partition map. The B firmware includes the prototype V86.P56 modem and DSP. Stop on Security deny and save the log. Never format or omit partitions to retry. Device authorization, physical USB writes, cold boot and connectivity are unverified. Migrated single-system installations retain [signed delta updates](docs/air6-profile.md).
