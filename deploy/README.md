# 配備例

院内サーバーで MedEval Manager を複数の職員に提供するための設定例です。**そのまま使わず、院内のネットワーク・証明書・権限の方針に合わせて調整してください。** 手順全体は [docs/INSTALL.md](../docs/INSTALL.md) を参照してください。

| ファイル | 用途 |
|---|---|
| [medeval.service.example](medeval.service.example) | Linux の systemd でアプリを常駐させる例 |
| [nginx.conf.example](nginx.conf.example) | nginx で HTTPS を終端し、127.0.0.1 のアプリへ転送する例 |
| [index.cgi](index.cgi) | Apache 等の CGI 用の入口（[OPERATIONS.md](../docs/OPERATIONS.md#apache-cgiの最小構成例)） |
| [index.py](index.py) | レンタルサーバー向けの **入力できる公開デモ**（架空データを自動作成し毎日初期化。立場を切替可能。[OPERATIONS.md](../docs/OPERATIONS.md#レンタルサーバーcgiで入力できる公開デモを動かすindexpy)） |
| [demo.htaccess](demo.htaccess) | 上記をフォルダーの URL で開くための `.htaccess` 例 |
| [public_demo.cgi](public_demo.cgi) | レンタルサーバー向けの閲覧専用公開デモ（SetEnv 不要。[OPERATIONS.md](../docs/OPERATIONS.md#レンタルサーバーcgiで閲覧専用の公開デモを動かす)） |
| [public_demo.wsgi](public_demo.wsgi) | 閲覧専用の公開デモ用 WSGI 入口（実 DB に接続しない） |

## 構成

```
ブラウザー ──HTTPS──> nginx / Apache（TLS 終端・レート制限・上限設定）
                         └─HTTP──> 127.0.0.1:8878  python app.py（Waitress）
                                                    └─ MEDEVAL_DATA/medeval.db
```

- アプリは常に 127.0.0.1 で待ち受け、外部からはリバースプロキシ経由でのみ接続させます。
- `MEDEVAL_ALLOWED_HOSTS` にプロキシから届く Host 名を設定します（未設定だと 400）。
- `MEDEVAL_HTTPS=1` を設定します（Cookie の Secure 属性と HSTS）。
- SQLite を使うため、アプリのプロセスは 1 つにしてください（Waitress が内部でスレッドを使います）。

## Linux（systemd + nginx）の手順例

```bash
# 1. 専用ユーザーと配置
sudo useradd --system --home /var/lib/medeval --shell /usr/sbin/nologin medeval
sudo git clone https://github.com/monou-jp/MedEvalManager.git /opt/medeval
sudo install -d -o medeval -g medeval -m 700 /var/lib/medeval

# 2. 初期化（管理者パスワードを対話で設定）
sudo -u medeval env MEDEVAL_DATA=/var/lib/medeval python3 /opt/medeval/app.py
#   パスワードを2回入力し、"http://127.0.0.1:8878/" と表示されたら Ctrl+C で停止

# 3. サービス登録
sudo cp /opt/medeval/deploy/medeval.service.example /etc/systemd/system/medeval.service
sudoedit /etc/systemd/system/medeval.service      # ホスト名などを編集
sudo systemctl daemon-reload
sudo systemctl enable --now medeval

# 4. nginx
sudo cp /opt/medeval/deploy/nginx.conf.example /etc/nginx/conf.d/medeval.conf
sudoedit /etc/nginx/conf.d/medeval.conf           # server_name と証明書を編集
sudo nginx -t && sudo systemctl reload nginx

# 5. 定期バックアップ（毎日 2:30。保持世代は運用管理画面で設定）
echo '30 2 * * * medeval MEDEVAL_DATA=/var/lib/medeval /usr/bin/python3 /opt/medeval/maintenance.py --backup' | sudo tee /etc/cron.d/medeval
```

確認: `sudo -u medeval env MEDEVAL_DATA=/var/lib/medeval MEDEVAL_HTTPS=1 MEDEVAL_ALLOWED_HOSTS=medeval.example.local python3 /opt/medeval/doctor.py`

## Windows Server の場合

- `start.bat` は対話的な初期化と単独利用向けです。常駐させる場合は、初期化後にタスク スケジューラ（「コンピューターの起動時」、専用ユーザー、「ユーザーがログオンしているかどうかにかかわらず実行」）で `python.exe C:\medeval\app\app.py --port 8878` を登録し、環境変数 `MEDEVAL_DATA`、`MEDEVAL_HTTPS`、`MEDEVAL_ALLOWED_HOSTS` をシステムまたはそのユーザーに設定します。
- HTTPS の終端には IIS（URL Rewrite + Application Request Routing）などのリバースプロキシを使い、Host ヘッダーを保持して `http://127.0.0.1:8878/` に転送します。
- データフォルダーは専用ユーザーと管理者だけがアクセスできるよう NTFS の権限を設定し、BitLocker 等で暗号化してください。

## 他の WSGI サーバーで動かす場合

WSGI のエントリは `app:application` です（`app.app` ではありません）。事前に `python app.py` で DB を初期化してください。WSGI として読み込む場合は、`MEDEVAL_ALLOWED_HOSTS` が未設定だと Host を検査しないため、必ず設定してください。SQLite のため、ワーカープロセスは 1 つにしてください。
