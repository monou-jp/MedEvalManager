# 実装構造とデータの流れ

1.1.0-rc1 の追加要件・設計・運用・確認事項は [拡張機能と検証](EXTENSIONS.md) を優先してください。以下には旧版時点の記録を含みます。

## コードを読む順序

|入口|責務|
|---|---|
|app.py|初期化、共通WSGI処理、認証、事務局設定、受審、評価項目、添付、改善、CLI|
|features.py|追加スキーマ、移行、資料要件、工程表、閲覧専用、ZIP、API|
|reminders.py|通知対象集計、送信予約、SMTP、結果記録|
|bridge.py|CSV列変換と明示的なHTTPS送信。標準ライブラリのみ|
|demo.py|架空の12項目。features.populate が閲覧者・期間・必要資料を補完|
|templates/ と static/（style.css、forms.js、favicon.svg）|自動エスケープされたHTML、レスポンシブ表示、印刷|
|deploy/index.cgi / deploy/public_demo.wsgi|CGI経由の配備と独立した閲覧デモ|
|tests/（test_app.py、test_security.py ほか）|WebTestでのWSGI呼び出し、サブプロセスでのCGI、モック通知|

WSGIの公開対象は app.application。Bottleインスタンス app.app を直接公開すると接続やトランザクションの管理を通らない。features.register は起動中のモジュールを受け取り、同じBottleにルートを追加する。CLI起動時は __main__、WSGIインポート時は app となる。

## 1.0.0-rc1 の構成

最新のDB版は4。app.SCHEMA、features.SCHEMA、workflow.SCHEMA、operations.SCHEMA の順に適用する。schema 4で closed（締め履歴の現状態）、routes（受審・主担当ごとの確認者）、revisions（自己評価の記録）、followup（改善の確認記録）、item_exclusions（可逆な除外）、people_changes（初回変更）を追加。新規に受審関連の更新経路を増やす場合は operations.editable の締め確認と除外条件、項目の権限と競合検出をセットで試験する。

operations.active_rows は一覧・事前点検で共有する。項目の詳細権限は app.allowed を参照。工程表、CSV、ZIP、審査ビュー、通知CLI、APIでも範囲の一貫性を保つ。項目を除外してもDBに残すので番号を使い回さない。状態は旧版の0〜4を維持する。

static/forms.js は外部ライブラリなしで入力忘れ警告、一括選択と印刷を補助する。サーバー側も入力・権限・期限を必ず判定する。integrity.py のファイル検査はファイルの安全性を保証しない。外部保存ログの照合は標準ライブラリによるHMAC-SHA256。署名鍵は環境から取得しDBや資料に保存しない。

## v0.3 追加モジュール

workflow.register が /workflow、/rule、/expiry、/history.csv を追加。teams と owners は項目ごとの協力部署と担当者、policy は受審ごとの確認方式、signoff は提出者・一次・最終のIDを記録する。方式3の一次確認後は state=2 のまま。確認中の改善追加・報告・確認では一次確認をリセットする。変更時は rev と CSRF の両方を検査する対象と、受審単位で変更する対象の違いに注意。

released は開示した資料ID、explanations は理由を表示する項目ID。審査ビュー、添付取得、提示用ZIPの3経路の判定を同時にテストする。期限は expiry、引き継いだ改善の元IDは carried。通常の閲覧者の期限判定はログイン時とアクセスごとに行う。restore.py は稼働DBを更新せず別フォルダで移行を検証する。

## DB関係

|テーブル|関係と役割|
|---|---|
|cycles → items|受審1件に項目多数。受審IDと番号が複合一意。revで同じ項目の編集を競合検出|
|items → docs|URLまたはBLOB。removed=1は通常の取得対象外。解除は物理削除ではない|
|items → requirements|必要資料名と対応するdocs.id。1要件につき資料1件。項目内で名称一意|
|items → planning|開始日。提出期限はitems.due。改善期日はactions.due|
|items → actions|指摘分類、計画、担当、期限、報告、確認状態。効果確認コメントはlogs|
|items → notices|督促は項目単位で既読を共有|
|users → sessions / failures|セッション識別子はハッシュ保存。失敗回数は利用者名ごとに管理|
|users → viewers|当日閲覧者は1アカウント1受審。通常の部署判定より優先|
|users → contacts / sent|通知先、利用者・受審・日ごとの送信状態|
|docs → imports|連携元・文書ID・版・項目の組み合わせで再送を判定|
|logs|操作概要。一般操作や管理操作はiidが空のこともある|

通常DBでは旧版テーブルを app.SCHEMA で定義。追加分は features.SCHEMA と workflow.SCHEMA、PRAGMA user_version は4。移行はトランザクション内でテーブルとインデックスを追加する。新しいDBバージョンを未知のまま開かない。通常版はDBファイルがない状態でWSGIだけを起動すると503を返す。

## 状態と処理単位

- 0 未着手 → 1 作業中 → 2 確認待ち → 4 完了。2から3差戻し、4から3再開も可能。3で修正後は1または2。4に改善を追加すれば1に戻る。
- 自己評価 grade、前回評価 prev、実際の審査結果 result、準備状態 state は別々。完了は採点結果を表さない。
- POSTは原則 BEGIN IMMEDIATE の下で権限・CSRF・revを再確認。HTTPエラーはロールバック、成功とリダイレクトはコミット。APIはCookieを使わず本文16KiB以下・専用Bearer認証。
- 通常利用者は所属部署と主副または協力部署の完全一致で認可。当日閲覧は許可リスト方式。事務局の設定変更とZIP出力には事務局権限が必要。
- 空の通常版は初回起動で管理者作成。公開デモはリクエストごとにSQLiteメモリDBを生成。操作デモはプロセス内ロックで時間切替を直列化する。定期処理はWeb画面のリクエストに依存させずCLIで起動する。
- CGIでURLを追加するときはテンプレートの base を使い、リダイレクトは共通関数を経由する。アプリ直下を想定した固定URLはサブパスで壊れる。

## 大きな変更を行う際の注意

SQLiteは単一書き込み。大量の添付を含むZIPを作成するときは書き込みロックの占有時間と一時領域を測る。多数のアクセスや大きな添付が必要なら出力処理の分離を検討する。APIの同じ文書IDで版を変えた場合は別資料になる。院内文書原本のアクセス権を複製しない。
