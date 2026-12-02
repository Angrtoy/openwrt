<div align="center">

# SoftBank Air 6 — OpenWrt (Linux 6.18.65)

**专为 SoftBank Air ターミナル 6（MT6990 / MediaTek T830）打造的 OpenWrt 满血固件**  
**默认 Aurora 主题 · 简体中文 / English / 日本語 三语自动适配 · 零变砖 A/B 在线 OTA · 原生签名全频段 5G 基带**

[![中文文档](https://img.shields.io/badge/文档-简体中文-blue?style=flat-square)](README.md)
[![English Docs](https://img.shields.io/badge/Docs-English-green?style=flat-square)](README_EN.md)
[![日本語ドキュメント](https://img.shields.io/badge/ドキュメント-日本語-red?style=flat-square)](README_JA.md)
[![Latest Release](https://img.shields.io/github/v/release/Angrtoy/openwrt?style=flat-square)](https://github.com/Angrtoy/openwrt/releases/latest)

**语言 / Language / 言語:** **简体中文** | [English](README_EN.md) | [日本語](README_JA.md)

</div>

---

## 项目简介

本仓库为 **SoftBank Air 6**（型号 `A775` / `A901`，联发科 **MT6990 / T830** 平台 + **Quectel RG620T** 5G 模组 + **MT7990** Wi-Fi 7 BE19000 三频无线）定制的 **OpenWrt Linux 6.18.65** 完整固件与刷机套件。

### 核心特性

- **默认 Aurora 现代主题**：开箱即用 **Aurora**（`/luci-static/aurora`）现代化响应式管理后台，同时预装 **Argon** 与 **Bootstrap** 主题，可在 `系统 → 系统 → 语言和界面` 自由切换。
- **日 / 中 / 英三语完整支持（默认 `auto` 自动识别）**：
  - 首次登录自动匹配浏览器语言，无缝支持 **日本語 (`ja`)**、**简体中文 (`zh_cn`)**、**English (`en`)**。
  - 完整覆盖 OpenWrt 核心菜单以及全部 Air 6 专属扩展页面（5G 移动网络、Wi-Fi 7 MLO、发射功率、温度监控、LED 灯光、USB 模式、在线终端、TurboACC、启动日志、在线 OTA 固件等）。
- **内置零变砖 A/B 在线 OTA（`系统 → Air6 固件`）**：
  - 已直接对接本仓库在线源：`https://raw.githubusercontent.com/Angrtoy/openwrt/main/ota/manifest.json` 与 GitHub Releases，内置 **`ghfast.top` / `gh-proxy.com` 自动镜像兜底**。
  - **绝不覆盖当前运行槽位**：自动识别当前活动槽位（Slot A ↔ Slot B），仅将签名内核与 RootFS 刷入空闲备用槽。
  - **全链路校验与自动回滚**：下载包、解压内核/RootFS、eMMC 回读三重 SHA-256 校验；可选保留现有路由器配置；重启前自动写入 MediaTek LK 单次试跑令牌（`TRY=1`）并激活 `air6-trial-guard` **10 分钟硬件/网络自动回滚守护**，确认无误后在网页一键锁定新槽位。
  - **自动同步 Slot B 原生签名基带**：升级至 Slot B 时自动检测 `md1dsp_b` 匹配性并按需同步最新原生签名 `md1img_b`。
- **原生 RSA-2048 合法签名全频段 5G 基带（零内存注入）**：
  - **Slot B（默认运行）**：内置迭代 9 原生签名 `V86.P56` 基带，支持 6 LTE（B1/3/5/8/41/42）+ 8 NR（n1/3/28/41/77/78/79）全频段、`n41` 全段 `2496–2690 MHz`、欧版 PA/ETM 100 MHz 上行校准与 5G SA 多载波聚合（CA-218），无需 DRAM 注入，开机直连上线。
  - **Slot A（安全兜底）**：完整保留原厂签名 `V109.P23` 基带。
- **可视化自定义 APN（含认证方式）**：`5G 移动网络 → Cellular & CA Status` 可直接填写 APN、用户名、密码与认证方式（无 / PAP / CHAP / PAP-CHAP）与 PDP 类型，保存后作为**固定配置**写入 `/overlay`，重启与重新插卡均保留，并优先于内置运营商表与 SIM 数据库；同时内置 **UQ mobile / au（PLMN 44051）** 官方零售参数（`uqmobile.jp` / `uq@uqmobile.jp` / `uq` / CHAP），不必再手工改 uci。
- **全功能预置（内置于 `/rom`）**：
  - Wi-Fi 7 BE19000 三频（2.4G / 5G / 6G）与 MLO 多链路聚合；
  - 预装 PassWall、Nikki (Mihomo)、OpenClash、HomeProxy、Lucky、Samba4 USB 3.0 NAS（`/mnt/usb`）、ttyd、DDNS、UPnP、WoL、TurboACC。

---

## 默认出厂信息

| 项目 | 默认值 |
| :--- | :--- |
| 管理后台地址 | `http://192.168.1.1` |
| 登录用户名 / 密码 | `root` / **留空（免密直登）** |
| 默认主题 | **Aurora**（可选 Argon / Bootstrap） |
| 默认语言 | `auto`（自动匹配 **简体中文 / English / 日本語**） |
| 默认 Wi-Fi | `QWRT_5G` / `QWRT_2.4G`（密码 `12345678`） |
| 在线 OTA 入口 | LuCI 后台 `系统 → Air6 固件`（`System → Air6 Firmware`） |

---

## 下载与刷机方式（唯一推荐：SP Flash Tool V6.2124 线刷）

> **强烈建议所有首次刷机用户仅使用下方的 SP Flash Tool V6.2124 线刷方式**（原厂锁 BL 机或已有其它系统的机器均适用）。  
> 已内置最新 `DA_BR.bin`（`0c6a814e...`）与 4K 对齐分区镜像，自动隐藏 `Format All`，**100% 保护本机 IMEI、MAC 与 5G 射频校准（`nvdata` / `nvcfg`）**。  
> **切勿**将 Release 里的 `.tar.gz` 在线升级包拿到 LuCI 原生「系统 → 备份/升级」中强刷。

### 第一步：SP Flash Tool V6.2124 一键线刷（首次刷机唯一推荐）

1. 前往 [**GitHub Releases 最新版本**](https://github.com/Angrtoy/openwrt/releases/latest) 下载一体化线刷压缩包：
   - `Air6_OpenWrt_Kernel6.18.65_SP_Flash_v26.12.05.zip`（含全部双槽镜像 + `SPFlashToolV6.exe` + MTK USB 驱动）
   - *也可克隆本仓库后在 Windows 下双击 `一键生成SP线刷包_Windows双击运行.bat`（或运行 `python3 unpack_sp_flash.py`）自动解包生成纯英文路径的线刷目录。*
2. 将压缩包解压到**纯英文、无空格路径**（例如 `C:\Air6_OpenWrt_SP_Flash`）。
3. 首次刷机先双击 `1_Install_MTK_Driver.bat` 安装联发科 USB 驱动（**Windows 11 需先关闭“核心隔离 → 内存完整性”并重启电脑**）。
4. 双击 `2_Start_SPFlashToolV6.bat` 启动工具（已自动预填 `download_agent/flash.xml`，模式保持 **`Download Only`**；若此前刷过 44 分区 `39Wrt` 等改分区固件或弹窗提示 GPT 分区变化，请改选 **`Firmware Upgrade`** 重建标准 43 分区表；**严禁点击顶栏 `Format` 页签或选择 `Format All`**），点击左上角绿色 **`Download`**。
5. **进入 BROM 刷机模式三步手法**：
   1. 同时拔掉 Air 6 的 **12V 电源线** 和 **背面 USB-A 线**，静置 5 秒放空残电；
   2. 用 USB-A 双公头线连接电脑主板 USB 口与 Air 6 背面白色 USB-A 口；
   3. 用取卡针顶住机身底部 `RESET` 小孔不松手 → 插上 12V 电源 → 默数 3 秒松开。
6. 进度条走完弹出绿色 **`Download Ok`** 后，**务必先拔掉背面 USB-A 线并断电 5 秒**（防止电脑 USB 5V 倒灌导致卡预引导不亮灯），再单独插上 12V 电源：
   - 通电约 **10 秒** 电源灯即亮**红灯**（表示内核已启动正在初始化）；
   - 首次开机初始化约 **50–70 秒** 后电源灯自动转为**绿灯**，状态灯与 Wi-Fi 灯同步点亮；电脑设为自动获取 IP 后访问 `http://192.168.1.1`（用户名 `root`，密码留空）。

### 后续版本升级：在线 A/B OTA 一键升级（仅限已刷入本固件后）

1. 登录后台 `http://192.168.1.1` → **`系统 → Air6 固件`**（`System → Air6 Firmware`）。
2. 点击 **检查更新（Check for Updates）**，自动读取 `ota/manifest.json` 并按当前语言展示中文 / 英文 / 日文更新日志。
3. 勾选 **保留当前路由器配置**，点击 **开始在线 A/B OTA 升级**，等待进度条完成并自动重启至备用槽。
4. 重启后确认网络正常，在页面顶部横幅点击 **确认并永久锁定新槽位**（如遇异常可一键回滚，或在 10 分钟后自动回滚至升级前槽位）。

也可以通过 SSH 命令行执行 OTA：

```bash
air6-ota-update status      # 查看当前版本、运行槽位与基带状态
air6-ota-update check       # 检查 GitHub / 镜像源最新版本
air6-ota-update upgrade --keep-config 1   # 后台启动 A/B 在线升级
air6-ota-update confirm     # 试跑重启后永久锁定新槽位
air6-ota-update rollback    # 立即回滚到旧槽位并重启
```

---

## 仓库目录结构

```text
openwrt/
├── README.md / README_EN.md / README_JA.md   # 中 / 英 / 日三语完整文档
├── ota/manifest.json                         # 在线 A/B OTA 清单（三语日志 + 精确 SHA-256）
├── images/                                   # 校验分片后的双槽签名镜像与原生 V86.P56 基带
├── custom_files/                             # Aurora 默认配置、OTA 后端/RPC/LuCI、三语 LMO 与脚本
├── tools/
│   ├── brom/ & spft/                         # 最新 DA_BR_patched.bin 与修复版 MT6990 Scatter XML
│   ├── signing/                              # 开源纯 Python 签名/校验工具链 + MTK SDK 默认测试密钥 (boot / md1img / md1dsp)
│   └── modem_builder/                        # 开源原生签名全频段 V86.P56 5G 基带构建源码、射频表与独立解锁脚本
├── nvdata_patch/ & overlay/                  # 射频/开机兼容补丁组件
├── scripts/                                  # i18n 编译、打包发布、SPFT 与 SSH 刷机脚本
├── flash.py / flash_qwrt.py                  # 跨平台 SSH 刷机工具
├── unpack_sp_flash.py                        # SP Flash Tool 线刷包本地组装脚本
└── checksums.sha256                          # 仓库全文件 SHA-256 校验表
```

---

## 开源签名工具链、密钥与 5G 基带构建源码

- **签名工具与测试密钥**（[`tools/signing/`](tools/signing/README.md)）：完整开源 SoftBank Air 6（MT6990 / T830）**纯 Python 3 + OpenSSL** 离线签名与校验工具（`sign_boot.py`、`verify_boot.py`、`sign_modem.py`、`verify_modem.py`）以及 MTK 参考 SDK 默认 RSA-2048 测试密钥组（`keys/RSA2048/`），无需任何联发科闭源 SDK 字节码即可独立签名 `boot_a/b.img`、`md1img` 与 `md1dsp`。
- **原生全频段 5G 基带开源构建器**（[`tools/modem_builder/`](tools/modem_builder/README.md)）：完整开源迭代 9 `V86.P56` 基带构建源码（`build_v86_native_modem.py`）、CA-218/TPC 射频表（`tables/`）及独立 NVRAM/网锁解锁脚本（`unlock_air6_nvram.sh`）；一键离线工具包（含原版参考底包与预编译成品）可直接从 [**GitHub Releases**](https://github.com/Angrtoy/openwrt/releases/latest) 下载 `Air6_V86.P56_Native_Modem_Toolkit_v26.12.01.zip`。

---

## 免责声明

- 本项目仅供 SoftBank Air 6 硬件学习与个人网络研究使用，刷机存在一定风险，请务必遵循文档步骤操作。
- 严禁在 SP Flash Tool 中执行 `Format` / `Format All`，否则可能清除设备独有的 IMEI 与射频校准数据。
