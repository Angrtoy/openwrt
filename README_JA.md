<div align="center">

# SoftBank Air 6 — OpenWrt (Linux 6.18.65)

**SoftBank Air ターミナル 6（MT6990 / MediaTek T830）専用 OpenWrt カスタムファームウェア**  
**Aurora · 日本語 / 英語 / 簡体字中国語 · 署名付き差分更新 · 5G SA · Wi-Fi 7 MLO**

[![简体中文](https://img.shields.io/badge/文档-简体中文-blue?style=flat-square)](README.md)
[![English](https://img.shields.io/badge/Docs-English-green?style=flat-square)](README_EN.md)
[![日本語](https://img.shields.io/badge/ドキュメント-日本語-red?style=flat-square)](README_JA.md)

**言語 / Language / 语言:** [简体中文](README.md) | [English](README_EN.md) | **日本語**

</div>

現在の開発基準は 512 MiB ルート領域の試作機、26.12.07-r4 です。対応済みのビルド 2026121303 で **システム → Air6 ファームウェア → 更新を確認** を選びます。[対象と更新手順](docs/air6-profile.md)。従来のイメージはこの構成に使用できません。

## Windows 保守パッケージ · RC1

起動できる `air6-512-v1` 移行済み端末専用です。**再インストールすると設定とプラグインが消去されます。** 工場出荷状態、デュアルシステム、39Wrt、起動不能な端末は対象外です。Windows 実機での書き込みと電源再投入の試験は未完了です。

[適用条件](docs/air6-windows.md)と[同梱手順](tools/air6-spft/README.txt)を確認し、まず `Verify.cmd` を実行します。正規の DA を用意して対象の端末を 1 台だけ接続し、`Prepare.cmd` で確認します。不一致の場合は中止してください。Download Only で rootfs_b のみを選択します。ソースから作成する場合は Python 3.10 以降で `python unpack_sp_flash.py` を実行します。[旧版](https://github.com/Angrtoy/openwrt/tree/v26.12.07)とは互換性がありません。
