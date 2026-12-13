<div align="center">

# SoftBank Air 6 — OpenWrt (Linux 6.18.65)

**Full-Featured OpenWrt Firmware for SoftBank Air Terminal 6 (MT6990 / MediaTek T830)**  
**Aurora · EN / JA / ZH · Signed updates · 5G SA · Wi-Fi 7 MLO**

[![简体中文](https://img.shields.io/badge/文档-简体中文-blue?style=flat-square)](README.md)
[![English](https://img.shields.io/badge/Docs-English-green?style=flat-square)](README_EN.md)
[![日本語](https://img.shields.io/badge/ドキュメント-日本語-red?style=flat-square)](README_JA.md)
[![Latest Release](https://img.shields.io/github/v/release/Angrtoy/openwrt?style=flat-square)](https://github.com/Angrtoy/openwrt/releases/latest)

**Language / 语言 / 言語:** [简体中文](README.md) | **English** | [日本語](README_JA.md)

</div>

The current development target is the prototype with a 512 MiB root filesystem, version 26.12.07-r4. Use **System → Air6 Firmware → Check for updates** on provisioned devices running build 2026121303. [Profile and update scope](docs/air6-profile.md). Do not use the earlier full images on this hardware layout.

<details>
<summary>Archived full firmware documentation for legacy dual-system devices only</summary>


---

## Overview

This repository provides a turnkey **OpenWrt (Linux 6.18.65)** firmware distribution, online A/B OTA feed, and flashing toolkit tailored specifically for the **SoftBank Air 6** (models `A775` / `A901`, powered by **MediaTek MT6990 / T830** SoC, **Quectel RG620T** 5G NR modem, and **MediaTek MT7990** Wi-Fi 7 BE19000 tri-band wireless).

### Key Highlights

- **Aurora Default Theme**: Ships with the modern responsive **Aurora** (`/luci-static/aurora`) LuCI theme enabled out of the box. **Argon** and **Bootstrap** remain pre-installed and selectable at `System → System → Language and Style`.
- **Full Trilingual Localization (`auto` Default)**:
  - Defaults to `lang='auto'`, automatically matching your browser locale across **English (`en`)**, **Japanese (`ja`)**, and **Simplified Chinese (`zh_cn`)**.
  - Includes compiled `.lmo` translation catalogs for both standard OpenWrt LuCI modules and all custom Air 6 applets (5G Modem, Wi-Fi 7 MLO, Wi-Fi TX Power, Thermal Monitor, LED Control, USB Mode, Clients, TurboACC, Boot Logs, Raw Data, and Online A/B OTA Firmware).
- **Built-in Zero-Brick Online A/B OTA (`System → Air6 Firmware`)**:
  - Directly connected to `https://raw.githubusercontent.com/Angrtoy/openwrt/main/ota/manifest.json` and GitHub Releases (`Angrtoy/openwrt`), with automatic mirror fallback (`ghfast.top` and `gh-proxy.com`).
  - **Never overwrites the active slot**: Automatically detects the booted slot (`Slot A` ↔ `Slot B`) and writes only to the inactive standby slot.
  - **End-to-end integrity & automatic rollback**: Verifies SHA-256 checksums for the downloaded archive, extracted kernel/rootfs images, and raw eMMC readback. Preserves router settings in an isolated 36 MiB `rootfs_data` overlay, arms MediaTek LK single-boot `TRY=1`, and enables `air6-trial-guard` (10-minute automatic rollback if unconfirmed).
  - **Automatic Slot B modem sync**: When targeting Slot B with a matching `md1dsp_b`, automatically checks and syncs the native signed `md1img_b` baseband image.
- **Native RSA-2048 Signed Full-Band 5G Baseband (Zero DRAM Injection)**:
  - **Slot B (Default)**: Bundles the Iteration 9 natively signed `V86.P56` baseband. The build configures 6 LTE bands (B1/3/8/28/41/42), 8 NR bands (n1/3/8/28/41/77/78/79), the `n41` `2496–2690 MHz` range, and 5G SA CA-218 combinations. Verify registration, bidirectional traffic, and CA activation on the target unit and serving cell.
  - **Slot A (Fallback)**: Preserves the stock signed `V109.P23` modem untouched.
- **Rich Pre-Installed Suite (in `/rom`)**:
  - Wi-Fi 7 BE19000 (2.4 GHz / 5 GHz / 6 GHz) with MLO support;
  - PassWall, Nikki (Mihomo), OpenClash, HomeProxy, Lucky, Samba4 USB 3.0 NAS (`/mnt/usb`), ttyd, DDNS, UPnP, WoL, and TurboACC.

---

## Default Access & Credentials

| Setting | Default Value |
| :--- | :--- |
| Web UI (LuCI) | `http://192.168.1.1` |
| Username / Password | `root` / *(empty — passwordless login on first boot)* |
| Default Theme | **Aurora** *(Argon & Bootstrap included)* |
| Default Language | `auto` (**English / 日本語 / 简体中文**) |
| Default Wi-Fi SSID | `QWRT_5G` / `QWRT_2.4G` (Password: `12345678`) |
| Online OTA Menu | `System → Air6 Firmware` |

---

## Installation & Upgrade (Recommended: SP Flash Tool V6.2124 Only)

> **For all initial installations (whether stock locked Air 6 or switching from another firmware), please use ONLY the SP Flash Tool V6.2124 method below.**  
> It bundles the latest `DA_BR.bin` (`0c6a814e...`) and 4K-aligned scatter images with `Format All` hidden so **factory IMEI, MAC addresses, and RF calibration (`nvdata` / `nvcfg`) remain 100% protected**.  
> **Do NOT** flash the Release `.tar.gz` OTA archives through standard LuCI `System → Backup / Flash Firmware`.

### Initial Installation: SP Flash Tool V6.2124 (Only Recommended Method)

1. Download the all-in-one SP Flash bundle from [**GitHub v26.12.06 flash release**](https://github.com/Angrtoy/openwrt/releases/tag/v26.12.06):
   - `Air6_OpenWrt_Kernel6.18.65_SP_Flash_v26.12.06.zip`
   - *Or clone this repository and run `python3 unpack_sp_flash.py` (or double-click `一键生成SP线刷包_Windows双击运行.bat` on Windows) to verify and assemble the SP Flash folder locally.*
2. Extract to a **pure ASCII path without spaces** (e.g., `C:\Air6_OpenWrt_SP_Flash`).
3. First-time Windows users: run `1_Install_MTK_Driver.bat` (**on Windows 11, disable Windows Security → Core Isolation → Memory Integrity and reboot first**).
4. Run `2_Start_SPFlashToolV6.bat`. It automatically pre-fills `download_agent/flash.xml` in **`Download Only`** mode (switch to **`Firmware Upgrade`** if migrating from a 44-partition layout such as `39Wrt` or if SPFT prompts a GPT layout change; **never open the `Format` tab or select `Format All`**), then click **`Download`**.
5. **Enter MediaTek BROM mode reliably**:
   1. Unplug **both** the 12V power cable and the rear USB-A cable, then wait 5 seconds to discharge residual power.
   2. Connect a USB-A male-to-male cable between your PC motherboard USB port and the Air 6 rear white USB-A port.
   3. Hold down the bottom `RESET` pinhole button → plug in 12V power → count 3 seconds and release.
6. After **`Download Ok`** appears, **unplug the rear USB-A cable FIRST and leave 12V unplugged for 5 seconds** (preventing USB 5V back-feed from stalling boot with dark LEDs), then plug in 12V power alone:
   - The Power LED turns **RED within ~10s** (kernel booting & initializing);
   - After **50–70s** on first boot, Power turns **GREEN** alongside Status & Wi-Fi LEDs. Set your PC to DHCP and open `http://192.168.1.1` (`root`, empty password).

### Future Upgrades: Online A/B OTA (Once Running This Firmware)

1. Open `http://192.168.1.1` → **`System → Air6 Firmware`**.
2. Click **`Check for Updates`** to fetch `ota/manifest.json` and view localized release notes.
3. Keep **`Keep current router configuration`** checked and click **`Start Online A/B OTA Upgrade`**.
4. Once rebooted into the updated slot, verify connectivity and click **`Confirm & Lock New Slot`** on the top trial banner (or click **`Rollback to Previous Slot`**; unconfirmed boots automatically roll back after 10 minutes).

CLI usage via SSH:

```bash
air6-ota-update status                    # Show firmware version, active/standby slot & modem state
air6-ota-update check                     # Query GitHub / mirrors for updates
air6-ota-update upgrade --keep-config 1   # Start background A/B OTA upgrade
air6-ota-update confirm                   # Permanently confirm newly booted slot
air6-ota-update rollback                  # Immediately roll back to previous slot
```

---

## Repository Layout

```text
openwrt/
├── README.md / README_EN.md / README_JA.md   # Chinese / English / Japanese documentation
├── ota/manifest.json                         # Live A/B OTA feed (trilingual notes + SHA-256)
├── images/                                   # Verified chunked dual-slot images & native V86.P56 modem
├── custom_files/                             # Aurora defaults, OTA worker/RPC/LuCI, trilingual LMO catalogs
├── tools/
│   ├── brom/ & spft/                         # Patched DA_BR.bin & verified MT6990 Scatter XML
│   ├── signing/                              # Pure-Python boot/modem sign & verify toolkit + MTK SDK default test keys
│   └── modem_builder/                        # Open-source native V86.P56 full-band 5G baseband builder & unlock script
├── nvdata_patch/ & overlay/                  # RF & boot compatibility overlays
├── scripts/                                  # i18n LMO compiler, release packager & flashing helpers
├── flash.py / flash_qwrt.py                  # Cross-platform SSH flasher
├── unpack_sp_flash.py                        # Local SP Flash Tool package assembler
└── checksums.sha256                          # SHA-256 verification table for repository assets
```

---

## Open-Source Signing Toolkit, Keys & 5G Baseband Builder

- **Signing Toolkit & Keys** ([`tools/signing/`](tools/signing/README.md)): Standalone **pure Python 3 + OpenSSL** offline sign/verify tools (`sign_boot.py`, `verify_boot.py`, `sign_modem.py`, `verify_modem.py`) plus MediaTek MT2737/MT6990 OpenSDK default RSA-2048 test keys (`keys/RSA2048/`) with zero proprietary SDK binaries.
- **Native 5G Baseband Builder** ([`tools/modem_builder/`](tools/modem_builder/README.md)): Full open-source `V86.P56` static DRDI Set 8 full-band + CA-218 baseband builder (`build_v86_native_modem.py`), RF/TPC/CA tables (`tables/`), and standalone NVRAM/SIMLock unlock script (`unlock_air6_nvram.sh`). An all-in-one offline bundle (`Air6_V86.P56_Native_Modem_Toolkit_v26.12.01.zip`) is also published on [**GitHub Releases**](https://github.com/Angrtoy/openwrt/releases/tag/v26.12.01).

---

## Disclaimer

- Provided for personal hardware interoperability and educational use on SoftBank Air 6 devices. Flash at your own risk and follow the instructions carefully.
- Never run `Format` / `Format All` in SP Flash Tool, as doing so can erase device-specific IMEI and RF calibration data.

</details>
