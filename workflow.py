# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 MONOU (https://monou.jp)
"""Hospital workflow extensions. Schema version 3, additive only."""
import datetime as dt
import os
import json
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS teams(iid INTEGER REFERENCES items,dept TEXT NOT NULL,
 PRIMARY KEY(iid,dept));
CREATE TABLE IF NOT EXISTS owners(iid INTEGER PRIMARY KEY REFERENCES items,uid INTEGER REFERENCES users);
CREATE TABLE IF NOT EXISTS policy(cid INTEGER PRIMARY KEY REFERENCES cycles,
 mode INTEGER NOT NULL CHECK(mode IN (1,2,3)));
CREATE TABLE IF NOT EXISTS signoff(iid INTEGER PRIMARY KEY REFERENCES items,
 submitted INTEGER REFERENCES users,first_uid INTEGER REFERENCES users,final_uid INTEGER REFERENCES users);
CREATE TABLE IF NOT EXISTS released(did INTEGER PRIMARY KEY REFERENCES docs,uid INTEGER REFERENCES users,at TEXT);
CREATE TABLE IF NOT EXISTS explanations(iid INTEGER PRIMARY KEY REFERENCES items);
CREATE TABLE IF NOT EXISTS expiry(uid INTEGER PRIMARY KEY REFERENCES viewers,until_day TEXT);
CREATE TABLE IF NOT EXISTS carried(aid INTEGER PRIMARY KEY REFERENCES actions,origin INTEGER REFERENCES actions);
CREATE INDEX IF NOT EXISTS teams_dept ON teams(dept,iid);
PRAGMA user_version=3;
"""

def copy_cycle(a, source, target, carry):
    a.check(a.one('SELECT id FROM cycles WHERE id=?',source) and int(source)!=target)
    a.run("""INSERT INTO teams SELECT n.id,t.dept FROM items o JOIN items n ON n.code=o.code
        JOIN teams t ON t.iid=o.id WHERE o.cid=? AND n.cid=?""",source,target)
    a.run('INSERT INTO policy SELECT ?,mode FROM policy WHERE cid=?',target,source)
    if carry:
        old=a.run("""SELECT x.*,n.id target FROM items o JOIN actions x ON x.iid=o.id
             JOIN items n ON n.code=o.code WHERE o.cid=? AND n.cid=? AND x.verified=0""",
             source,target).fetchall()
        for x in old:
            new=a.run("""INSERT INTO actions(iid,category,note,owner,due)
                 VALUES(?,?,?,?,?)""",x['target'],x['category'],x['note'],x['owner'],x['due']).lastrowid
            a.run('INSERT INTO carried VALUES(?,?)',new,x['id'])
            a.log(f"受審 #{source} から未解決の改善 #{x['id']} を継承。担当と期限を再確認してください",x['target'])
        a.log(f'受審 #{target} に未解決の改善を{len(old)}件コピー')

def mode(a,cid):
    p=a.one('SELECT mode FROM policy WHERE cid=?',cid)
    return p[0] if p else 1

def approve(a,i,cid):
    rule=mode(a,cid)
    uid=a.user()['id']
    sig=a.one('SELECT * FROM signoff WHERE iid=?',i)
    if rule>=2:
        a.check(sig and sig['submitted'],'旧版の提出です。差戻して再提出を依頼してください',409)
        a.check(sig['submitted']!=uid,'提出者とは別の事務局担当者が確認してください',403)
    if rule==3:
        if not sig['first_uid']:
            a.run('UPDATE signoff SET first_uid=? WHERE iid=?',uid,i)
            return 2,'一次確認完了・最終確認待ち'
        a.check(sig['first_uid']!=uid,'一次確認者と異なる担当者が必要です',403)
    a.run('INSERT OR IGNORE INTO signoff(iid) VALUES(?)',i)
    a.run('UPDATE signoff SET final_uid=? WHERE iid=?',uid,i)
    return 4,'事務局確認完了'

def clear(a,i):
    a.run('DELETE FROM signoff WHERE iid=?',i)
    a.run('DELETE FROM explanations WHERE iid=?',i)
    a.run('DELETE FROM released WHERE did IN (SELECT id FROM docs WHERE iid=?)',i)

def details(a,r):
    i=r['id']
    teams=[x[0] for x in a.run('SELECT dept FROM teams WHERE iid=? ORDER BY dept',i)]
    owner=a.one('SELECT name,active FROM users JOIN owners ON uid=users.id WHERE iid=?',i)
    choices=[]
    if a.user()['admin']:
        choices=[x for x in a.run('SELECT id,name,dept FROM users WHERE active=1 AND id NOT IN (SELECT uid FROM viewers) ORDER BY dept,name')
                 if x['dept'] in teams+[r['dept'],r['sub']]]
    return dict(teams=teams,owner=owner,choices=choices,mode=mode(a,r['cid']),
        reason_ok=bool(a.one('SELECT iid FROM explanations WHERE iid=?',i)),
        visible={x[0] for x in a.run('SELECT did FROM released JOIN docs ON docs.id=did WHERE iid=?',i)},
        sig=a.one("""SELECT s.name submitted,b.name first_name,f.name final_name FROM signoff l
            LEFT JOIN users s ON s.id=l.submitted LEFT JOIN users b ON b.id=l.first_uid
            LEFT JOIN users f ON f.id=l.final_uid WHERE iid=?""",i))

def register(a):
    run,one,field,check=a.run,a.one,a.field,a.check

    @a.app.post('/workflow/<i:int>')
    def modify(i):
        a.admin()
        r=a.item(i)
        check(field('rev')==str(r['rev']),'同時更新がありました。開き直してください',409)
        op=field('op',True)
        if op=='team':
            deps=[d.strip() for d in field('deps',False,3000).splitlines() if d.strip()]
            check(len(deps)<=40 and all(len(d)<=200 and d not in (r['dept'],r['sub']) for d in deps)
                  and len(deps)==len(set(deps)),'主副担当との重複、部署名の長さ、重複行をご確認ください')
            run('DELETE FROM teams WHERE iid=?',i)
            for d in deps:
                run('INSERT INTO teams VALUES(?,?)',i,d)
            run('DELETE FROM owners WHERE iid=? AND uid NOT IN (SELECT id FROM users WHERE dept IN (?,?) OR dept IN (SELECT dept FROM teams WHERE iid=?))',i,r['dept'],r['sub'],i)
            event='協力部署更新 '+(' / '.join(deps) or 'なし')
        elif op=='owner':
            uid=field('uid')
            run('DELETE FROM owners WHERE iid=?',i)
            event='担当者解除'
            if uid:
                names={str(x['id']):x['name'] for x in details(a,r)['choices']}
                check(uid in names,'担当部署の有効な利用者を選んでください')
                run('INSERT INTO owners VALUES(?,?)',i,uid)
                event='担当者変更 '+names[uid]
        elif op=='release':
            check(r['state']==4,'完了後に提示範囲を選んでください',409)
            ids=a.req.forms.getall('doc')
            run('DELETE FROM released WHERE did IN (SELECT id FROM docs WHERE iid=?)',i)
            for d in set(ids):
                check(one('SELECT id FROM docs WHERE id=? AND iid=? AND removed=0',d,i))
                run('INSERT INTO released VALUES(?,?,?)',d,a.user()['id'],a.stamp())
            run('DELETE FROM explanations WHERE iid=?',i)
            show=field('reason')=='1'
            if show:
                run('INSERT INTO explanations VALUES(?)',i)
            event='審査提示を更新　理由 '+('表示' if show else '非表示')+'　資料ID '+(','.join(ids) or 'なし')
        else:
            a.abort(400)
        run('UPDATE items SET rev=rev+1 WHERE id=?',i)
        a.log(event,i)
        a.redirect('/item/'+str(i))

    @a.app.post('/rule/<cid:int>')
    def rule(cid):
        a.admin()
        a.operations.editable(a,cid)
        check(not one('SELECT cid FROM routes WHERE cid=?',cid),'部署別承認者を先に解除してください',409)
        m=field('mode',True)
        check(m in ('1','2','3') and one('SELECT id FROM cycles WHERE id=?',cid))
        check(not one('SELECT id FROM items WHERE cid=? AND state=2',cid),'確認待ちがあるため変更できません。確認または差戻しを先に行ってください',409)
        run('INSERT OR REPLACE INTO policy VALUES(?,?)',cid,m)
        run('UPDATE items SET rev=rev+1 WHERE cid=?',cid)
        a.log(f'受審 #{cid} 承認方式 {m} に変更')
        a.redirect('/settings')

    @a.app.post('/expiry/<uid:int>')
    def expiry(uid):
        a.admin()
        check(one('SELECT uid FROM viewers WHERE uid=?',uid))
        until=a.date(field('until',True))
        run('INSERT OR REPLACE INTO expiry VALUES(?,?)',uid,until)
        run('DELETE FROM sessions WHERE uid=?',uid)
        a.log(f'閲覧者 #{uid} 期限を {until} に変更')
        a.redirect('/settings')

    @a.app.post('/history.csv')
    def audit():
        a.admin()
        a.log('全受審の操作履歴CSV出力')
        return a.export('history',[['ID','日時 JST','利用者','項目ID','操作']]+
            [list(r) for r in run('SELECT * FROM logs ORDER BY id')])

def archive(a,target):
    """Write a consistent JSON Lines snapshot into a non-public directory."""
    from contextlib import closing
    if a.DEMO or not (a.DATA/'medeval.db').exists():
        raise RuntimeError('Normal database required')
    dest=Path(target).resolve()
    if dest==a.ROOT or a.ROOT in dest.parents:
        raise ValueError('Choose a directory outside the application')
    dest.mkdir(mode=0o700,parents=True,exist_ok=True)
    name=dest/a.now().strftime('history-%Y%m%d-%H%M%S-%f.jsonl')
    temp=name.with_suffix('.part')
    with closing(a.connect()) as db,temp.open('x',encoding='utf8') as f:
        for row in db.execute('SELECT * FROM logs ORDER BY id'):
            f.write(json.dumps(dict(row),ensure_ascii=False)+'\n')
        f.flush()
        os.fsync(f.fileno())
    temp.rename(name)
    from integrity import seal
    seal(name)
    return name

