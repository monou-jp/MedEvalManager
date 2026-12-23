# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 MONOU (https://monou.jp)
"""MedEval 0.2 -- preparation, review and controlled evidence exchange."""
import suite
import workflow
import operations
import csv
import datetime as dt
import io
import json
import os
import re
import secrets
import tempfile
from urllib.parse import urlsplit
from zipfile import ZipFile, ZIP_DEFLATED

SCHEMA = """
CREATE TABLE IF NOT EXISTS requirements(
 id INTEGER PRIMARY KEY, iid INTEGER REFERENCES items, label TEXT NOT NULL,
 doc INTEGER REFERENCES docs, UNIQUE(iid,label));
CREATE TABLE IF NOT EXISTS planning(
 iid INTEGER PRIMARY KEY REFERENCES items, start TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS viewers(
 uid INTEGER PRIMARY KEY REFERENCES users, cid INTEGER REFERENCES cycles);
CREATE TABLE IF NOT EXISTS contacts(
 uid INTEGER PRIMARY KEY REFERENCES users, email TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sent(
 uid INTEGER REFERENCES users, cid INTEGER REFERENCES cycles, day TEXT,
 status TEXT, PRIMARY KEY(uid,cid,day));
CREATE TABLE IF NOT EXISTS imports(
 did INTEGER PRIMARY KEY REFERENCES docs, source TEXT, remote_id TEXT,
 version TEXT, iid INTEGER REFERENCES items, UNIQUE(source,remote_id,version,iid));
CREATE INDEX IF NOT EXISTS doc_items ON docs(iid,removed);
CREATE INDEX IF NOT EXISTS action_items ON actions(iid,verified);
CREATE INDEX IF NOT EXISTS history_items ON logs(iid);
CREATE INDEX IF NOT EXISTS notice_items ON notices(iid,seen);
CREATE INDEX IF NOT EXISTS requirement_items ON requirements(iid);
PRAGMA user_version=2;
"""

def migrate(c):
    version=c.execute("PRAGMA user_version").fetchone()[0]
    if version>5:
        raise RuntimeError("Unknown database version")
    if version<5:
        path=c.execute('PRAGMA database_list').fetchone()[2]
        if path and not c.in_transaction and c.execute('SELECT 1 FROM users LIMIT 1').fetchone():
            from pathlib import Path
            import control
            if Path(path).name=='medeval.db':control.backup(Path(path).parent,'migration')
        c.executescript("BEGIN IMMEDIATE;\n"+SCHEMA+workflow.SCHEMA+operations.SCHEMA+suite.SCHEMA+"\nCOMMIT;")

def populate(c,day):
    from demo import seed
    seed(c,day)
    c.execute("INSERT INTO users(name,dept,admin,pw) SELECT 'review','審査閲覧',0,pw FROM users WHERE name='admin'")
    c.execute("INSERT INTO viewers VALUES(3,1)")
    # More demo roles: a second department and a mock-survey reviewer.
    c.execute("INSERT INTO users(name,dept,admin,pw) SELECT 'pharmacy','薬剤部',0,pw FROM users WHERE name='admin'")
    c.execute("INSERT INTO users(name,dept,admin,pw) SELECT 'mock','模擬審査員',0,pw FROM users WHERE name='admin'")
    c.execute("INSERT INTO panel SELECT id,1,'院内模擬審査（体験）','2099-12-31' FROM users WHERE name='mock'")
    c.execute("INSERT INTO released SELECT d.id,1,? FROM docs d JOIN items i ON i.id=d.iid WHERE i.state=4",(day.isoformat(),))
    c.execute("INSERT INTO explanations SELECT id FROM items WHERE state=4")
    for i in range(1,13):
        c.execute("INSERT INTO planning VALUES(?,?)",(i,(day-dt.timedelta(days=i+5)).isoformat()))
        doc=c.execute('SELECT id FROM docs WHERE iid=?',(i,)).fetchone()
        c.execute("INSERT INTO requirements(iid,label,doc) VALUES(?,?,?)",
                  (i,'直近の点検記録',doc[0] if doc else None))

def pending(c,i):
    return c.execute("""SELECT count(*) FROM requirements r
        LEFT JOIN docs d ON r.doc=d.id AND d.iid=r.iid AND d.removed=0
        WHERE r.iid=? AND d.id IS NULL""",(i,)).fetchone()[0]

def register(a):
    app,run,one,req,res=a.app,a.run,a.one,a.req,a.res
    field,check,log,admin=a.field,a.check,a.log,a.admin

    def get_cycle(cid):
        row=one("SELECT * FROM cycles WHERE id=?",cid)
        check(row,'受審が存在しません',404)
        return row

    @app.post('/prepare/<i:int>')
    def prepare(i):
        row=a.item(i)
        check(str(row['rev'])==field('rev'),'画面を開き直してください',409)
        op=field('op')
        if op=='plan':
            admin()
            start=a.date(field('start'))
            due=a.date(field('due'))
            check(not start or not due or start<=due,'開始日は提出期限以前にしてください')
            run('INSERT OR REPLACE INTO planning VALUES(?,?)',i,start)
            run('UPDATE items SET due=? WHERE id=?',due,i)
            event='計画期間変更 '+start+' 〜 '+due
        else:
            if op in ('require','drop'):
                admin()
            check(row['state'] in (0,1,3),'先に差戻しまたは再開してください',409)
            if op=='require':
                admin()
                label=field('label',True)
                check(not one('SELECT id FROM requirements WHERE iid=? AND label=?',i,label),'登録済みです')
                run('INSERT INTO requirements(iid,label) VALUES(?,?)',i,label)
                event='資料要件追加 '+label
            else:
                rid=field('rid',True)
                r=one('SELECT * FROM requirements WHERE id=? AND iid=?',rid,i)
                check(r)
                if op=='drop':
                    admin()
                    run('DELETE FROM requirements WHERE id=?',rid)
                    event='資料要件取消 '+r['label']
                else:
                    check(op=='bind')
                    d=field('doc') or None
                    check(not d or one('SELECT id FROM docs WHERE iid=? AND id=? AND removed=0',i,d))
                    run('UPDATE requirements SET doc=? WHERE id=?',d,rid)
                    event='資料対応 '+r['label']+' → '+(d or '未設定')
        run('UPDATE items SET rev=rev+1 WHERE id=?',i)
        log(event,i)
        a.redirect('/item/'+str(i))

    @app.get('/plan/<cid:int>')
    def gantt(cid):
        c=get_cycle(cid)
        today=a.now().date()
        def date(s):
            return dt.date.fromisoformat(s) if s else None
        tasks=[]
        dates=[today]
        for r in run("""SELECT i.*,p.start FROM items i LEFT JOIN planning p ON p.iid=i.id
                       WHERE cid=? AND i.id NOT IN (SELECT iid FROM item_exclusions) ORDER BY dept,code""",cid):
            if not a.allowed(r):
                continue
            def task(label,owner,start,end,done):
                dates.extend(x for x in [start,end] if x)
                tasks.append(dict(i=r['id'],label=label,owner=owner,start=start,end=end,
                    done=done,late=end and end<today and not done))
            task(r['code']+' '+r['title'],r['dept'],date(r['start']),date(r['due']),r['state']==4)
            for act in run('SELECT * FROM actions WHERE iid=? ORDER BY due',r['id']):
                task('↳ '+act['note'][:42],act['owner'],None,date(act['due']),act['verified'])
        if c['visit']:
            dates.append(date(c['visit']))
        start,end=min(dates),max(dates)
        span=(end-start).days+1
        def pos(x):
            return round((x-start).days*100/span,3)
        for t in tasks:
            stop=t['end']
            t['x']=pos(t['start'] or stop) if stop else None
            t['w']=round(pos(stop)+100/span-t['x'],3) if stop else None
        return a.render('plan',c=c,tasks=tasks,left=start,right=end,mark=pos(today),
                        visit=pos(date(c['visit'])) if c['visit'] else None)

    @app.get('/review/<cid:int>')
    def review(cid):
        admin_or_viewer=a.user()['admin'] or a.user()['viewer']==cid
        check(admin_or_viewer,'閲覧権限がありません',403)
        c=get_cycle(cid)
        term=req.query.getunicode('key','').strip()
        rows=[]
        for row in run('SELECT * FROM items WHERE cid=? AND state=4 AND id NOT IN (SELECT iid FROM item_exclusions) ORDER BY code',cid):
            row=dict(row)
            if not one('SELECT iid FROM explanations WHERE iid=?',row['id']):
                row['reason']=''
            docs=run('SELECT id,title,url,filename FROM docs JOIN released ON did=id WHERE iid=? AND removed=0',row['id']).fetchall()
            haystack=' '.join([row[k] for k in ('title','dept','code','reason')]+[d['title'] for d in docs])
            if term.casefold() in haystack.casefold():
                rows.append((row,docs))
        return a.render('review',rows=rows,c=c,term=term)

    @app.post('/office')
    def office():
        admin()
        op=field('op')
        if op=='viewer':
            name=field('name',True,50)
            cid=field('cid',True)
            get_cycle(cid)
            operations.editable(a,cid)
            pw=req.forms.getunicode('pw','')
            check(12<=len(pw)<=256 and not one('SELECT id FROM users WHERE name=?',name),'利用者名またはパスワードを確認してください')
            uid=run('INSERT INTO users(name,dept,admin,pw) VALUES(?,?,0,?)',name,'審査閲覧',a.password(pw)).lastrowid
            run('INSERT INTO viewers VALUES(?,?)',uid,cid)
            until=a.date(field('until')) or (a.now().date()+dt.timedelta(days=1)).isoformat()
            run('INSERT INTO expiry VALUES(?,?)',uid,until)
            log('当日閲覧者登録 '+name+' 受審 #'+cid)
        elif op=='contact':
            uid=field('uid',True)
            check(one('SELECT id FROM users WHERE id=? AND id NOT IN (SELECT uid FROM viewers)',uid))
            email=field('email')
            if email:
                check(re.fullmatch(r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[A-Za-z]{2,}',email),'メール形式を確認してください')
                run('INSERT OR REPLACE INTO contacts VALUES(?,?)',uid,email)
            else:
                run('DELETE FROM contacts WHERE uid=?',uid)
            log('通知先変更 利用者 #'+uid)
        elif op=='edit':
            cid=field('cid',True)
            get_cycle(cid)
            operations.editable(a,cid)
            title=field('title',True)
            check(not one('SELECT id FROM cycles WHERE title=? AND id<>?',title,cid),'受審名が重複しています')
            run('UPDATE cycles SET title=?,kind=?,version=?,visit=? WHERE id=?',
                title,field('kind',True),field('version',True),a.date(field('visit')),cid)
            log('受審情報更新 #'+cid)
        else:
            a.abort(400)
        a.redirect('/settings')

    @app.post('/bundle/<cid:int>')
    def bundle(cid):
        admin()
        get_cycle(cid)
        approved=field('scope')=='approved'
        sql="SELECT * FROM items WHERE cid=? AND id NOT IN (SELECT iid FROM item_exclusions)"+(' AND state=4' if approved else '')+' ORDER BY code'
        rows=run(sql,cid).fetchall()
        check(rows,'出力対象がありません')
        out=tempfile.SpooledTemporaryFile(max_size=8*1024**2)
        def sheet(z,path,entries):
            data=io.StringIO(newline='')
            w=csv.writer(data)
            for row in entries:
                w.writerow([("'"+str(v)) if str(v).lstrip().startswith(('=','+','-','@')) else v for v in row])
            z.writestr(path,data.getvalue().encode('utf-8-sig'))
        try:
            with ZipFile(out,'w',compression=ZIP_DEFLATED,allowZip64=True) as z:
                index=[['フォルダ','項目番号','項目名','主担当','自己評価','説明','状況']]
                docs=[['項目番号','資料名','元ファイル名','格納パスまたはURL']]
                gaps=[['項目番号','必要資料','対応資料']]
                actions=[['項目番号','分類','指摘','担当','期限','改善報告','確認済み']]
                for r in rows:
                    i=r['id']
                    folder=f'item-{i:05}'
                    r=dict(r)
                    if approved and not one('SELECT iid FROM explanations WHERE iid=?',i):
                        r['reason']=''
                    index.append([folder,r['code'],r['title'],r['dept'],r['grade'],r['reason'],a.STATES[r['state']]])
                    only=' AND id IN (SELECT did FROM released)' if approved else ''
                    for d in run('SELECT * FROM docs WHERE iid=? AND removed=0'+only,i):
                        path=d['url']
                        if d['body'] is not None:
                            suffix=d['filename'].split('.')[-1].lower()
                            if suffix not in ('pdf','xlsx','docx','pptx','png','jpg','jpeg','txt','csv'):
                                suffix='bin'
                            path=folder+'/doc-'+str(d['id'])+'.'+suffix
                            z.writestr(path,d['body'])
                        docs.append([r['code'],d['title'],d['filename'],path])
                    if not approved:
                        for s in run('SELECT r.label,d.title FROM requirements r LEFT JOIN docs d ON d.id=r.doc AND d.removed=0 WHERE r.iid=?',i):
                            gaps.append([r['code'],s['label'],s['title'] or '未対応'])
                        for t in run('SELECT category,note,owner,due,report,verified FROM actions WHERE iid=?',i):
                            actions.append([r['code'],*t])
                sheet(z,'01-items.csv',index)
                sheet(z,'02-evidence.csv',docs)
                if not approved:
                    sheet(z,'03-checklist.csv',gaps)
                    sheet(z,'04-improvement.csv',actions)
            size=out.tell()
            out.seek(0)
            log(f'一括出力 #{cid} {len(rows)}項目 '+('完了分' if approved else '院内用'))
            res.content_type='application/zip'
            res.content_length=size
            res.set_header('Content-Disposition',f'attachment; filename="evidence-{cid}.zip"')
            return out
        except Exception:
            out.close()
            raise

    @app.post('/api/v1/evidence')
    def incoming():
        # A separate, write-only integration key. No user session is accepted.
        secret=os.getenv('MEDEVAL_API_KEY','')
        dept=os.getenv('MEDEVAL_API_DEPT','')
        check(not a.DEMO and dept and len(secret)>=32 and secrets.compare_digest(
            req.get_header('Authorization','').encode(),('Bearer '+secret).encode()),'API未設定または認証エラー',403)
        check(req.content_type.split(';')[0]=='application/json' and req.content_length<=16384)
        obj=req.json
        check(isinstance(obj,dict))
        def val(k,n=200):
            s=obj.get(k)
            check(isinstance(s,str) and s.strip() and len(s)<=n and all(ord(ch)>=32 for ch in s),k+' を確認してください')
            return s.strip()
        source=val('source')
        remote=val('remote_id')
        ver=val('version',64)
        title=val('title')
        link=val('url',2000)
        try:
            parts=urlsplit(link)
            check(parts.scheme=='https' and parts.hostname and not parts.username and '\\' not in link and
                  not any(x.isspace() for x in link) and parts.netloc.lower() in os.getenv('MEDEVAL_API_HOSTS','').lower().split(','))
        except ValueError:
            a.abort(400,'URL形式を確認してください')
        row=one('SELECT * FROM items WHERE cid=? AND code=? AND (dept=? OR sub=? OR id IN (SELECT iid FROM teams WHERE dept=?))',val('cycle'),val('code'),dept,dept,dept)
        check(row,'該当項目なし',404)
        i=row['id']
        operations.editable(a,row['cid'])
        check(not one('SELECT iid FROM item_exclusions WHERE iid=?',i),'対象外',409)
        old=one('SELECT d.id,d.title,d.url,d.removed FROM imports x JOIN docs d ON d.id=x.did WHERE x.iid=? AND x.source=? AND x.remote_id=? AND x.version=?',i,source,remote,ver)
        caption=f'{title} / {source} {ver}'
        if old:
            check(old['url']==link and old['title']==caption and not old['removed'],'同じ版が変更または解除済みです',409)
            return {'id':old['id'],'created':False}
        check(row['state'] in (0,1,3),'差戻しまたは再開が必要です',409)
        did=run("INSERT INTO docs(iid,title,url,filename) VALUES(?,?,?,'')",i,caption,link).lastrowid
        run('INSERT INTO imports VALUES(?,?,?,?,?)',did,source,remote,ver,i)
        run('UPDATE items SET rev=rev+1,state=1 WHERE id=?',i)
        run('INSERT INTO logs(at,actor,iid,event) VALUES(?,?,?,?)',a.stamp(),'API '+dept,i,'資料登録 '+caption)
        res.status=201
        return {'id':did,'created':True}

