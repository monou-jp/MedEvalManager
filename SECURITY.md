# セキュリティポリシー / Security Policy

## 脆弱性の報告

**公開 Issue には書かないでください。** GitHub の非公開報告機能を使ってください。

1. リポジトリの **Security** タブ → **Report a vulnerability** を開く
   （直接リンク: <https://github.com/monou-jp/MedEvalManager/security/advisories/new>）
2. 影響、再現手順（体験版データで）、想定される対策を記載する

- 患者情報・院内の実データ・実際の認証情報は報告に含めないでください。
- 受領の連絡は原則として 7 日以内に行います（努力目標であり、保証ではありません）。
- 修正版の公開までは詳細の公表を控えてください。公表時期はご相談のうえ決めます。

## 対象バージョン

| バージョン | 修正の提供 |
|---|---|
| 最新のリリース（`main`） | ✅ |
| それ以前 | ❌（最新版への更新をお願いします） |

## 設計上の前提と利用者の責任

MedEval Manager は、病院内で受審準備の資料と進捗を管理する小規模な Web アプリです。**患者を特定できる情報を登録しない運用** を前提にしています。導入時は [docs/INSTALL.md](docs/INSTALL.md) と [docs/OPERATIONS.md](docs/OPERATIONS.md) に従ってください。

アプリが行う対策:

- パスワードは PBKDF2-SHA256（60万回）で保存。セッション ID はハッシュ化して DB に保存し、Cookie は HttpOnly / SameSite。`MEDEVAL_HTTPS=1` で Secure 属性と HSTS を付与
- 変更系はすべて POST + CSRF トークン。部署・閲覧専用・事務局の権限をサーバー側で判定
- ログイン失敗の利用者名ごとの制限（5分間に8回）、無操作タイムアウト、任意の TOTP 二要素認証
- 事務局による仮パスワード発行・二要素認証の解除は、操作者本人のパスワード再入力が必要で、事務局アカウントは対象外（サーバー側の CLI のみ）。すべて操作履歴に記録
- Cookie はアプリのパス（CGI の場合は `index.cgi` まで）に限定。CGI でデータフォルダーが `DOCUMENT_ROOT` の内側にある場合は起動を拒否
- Jinja2 の自動エスケープ、Content-Security-Policy、X-Frame-Options、nosniff、Referrer-Policy
- SQL のパラメータ化。添付は DB に保存し、ファイルシステムのパスに利用者入力を使わない
- 添付の拡張子・形式・Office 内部構造（マクロ等）の検査。任意で ClamAV 連携（`MEDEVAL_CLAMSCAN`）
- CSV 出力の数式インジェクション対策
- Host ヘッダーの許可リスト（`MEDEVAL_ALLOWED_HOSTS`。ローカル起動時は自動で 127.0.0.1 / localhost のみ）

アプリが **行わない** こと（運用側で対策してください）:

- DB・添付の暗号化（OS のディスク暗号化とアクセス権で保護してください）
- ウイルス対策そのもの（形式検査は代替になりません）
- IP アドレス単位のレート制限、WAF、TLS 終端（リバースプロキシで設定してください）
- 操作ログの改ざん防止（`--archive` と `MEDEVAL_AUDIT_KEY` による出力後の照合のみ）

体験版（`--demo`、`--demo --direct`）は固定の認証情報またはログインなしで動作します。**ネットワークに公開せず、実データを入力しないでください。** 外部公開用には閲覧専用の公開デモ（`MEDEVAL_PUBLIC_DEMO=1`）を別プロセス・別ホストで使用してください。

---

## English

Please report vulnerabilities privately via GitHub's **Security → Report a vulnerability** (<https://github.com/monou-jp/MedEvalManager/security/advisories/new>), not through public issues. Do not include patient data or real credentials. Only the latest release receives fixes. MedEval is designed for intranet use without patient-identifiable data; operators are responsible for TLS termination, disk encryption, malware scanning, IP-based rate limiting and keeping demo modes off the network.
