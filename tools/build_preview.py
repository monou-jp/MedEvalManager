# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 MONOU (https://monou.jp)
"""Produce a self-contained HTML tour from synthetic data without using any local DB."""
from pathlib import Path
from contextlib import closing
import os
import tempfile
from bs4 import BeautifulSoup
import webtest

root=Path(__file__).resolve().parent.parent
import sys
sys.path.insert(0,str(root))
with tempfile.TemporaryDirectory() as tmp:
    os.environ['MEDEVAL_DATA']=tmp
    os.environ.pop('MEDEVAL_PUBLIC_DEMO',None)
    os.environ.pop('MEDEVAL_HTTPS',None)
    import app
    import features
    if app.DATA!=Path(tmp).resolve() or app.PUBLIC:
        raise RuntimeError('Start a dedicated process for the simulated data')
    app.initialize('demo-local-only')
    with closing(app.connect()) as db,db:
        features.populate(db,app.now().date())
        db.execute("INSERT INTO owners VALUES(5,2)")
        db.execute("UPDATE items SET reason='看護部・外来の合同研修で手順を再確認。来月の巡視で実施状況を点検予定。',grade='B' WHERE id=5")
    session=webtest.TestApp(app.application)
    f=session.get('/login').form
    f['name']='admin'
    f['pw']='demo-local-only'
    f.submit().follow()
    with closing(app.connect()) as db,db:
        import json
        for n in db.execute('SELECT id FROM items WHERE cid=1').fetchall():
            db.execute("INSERT INTO notes5(cid,iid,kind,data,author,at) VALUES(1,?,'tree',?,'事務局',?)",(n[0],json.dumps({'領域':['組織運営','安全管理','診療支援','人材育成'][n[0]%4]}),app.stamp()))
        db.execute("INSERT INTO notes5(cid,kind,data,author,at) VALUES(1,'cert',?,'事務局',?)",(json.dumps({'認定開始日':'2025-04-01','有効期限':'2030-03-31','提出期限':'2027-04-30'}),app.stamp()))
    views=[
        ('/hub/1','期中確認','記載漏れ、準備課題、領域別進捗を確認します。'),
        ('/hub/1?i=5','項目支援','評価の要素、相談、資料期限、審査対応を記録します。'),
        ('/control','運用管理','事務局がバックアップや認証を管理します。'),
        ('/','受審状況','部署別の完了率と遅れている項目を確認します。'),
        ('/item/5','部署の入力','資料を登録し、評価理由や想定問答を記入して事務局に提出します。'),
        ('/plan/1','準備工程表','提出期限・訪問予定日・改善期限を同じ時間軸で把握します。'),
        ('/report/1','改善台帳','部署をまたいで指摘を追跡し、提出前の不足を確認します。'),
        ('/item/2','改善記録','指摘を受けた部署が報告し、事務局が効果を確認します。'),
        ('/item/1','提示範囲','事務局が完了項目ごとに提示する資料と理由を選びます。'),
        ('/review/1','審査当日','審査閲覧者は、完了項目と許可された理由・資料を参照できます。'),
    ]
    css=(root/'static'/'style.css').read_text('utf8')
    out=['''<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>MedEval Manager 画面見本</title><style>''',css,
    '''.showcase{padding:20px max(20px,calc((100vw - 1170px)/2));background:#13374a; color:white}
    .tour{display:flex;gap:8px;flex-wrap:wrap;padding:14px 0 0}.tour a{color:#dbf4f0;border:1px solid #547685;padding:5px 12px;border-radius:9px}
    .tour a:hover{background:#1f5661}.screen{margin:24px auto 60px;max-width:1230px;padding:0 24px;scroll-margin-top:20px}
    .screen:not(#v0){display:none}.screen:target{display:block!important}body:has(.screen:target) #v0:not(:target){display:none}
    .screen [disabled]{opacity:.88;cursor:default}.screen a:not([href]){cursor:default;text-decoration:none}.callout{padding:14px 18px;border-radius:12px;background:#dcf3ee;color:#124f4c;margin-bottom:20px}
    .screen .callout a{float:right}.showcase b{font-size:22px}@media print{.showcase{display:none}.screen{padding:0}}
    </style></head><body><div class="showcase"><b>MedEval Manager</b>　門王　／　架空病院の画面見本　・　入力、登録、出力はできません<div class="tour">''']
    for i,(_,label,_) in enumerate(views):
        out.append(f'<a href="#v{i}">{i+1}　{label}</a>')
    out.append('</div></div>')
    lookup={path:'#v'+str(i) for i,(path,_,_) in enumerate(views)}
    for i,(path,label,caption) in enumerate(views):
        dom=session.get(path).html.main
        for node in dom.select('input[type=hidden],input[type=password],script,button[data-print]'):
            node.decompose()
        for form in dom.select('form'):
            form.name='div'
            for key in ('method','action','enctype','id'):
                form.attrs.pop(key,None)
        for node in dom.select('input,select,textarea,button'):
            node.attrs.pop('form',None)
            node['disabled']='disabled'
        for node in dom.select('[id]'):
            del node['id']
        for link in dom.select('a'):
            where=link.attrs.pop('href','').split('?')[0].split('#')[0]
            link.attrs.pop('target',None)
            if where in lookup:
                link['href']=lookup[where]
        out.append(f'<div id="v{i}" class="screen"><div class="callout"><a href="#v{(i+1)%len(views)}">{"最初へ" if i==len(views)-1 else "次へ"} →</a><b>{label}</b>　{caption}</div>{dom.decode_contents()}</div>')
    out.append('</body></html>')
    result=''.join(out)
    parsed=BeautifulSoup(result,'html.parser')
    assert not parsed.select('form,script,[name=csrf],input[type=password],[src]')
    assert len(parsed.select('.screen'))==len(views)==10 and all(a['href'].startswith('#v') for a in parsed.select('[href]'))
    (root/'dist').mkdir(exist_ok=True)
    (root/'dist'/f'MedEval_Preview_{app.VERSION}.html').write_text(result,'utf8')

