# 第三者ソフトウェアの表示 / Third-Party Notices

MedEval Manager は、追加のインストールなしで動作するよう、次のライブラリの Python 実装を `vendor/` に同梱しています。これらは各ライセンスに従い、MedEval 本体のライセンス（AGPL-3.0-or-later / 商用ライセンス）の対象ではありません。ライセンス全文は `vendor/` 内の各ファイルにあります。

| ライブラリ | バージョン | ライセンス | 全文 | 入手元 |
|---|---|---|---|---|
| Bottle | 0.13.5 | MIT | [vendor/bottle-LICENSE.txt](vendor/bottle-LICENSE.txt) | https://bottlepy.org/ |
| Jinja2 | 3.1.6 | BSD-3-Clause | [vendor/jinja2-LICENSE.txt](vendor/jinja2-LICENSE.txt) | https://palletsprojects.com/p/jinja/ |
| MarkupSafe | 3.0.4 | BSD-3-Clause | [vendor/markupsafe-LICENSE.txt](vendor/markupsafe-LICENSE.txt) | https://palletsprojects.com/p/markupsafe/ |
| Waitress | 3.0.2 | ZPL-2.1 | [vendor/waitress-LICENSE.txt](vendor/waitress-LICENSE.txt) | https://github.com/Pylons/waitress |

MarkupSafe は C 拡張（`_speedups`）を除いた純 Python 実装のみを同梱しています。

## 開発時のみ使用するもの（同梱していません）

`requirements-dev.txt` で導入します。配布物には含まれません。

| ライブラリ | ライセンス | 用途 |
|---|---|---|
| WebTest | MIT | WSGI のテスト |
| beautifulsoup4 | MIT | テストと画面見本の生成 |
| Markdown | BSD-3-Clause | 引き継ぎ資料（HTML）の生成 |

## vendor を更新するとき

1. 新しいバージョンの純 Python 実装を `vendor/` に置き換える
2. ライセンスファイルを差し替え、この表のバージョンを更新する
3. `python -m unittest -v` と `python tools/acceptance.py` で確認する
