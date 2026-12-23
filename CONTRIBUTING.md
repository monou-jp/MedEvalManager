# 貢献ガイド / Contributing

MedEval Manager への関心をありがとうございます。不具合報告、改善提案、ドキュメントの修正、プルリクエストを歓迎します。

## はじめに必ずお読みください

- **患者情報・個人情報・院内の実データを Issue やプルリクエストに含めないでください。** 再現手順は架空のデータ（`python app.py --demo --direct --open` の体験版データなど）で記載してください。スクリーンショットも同様です。
- **脆弱性は公開 Issue に書かず**、[SECURITY.md](SECURITY.md) の手順で非公開に報告してください。
- 本プロジェクトは AGPL-3.0-or-later と商用ライセンスのデュアルライセンスです（[LICENSING.md](LICENSING.md)）。プルリクエストの取込みには **[CLA](CLA.md) への同意が必要** です。

## CLA（コントリビューター・ライセンス契約）

デュアルライセンスを維持するため、貢献物を門王（MONOU）が AGPL と商用ライセンスの両方で配布できるよう、[CLA](CLA.md) への同意をお願いしています。著作権は貢献者に残ります。

同意の方法（どちらか）:

1. プルリクエストのテンプレートにある「CLA に同意します」にチェックを入れる。
2. プルリクエストに次の文をコメントする。
   > I have read the CLA Document and I hereby sign the CLA.

一度同意すると、その後の貢献にも適用されます。同意のないプルリクエストはマージできません。勤務先の業務として貢献する場合は、事前に勤務先の許可を確認してください。

## 開発環境

必要なもの: Python 3.11 以上（CPython）。実行時の依存ライブラリは `vendor/` に同梱しているため、アプリの起動に pip は不要です。テストには WebTest と beautifulsoup4 を使います。

```bash
git clone https://github.com/monou-jp/MedEvalManager.git
cd MedEvalManager
python -m venv .venv
# Windows: .venv\Scripts\activate   macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m unittest -v
```

体験版の起動: `python app.py --demo --direct --open`（一時DB、127.0.0.1 のみ）

## 変更時の約束

実装の構造は [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) にあります。主な約束は次のとおりです。

- 画面は日本語、日時は JST。変更系の操作は POST と CSRF トークンで行い、担当部署・閲覧専用・事務局の権限はサーバー側で判定する。
- SQL は必ずパラメータ化する。添付の保存に利用者が入力したパスを使わない。
- DB を変更する場合は `features.migrate` のバージョンを進め、旧版からのデータ保持と繰り返し起動をテストする。`restore.validate` の許可バージョンと必須テーブルも更新する。
- 外部ライブラリの追加は慎重に。追加する場合は `vendor/` に同梱し、[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) とライセンス表示を更新する。CDN は使わない。
- テストで SMTP や外部 API に実送信しない。
- UI を変更した場合は、実ブラウザでの確認と自動のフォーム試験を区別してプルリクエストに記載する。
- 利用者に見える変更は [CHANGELOG.md](CHANGELOG.md) と関係するドキュメントを更新する。

## プルリクエストの流れ

1. 大きな変更は先に Issue で方針を相談してください。
2. `main` からブランチを作成し、変更とテストを追加します。
3. `python -m unittest -v` がすべて成功することを確認します。
4. テンプレートの項目（CLA 同意を含む）を記入してプルリクエストを作成します。

## ファイル配置

```
app.py, features.py, ...  アプリ本体（Python モジュール）
templates/                Jinja2 テンプレート
static/                   CSS・JavaScript・アイコン
vendor/                   同梱の第三者ライブラリ
tests/                    自動テスト（python -m unittest）
tools/                    開発用スクリプト（負荷試験、画面見本・資料の生成）
deploy/                   CGI / WSGI の入口と配備例
scripts/                  Windows 用の補助バッチ
docs/                     利用者・運用者・開発者向け資料
examples/                 連携用のサンプル
```

---

## English

Thank you for contributing! Please **never include patient data, personal data or real hospital data** in issues or pull requests; use the demo data instead. Report vulnerabilities privately as described in [SECURITY.md](SECURITY.md).

Because MedEval Manager is dual-licensed (AGPL-3.0-or-later and a commercial license), **all contributors must agree to the [CLA](CLA.md)** before a pull request can be merged — tick the CLA box in the pull request template or comment "I have read the CLA Document and I hereby sign the CLA." You keep the copyright in your work.

Development: Python 3.11+, `pip install -r requirements-dev.txt`, then `python -m unittest -v`. Coding rules: parameterized SQL, POST + CSRF for state changes, server-side authorization, migrations via `features.migrate` (details above in Japanese and in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)).
