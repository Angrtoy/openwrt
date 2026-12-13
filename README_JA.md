<div align="center">

# SoftBank Air 6 — OpenWrt (Linux 6.18.65)

**SoftBank Air ターミナル 6（MT6990 / MediaTek T830）専用 OpenWrt カスタムファームウェア**  
**Aurora · 日本語 / 英語 / 簡体字中国語 · 署名付き差分更新 · 5G SA · Wi-Fi 7 MLO**

[![简体中文](https://img.shields.io/badge/文档-简体中文-blue?style=flat-square)](README.md)
[![English](https://img.shields.io/badge/Docs-English-green?style=flat-square)](README_EN.md)
[![日本語](https://img.shields.io/badge/ドキュメント-日本語-red?style=flat-square)](README_JA.md)

**言語 / Language / 语言:** [简体中文](README.md) | [English](README_EN.md) | **日本語**

</div>

## Windows · RC2 公開テスト

[Windows 版をダウンロード](https://github.com/Angrtoy/openwrt/releases/download/v26.12.07-r4-spft-rc2/Air6-r4-SPFT-RC2.zip) · [構成一覧](docs/air6-windows.md) · [Windows テスト](https://github.com/Angrtoy/openwrt/actions/runs/49103741821)

展開後に **Start.cmd** を開き、現在のパーティション構成を選択します。以前使用した scatter XML のドラッグにも対応します。1 は工場出荷時の 512 MiB、2 は 39Wrt、3 は OpenWrt 128 MiB、4 は AirOS 128 MiB、5 は移行済み単一システムです。端末の起動、ADB、Python、ハッシュ入力は不要です。

事前にバックアップしてください。デュアル構成では両方のシステムを置き換えます。パーティション表、モデム、校正領域は維持します。SP Flash Tool V6、ドライバーと正規の DA_BR.bin は別途必要です。実機での USB 書き込みと電源再投入は未検証です。移行済みの r3 は[署名付き差分](docs/air6-profile.md)で更新できます。
