# インストールガイド

MedEval Manager を入手して体験し、院内で使い始めるまでの手順です。運用の詳細は [OPERATIONS.md](OPERATIONS.md)、サーバー配備の例は [deploy/README.md](../deploy/README.md) を参照してください。

## 1. 動作環境

| 項目 | 要件 |
|---|---|
| Python | 3.11 以上の CPython（Windows / macOS / Linux）。自動テストは Windows の Python 3.13〜3.15 で実施。GitHub Actions では Ubuntu / Windows の 3.11〜3.13 で実行 |
| 追加パッケージ | 不要（Bottle、Jinja2、MarkupSafe、Waitress を `vendor/` に同梱） |
| レンタルサーバー | 公開デモ（入力できる `deploy/index.py`、または閲覧専用）に限り CGI で動作。実データの運用には使わない。Python 3.7 / 3.8 のサーバーでは `vendor/` の MarkupSafe を 2.1.5 に差し替える（[OPERATIONS.md](OPERATIONS.md#レンタルサーバーcgiで閲覧専用の公開デモを動かす)） |
| ブラウザー | 最新の Microsoft Edge、Google Chrome、Firefox、Safari（JavaScript が無効でも主要な操作は可能） |
| ディスク | アプリ約 2MB ＋ DB（添付を含む）。添付は 1 件 8MiB まで |
| ネットワーク | 不要（インターネット接続なしで動作）。メール督促や連携 API を使う場合のみ設定 |

## 2. 入手

```bash
git clone https://github.com/monou-jp/MedEvalManager.git
cd MedEvalManager
```

Git を使わない場合は、GitHub の **Code → Download ZIP** でダウンロードし、**すべて展開** してから使ってください（ZIP の中のまま実行しないでください）。

> Windows で `python` と入力して Microsoft Store が開く場合は、python.org から Python を導入し、「設定 → アプリ → アプリ実行エイリアス」で python.exe / python3.exe のエイリアスをオフにしてください。`py` ランチャーでも起動できます（バッチは自動で `py -3` を試します）。

## 3. 体験版で試す

| 起動方法 | URL | 内容 |
|---|---|---|
| `demo.bat`（Windows）<br>`python3 app.py --demo --direct --open` | http://127.0.0.1:8891/admin/ | ログイン不要。上部のリンクで事務局・看護部・薬剤部・審査閲覧・模擬審査を切替 |
| `python3 app.py --demo --open` | http://127.0.0.1:8879/ | ログイン画面あり。利用者 `admin` / `nurse` / `review`、パスワード `demo-local-only` |
| `scripts\public_preview.bat`<br>`python3 app.py --public-demo --open` | http://127.0.0.1:8880/ | 閲覧専用。要求ごとに架空データを作り直す |

- 体験版のデータは一時フォルダーに作られ、終了すると消えます。60分ごと（`MEDEVAL_DEMO_MINUTES` で変更可）に初期状態へ戻ります。
- 体験版は 127.0.0.1 でのみ待ち受け、ネットワークには公開できません。**実際の院内情報は入力しないでください。**
- 終了はコンソールで `Ctrl+C`。
- レンタルサーバーなどに **誰でも入力できる公開デモ** を置く場合は `deploy/index.py`（CGI）を使います（[OPERATIONS.md](OPERATIONS.md#レンタルサーバーcgiで入力できる公開デモを動かすindexpy)）。

## 4. 通常版の初期設定

### 4.1 起動と管理者パスワード

```bash
python app.py --open      # Windows は start.bat でも可
```

初回だけ `admin` のパスワード（12〜256文字）を2回入力します。入力中の文字は表示されません。ブラウザーで http://127.0.0.1:8878/ を開き、`admin` でログインします。

既定では **この PC からのみ** 接続できます。複数の職員で使う場合は「5. 院内サーバーで使う」を参照してください。

### 4.2 データの保存先

| 内容 | 既定の場所 |
|---|---|
| DB（添付を含む） | `~/.medeval/medeval.db`（Windows: `C:\Users\<ユーザー>\.medeval\medeval.db`） |
| 手動・自動バックアップ | 同じフォルダーの `backup-*.db`、`snapshots/` |

保存先を変えるには、起動前に環境変数 `MEDEVAL_DATA` に **アプリとは別の** ローカルフォルダーの絶対パスを設定します。共有ドライブや Web 公開フォルダーには置かないでください。

```bat
rem Windows (コマンドプロンプト)
set MEDEVAL_DATA=D:\medeval-data
python app.py --open
```

```bash
# macOS / Linux
MEDEVAL_DATA=/srv/medeval-data python3 app.py --open
```

### 4.3 最初の設定

1. **事務局設定 → 受審を登録**: 受審名、機能種別、評価版、訪問予定日を登録します。
2. **事務局設定 → 利用者と担当部署**: 職員ごとに利用者を作成します。部署名は評価項目の主担当・副担当・協力部署と **完全一致** させてください（表記ゆれに注意）。「初回変更」にチェックすると、初回ログイン時にパスワード変更を求めます。
3. **受審状況 → 評価項目を登録 / CSV取り込み**: 「CSVひな形」をダウンロードし、UTF-8 の CSV（見出し `番号,項目名,主担当,副担当,提出期限,前回評価`）で一括登録します。「検査のみ」で内容を確認してから登録できます。1回 2,000 件まで。
4. 必要に応じて **事務局設定 → 承認方式**、**受審の管理 → 部署別承認者**、**運用管理 → 二要素認証** を設定します。

評価項目は各施設で利用できる資料から登録してください。本ソフトウェアには公式の評価項目は含まれていません。

### 4.4 環境の確認

```bash
python doctor.py          # Windows は scripts\check.bat でも可
```

Python のバージョン、テンプレート、DB の版、空き容量、未設定の項目を表示します（外部への接続は行いません）。

## 5. 院内サーバーで使う

複数の職員がネットワーク越しに使う場合は、**HTTPS を終端するリバースプロキシ** の背後で動かしてください。設定例は [deploy/README.md](../deploy/README.md) にあります。

最低限必要な設定:

1. 専用の OS ユーザーで、アプリとデータを別フォルダーに置く（データフォルダーはそのユーザーだけが読み書きできる権限に）
2. 一度だけ対話的に `python app.py` を実行して管理者パスワードを設定し、停止する
3. 次の環境変数を設定して起動する

   ```bash
   MEDEVAL_DATA=/var/lib/medeval
   MEDEVAL_HTTPS=1                               # Cookie の Secure 属性と HSTS
   MEDEVAL_ALLOWED_HOSTS=medeval.example.local   # プロキシから届く Host 名
   python3 app.py --port 8878                    # 127.0.0.1:8878 で待受
   ```

4. リバースプロキシで HTTPS、アップロード上限（11MB 以上）、`/login` のレート制限を設定する
5. バックアップ（`python maintenance.py --backup`）を定期実行し、別媒体に保管する

> **`MEDEVAL_ALLOWED_HOSTS` を設定しないと、プロキシ経由のアクセスは `400 Host not allowed` になります。** `python app.py` で起動した場合、未設定なら `127.0.0.1` / `localhost` だけを許可します（DNS リバインディング対策）。

Apache の CGI で動かす方法は [OPERATIONS.md の「Apache CGIの最小構成例」](OPERATIONS.md#apache-cgiの最小構成例) を参照してください（入口は `deploy/index.cgi`）。

## 6. 環境変数

| 変数 | 既定値 | 説明 |
|---|---|---|
| `MEDEVAL_DATA` | `~/.medeval` | DB とバックアップの保存先（アプリの外の絶対パス） |
| `MEDEVAL_HTTPS` | なし | `1` で Cookie に Secure を付け、HSTS を送信。HTTPS で公開する場合は必須 |
| `MEDEVAL_ALLOWED_HOSTS` | なし（ローカル起動時は 127.0.0.1 / localhost） | 受け付ける Host ヘッダー（カンマ区切り。例 `medeval.example.local,medeval.example.local:8443`） |
| `MEDEVAL_SOURCE_URL` | このリポジトリ | 画面下部「ソースコード」のリンク先。**改変版を運用する場合は改変後のソースの公開先を設定**（AGPL 第13条） |
| `MEDEVAL_DEMO_MINUTES` | `60` | 体験版を初期化する間隔（分） |
| `MEDEVAL_PUBLIC_DEMO` | なし | `1` で閲覧専用の公開デモ（WSGI / CGI 用。実 DB に接続しない） |
| `MEDEVAL_SSO` | なし | `1` かつ HTTPS で、Web サーバーが設定した `REMOTE_USER` によるログインを許可 |
| `MEDEVAL_URL` | なし | メール本文・連携ツールで使う院内の HTTPS ベース URL |
| `MEDEVAL_SMTP_HOST` / `_PORT` / `_MODE` / `_USER` / `_PASSWORD`、`MEDEVAL_FROM`、`MEDEVAL_DAYS` | — | メール督促（[OPERATIONS.md](OPERATIONS.md#メール自動督促)） |
| `MEDEVAL_API_KEY` / `MEDEVAL_API_DEPT` / `MEDEVAL_API_HOSTS` | — | 根拠資料の受信 API（[API.md](API.md)） |
| `MEDEVAL_AUDIT_KEY` | — | 履歴出力（`--archive`）の HMAC 鍵（32バイト以上） |
| `MEDEVAL_CLAMSCAN` | — | 添付を検査する `clamscan` 等の絶対パス |
| `MEDEVAL_LINK_HOSTS` | — | `maintenance.py --links` でリンク確認するホスト |
| `MEDEVAL_OLLAMA_MODEL` | — | 同一 PC の Ollama（127.0.0.1:11434）による下書き機能のモデル名 |
| `MEDEVAL_ROOT` | — | CGI の入口からアプリ本体を探すためのパス |
| `MEDEVAL_DEMO_DATA` | `index.py` と同じフォルダーの `demo-data` | 公開デモ（`deploy/index.py`）のデータ置き場 |
| `MEDEVAL_DEMO_MAX_MB` | `30` | 公開デモで1日に許す DB の大きさ（MB）。超えると翌日まで保存できない |

秘密値（API 鍵、SMTP パスワード、HMAC 鍵）はコマンドライン引数や公開フォルダーの設定ファイルに書かず、サービスの環境設定で渡してください。

## 7. コマンド一覧

```text
python app.py [--open] [--port N] [--host ADDR]   通常版
python app.py --demo --direct --open              体験版（ログイン不要）
python app.py --backup                            バックアップを作成（DB と同じフォルダー）
python app.py --reset-password                    利用者のパスワードを再設定（事務局アカウントもこちら）
python app.py --reset-otp                         利用者の二要素認証を解除（認証アプリ紛失時）
python app.py --remind [--send]                   督促メールの対象表示（--send で送信）
python app.py --archive DIR                       操作履歴を JSON Lines で出力
python app.py --version / --help
python restore.py BACKUP.db [--to NEW_DIR]        バックアップの検証・別フォルダーへの復元
python maintenance.py --backup [--links]          定期バックアップ・資料期限とリンクの点検
python doctor.py                                  環境の確認
python bridge.py CSV MAPPING.json [--send]        外部台帳から API 形式へ変換（examples/ 参照）
```

## 8. バックアップと復元

- `python app.py --backup`（Windows は `scripts\backup.bat`）で日時付きのコピーを作ります。セッション情報は除かれます。**別の媒体に保管してください。**
- 復元の試験は `python restore.py <バックアップ>` で行います（一時フォルダーで検証して破棄）。
- 実際に戻すときは、アプリを停止し、現在の `medeval.db` を退避してから、バックアップのコピーを `medeval.db` として置き、起動後に件数と添付を確認します。手順の詳細は [OPERATIONS.md](OPERATIONS.md#復元を試す) を参照してください。

## 9. 更新

1. アプリを停止し、`python app.py --backup` でバックアップを取って別媒体に保管します。
2. 新しい版を **別のフォルダー** に展開する（または `git pull`）。データは `MEDEVAL_DATA` にあるため、アプリのフォルダーを置き換えても失われません。
3. [CHANGELOG.md](../CHANGELOG.md) の「互換性に注意」を確認します。
4. 起動します。DB の版が古い場合は最初のアクセスで自動的に移行し、移行前のコピーを `snapshots/` に保存します。
5. 戻す場合は、新しい版を停止し、旧版のアプリと更新前のバックアップを組み合わせて使います（移行後の DB は旧版では開けません）。

## 10. アンインストール

アプリのフォルダーを削除します。データも削除する場合は `MEDEVAL_DATA`（既定 `~/.medeval`）を、必要なバックアップを取ったうえで削除してください。

## 11. トラブルシューティング

| 症状 | 対処 |
|---|---|
| `python` が見つからない / Microsoft Store が開く | python.org から導入し、PATH を通すか `py -3 app.py` で起動。アプリ実行エイリアスをオフにする |
| ログイン時に「ログイン画面の有効期限が切れた」と表示される | ブラウザーの Cookie が無効になっていないか確認し、ログイン画面を開き直す。プライベートブラウズや Cookie を消す拡張機能の影響も確認 |
| `400 Host not allowed` | アドレスバーの URL を `http://127.0.0.1:<ポート>/` にする。プロキシ経由の場合は `MEDEVAL_ALLOWED_HOSTS` にホスト名を設定 |
| `Run app.py to initialize MedEval first.`（503） | DB が未作成。対話的に `python app.py` を実行して管理者パスワードを設定する。`MEDEVAL_DATA` の指定も確認 |
| ポートが使用中（`OSError` / `address already in use`） | 既に起動していないか確認。`--port 8890` などで別のポートを指定 |
| `Local single-user server` と表示される | Waitress を起動できず、標準ライブラリのサーバーで起動した状態。単独での試用には問題ないが、院内配備では原因を確認 |
| 一般利用者に項目が表示されない | 利用者の部署名と、項目の主担当・副担当・協力部署が完全一致しているか確認 |
| 添付を登録できない | 8MiB 以下、対応形式（PDF、Office、PNG、JPEG、CSV、TXT）、マクロや暗号化がないことを確認 |
| パスワードを忘れた | 部署担当・審査閲覧は、事務局が「事務局設定 → 利用者と担当部署 → 認証の再設定」で仮パスワードを発行。事務局アカウントは DB にアクセスできる管理者が `python app.py --reset-password` を実行 |
| 認証アプリ（二要素認証）を紛失した | 部署担当は事務局が同じ画面で「二要素認証を解除」。事務局アカウントは `python app.py --reset-otp` |

解決しない場合は、患者情報や院内データを含めずに [Issue](https://github.com/monou-jp/MedEvalManager/issues) で報告してください。脆弱性は [SECURITY.md](../SECURITY.md) の手順で報告してください。
