<div align="center">

# SoftBank Air 6 — OpenWrt (Linux 6.18.65)

**SoftBank Air ターミナル 6（MT6990 / MediaTek T830）専用 OpenWrt カスタムファームウェア**  
**Aurora · 日本語 / 英語 / 簡体字中国語 · 署名付き差分更新 · 5G SA · Wi-Fi 7 MLO**

[![简体中文](https://img.shields.io/badge/文档-简体中文-blue?style=flat-square)](README.md)
[![English](https://img.shields.io/badge/Docs-English-green?style=flat-square)](README_EN.md)
[![日本語](https://img.shields.io/badge/ドキュメント-日本語-red?style=flat-square)](README_JA.md)
[![Latest Release](https://img.shields.io/github/v/release/Angrtoy/openwrt?style=flat-square)](https://github.com/Angrtoy/openwrt/releases/latest)

**言語 / Language / 语言:** [简体中文](README.md) | [English](README_EN.md) | **日本語**

</div>

現在の開発基準は 512 MiB ルート領域の試作機、26.12.07-r3 です。対応済みのビルド 2026121302 で **システム → Air6 ファームウェア → 更新を確認** を選びます。[対象と更新手順](docs/air6-profile.md)。従来のイメージはこの構成に使用できません。

<details>
<summary>従来のデュアルシステム機向けの資料</summary>


---

## 概要

本リポジトリは、**SoftBank Air ターミナル 6**（型番 `A775` / `A901`、**MediaTek MT6990 / T830** SoC・**Quectel RG620T** 5G NR モデム・**MediaTek MT7990** Wi-Fi 7 BE19000 トライバンド無線搭載）向けに構築された **OpenWrt（Linux 6.18.65）** ファームウェア、オンライン A/B OTA 配信システム、および書き込みツール一式です。

### 主な特長

- **デフォルトテーマに Aurora を採用**：洗練されたレスポンシブ管理画面 **Aurora**（`/luci-static/aurora`）を初期テーマとして設定済みです。**Argon** および **Bootstrap** もプリインストールされており、`システム → システム → 言語とスタイル` からいつでも切り替え可能です。
- **日本語 / 英語 / 簡体字中国語の 3 言語に完全対応（初期設定 `auto`）**：
  - ブラウザの言語設定に応じて **日本語 (`ja`)**・**English (`en`)**・**简体中文 (`zh_cn`)** を自動選択します。
  - OpenWrt 標準 LuCI メニューに加え、Air 6 専用の全カスタム画面（5G モバイルネットワーク、Wi-Fi 7 MLO、送信出力、温度監視、LED 制御、USB モード、接続クライアント、TurboACC、起動ログ、オンライン OTA ファームウェア等）の日本語 `.lmo` 辞書を完全収録しています。
- **ゼロブリック A/B オンライン OTA 内蔵（`システム → Air6 ファームウェア`）**：
  - 本リポジトリの配信マニフェスト（`https://raw.githubusercontent.com/Angrtoy/openwrt/main/ota/manifest.json`）および GitHub Releases と連携済みで、通信環境に応じて **`ghfast.top` / `gh-proxy.com` ミラーへ自動フォールバック**します。
  - **稼働中のスロットを絶対に上書きしません**：現在の起動スロット（Slot A ↔ Slot B）を自動判別し、待機側の非アクティブスロットのみへ書き込みます。
  - **エンドツーエンド SHA-256 検証＆10 分間自動ロールバック**：ダウンロード書庫・展開済みカーネル/RootFS・eMMC 書込後リードバックの 3 段階 SHA-256 検証を実施。既存設定を保持した独立オーバーレイを生成し、MediaTek LK 単回試行フラグ（`TRY=1`）と `air6-trial-guard` を有効化するため、万が一起動や通信に異常があっても 10 分後に自動で元のスロットへ復旧します。
  - **Slot B ネイティブ署名モデムの自動同期**：Slot B 更新時に `md1dsp_b` の整合性を確認したうえで、必要に応じて最新のネイティブ署名 `md1img_b` を自動同期します。
- **ネイティブ RSA-2048 署名フルバンド 5G ベースバンド（ゼロ DRAM 注入）**：
  - **Slot B（標準起動）**：Iteration 9 ネイティブ署名 `V86.P56` モデムを内蔵。ビルドの設定には LTE 6 バンド（B1/3/8/28/41/42）、NR 8 バンド（n1/3/8/28/41/77/78/79）、`n41` の `2496–2690 MHz`、5G SA の CA-218 組み合わせを含みます。接続、双方向通信、CA の有効化は対象機器と接続先セルで確認してください。
  - **Slot A（バックアップ）**：純正署名 `V109.P23` モデムをそのまま保持しています。
- **充実のプリインストール構成（`/rom` 内蔵）**：
  - Wi-Fi 7 BE19000（2.4GHz / 5GHz / 6GHz）および MLO マルチリンク動作；
  - PassWall、Nikki (Mihomo)、OpenClash、HomeProxy、Lucky、Samba4 USB 3.0 NAS（`/mnt/usb`）、ttyd、DDNS、UPnP、WoL、TurboACC を同梱。

---

## 初期設定情報

| 項目 | 初期値 |
| :--- | :--- |
| 管理画面 (LuCI) | `http://192.168.1.1` |
| ユーザー名 / パスワード | `root` / **空欄（パスワードなしで初回ログイン）** |
| 標準テーマ | **Aurora**（Argon / Bootstrap 切替可） |
| 標準言語 | `auto`（**日本語 / English / 简体中文** 自動判別） |
| 初期 Wi-Fi | `QWRT_5G` / `QWRT_2.4G`（パスワード `12345678`） |
| オンライン OTA メニュー | `システム → Air6 ファームウェア` |

---

## ダウンロードおよび書き込み方法（推奨：SP Flash Tool V6.2124 専用）

> **初回導入時は、純正未改造機・他ファームウェア導入済み機のいずれの場合も、以下の SP Flash Tool V6.2124 による書き込み方法のみをご利用ください。**  
> 最新 `DA_BR.bin`（`0c6a814e...`）と 4K アライメント済みイメージを同梱し、`Format All` を無効化しているため、**端末固有の IMEI・MAC アドレス・RF 校正データ（`nvdata` / `nvcfg`）を 100% 保護**します。  
> Release 内の `.tar.gz` ファイルを通常の LuCI「システム → バックアップ / フラッシュ」から書き込まないでください。

### 初回書き込み：SP Flash Tool V6.2124 一括書き込み（唯一の推奨手順）

1. [**GitHub v26.12.06 フラッシュ版**](https://github.com/Angrtoy/openwrt/releases/tag/v26.12.06) からオールインワンパッケージをダウンロードします：
   - `Air6_OpenWrt_Kernel6.18.65_SP_Flash_v26.12.06.zip`
   - *または本リポジトリをクローンし、`python3 unpack_sp_flash.py`（Windows では `一键生成SP线刷包_Windows双击运行.bat`）を実行してローカルで生成することも可能です。*
2. **日本語や空白を含まない半角英数パス**（例：`C:\Air6_OpenWrt_SP_Flash`）へ展開します。
3. Windows で初めて書き込む場合は `1_Install_MTK_Driver.bat` を実行して MediaTek USB ドライバをインストールしてください（**Windows 11 では「Windows セキュリティ → デバイス セキュリティ → コア分離 → メモリ整合性」をオフにして再起動する必要があります**）。
4. `2_Start_SPFlashToolV6.bat` を起動します（`download_agent/flash.xml` が自動設定され、モードは **`Download Only`** です。44 パーティション構成の `39Wrt` 等から移行する場合や GPT 変更ダイアログが出る場合は **`Firmware Upgrade`** へ変更してください。**上部の `Format` タブや `Format All` は絶対に実行しないでください**）。左上の緑色 **`Download`** ボタンを押します。
5. **BROM 書き込みモードへの確実な入り方（3 ステップ）**：
   1. Air 6 の **12V 電源ケーブル** と **背面 USB-A ケーブル** を両方抜き、5 秒間待って残留電力を放電します；
   2. USB-A オス-オス ケーブルで PC マザーボードの USB ポートと Air 6 背面白色 USB-A ポートを接続します；
   3. 底面の `RESET` 穴をピンで押したまま → 12V 電源を接続 → 3 秒数えて離します。
6. 緑色の **`Download Ok`** が表示されたら、**必ず先に背面 USB-A ケーブルを抜き、12V 電源も 5 秒間抜いて完全に放電してから**（PC からの 5V 逆流による起動停止・LED 消灯を防止）12V 電源のみ挿し直してください：
   - 通電後 **約 10 秒** で電源 LED が **赤点灯**（カーネル起動・初期化中）；
   - 初回起動 **約 50〜70 秒** で電源 LED が **緑点灯** に切り替わり、ステータス・Wi-Fi LED も点灯します。PC を DHCP にして `http://192.168.1.1`（`root` / パスワード空欄）へアクセスしてください。

### 今後のアップデート：オンライン A/B OTA 更新（本ファームウェア導入後）

1. 管理画面 `http://192.168.1.1` → **`システム → Air6 ファームウェア`** を開きます。
2. **更新を確認** をクリックすると `ota/manifest.json` を取得し、日本語の更新履歴を表示します。
3. **現在のルーター設定を保持する** をオンにしたまま **オンライン A/B OTA 更新を開始** をクリックします。
4. 待機スロットで再起動後、通信が正常であることを確認して画面上部のバナーから **新スロットを確定してロック** をクリックしてください（異常時は **前のスロットへロールバック** 可能。未確定のまま 10 分経過すると自動的に元のスロットへ戻ります）。

SSH からのコマンドライン実行にも対応しています：

```bash
air6-ota-update status                    # バージョン・稼働スロット・モデム状態を表示
air6-ota-update check                     # GitHub / ミラーから最新更新を確認
air6-ota-update upgrade --keep-config 1   # バックグラウンドで A/B OTA 更新を実行
air6-ota-update confirm                   # 試行起動後の新スロットを恒久確定
air6-ota-update rollback                  # 前のスロットへ即座にロールバック
```

---

## リポジトリ構成

```text
openwrt/
├── README.md / README_EN.md / README_JA.md   # 中国語 / 英語 / 日本語ドキュメント
├── ota/manifest.json                         # オンライン A/B OTA マニフェスト（3 言語対応・SHA-256 付）
├── images/                                   # 検証済み分割デュアルスロットイメージ・V86.P56 モデム
├── custom_files/                             # Aurora 初期設定・OTA エンジン/RPC/LuCI・3 言語 LMO
├── tools/
│   ├── brom/ & spft/                         # 修正済み DA_BR.bin・MT6990 Scatter XML
│   ├── signing/                              # 純 Python 署名/検証ツール一式 + MTK SDK テスト鍵 (boot / md1img / md1dsp)
│   └── modem_builder/                        # オープンソース V86.P56 フルバンド 5G ベースバンドビルドツール＆解除スクリプト
├── nvdata_patch/ & overlay/                  # RF・起動互換パッチ
├── scripts/                                  # LMO ビルド・リリース生成・書き込みスクリプト
├── flash.py / flash_qwrt.py                  # クロスプラットフォーム SSH 書き込みツール
├── unpack_sp_flash.py                        # SP Flash Tool パッケージ展開ツール
└── checksums.sha256                          # 全ファイル SHA-256 チェックサム一覧
```

---

## オープンソース署名ツール・テスト鍵・5G ベースバンドビルダー

- **署名ツール＆テスト鍵**（[`tools/signing/`](tools/signing/README.md)）：プロプライエタリ SDK 不要の **純 Python 3 + OpenSSL** オフライン署名・検証ツール（`sign_boot.py`・`verify_boot.py`・`sign_modem.py`・`verify_modem.py`）および MediaTek MT2737/MT6990 OpenSDK デフォルト RSA-2048 テスト鍵一式（`keys/RSA2048/`）。
- **5G ベースバンドビルドソース**（[`tools/modem_builder/`](tools/modem_builder/README.md)）：Iteration 9 ネイティブ署名 `V86.P56` フルバンド＋CA-218 モデムを静的生成する `build_v86_native_modem.py`・RF/TPC/CA テーブル（`tables/`）・単独導入用アンロックスクリプト（`unlock_air6_nvram.sh`）を完全公開しています。オフライン完結版ツールキット（`Air6_V86.P56_Native_Modem_Toolkit_v26.12.01.zip`）は [**GitHub Releases**](https://github.com/Angrtoy/openwrt/releases/tag/v26.12.01) から一括ダウンロード可能です。

---

## 免責事項

- 本プロジェクトは SoftBank Air 6 の技術検証および個人利用を目的として提供されています。書き込みおよび運用はすべて自己責任にて実施してください。
- SP Flash Tool で `Format` / `Format All` を実行すると端末固有の IMEI や RF 校正データが消失する恐れがあるため絶対に実行しないでください。

</details>
