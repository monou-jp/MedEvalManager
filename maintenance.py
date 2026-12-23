# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 MONOU (https://monou.jp)
"""Scheduled local maintenance, explicit opt-in network actions."""
import argparse,os,json,http.client,ssl
from urllib.parse import urlsplit
from contextlib import closing
import app,control,features,reminders,restore
def check_link(url,hosts):
    try:
        p=urlsplit(url)
        if p.scheme!='https' or not p.hostname or p.hostname not in hosts or p.port not in (443,None) or p.username is not None or '\\' in url:return None
        con=http.client.HTTPSConnection(p.hostname,timeout=5,context=ssl.create_default_context())
        try:
            con.request('HEAD',(p.path or '/')+('?'+p.query if p.query else ''))
            return '正常' if 200<=con.getresponse().status<300 else '要修正'
        finally:con.close()
    except (ValueError,OSError,http.client.HTTPException,UnicodeError):return '要修正'
def run(a,backup=False,links=False):
    if a.DEMO or not (a.DATA/'medeval.db').is_file():raise RuntimeError('Production profile required')
    with closing(a.connect()) as db:
        features.migrate(db)
        if backup:
            saved=control.backup(a.DATA,'auto')
            keep=db.execute("SELECT value FROM config5 WHERE key='keep'").fetchone()
            for p in sorted(saved.parent.glob('auto-*.db'),reverse=True)[int(keep[0]) if keep else 7:]:
                if p.stem[5:].isdigit():p.unlink()
        hosts=set(os.getenv('MEDEVAL_LINK_HOSTS','').lower().split(','))
        day=a.now().date().isoformat()
        records=db.execute("""SELECT d.id,d.iid,d.url,b.cid FROM docs d JOIN items b ON b.id=d.iid
            WHERE d.removed=0 AND b.cid NOT IN (SELECT cid FROM closed) AND b.id NOT IN (SELECT iid FROM item_exclusions)""").fetchall()
        for x in records:
            status=check_link(x['url'],hosts) if links and x['url'] else None
            with db:
                db.execute('BEGIN IMMEDIATE')
                if db.execute('SELECT 1 FROM closed WHERE cid=?',(x['cid'],)).fetchone():continue
                d=next((v for v in (json.loads(n[0]) for n in db.execute("SELECT data FROM notes5 WHERE iid=? AND kind='life' ORDER BY id DESC",(x['iid'],))) if v['資料ID']==x['id']),{'資料ID':x['id']})
                if status:
                    d.update(リンク確認=status,リンク点検日=day)
                    db.execute("INSERT INTO notes5(cid,iid,kind,data,author,at) VALUES(?,?,'life',?,'scheduler',?)",(x['cid'],x['iid'],json.dumps(d),a.stamp()))
                if d.get('リンク確認')=='要修正' or any(d.get(k) and d[k]<=day for k in ('有効期限','次回確認','保存期限')):
                    message='資料期限・リンクの確認 #'+str(x['id'])
                    db.execute("INSERT INTO notices(iid,message,at) SELECT ?,?,? WHERE NOT EXISTS(SELECT 1 FROM notices WHERE iid=? AND message=? AND (seen=0 OR substr(at,1,10)=?))",(x['iid'],message,a.stamp(),x['iid'],message,day))
if __name__=='__main__':
    cli=argparse.ArgumentParser()
    cli.add_argument('--backup',action='store_true')
    cli.add_argument('--links',action='store_true')
    cli.add_argument('--smtp-test')
    cli.add_argument('--send',action='store_true')
    args=cli.parse_args()
    if args.smtp_test:
        if app.DEMO:raise RuntimeError('Demo disabled')
        if args.send:reminders.deliver(args.smtp_test,'MedEval Manager 通知テスト')
        else:print('Preview only. Use --send to deliver.')
    else:run(app,args.backup,args.links)
