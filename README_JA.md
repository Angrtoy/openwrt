<div align="center">

# SoftBank Air 6 — OpenWrt (Linux 6.18.65)

**SoftBank Air ターミナル 6（MT6990 / MediaTek T830）専用 OpenWrt カスタムファームウェア**  
**Aurora · 日本語 / 英語 / 簡体字中国語 · 署名付き差分更新 · 5G SA · Wi-Fi 7 MLO**

[![简体中文](https://img.shields.io/badge/文档-简体中文-blue?style=flat-square)](README.md)
[![English](https://img.shields.io/badge/Docs-English-green?style=flat-square)](README_EN.md)
[![日本語](https://img.shields.io/badge/ドキュメント-日本語-red?style=flat-square)](README_JA.md)

**言語 / Language / 语言:** [简体中文](README.md) | [English](README_EN.md) | **日本語**

</div>

## Windows 版 RC5 公開テスト

[RC5 Auto Full](https://github.com/Angrtoy/openwrt/releases/download/v26.12.07-r4-spft-rc5/Air6-RC5-Auto-Full.zip) · [RC5 SPFT](https://github.com/Angrtoy/openwrt/releases/download/v26.12.07-r4-spft-rc5/Air6-r4-SPFT-RC5.zip) · [SHA-256](https://github.com/Angrtoy/openwrt/releases/download/v26.12.07-r4-spft-rc5/SHA256SUMS.txt) · [構成一覧](docs/air6-windows.md)

**事前に実機のバックアップを保存してください。** 自動版と手動版の両方が qraw、ファームウェア、システムを上書きし、user_data を消去します。端末固有の NV と校正領域は保持します。Auto Full には手動版、SP Flash Tool V6.2124、USB ドライバー、VC++、DA が含まれます。

Check.html で対象端末の GPT バックアップを確認してください。新しい 6 Stock43 は実測した A775 の 43 項目、各 128 MiB、user_data 長 0xBD4F0000 の構成に対応します。出荷時の構成には複数の種類があります。B 側には試作機と同じ V86.P56 モデムと DSP を収録しています。Security deny が表示された場合は作業を中止し、ログを保存してください。フォーマットや項目を外しての再試行は避けてください。実機の認証、USB 書き込み、起動および通信は未検証です。移行済み単一システムには[署名付き差分](docs/air6-profile.md)が利用できます。
