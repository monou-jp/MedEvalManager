# ライセンスについて / Licensing

MedEval Manager は **デュアルライセンス** で提供しています。

| 提供形態 | 条件 | 向いている用途 |
|---|---|---|
| **GNU Affero General Public License v3.0 以降（AGPL-3.0-or-later）** | 無償。改変版をネットワーク越しに利用させる場合も含め、AGPL の条件（ソースコードの提供など）に従う | 院内での利用、自院向けの改変、改変内容を公開できる事業者・研究者 |
| **商用ライセンス（有償・個別契約）** | AGPL のソースコード開示義務を負わずに利用・改変・組込みができる | 改変部分を非公開のままクラウド提供したい、自社の非公開製品に組み込みたい場合など |

全文は [LICENSE](LICENSE)（AGPL-3.0）を参照してください。各ソースファイルには `SPDX-License-Identifier: AGPL-3.0-or-later` を記載しています。

## AGPL で利用する場合の注意

- 改変しないまま院内で利用する場合も、AGPL の条件の範囲で自由に使えます。
- **改変した MedEval をネットワーク越しに利用者へ提供する場合**（院内LANやクラウドで他の職員に使わせる場合を含む）、AGPL 第13条により、その利用者に対応するソースコードを入手できるようにする必要があります。
  - 画面下部の「ソースコード」リンクは、既定でこのリポジトリ（`https://github.com/monou-jp/MedEvalManager`）を指します。改変版を運用する場合は、環境変数 `MEDEVAL_SOURCE_URL` に改変後のソースコードの公開先を設定してください。
- 再配布時は LICENSE、本ファイル、[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) と各ライセンス表示を維持してください。
- AGPL には無保証条項があります（第15条・第16条）。

## 商用ライセンス

AGPL の条件に従うことが難しい場合は、門王（MONOU、<https://monou.jp>）から有償の商用ライセンスを受けることができます。商用ライセンスではソースコードの公開を条件としません。範囲、価格、サポートの有無は個別契約で定めます。

- 問い合わせ先: 門王のウェブサイト <https://monou.jp> からお問い合わせください。
- 公開 Issue には契約条件や院内情報を書かないでください。

## 第三者のソフトウェア

`vendor/` には実行時に必要な第三者のライブラリ（Bottle、Jinja2、MarkupSafe、Waitress）を同梱しています。これらは各ライブラリのライセンス（MIT、BSD-3-Clause、ZPL-2.1）に従い、MedEval のデュアルライセンスの対象ではありません。詳細は [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) を参照してください。

## 貢献（プルリクエスト）について

デュアルライセンスを維持するため、プルリクエストを受け入れる前に [コントリビューター・ライセンス契約（CLA）](CLA.md) への同意をお願いしています。CLA では、著作権は貢献者に残したまま、門王が貢献物を AGPL および商用ライセンスの双方で配布できる許諾をいただきます。手順は [CONTRIBUTING.md](CONTRIBUTING.md) を参照してください。

## 名称・商標

「MedEval Manager」および「門王 / MONOU」の名称・ロゴはライセンスの対象外です。改変版を配布・提供する場合は、公式版と誤認されない名称を使用してください。

「病院機能評価」は公益財団法人日本医療機能評価機構の事業名です。本ソフトウェアは同機構と関係がなく、同機構による承認・推奨を受けたものではありません。公式の評価項目や解説集は含みません。

---

## English summary

MedEval Manager is dual-licensed:

1. **AGPL-3.0-or-later** — free of charge. If you modify MedEval and let users interact with it over a network, you must offer them the corresponding source code (AGPL section 13). Set `MEDEVAL_SOURCE_URL` so that the "source code" link in the footer points to your modified source.
2. **Commercial license** — a paid license from MONOU that does not require you to publish your source code. Contact: <https://monou.jp>.

Bundled third-party libraries in `vendor/` remain under their own licenses (see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)). Contributions require agreement to the [CLA](CLA.md) so that MONOU can distribute them under both licenses. The project names and logos are not licensed under the AGPL. This software is not affiliated with or endorsed by the Japan Council for Quality Health Care (JQHC).
