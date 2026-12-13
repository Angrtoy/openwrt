<div align="center">

# SoftBank Air 6 — OpenWrt (Linux 6.18.65)

**SoftBank Air ターミナル 6（MT6990 / MediaTek T830）専用 OpenWrt カスタムファームウェア**  
**Aurora · 日本語 / 英語 / 簡体字中国語 · 署名付き差分更新 · 5G SA · Wi-Fi 7 MLO**

[![简体中文](https://img.shields.io/badge/文档-简体中文-blue?style=flat-square)](README.md)
[![English](https://img.shields.io/badge/Docs-English-green?style=flat-square)](README_EN.md)
[![日本語](https://img.shields.io/badge/ドキュメント-日本語-red?style=flat-square)](README_JA.md)

**言語 / Language / 语言:** [简体中文](README.md) | [English](README_EN.md) | **日本語**

</div>

## Windows 自動書き込みテスト版

[RC4 Auto Full](https://github.com/Angrtoy/openwrt/releases/download/v26.12.07-r4-spft-rc4/Air6-RC4-Auto-Full.zip) · [RC4 Auto Launcher](https://github.com/Angrtoy/openwrt/releases/download/v26.12.07-r4-spft-rc4/Air6-RC4-Auto-Launcher.zip) · [Windows CI](https://github.com/Angrtoy/openwrt/actions/runs/49126768057)

**Air6-Auto.exe** で現在の構成を選択して確認します。qraw と NV は保持され、user_data は消去されます。先にバックアップしてください。

## Windows · RC4 公開テスト

[Windows 版をダウンロード](https://github.com/Angrtoy/openwrt/releases/download/v26.12.07-r4-spft-rc4/Air6-r4-SPFT-RC4.zip) · [構成一覧](docs/air6-windows.md) · [Windows テスト](https://github.com/Angrtoy/openwrt/actions/runs/49117448614)

SP Flash Tool V6.2124、MediaTek USB ドライバー、VC++ ランタイム、3 種類の DA を同梱しています。解凍後に **Start.cmd** を開き、ドライバーが必要な場合は **D**、ランタイムが必要な場合は **R** を押してください。現在の構成を選択すると DA が自動でコピーされ、ツールが起動します。以前使用した scatter XML のドラッグにも対応します。1 は工場出荷時の 512 MiB、2 は 39Wrt、3 は OpenWrt 128 MiB、4 は AirOS 128 MiB、5 は移行済み単一システムです。端末の起動、ADB、Python、ハッシュ入力は不要です。

事前にバックアップしてください。デュアル構成では両方のシステムを置き換えます。RC4 はモデム、DSP、MCF、LK、TEE などを更新し、B 起動に設定して user_data を消去します。GPT、preloader、NV と校正領域は保持します。Download Only と対象ファイルを確認してください。実機でのドライバー導入、認証、USB 書き込みと電源再投入は未検証です。移行済みの r3 は[署名付き差分](docs/air6-profile.md)で更新できます。
