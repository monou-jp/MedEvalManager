# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 MONOU (https://monou.jp)
"""Build the standalone handover guide. Development-only dependency: Markdown."""
from pathlib import Path
import re
import markdown
ROOT=Path(__file__).resolve().parent.parent
VERSION=re.search(r"^VERSION = '([^']+)'",(ROOT/'app.py').read_text('utf8'),re.M).group(1)
pages=[
 ('extension','追加機能と検証','docs/EXTENSIONS.md'),
 ('start','引き継ぎ','docs/internal/HANDOFF.md'),
 ('install','インストール','docs/INSTALL.md'),
 ('needs','ニーズ調査','docs/internal/RESEARCH.md'),
 ('spec','要件と目的','docs/SPEC.md'),
 ('status','開発経過・残課題','docs/internal/STATUS.md'),
 ('readme','起動・使い方','README.md'),
 ('architecture','設計・DB','docs/ARCHITECTURE.md'),
 ('ops','運用・移行','docs/OPERATIONS.md'),
 ('api','製品連携','docs/API.md'),
 ('acceptance','導入判定・試験','docs/ACCEPTANCE.md'),
 ('agents','AI向け開発規則','AGENTS.md'),
 ('licensing','ライセンス','LICENSING.md')]
# Internal notes (docs/internal/) are not in the public repository; skip when absent.
pages=[p for p in pages if (ROOT/p[2]).is_file()]
style="""
*{box-sizing:border-box}html{scroll-padding-top:23px}body{background:#f0f4f6;color:#213f51;margin:0;font:15px/1.9 'Yu Gothic UI',Meiryo,sans-serif;overflow-wrap:anywhere}header{background:#123146;color:white;padding:42px max(4vw,calc((100vw - 1210px)/2)) 48px;border-bottom:5px solid #21b59c}header strong{font-size:clamp(27px,4vw,46px);line-height:1.35;letter-spacing:-1px}header small{font-size:13px;color:#91e9d9;letter-spacing:2px}header p{margin:10px 0 0;font-size:18px}main{max-width:1260px;margin:30px auto;display:grid;grid-template-columns:205px minmax(0,1fr);gap:25px;padding:0 18px}nav{align-self:start;position:sticky;top:18px}nav a{display:block;border-bottom:1px solid #d5e0e4;text-decoration:none;padding:10px 2px;color:#194357;font-weight:bold}nav span,article>small{color:#008371;font-weight:bold;margin-right:10px;letter-spacing:1px}article{background:white;padding:36px 4.5%;margin-bottom:24px;border-radius:12px;border:1px solid #dce6ea}h1{font-size:26px;line-height:1.4;margin:10px 0 20px}h2{font-size:20px;margin:34px 0 12px;padding-left:12px;border-left:4px solid #0da18d;line-height:1.5}a{color:#007369}a:hover{text-decoration:underline}table{border-collapse:collapse;width:100%;font-size:14px;line-height:1.65}td,th{padding:10px 11px;text-align:left;vertical-align:top;border-bottom:1px solid #dae4ea}th{color:white;background:#204557}tr:nth-child(even){background:#f4f8f9}blockquote{margin:0;background:#e9f8f4;padding:4px 20px;border-radius:8px}pre{background:#142f41;color:white;padding:16px;font:13px/1.6 monospace;white-space:pre-wrap;overflow-wrap:anywhere;border-radius:7px}li{margin-bottom:7px}ul,ol{padding-left:1.5em}
@media(max-width:830px){main{display:block;padding:0 9px}nav{position:static;display:flex;flex-wrap:wrap;gap:11px;margin-bottom:15px}nav a{font-size:13px}article{padding:20px 14px}table{font-size:12px;display:block;overflow:auto}td,th{min-width:80px}h1{font-size:22px}}
@page{size:A4;margin:15mm}
@media print{body{background:white;font-size:10pt}nav{display:none}main{display:block;margin:0;padding:0}header{color:#123146;background:white;padding:12px}article{border:0;padding:10px 0}article+article{break-before:page}h1,h2{break-after:avoid}tr,pre{break-inside:avoid}table{font-size:9pt}th,pre{background:#e6f1f3;color:#18354a}td,th{padding:5px}a{color:#13455a}#needs a[href^=https]::after{content:' (' attr(href) ')';font-size:8pt}}
"""
out=['<!doctype html><html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>MedEval Manager 開発・引き継ぎ資料</title><style>'+style+'</style><header><small>MONOU　 /　 '+VERSION+'</small><br><strong>MedEval Manager</strong><p>病院機能評価の受審準備　開発・引き継ぎ資料</p></header><main><nav>']
for n,(key,name,path) in enumerate(pages,1):
    out.append(f'<a href="#{key}"><span>{n:02}</span>{name}</a>')
out.append('<a href="#tests"><span>'+f'{len(pages)+1:02}'+'</span>試験記録</a></nav><div>')
for n,(key,name,path) in enumerate(pages,1):
    text=(ROOT/path).read_text('utf8')
    if key=='agents':
        text=text.replace('# MedEval Manager 開発者向け','# 次のAI向け開発規則')
    body=markdown.markdown(text,extensions=['tables','fenced_code'])
    for ref,_,filename in pages:
        body=body.replace('href="'+filename+'"','href="#'+ref+'"')
    out.append(f'<article id="{key}"><small>{n:02}　/　{path}</small>{body}</article>')
import html
results=html.escape('\n\n'.join(p.read_text('utf8') for p in (ROOT/'docs/internal/test-results.txt',ROOT/'docs/internal/load-results.txt') if p.is_file()) or 'python -m unittest -v の結果を docs/internal/test-results.txt に保存してください。')
out.append('<article id="tests"><small>'+f'{len(pages)+1:02}'+'　/　TEST RESULTS</small><h1>試験記録</h1><p>メール送信処理はモックに差し替えています。外部には送信していません。</p><pre>'+results+'</pre></article></div></main></html>')
(ROOT/'dist').mkdir(exist_ok=True)
(ROOT/'dist'/f'MedEval_Handoff_{VERSION}.html').write_text('\n'.join(out),'utf8')

