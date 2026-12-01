# SoftBank Air 6 (MT6990 / T830) 开源签名工具链与公钥/测试密钥说明

**简体中文** | **English** | **日本語**

---

## 1. 签名密钥从何而来？（Why Retail SoftBank Air 6 Accepts These Keys）

- **来源**：本目录 `keys/RSA2048/` 中的 RSA-2048 密钥来自联发科 **MT2737 / MT6990 (T830)** 官方参考 SDK（`fg370-2305-opensdk`）内置的公开测试密钥组 `mtk/tools/common/security/sign_master/hsm_test_keys/RSA2048/`（此前亦已随开源 MT6990 OpenWrt 项目公开于社区）。
- **为何零售版 SoftBank Air 6 原生放行**：零售量产的 SoftBank Air 6（`A775` / `A901`）在出厂安全启动链（`sec_level_0`）中保留了这套 MTK 默认测试根证书与镜像证书指纹，而未替换为私有量产 HSM 密钥：
  - `ROOT_prvk.pem`（以及 `DA_prvk.pem` / `EPP_prvk.pem`）公钥 SPKI SHA-256：
    `edf343d880317d38c6cd9ba2ab77505156045024cd6cfdb0a7addda997bebe68`
  - `IMAGE_prvk.pem`（用于签名 `boot` / `md1img` / `md1dsp` 的 `cert2`）公钥 SPKI SHA-256：
    `051e3c5a1d927b9c756a339e62ed04124d9e3f54246c66fb3202ecffeae26a87`
- **工作机制**：保留 Air 6 原厂 `cert1` / `cert1md` 信任链逐字节不变，仅重算镜像头与载荷的 SHA-256 摘要并填入 `cert2` ASN.1 TBS 结构，再使用 `IMAGE_prvk.pem` 按 **RSA-2048-PSS（SHA-256 / MGF1-SHA256 / saltlen=32）** 签名，即可 100% 通过联发科 LK / BootROM / Modem 原生安全校验（`verify_rc=0`）。

> **English**: The RSA-2048 keys in `keys/RSA2048/` are MediaTek's default SDK sample test keys (`hsm_test_keys/RSA2048` from `fg370-2305-opensdk` for MT2737/MT6990 T830). Retail SoftBank Air 6 units shipped with this default `sec_level_0` root/image trust chain (`ROOT_SHA=edf343d8...`, `IMAGE_SHA=051e3c5a...`), enabling pure-Python + OpenSSL native signing of `boot_a/b`, `md1img`, and `md1dsp` without any proprietary SDK bytecode.
>
> **日本語**: `keys/RSA2048/` の RSA-2048 鍵セットは MediaTek MT2737/MT6990 (T830) 参考 SDK（`fg370-2305-opensdk`）に含まれる公開テスト鍵（`hsm_test_keys/RSA2048`）です。市販の SoftBank Air 6 がこのデフォルト `sec_level_0` 信頼チェーンを採用しているため、プロプライエタリ SDK バイナリ不要の純 Python 3 + OpenSSL ツールのみで `boot_a/b`・`md1img`・`md1dsp` のネイティブ署名と検証が可能です。

---

## 2. 工具清单（纯 Python 3 + OpenSSL，零专有 SDK 依赖）

支持 macOS / Linux / Windows，只需系统已安装 **Python 3.8+** 与 **`openssl`** 命令行工具：

| 文件 | 功能 |
| :--- | :--- |
| `sign_boot.py` | 为 `boot_a.img` / `boot_b.img` 签名（支持 `--unsigned` 直接签名，或 `--kernel Image --dtb air6.dtb` 打包并签名 Android Boot v2） |
| `verify_boot.py` | 独立离线校验 `boot_a.img` / `boot_b.img` 的 `cert1`/`cert2` RSA-PSS 签名与头/载荷 SHA-256（无需私钥） |
| `sign_modem.py` | 为 5G 基带 `md1img`（`md1rom` + `md1drdi`）与 `md1dsp` 签名并自动自检 |
| `verify_modem.py` | 独立离线校验 `md1img` / `md1dsp` 全部 MKIMG 块与 `cert1md`/`cert2` 签名（无需私钥） |
| `keys/RSA2048/*.pem` | MTK `MT2737/MT6990` OpenSDK 默认测试密钥组（含 `IMAGE_prvk.pem`、`ROOT_prvk.pem`、`DA_prvk.pem`、`SLA_prvk.pem` 等） |

---

## 3. 快速使用示例 / Usage Examples

### 签名与校验内核（`boot_a.img` / `boot_b.img`）

```bash
# 校验仓库内置的签名内核
python3 tools/signing/verify_boot.py images/boot_b.img.gz
python3 tools/signing/verify_boot.py images/boot_a.img.gz

# 方式 A：对已有未签名 Android Boot v2 镜像签名（自动补齐 32 MiB 并校验）
python3 tools/signing/sign_boot.py \
  --slot b \
  --unsigned path/to/boot_b-unsigned.img \
  -o out/boot_b.img

# 方式 B：直接将编译好的 ARM64 Image + Air 6 DTB 打包并签名为 boot_b.img
python3 tools/signing/sign_boot.py \
  --slot b \
  --kernel path/to/Image \
  --dtb path/to/image-mt6990-softbank-air6-b.dtb \
  -o out/boot_b.img
```

### 签名与校验 5G 基带与 DSP（`md1img` / `md1dsp`）

```bash
# 校验仓库内置的迭代 9 原生签名 V86.P56 基带与 DSP
python3 tools/signing/verify_modem.py images/md1img_b.img.gz
python3 tools/signing/verify_modem.py images/md1dsp_b.img.gz

# 替换自定义 md1rom / md1drdi 并重签为 80 MiB 标准分区镜像
python3 tools/signing/sign_modem.py \
  --md1rom path/to/md1rom.bin \
  --md1drdi path/to/md1drdi.bin \
  --pad-to 83886080 \
  -o out/md1img_b.img

# 重签 md1dsp
python3 tools/signing/sign_modem.py \
  --dsp \
  --md1dsp path/to/md1dsp.bin \
  -o out/md1dsp_b.img
```
