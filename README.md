# MedEval Manager

[![tests](https://github.com/monou-jp/MedEvalManager/actions/workflows/test.yml/badge.svg)](https://github.com/monou-jp/MedEvalManager/actions/workflows/test.yml)
[![License: AGPL v3+](https://img.shields.io/badge/License-AGPL_v3%2B-blue.svg)](LICENSING.md)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)

**病院機能評価の受審準備と、指摘後の改善を院内で部署横断して管理する Web アプリです。**
評価項目ごとに担当部署・根拠資料・自己評価・事務局の確認・改善活動をまとめ、受審当日は確認済みの資料だけを提示できます。

*A small, offline-capable web app for Japanese hospitals to prepare for hospital accreditation surveys and track improvement actions across departments. The UI is in Japanese.*

> [!IMPORTANT]
> - 本ソフトウェアは公益財団法人日本医療機能評価機構とは関係がなく、同機構の承認・推奨を受けたものではありません。公式の評価項目・解説集は含みません。評価の判定や認定を保証するものではありません。
> - **患者を特定できる情報を登録しない運用** を前提としています。
> - 現在はリリース候補（`1.2.0-rc1`）です。実病院での本番運用前に、院内の環境と運用手順で受入確認を行ってください（[docs/ACCEPTANCE.md](docs/ACCEPTANCE.md)）。

## 主な機能

| 場面 | できること |
|---|---|
| 準備 | 受審回（機能種別・評価版・訪問日）の登録、評価項目の個別登録と CSV / Excel 一括登録、主担当・副担当・協力部署、必要資料リスト、工程表 |
| 部署の作業 | 根拠資料（院内リンクまたは 8MiB までの添付）、自己評価（S/A/B/C/対象外）と理由・想定問答、下書きと提出 |
| 事務局 | 確認・差戻し、承認方式（通常／提出者と分離／二段階）、部署別承認者、期限付き代理承認、督促（画面内・メール）、一括変更、部署別進捗 |
| 改善 | 模擬審査・本審査・自主点検の指摘、改善計画・報告・効果確認、改善台帳、次回受審への引継ぎ |
| 審査当日 | 期限付きの閲覧専用 ID、提示を許可した資料と理由だけの当日ビュー、提示用 ZIP |
| 期中・委員会 | 認定・期中提出の期限計算、領域別進捗、評価要素、資料の鮮度管理、共通資料の版管理、部署間相談、追加資料依頼、独立した模擬採点 |
| 運用 | バックアップと別領域への復元、TOTP 二要素認証、無操作タイムアウト、操作履歴（CSV / JSONL と HMAC 照合）、環境点検、CGI / WSGI 配備、連携 API |

外部サービスや CDN に依存せず、Python と同梱ライブラリだけで動作します（院内の閉じたネットワークでも利用可能）。

## 画面

画面はすべて体験版の架空データです。

| 受審状況（事務局） | 項目の入力（担当部署） |
|---|---|
| ![受審状況の画面。事務局の確認が必要な提出の一覧、完了率、期限超過、部署別の進捗を表示](docs/images/dashboard.png) | ![評価項目の画面。提出までの手順（根拠資料・必要資料・自己評価・提出）と根拠資料の登録欄](docs/images/item.png) |
| **審査当日ビュー（閲覧専用 ID）** | **改善台帳・事前点検** |
| ![審査当日ビュー。事務局が提示を許可した資料だけを表示](docs/images/review.png) | ![改善台帳。指摘と改善の状況、受審前の確認事項](docs/images/report.png) |

## すぐに試す（体験版）

**インストールせずに画面を見る**: <https://medeval.monou.jp/>（公開デモ。**動作イメージを確認するためのもので、実際に運用するシステムではありません**。ファイル添付・メール督促・バックアップなどは無効です。すべての機能は、下記の手順でインストールしてお試しください。架空データで、ログイン不要で事務局・看護部・薬剤部・審査閲覧・模擬審査を切り替えられます。どなたでも入力でき、毎日初期化されます。個人情報や実際の院内情報は入力しないでください）

手元の PC で試す場合:

Python 3.11 以上が必要です（[python.org](https://www.python.org/downloads/) から導入。Windows では「Add python.exe to PATH」にチェック）。追加のパッケージのインストールは不要です。

1. このリポジトリを取得します。
   - Git: `git clone https://github.com/monou-jp/MedEvalManager.git`
   - または GitHub の **Code → Download ZIP** で取得し、すべて展開します。
2. 体験版を起動します。
   - **Windows**: `demo.bat` をダブルクリック
   - **macOS / Linux**: `python3 app.py --demo --direct --open`
3. ブラウザーで <http://127.0.0.1:8891/admin/> が開きます（自動で開かない場合は手動で開いてください）。ログインは不要です。右上の「表示する立場」メニューで、事務局・看護部・薬剤部・審査閲覧・模擬審査を切り替えられます。
4. 終了するときは、黒い画面（ターミナル）で `Ctrl+C` を押します。データは一時フォルダーに作られ、終了すると消えます。

> 体験版はこの PC からのみ接続でき、架空の病院データを使います。**実際の院内情報を入力しないでください。**

### 5分で試せる操作

1. **看護部** で「外来での本人確認」を開き、督促を「確認済み」にします。根拠資料に架空の資料名と `https://example.org/manual` を登録し、必要資料「直近の点検記録」にその資料を対応付けます。
2. 自己評価 B と理由を入力して **事務局に提出** します。
3. **事務局** で「確認待ち」から同じ項目を開き、確認完了または理由を添えて差戻します。完了後、「審査当日に提示する内容」で提示する資料を選びます。
4. **審査閲覧** に切り替え、提示を許可した資料だけが見えることを確認します。
5. 「救急カートの定数点検」で改善報告を保存し、事務局が効果を確認します。受審状況の「改善台帳・事前点検」で全体を確認できます。

## 院内で使う（通常版）

インストール、初期設定、院内サーバーへの配備、バックアップ、更新の手順は **[インストールガイド（docs/INSTALL.md）](docs/INSTALL.md)** を参照してください。

```bash
python app.py --open        # Windows では start.bat。初回は admin のパスワード（12文字以上）を設定
```

既定では `http://127.0.0.1:8878/` で起動し、この PC からのみ接続できます。データはホームフォルダーの `.medeval/medeval.db` に保存されます（`MEDEVAL_DATA` で変更可）。

## ドキュメント

| 資料 | 内容 |
|---|---|
| [docs/INSTALL.md](docs/INSTALL.md) | インストール、初期設定、環境変数、更新、トラブルシューティング |
| [deploy/README.md](deploy/README.md) | 院内サーバー（リバースプロキシ、systemd、CGI）への配備例 |
| [docs/OPERATIONS.md](docs/OPERATIONS.md) | 運用手順（承認方式、当日提示、メール督促、復元、履歴保全） |
| [docs/EXTENSIONS.md](docs/EXTENSIONS.md) | 期中確認・審査支援・運用管理などの拡張機能（F31〜F46） |
| [docs/API.md](docs/API.md) | 根拠資料リンクの受信 API と CSV 変換ツール |
| [docs/SPEC.md](docs/SPEC.md) | 目的と要件（F01〜F30） |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | 実装構造、DB、権限、状態遷移 |
| [docs/ACCEPTANCE.md](docs/ACCEPTANCE.md) | 受入試験票、負荷・制約 |
| [CHANGELOG.md](CHANGELOG.md) | 変更履歴 |
| [SECURITY.md](SECURITY.md) | 脆弱性の報告方法とセキュリティ上の前提 |

## 開発に参加する

不具合報告・提案・プルリクエストを歓迎します。[CONTRIBUTING.md](CONTRIBUTING.md) をお読みください。デュアルライセンスを維持するため、プルリクエストには [CLA](CLA.md) への同意をお願いしています。

```bash
python -m pip install -r requirements-dev.txt   # テスト用（WebTest など）
python -m unittest -v
```

## ライセンス

MedEval Manager は **デュアルライセンス** です。

- **[GNU AGPL v3.0 以降](LICENSE)**（無償）: 改変版をネットワーク越しに提供する場合は、利用者にソースコードを提供する必要があります。
- **商用ライセンス**（有償）: ソースコードの公開を条件とせずに利用できます。

詳しくは [LICENSING.md](LICENSING.md) を参照してください。同梱ライブラリ（`vendor/`）は各ライセンスに従います（[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)）。

Copyright (C) 2026 門王（MONOU / <https://monou.jp>）

---

## English summary

MedEval Manager helps Japanese hospitals prepare for accreditation surveys: per-item department assignments, evidence links/attachments, self-assessment, coordinator review, improvement tracking, and a restricted read-only view for survey day. It runs with Python 3.11+ only (dependencies are vendored), stores data in SQLite, and works offline.

- Online demo: <https://medeval.monou.jp/> — a preview of the screens only, not a production system (attachments, mail, backups etc. are disabled; install it to try every feature). Fictitious data, reset daily, anyone can edit — do not enter real information.
- Try it locally: `python3 app.py --demo --direct --open` (Windows: double-click `demo.bat`) and open <http://127.0.0.1:8891/admin/>. Demo data is fictitious and temporary.
- Install for real use: see [docs/INSTALL.md](docs/INSTALL.md) (Japanese).
- License: AGPL-3.0-or-later, or a commercial license from MONOU (<https://monou.jp>) — see [LICENSING.md](LICENSING.md). Contributions require the [CLA](CLA.md).
- Not affiliated with the Japan Council for Quality Health Care. Do not store patient-identifiable data.
