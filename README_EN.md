<div align="center">

# SoftBank Air 6 — OpenWrt (Linux 6.18.65)

**Full-Featured OpenWrt Firmware for SoftBank Air Terminal 6 (MT6990 / MediaTek T830)**  
**Aurora · EN / JA / ZH · Signed updates · 5G SA · Wi-Fi 7 MLO**

[![简体中文](https://img.shields.io/badge/文档-简体中文-blue?style=flat-square)](README.md)
[![English](https://img.shields.io/badge/Docs-English-green?style=flat-square)](README_EN.md)
[![日本語](https://img.shields.io/badge/ドキュメント-日本語-red?style=flat-square)](README_JA.md)

**Language / 语言 / 言語:** [简体中文](README.md) | **English** | [日本語](README_JA.md)

</div>

## Windows automatic installer preview

[RC4 Auto Full](https://github.com/Angrtoy/openwrt/releases/download/v26.12.07-r4-spft-rc4/Air6-RC4-Auto-Full.zip) · [RC4 Auto Launcher](https://github.com/Angrtoy/openwrt/releases/download/v26.12.07-r4-spft-rc4/Air6-RC4-Auto-Launcher.zip) · [Windows CI](https://github.com/Angrtoy/openwrt/actions/runs/49126768057)

Open **Air6-Auto.exe**, choose the current layout and confirm. Back up first. This version preserves qraw and NV and clears user_data.

## Windows · RC4 public test

[Download the Windows ZIP](https://github.com/Angrtoy/openwrt/releases/download/v26.12.07-r4-spft-rc4/Air6-r4-SPFT-RC4.zip) · [Layout guide](docs/air6-windows.md) · [Windows checks](https://github.com/Angrtoy/openwrt/actions/runs/49117448614)

The ZIP includes SP Flash Tool V6.2124, MediaTek USB driver setup, VC++ runtimes and three download agents. Extract and open **Start.cmd**. Press **D** if you need the driver, or **R** if the tool needs the VC++ runtime. Select the existing layout or drop the previous scatter XML on the script. Select 1 for Factory 512 MiB, 2 for 39Wrt, 3 for OpenWrt 128 MiB, 4 for AirOS 128 MiB or 5 for the migrated single system. No running OS, ADB, Python or typed checksum required.

Back up first. Dual-system installs replace both boot and root images. Single-system installs replace one pair. RC4 writes the modem, DSP, MCF, LK, TEE and companion firmware, selects B and clears user_data. GPT, preloader, NV and calibration partitions are preserved. The launcher copies the corresponding DA and opens the tool. Verify Download Only and the selected files before writing. Driver installation, device authorization, hardware download and cold boot are pending. The [signed delta](docs/air6-profile.md) remains available for migrated r3 devices.
