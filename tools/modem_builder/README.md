# SoftBank Air 6 — 开源原生全频段 5G 基带构建工具（V86.P56 Native Modem Builder）

**简体中文** | **English** | **日本語**

---

## 1. 概述 / Overview / 概要

本目录开源了 SoftBank Air 6（`MT6990 / T830 / MD800 / RG620T`）**原生静态修改 + RSA-2048 合法签名 5G 基带（Iteration 9 `V86.P56`）** 的完整构建源码与射频表。

无需任何开机 DRAM 内存注入（零 META 模式注入、零停机延迟），直接将全频段与多载波聚合静态编译写入 `md1rom` 与 `md1drdi`（DRDI Set 8），并调用 [`tools/signing/sign_modem.py`](../signing/sign_modem.py) 完成原生签名，实机通过 BootROM / LK / Modem 原生验签（`verify_rc=0`）。

### 核心改动清单（相对原版 `MOLY.NR16.R2.MD800.MP.V86.P56`）
- **DRDI Set 8 动态重定位（Groups 5 / 6 / 7）**：自动追加到 `md1drdi` 尾部（32B 对齐），同步更新 `md1rom` 内的 **T1（src/dst/size）**、**T2（dst/size）**、**T3（32-bit word XOR 校验和）** 及 **CHECK_HEADER v6 `+0x0b0` (`md_img_size`)**，绝不破坏其它 63 个硬件 Set。
- **全频段解锁（6 LTE + 8 NR）**：
  - LTE：**B1 / B3 / B8 / B28 / B41 / B42**（补齐 B3/B28 的 EL1D 频段表、TPC 策略表与 4 套 Set 2 MPR/A-MPR 表）
  - 5G NR：**n1 / n3 / n8 / n28 / n41 / n77 / n78 / n79**（补齐 n1/n8 的 NL1D 频段表与 10 套 NR TPC 表）
- **n41 全段与 100 MHz 上行射频优化**：
  - 将 `n41` 频点范围从软银局部扩展为完整 **2496–2690 MHz**（ARFCN `499200–538000`）
  - 继承欧版 Set 2 `PA[15]` + `ETM[9]` 100 MHz 宽带上行表，修复 100 MHz 满宽发包掉速与功放限幅
- **5G SA 多载波聚合（CA-218）与 SRS 天线轮发**：
  - 静态写入 218 组经过 G7 射频路由过滤校验的 CA 组合（支持 `n41+n28`、`n78+n1`、`n78+n28`、`n78+n79` 等 2CC/3CC/4CC SA 聚合与 HPUE/SRS 表）
- **原生 RSA-2048-PSS 合法签名**：保留原厂 `cert1md`，使用 [`tools/signing/keys/RSA2048/IMAGE_prvk.pem`](../signing/keys/RSA2048/IMAGE_prvk.pem) 签发 `cert2`，并自动通过 `verify_modem.py` 离线验签。

> **English**: Full open-source static builder for SoftBank Air 6's natively RSA-2048 signed `V86.P56` full-band + CA-218 baseband (zero DRAM injection). Patches DRDI Set 8 Groups 5/6/7 (T1/T2/T3 XOR32 + CHECK_HEADER v6), adds LTE B3/B28 & NR n1/n8 TPC/MPR tables, expands `n41` to full 2496–2690 MHz with EU Set 2 `PA[15]+ETM[9]` 100 MHz uplink, embeds 218 G7-validated 5G SA CA combos, and signs via pure Python + OpenSSL.
>
> **日本語**: SoftBank Air 6（MT6990 / T830）向けネイティブ RSA-2048 署名フルバンド＋CA-218 ベースバンド（`V86.P56`）の完全オープンソースビルドツールです。DRAM 注入なしで DRDI Set 8（G5/G6/G7・T1/T2/T3 XOR・CHECK_HEADER v6）を静的再構築し、6 LTE + 8 NR、`n41` 2496–2690 MHz、100 MHz 上り最適化、218 種の 5G SA CA 組合せを組み込んで純 Python + OpenSSL で署名します。

---

## 2. 目录文件说明

| 文件 | 说明 |
| :--- | :--- |
| `build_v86_native_modem.py` | 一键从原版 `V86.P56` `md1img` 构建并签出 80 MiB 全频段原生基带的主程序 |
| `tables/ca_mml1_tables.inc` | 5G SA/NSA CA 组合、Band 参数与 MML1 重映射表 |
| `tables/tpc_policy_tables.inc` | LTE B3/B28 与 NR n1/n8 的 10+11 套发射功率控制（TPC）策略表 |
| `flash_modem_only.sh` | **独立安全 SSH 刷入脚本**：仅刷写 `md1img` + `md1dsp`（校验 GPT `PARTNAME` + 前后 SHA-256 回读），绝不动系统与 `nvdata` |
| `package_modem_dsp_only.py` | 一键打包并全自动核验 **SP Flash Tool V6 + SSH 双栖 Modem+DSP 独立单刷包**（仅勾选 `md1img_a/b` 与 `md1dsp_a/b`，锁定 `Download Only`） |
| `unlock_air6_nvram.sh` | **单刷基带配套解锁脚本**：供未刷本仓库完整 OpenWrt 的设备在路由器端一键切换物理 SIM 卡槽、清除软银网锁/1CC 锁并写入 `NL06_001` / `NLCA_001` / `EPBSEH` / `ESBP` |

---

## 3. 从零复现构建（How to Build）

前提：已安装 **Python 3.8+** 与 **`openssl`**；并准备好原版未改动的 `V86.P56` 基带镜像（SHA-256 `f170ac4fc0c723458422be71b2754a4cec0d36ceda388eca2a63632c3c3ee63e`，可从 [GitHub Releases](https://github.com/Angrtoy/openwrt/releases/latest) 的 `Air6_V86.P56_Native_Modem_Toolkit_v26.12.01.zip` 中获取 `stock_reference/md1img_b-v86p56-stock.orig.img.gz`）。

```bash
# 1. 从原版 V86.P56 一键构建并自动完成 RSA-2048 签名 + 离线验签
python3 tools/modem_builder/build_v86_native_modem.py \
  --stock path/to/md1img_b-v86p56-stock.orig.img.gz \
  -o out/md1img_b.img

# 2. 独立校验签名与所有 MKIMG 段完整性
python3 tools/signing/verify_modem.py out/md1img_b.img
```

> 注：因为 RSA-2048-PSS 每次签名使用随机 32 字节 Salt，重新签出的 `cert2` 字节不同，但 `md1rom` 与 `md1drdi` 载荷 SHA-256 与本仓库发布的 `images/md1img_b.img.gz` 逐字节完全一致。

---

## 4. 独立刷入其它系统时的注意事项

如果你刷的是本仓库完整的 OpenWrt 固件，开机自动解锁一切，**无需手动操作**。  
如果你只单独提取 `md1img_b.img` 刷入原厂或其它第三方固件，请务必同时完成：

1. 将 `md1img_b.img` 与配套的 `md1dsp_b.img`（`3fc795f2...`）**成对刷入**（`md1img_b` → `/dev/mmcblk0p28`，`md1dsp_b` → `/dev/mmcblk0p29`）。
2. 将 `unlock_air6_nvram.sh`（连同 `nvdata_patch/NL06_001_patched` 与 `NLCA_001_2cc`）拷入路由器运行一次：
   ```sh
   sh unlock_air6_nvram.sh
   ```
   该脚本会自动切实体卡槽（`QUIMSLOT=1`）、永久解除软银 SIMLock、删除 `NR11_001`、部署 `NL06_001` / `NLCA_001` 并开启全频段与 5G SA 2CC–4CC CA（**不修改 IMEI 与出厂射频校准**）。
