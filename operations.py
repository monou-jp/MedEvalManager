# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 MONOU (https://monou.jp)
"""Cycle lifecycle, routing, reporting and account management."""
import csv
import io
import secrets
from urllib.parse import parse_qsl

SCHEMA = """
CREATE TABLE IF NOT EXISTS closed(cid INTEGER PRIMARY KEY REFERENCES cycles,
 actor TEXT NOT NULL, at TEXT NOT NULL, note TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS routes(cid INTEGER REFERENCES cycles,dept TEXT NOT NULL,
 first_uid INTEGER REFERENCES users,final_uid INTEGER NOT NULL REFERENCES users,
 PRIMARY KEY(cid,dept));
CREATE TABLE IF NOT EXISTS revisions(iid INTEGER REFERENCES items,rev INTEGER,
 actor TEXT,at TEXT,grade TEXT,reason TEXT,qa TEXT,state INTEGER, PRIMARY KEY(iid,rev));
CREATE TABLE IF NOT EXISTS followup(aid INTEGER PRIMARY KEY REFERENCES actions,
 note TEXT NOT NULL,actor TEXT NOT NULL,at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS item_exclusions(iid INTEGER PRIMARY KEY REFERENCES items,
 note TEXT NOT NULL,actor TEXT NOT NULL,at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS people_changes(uid INTEGER PRIMARY KEY REFERENCES users,
 rotation INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS idx_state ON items(cid,state,dept);
CREATE INDEX IF NOT EXISTS idx_carried ON carried(origin);
PRAGMA user_version=4;
"""

def locked(a,cid):
    return a.one('SELECT * FROM closed WHERE cid=?',cid)

def editable(a,cid):
    a.check(not locked(a,cid),'この受審は締め済みです。変更には事務局の再開操作が必要です。',409)

def route(a,r):
    return a.one("""SELECT x.*,u.name first_name,v.name final_name FROM routes x
        LEFT JOIN users u ON u.id=x.first_uid JOIN users v ON v.id=x.final_uid
        WHERE x.cid=? AND x.dept=?""",r['cid'],r['dept'])

def check_approver(a,r):
    policy=route(a,r)
    if policy:
        signed=a.one('SELECT first_uid FROM signoff WHERE iid=?',r['id'])
        uid=policy['first_uid'] if policy['first_uid'] and not (signed and signed[0]) else policy['final_uid']
        day=a.now().date().isoformat()
        acting=a.one("SELECT 1 FROM delegate5 WHERE cid=? AND principal=? AND agent=? AND start<=? AND stop>=?",r['cid'],uid,a.user()['id'],day,day)
        if acting:a.log('代理承認 元担当 #'+str(uid),r['id'])
        a.check(uid==a.user()['id'] or acting,'この段階の確認は指定された事務局担当者が行います',403)

def snapshot(a,r):
    a.run("""INSERT OR IGNORE INTO revisions VALUES(?,?,?,?,?,?,?,?)""",
          r['id'],r['rev'],a.user()['name'],a.stamp(),r['grade'],r['reason'],r['qa'],r['state'])

def active_rows(a,cid):
    """One query for the list, with the same department boundaries as item()."""
    u=a.user()
    return [dict(r) for r in a.run("""SELECT i.*,
      (SELECT count(*) FROM docs WHERE iid=i.id AND removed=0) evidence,
      (SELECT count(*) FROM notices WHERE iid=i.id AND seen=0) alerts,
      (SELECT count(*) FROM actions WHERE iid=i.id AND verified=0) pending,
      (SELECT min(due) FROM actions WHERE iid=i.id AND verified=0) nextdate,
      (SELECT count(*) FROM actions WHERE iid=i.id AND verified=0 AND COALESCE(report,'')='') unreported,
      (SELECT count(*) FROM actions WHERE iid=i.id AND verified=0 AND COALESCE(report,'')<>'') reported,
      o.uid owner_id,u.name owner_name,u.active owner_active,
      COALESCE((SELECT group_concat(dept,'、') FROM teams WHERE iid=i.id),'') teams,
      CASE WHEN i.grade='対象外' THEN 0 ELSE (SELECT count(*) FROM requirements r
        LEFT JOIN docs d ON d.id=r.doc AND d.iid=r.iid AND d.removed=0
        WHERE r.iid=i.id AND d.id IS NULL) END missing,
      (SELECT count(*) FROM docs d JOIN released p ON p.did=d.id WHERE d.iid=i.id AND d.removed=0) shared
      FROM items i LEFT JOIN owners o ON o.iid=i.id LEFT JOIN users u ON u.id=o.uid
      WHERE i.cid=? AND i.id NOT IN (SELECT iid FROM item_exclusions)
      AND (?=1 OR i.dept=? OR i.sub=? OR i.id IN (SELECT iid FROM teams WHERE dept=?))
      ORDER BY i.code""",cid,u['admin'],u['dept'],u['dept'],u['dept'])]

def register(a):
    app,run,one,admin,field,check=a.app,a.run,a.one,a.admin,a.field,a.check
    def cycle(cid):
        c=one('SELECT * FROM cycles WHERE id=?',cid)
        check(c,'受審がありません',404)
        return c

    @app.route('/account',method=['GET','POST'])
    def account():
        if a.req.method=='GET':
            return a.render('account')
        check(not a.DEMO,'デモのパスワードは固定です',403)
        uid=a.user()['id']
        old=one('SELECT pw FROM users WHERE id=?',uid)[0]
        p=a.req.forms.getunicode('old','')
        new=a.req.forms.getunicode('new','')
        check(secrets.compare_digest(old,a.password(p,old.split(':')[0])),'現在のパスワードが違います')
        check(12<=len(new)<=256 and new==a.req.forms.getunicode('again','') and p!=new,
              '新しいパスワードと確認入力を確認してください。12～256文字で、現在と異なるものを指定します。')
        run('UPDATE users SET pw=? WHERE id=?',a.password(new),uid)
        run('DELETE FROM people_changes WHERE uid=?',uid)
        run('DELETE FROM sessions WHERE uid=?',uid)
        a.log('本人によるパスワード変更・全端末ログアウト')
        a.redirect('/login')

    @app.post('/person/<uid:int>')
    def person(uid):
        admin()
        check(uid!=a.user()['id'],'自分自身の設定変更は別の事務局担当者に依頼してください')
        person=one('SELECT * FROM users WHERE id=? AND id NOT IN (SELECT uid FROM panel) AND id NOT IN (SELECT uid FROM viewers)',uid)
        check(person)
        new=field('dept',True)
        flag=int(field('admin')=='1')
        check(flag or not one('SELECT 1 FROM routes WHERE (first_uid=? OR final_uid=?) AND cid NOT IN (SELECT cid FROM closed)',uid,uid),
              '先に指定承認者を変更してください',409)
        run('UPDATE users SET dept=?,admin=? WHERE id=?',new,flag,uid)
        if person['dept']!=new:
            run("""DELETE FROM owners WHERE uid=? AND iid IN
                (SELECT id FROM items WHERE cid NOT IN (SELECT cid FROM closed)
                 AND dept<>? AND sub<>? AND id NOT IN (SELECT iid FROM teams WHERE dept=?))""",uid,new,new,new)
        run('DELETE FROM sessions WHERE uid=?',uid)
        a.log(f"利用者 #{uid} 所属 {person['dept']} → {new} 事務局={flag}")
        a.redirect('/settings')

    @app.post('/credential/<uid:int>')
    def credential(uid):
        """Coordinator-side recovery: temporary password or removal of a lost authenticator."""
        admin()
        check(not a.DEMO,'デモでは利用できません',403)
        me=a.user()
        check(uid!=me['id'],'ご自身の認証情報は「パスワード変更」と「運用管理」から変更してください')
        target=one('SELECT * FROM users WHERE id=?',uid)
        check(target,'利用者が存在しません',404)
        # Resetting another coordinator would let one person act as two approvers
        # (approval modes 2 and 3). That needs server access and leaves a CLI log entry.
        check(not target['admin'],'事務局の認証情報は、サーバー管理者が python app.py --reset-password / --reset-otp で再設定してください',403)
        mine=one('SELECT pw FROM users WHERE id=?',me['id'])[0]
        given=a.req.forms.getunicode('pw','')[:1024]
        check(secrets.compare_digest(mine,a.password(given,mine.split(':')[0])),'ご自身の現在のパスワードを入力してください',403)
        op=field('op',True)
        if op=='password':
            temp=secrets.token_urlsafe(12)
            run('UPDATE users SET pw=? WHERE id=?',a.password(temp),uid)
            # Viewer and mock-review accounts cannot open /account; they keep the issued password.
            temporary_account=one('SELECT 1 FROM viewers WHERE uid=? UNION SELECT 1 FROM panel WHERE uid=?',uid,uid)
            if not temporary_account:
                run('INSERT OR REPLACE INTO people_changes VALUES(?,1)',uid)
            run('DELETE FROM sessions WHERE uid=?',uid)
            run('DELETE FROM failures WHERE name=?',target['name'])
            a.log('仮パスワード発行 '+target['name'])
            return a.settings_page(issued=dict(name=target['name'],password=temp,rotate=not temporary_account))
        check(op=='otp')
        check(run('DELETE FROM otp5 WHERE uid=?',uid).rowcount,'この利用者は二要素認証を設定していません',409)
        run('DELETE FROM config5 WHERE key=?','pending-'+str(uid))
        run('DELETE FROM sessions WHERE uid=?',uid)
        a.log('二要素認証の解除 '+target['name'])
        a.redirect('/settings')

    @app.get('/logs')
    def history():
        """Searchable audit log for coordinators."""
        admin()
        q=a.req.query
        def value(k,size=200):
            v=(q.getunicode(k,'') or '').strip()
            check(len(v)<=size and '\0' not in v,'検索条件を確認してください')
            return v
        def number(k):
            v=value(k,12)
            check(not v or (v.isascii() and v.isdigit()),'番号は数字で指定してください')
            return v
        def like(v):
            return '%'+v.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')+'%'
        f=dict(key=value('key'),actor=value('actor',50),since=a.date(value('since',10)),until=a.date(value('until',10)),
               iid=number('iid'),cid=number('cid'))
        check(not (f['since'] and f['until']) or f['since']<=f['until'],'期間の開始と終了を確認してください')
        where,params=[],[]
        if f['key']:
            where.append("l.event LIKE ? ESCAPE '\\'"); params.append(like(f['key']))
        if f['actor']:
            where.append("l.actor LIKE ? ESCAPE '\\'"); params.append(like(f['actor']))
        if f['since']:
            where.append('substr(l.at,1,10)>=?'); params.append(f['since'])
        if f['until']:
            where.append('substr(l.at,1,10)<=?'); params.append(f['until'])
        if f['iid']:
            where.append('l.iid=?'); params.append(int(f['iid']))
        if f['cid']:
            where.append('l.iid IN (SELECT id FROM items WHERE cid=?)'); params.append(int(f['cid']))
        sql=' FROM logs l LEFT JOIN items i ON i.id=l.iid'+(' WHERE '+' AND '.join(where) if where else '')
        total=one('SELECT count(*)'+sql,*params)[0]
        if q.csv:
            rows=[[r['id'],r['at'],r['actor'],r['cid'] or '',r['iid'] or '',r['code'] or '',r['event']]
                  for r in run('SELECT l.*,i.code,i.cid'+sql+' ORDER BY l.id',*params)]
            a.log('操作履歴CSV出力（検索条件付き '+str(total)+'件）')
            return a.export('history-search',[['ID','日時 JST','利用者','受審ID','項目ID','項目番号','操作']]+rows)
        per=100
        pages=max(1,(total+per-1)//per)
        page=value('page',6)
        page=min(max(int(page) if page.isascii() and page.isdigit() else 1,1),pages)
        rows=run('SELECT l.*,i.code,i.cid'+sql+' ORDER BY l.id DESC LIMIT ? OFFSET ?',*params,per,(page-1)*per).fetchall()
        from urllib.parse import urlencode
        return a.render('logs',rows=rows,total=total,page=page,pages=pages,f=f,
            path=urlencode({k:v for k,v in f.items() if v}),cycles=run('SELECT id,title FROM cycles ORDER BY id DESC').fetchall())

    @app.get('/manage/<cid:int>')
    def manage(cid):
        admin()
        return a.render('manage',c=cycle(cid),closed=locked(a,cid),
          routes=run("""SELECT x.*,u.name first_name,v.name final_name,u.active a1,v.active a2
                       FROM routes x LEFT JOIN users u ON u.id=x.first_uid JOIN users v ON v.id=x.final_uid
                       WHERE cid=? ORDER BY dept""",cid).fetchall(),
          admins=run('SELECT id,name FROM users WHERE admin=1 AND active=1 ORDER BY name').fetchall(),
          mode=a.workflow.mode(a,cid),
          deps=run('SELECT DISTINCT dept FROM items WHERE cid=? ORDER BY dept',cid).fetchall(),
          excluded=run('SELECT i.*,x.note FROM items i JOIN item_exclusions x ON i.id=x.iid WHERE cid=?',cid).fetchall(),
          pending=one('SELECT count(*) FROM actions WHERE verified=0 AND iid IN (SELECT id FROM items WHERE cid=?)',cid)[0],
          incomplete=one('SELECT count(*) FROM items WHERE cid=? AND state<>4 AND id NOT IN (SELECT iid FROM item_exclusions)',cid)[0])

    @app.post('/manage/<cid:int>')
    def configure(cid):
        admin()
        c=cycle(cid)
        op=field('op',True)
        if op in ('close','open'):
            check(field('confirm')==c['title'],'受審名の確認入力が一致しません')
            note=field('note',True,1000)
            if op=='close':
                editable(a,cid)
                run('INSERT INTO closed VALUES(?,?,?,?)',cid,a.user()['name'],a.stamp(),note)
                run('DELETE FROM sessions WHERE uid IN (SELECT uid FROM viewers WHERE cid=?)',cid)
                run('UPDATE users SET active=0 WHERE id IN (SELECT uid FROM viewers WHERE cid=?)',cid)
            else:
                check(locked(a,cid))
                run('DELETE FROM closed WHERE cid=?',cid)
            run('UPDATE items SET rev=rev+1 WHERE cid=?',cid)
            a.log(f"受審 #{cid} "+('締め ' if op=='close' else '再開 ')+note)
        else:
            editable(a,cid)
            check(op in ('route','clear'))
            dep=field('dept',True)
            check(not one('SELECT id FROM items WHERE cid=? AND dept=? AND state=2',cid,dep),'確認待ちの項目を先に処理してください',409)
            if op=='route':
                check(one('SELECT id FROM items WHERE cid=? AND dept=?',cid,dep))
                final=field('final',True)
                first=field('first',True) if a.workflow.mode(a,cid)==3 else None
                check(final!=first,'一次と最終は別の人を選択してください')
                for uid in (first,final):
                    if uid:
                        check(one('SELECT id FROM users WHERE id=? AND admin=1 AND active=1',uid),'利用可能な事務局担当者を選択してください')
                run('INSERT OR REPLACE INTO routes VALUES(?,?,?,?)',cid,dep,first,final)
            else:
                run('DELETE FROM routes WHERE cid=? AND dept=?',cid,dep)
            run('UPDATE items SET rev=rev+1 WHERE cid=? AND dept=?',cid,dep)
            a.log(f'受審 #{cid} 承認経路 {dep} '+('解除' if op=='clear' else f'一次 {first or "-"} 最終 {final}'))
        a.redirect(f'/manage/{cid}')

    @app.post('/exclude/<i:int>')
    def exclude(i):
        admin()
        r=one('SELECT * FROM items WHERE id=?',i)
        check(r)
        editable(a,r['cid'])
        check(str(r['rev'])==field('rev'),'更新されています',409)
        if field('op')=='restore':
            check(run('DELETE FROM item_exclusions WHERE iid=?',i).rowcount)
            event='対象に復帰'
        else:
            check(field('op')=='exclude' and r['state'] in (0,1,3),'確認済み項目は先に再開してください')
            check(not one('SELECT id FROM actions WHERE iid=? AND verified=0',i),'未解決の指摘があります')
            note=field('note',True,500)
            run('INSERT INTO item_exclusions VALUES(?,?,?,?)',i,note,a.user()['name'],a.stamp())
            event='集計対象から除外 '+note
        run('UPDATE items SET rev=rev+1 WHERE id=?',i)
        a.log(event,i)
        a.redirect('/manage/'+str(r['cid']))

    @app.get('/report/<cid:int>')
    def report(cid):
        c=cycle(cid)
        q=dict(parse_qsl(a.req.query_string))
        today=a.now().date().isoformat()
        rows=active_rows(a,cid)
        by_id={r['id']:r for r in rows}
        gaps=[]
        for r in rows:
            warnings=[]
            if not r['due'] and r['state']!=4: warnings.append('提出期限なし')
            if r['due'] and r['due']<today and r['state']!=4: warnings.append('提出期限超過')
            if r['owner_id'] and not r['owner_active']: warnings.append('担当者停止中')
            if r['grade']!='対象外' and not r['evidence']: warnings.append('資料なし')
            if r['missing']: warnings.append(f"要件未対応 {r['missing']}件")
            if r['state']==4 and not r['shared'] and r['grade']!='対象外': warnings.append('提示資料未選択')
            if r['state']==3: warnings.append('差戻し')
            if r['grade']=='C' or r['result']=='C': warnings.append('評価C')
            if warnings:
                gaps.append((r,' / '.join(warnings)))
        tasks=[]
        for row in run("""SELECT x.*,f.actor,f.at,f.note confirmation,k.origin,
               (SELECT count(*) FROM carried y WHERE y.origin=x.id) copied
               FROM actions x JOIN items i ON x.iid=i.id LEFT JOIN followup f ON f.aid=x.id
               LEFT JOIN carried k ON k.aid=x.id WHERE i.cid=? ORDER BY verified,x.due,x.id""",cid):
            if row['iid'] not in by_id:
                continue
            t=dict(row)
            t['item']=by_id[t['iid']]
            t['status']='確認済み' if t['verified'] else '効果確認待ち' if t['report'] else '改善中'
            t['late']=not t['verified'] and t['due']<today
            tasks.append(t)
        waiting=sum(not x['verified'] and bool(x['report']) for x in tasks)
        late=sum(x['late'] for x in tasks)
        count=len(tasks)
        if q.get('show')=='late': tasks=[t for t in tasks if t['late']]
        elif q.get('show')=='open': tasks=[t for t in tasks if not t['verified']]
        elif q.get('show')=='waiting': tasks=[t for t in tasks if t['status']=='効果確認待ち']
        if q.get('csv')=='tasks':
            return a.export('actions',[['番号','項目','主担当','改善ID','区分','指摘・計画','担当','期限','状況','期限超過','実施報告','確認者','確認日時','効果確認','継承元ID']]+
                [[x['item']['code'],x['item']['title'],x['item']['dept'],x['id'],x['category'],x['note'],x['owner'],x['due'],x['status'],'超過' if x['late'] else '',x['report'],x['actor'] or '',x['at'] or '',x['confirmation'] or '',x['origin'] or ''] for x in tasks])
        if q.get('csv')=='gaps':
            return a.export('readiness',[['番号','項目','主担当','担当者','要確認事項']]+[[r['code'],r['title'],r['dept'],r['owner_name'] or '',m] for r,m in gaps])
        return a.render('report',c=c,rows=rows,tasks=tasks,waiting=waiting,late=late,count=count,gaps=gaps,
            show=q.get('show',''),done=sum(r['state']==4 for r in rows),closed=locked(a,cid))

    @app.post('/reschedule/<i:int>')
    def reschedule(i):
        a.admin()
        r=a.item(i)
        editable(a,r['cid'])
        check(str(r['rev'])==field('rev'),'更新されています',409)
        aid=field('aid',True)
        x=one('SELECT * FROM actions WHERE id=? AND iid=? AND verified=0',aid,i)
        check(x)
        owner=field('owner',True)
        due=a.date(field('due',True))
        note=field('note',True,1000)
        run('UPDATE actions SET owner=?,due=? WHERE id=?',owner,due,aid)
        run('UPDATE items SET rev=rev+1 WHERE id=?',i)
        run('UPDATE signoff SET first_uid=NULL WHERE iid=?',i)
        a.log(f"改善 #{aid} 担当 {x['owner']} → {owner} 期限 {x['due']} → {due} 理由 {note}",i)
        a.redirect(f'/item/{i}')

    @app.post('/batch/<cid:int>')
    def batch(cid):
        admin()
        cycle(cid)
        editable(a,cid)
        ids=a.req.forms.getall('chosen')
        check(0<len(ids)<=500,'1～500項目を選択してください')
        op=field('op',True)
        check(op in ('notice','due','need'))
        data=field('value',True)
        if op=='due': a.date(data)
        for pair in set(ids):
            i,sep,rev=pair.partition(':')
            r=one('SELECT * FROM items WHERE id=? AND cid=? AND rev=? AND id NOT IN (SELECT iid FROM item_exclusions)',i,cid,rev)
            check(sep and r and r['state']!=4,'完了済みまたは更新された項目があります。全件取り消しました',409)
            if op=='notice':
                run('INSERT INTO notices(iid,message,at) VALUES(?,?,?)',i,data,a.stamp())
            elif op=='need':
                check(r['state']!=2 and not one('SELECT id FROM requirements WHERE iid=? AND label=?',i,data),'確認待ちか要件重複があります。全件取り消しました',409)
                run('INSERT INTO requirements(iid,label) VALUES(?,?)',i,data)
            else:
                check(not one('SELECT iid FROM planning WHERE iid=? AND start>?',i,data),'開始日以前の期限があります。全件取り消しました')
                run('UPDATE items SET due=? WHERE id=?',data,i)
            run('UPDATE items SET rev=rev+1 WHERE id=?',i)
            a.log('一括'+dict(due='期限変更',notice='督促',need='必要資料追加')[op]+' '+data,i)
        a.redirect('/?c='+str(cid))

