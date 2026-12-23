# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 MONOU (https://monou.jp)
"""Cycle and item workspaces. No external services required."""
import calendar, datetime as dt, json, os, math, hashlib, secrets
import control, sheets
SCHEMA="""
CREATE TABLE IF NOT EXISTS notes5(id INTEGER PRIMARY KEY,cid INTEGER REFERENCES cycles,iid INTEGER REFERENCES items,kind TEXT,data TEXT,author TEXT,at TEXT);
CREATE INDEX IF NOT EXISTS scope5 ON notes5(cid,kind,iid);
CREATE TABLE IF NOT EXISTS panel(uid INTEGER PRIMARY KEY REFERENCES users,cid INTEGER REFERENCES cycles,round TEXT,until_day TEXT);
CREATE TABLE IF NOT EXISTS ratings(uid INTEGER REFERENCES panel,iid INTEGER REFERENCES items,grade TEXT,note TEXT,at TEXT,PRIMARY KEY(uid,iid));
CREATE TABLE IF NOT EXISTS library5(did INTEGER PRIMARY KEY REFERENCES docs,series TEXT,edition TEXT,page TEXT,origin INTEGER REFERENCES docs);
CREATE TABLE IF NOT EXISTS delegate5(cid INTEGER REFERENCES cycles,principal INTEGER REFERENCES users,agent INTEGER REFERENCES users,start TEXT,stop TEXT,PRIMARY KEY(cid,principal));
CREATE TABLE IF NOT EXISTS config5(key TEXT PRIMARY KEY,value TEXT);
CREATE TABLE IF NOT EXISTS otp5(uid INTEGER PRIMARY KEY REFERENCES users,secret TEXT,last INTEGER);
CREATE TABLE IF NOT EXISTS idle5(token TEXT PRIMARY KEY REFERENCES sessions ON DELETE CASCADE,at INTEGER);
CREATE TABLE IF NOT EXISTS dep5(name TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS sites5(site TEXT,period TEXT,total INTEGER,done INTEGER,pending INTEGER,late INTEGER,PRIMARY KEY(site,period));
CREATE TABLE IF NOT EXISTS extra5(nid INTEGER PRIMARY KEY REFERENCES notes5,name TEXT,body BLOB);
PRAGMA user_version=5;
"""
# * required, : date, + long text, | choice
forms={
 'cert':('認定・期中確認','*認定開始日: *有効期限: 提出期限: 提出済日:'),
 'case':('質改善活動事例','*活動名 *背景+ *取組+ *開始: *終了: 予算 *成果+ 課題+ 工夫+'),
 'visit':('審査日程','*日付: *時刻 *場所 *内容 *担当'),
 'area':('領域責任者','*領域 *責任者'),
 'annual':('年間活動・定期点検','*活動名 *担当 *期限: 周期月|0|1|3|6|12'),
 'tree':('評価基準・機能種別','*領域 *大項目 *中項目 評価の視点+ 共通機能種別 主副|主|副'),
 'element':('評価の要素','*確認事項'),
 'mid':('期中評価','現在評価|未入力|S|A|B|C 改善状況+'),
 'talk':('部署間相談','*宛先 *相談内容+'),
 'ask':('追加資料・質問','*優先度|緊急|通常 *担当部署 *依頼内容+'),
 'quiz':('理解度テスト','*設問+ *正答 *解説+'),
 'life':('資料の期限・確認','作成日: 対象開始: 対象終了: 有効期限: 最終確認: 次回確認: 周期月|0|1|3|6|12 保存期限: リンク確認|未確認|正常|要修正'),
 'share':('共通資料に登録','*資料キー *版 ページ'),
 'use':('最新版を紐付け','*資料キー ページ'),
 'ai':('院内AI下書き','用途|自己評価|根拠候補|矛盾・不足|想定質問|改善案|引き継ぎ'),
}
def shift(s,n):
    d=dt.date.fromisoformat(s)
    y,m=divmod(d.year*12+d.month-1+n,12)
    return dt.date(y,m+1,min(d.day,calendar.monthrange(y,m+1)[1])).isoformat()
def deadline(d):
    s=shift(d['認定開始日'],24)
    return d.get('提出期限') or s[:8]+str(calendar.monthrange(int(s[:4]),int(s[5:7]))[1])
def alert(d,day):
    if d.get('提出済日'):return ''
    end=deadline(d)
    if day>end:return '提出期限超過'
    return next((str(n)+'か月以内' for n in (3,6,12) if shift(end,-n)<=day),'')
def insert(a,c,i,k,d):
    return a.run('INSERT INTO notes5(cid,iid,kind,data,author,at) VALUES(?,?,?,?,?,?)',c,i,k,json.dumps(d,ensure_ascii=False),a.user()['name'],a.stamp()).lastrowid
def carry(a,c,source):
    for n in a.run("""SELECT n.*,b.id target FROM notes5 n JOIN items x ON x.id=n.iid JOIN items b ON b.code=x.code AND b.cid=?
        WHERE n.cid=? AND n.kind IN ('tree','element','mid') ORDER BY n.id""",c,source).fetchall():
        d=json.loads(n['data'])
        if n['kind']=='element':d={'確認事項':d['確認事項']}
        insert(a,c,n['target'],'prior' if n['kind']=='mid' else n['kind'],d)
def notify(a,i,msg):
    a.run('INSERT INTO notices(iid,message,at) VALUES(?,?,?)',i,msg,a.stamp())
def parse(a,k):
    d={}
    for index,spec in enumerate(forms[k][1].split()):
        name=spec.split('|')[0].strip('*+:')
        v=a.field('field'+str(index),spec.startswith('*'),4000 if spec.endswith('+') else 200)
        if spec.endswith(':'):
            a.date(v)
            a.check(not v or '1900'<=v[:4]<='9900')
        if '|' in spec:a.check(v in spec.split('|')[1:])
        d[name]=v
    for l,r in [('開始','終了'),('認定開始日','有効期限'),('対象開始','対象終了'),('最終確認','次回確認')]:
        if d.get(l) and d.get(r):a.check(d[l]<=d[r])
    if k=='life' and d['最終確認'] and not d['次回確認'] and int(d['周期月']):
        d['次回確認']=shift(d['最終確認'],int(d['周期月']))
    if k=='cert':d['提出期限']=deadline(d)
    return d
def filedata(a,f):
    name=f.raw_filename.replace('\\','/').split('/')[-1]
    b=f.file.read()
    a.check(b and len(b)<=8388608 and a.integrity.admitted(name,b),'ファイル形式・容量を確認してください')
    control.scan(a,b)
    return name,b
def register(a):
    get,post=a.app.get,a.app.post
    one,run,check,f=a.one,a.run,a.check,a.field
    control.register(a)
    @get('/pulse')
    def pulse():
        u=a.user()
        messages=run('''SELECT n.id,i.id iid,i.code,n.message FROM notices n JOIN items i ON i.id=n.iid
          WHERE n.seen=0 AND i.cid NOT IN (SELECT cid FROM closed) AND i.id NOT IN (SELECT iid FROM item_exclusions)
          AND (? OR i.dept=? OR i.sub=? OR EXISTS(SELECT 1 FROM teams t WHERE t.iid=i.id AND t.dept=?))
          ORDER BY n.id DESC LIMIT 5''',u['admin'],u['dept'],u['dept'],u['dept'])
        return {'messages':[dict(x) for x in messages]}
    @get('/panel')
    @post('/panel')
    def blind():
        u=a.user()
        p=one('SELECT * FROM panel WHERE uid=? AND until_day>=?',u['id'],a.now().date().isoformat())
        check(p and not a.operations.locked(a,p['cid']),'模擬審査は終了しました',403)
        if a.req.method=='POST':
            i=f('iid',True)
            check(one('SELECT id FROM items WHERE id=? AND cid=? AND id NOT IN (SELECT iid FROM item_exclusions)',i,p['cid']) and f('score') in a.GRADES[1:])
            check(not one('SELECT 1 FROM ratings WHERE uid=? AND iid=?',u['id'],i),'採点済みです',409)
            run('INSERT INTO ratings VALUES(?,?,?,?,?)',u['id'],i,f('score'),f('note',True,3000),a.stamp())
            a.log('模擬採点',i)
            a.redirect('/panel#i'+str(i))
        return a.render('panel',blind=True,p=p,rows=run('SELECT code,title,items.id,r.grade,r.note FROM items LEFT JOIN ratings r ON r.iid=items.id AND r.uid=? WHERE cid=? AND items.id NOT IN (SELECT iid FROM item_exclusions) ORDER BY code',u['id'],p['cid']).fetchall())
    @get('/hub/<c:int>')
    @post('/hub/<c:int>')
    def hub(c):
        cycle=one('SELECT * FROM cycles WHERE id=?',c)
        check(cycle)
        u=a.user()
        admin=u['admin']
        day=a.now().date().isoformat()
        rows={r['id']:r for r in a.operations.active_rows(a,c)}
        i=int(a.req.query.i) if a.req.query.i.isascii() and a.req.query.i.isdigit() and len(a.req.query.i)<12 else None
        if a.req.query.i:check(i and i in rows,'担当外です',403)
        path='/hub/'+str(c)+('?i='+str(i) if i else '')
        data={}
        allnotes={}
        for n in run('SELECT * FROM notes5 WHERE cid=? ORDER BY id',c):
            if n['iid'] and n['iid'] not in rows:continue
            d=json.loads(n['data'])
            n=dict(n,d=d)
            data.setdefault((n['iid'],n['kind']),[]).append(n)
            allnotes[n['id']]=n
        def last(j,k):
            return data.get((j,k),[{'d':{}}])[-1]['d']
        docs={x['id']:dict(x) for x in run("""SELECT d.id,d.title,d.url,d.filename,d.removed,d.iid,l.series,l.edition,l.page,l.origin,m.version,m.remote_id FROM docs d JOIN items b ON b.id=d.iid
        LEFT JOIN library5 l ON l.did=d.id LEFT JOIN imports m ON m.did=d.id WHERE b.cid=? ORDER BY d.id""",c) if x['iid'] in rows}
        latest={x['series']:x['id'] for x in docs.values() if x['origin']==x['id']}
        lives={n['d']['資料ID']:n['d'] for n in allnotes.values() if n['kind']=='life'}
        for x in docs.values():
            d=lives.get(x['id'],{})
            x['life']=d
            x['flags']=[v for k,v in [('有効期限','失効'),('次回確認','要点検'),('保存期限','廃棄検討')] if d.get(k) and d[k]<day]
            if x['series'] and (latest.get(x['series'],x['origin'])!=x['origin'] or one('SELECT 1 FROM library5 l JOIN docs d ON d.id=l.did JOIN items t ON t.id=d.iid WHERE t.cid=? AND l.series=? AND l.origin=l.did AND l.did>?',c,x['series'],x['origin'])):x['flags'].append('旧版')
            if d.get('リンク確認')=='要修正':x['flags'].append('リンク異常')
        scores=[dict(x) for x in run('SELECT r.*,p.round,u.name FROM ratings r JOIN panel p ON p.uid=r.uid JOIN users u ON u.id=r.uid WHERE p.cid=?',c) if x['iid'] in rows]
        output=''
        options=('tree element mid talk ask quiz life share use ai' if i else 'cert case visit area annual').split()
        if a.req.method=='POST':
            a.operations.editable(a,c)
            k=f('op',True)
            if k not in ('mid','talk','answer','check','reply','learn','life','ai','replace'):a.admin()
            if i:check(f('revision')==str(rows[i]['rev']),'情報が更新されました。再読込してください',409)
            if k in ('share','life','replace','purge'):
                x=docs.get(int(f('did')) if f('did').isascii() and f('did').isdigit() and len(f('did'))<15 else -1)
                check(x and x['iid']==i and (not x['removed'] or k=='purge'))
            if k in options:
                d=parse(a,k)
                if k=='ai':
                    files=[x['title'] for x in docs.values() if x['iid']==i and not x['removed']]
                    if d['用途']=='根拠候補':
                        term=rows[i]['title']+rows[i]['reason']
                        grams={term[n:n+2] for n in range(len(term)-1)}
                        candidates=sorted((x for x in docs.values() if not x['removed']),key=lambda x:sum(g in x['title'] for g in grams),reverse=True)
                        files=[str(x['id'])+' '+x['title'] for x in candidates[:40]]
                    output=control.draft(a,rows[i],d['用途'],files)
                elif k=='share':
                    check(not x['series'] and not any(t['series']==d['資料キー'] and t['edition']==d['版'] for t in docs.values()),'登録済みです')
                    run('INSERT INTO library5 VALUES(?,?,?,?,?)',x['id'],d['資料キー'],d['版'],d['ページ'],x['id'])
                    for j in set(t['iid'] for t in docs.values() if t['series']==d['資料キー'] and not t['removed']):notify(a,j,'共通資料の新版を確認 '+d['資料キー'])
                elif k=='use':
                    src=latest.get(d['資料キー'])
                    check(src and not docs[src]['removed'] and rows[i]['state'] in (0,1,3),'最新版または項目の再開を確認してください')
                    check(not any(t['origin']==src and t['iid']==i and not t['removed'] for t in docs.values()),'紐付け済みです')
                    b=one('SELECT body FROM docs WHERE id=?',src)[0]
                    if b:control.scan(a,b)
                    did=run('INSERT INTO docs(iid,title,url,filename,body) SELECT ?,title,url,filename,body FROM docs WHERE id=?',i,src).lastrowid
                    run('INSERT INTO library5 VALUES(?,?,?,?,?)',did,d['資料キー'],docs[src]['edition'],d['ページ'],src)
                    if src in lives:insert(a,c,i,'life',dict(lives[src],資料ID=did))
                    run('UPDATE items SET state=1 WHERE id=?',i)
                else:
                    if k=='life':
                        if not admin:d['保存期限']=x['life'].get('保存期限','')
                        d['資料ID']=x['id']
                    if k=='ask':
                        check(d['担当部署'] in [rows[i]['dept'],rows[i]['sub']]+[t[0] for t in run('SELECT dept FROM teams WHERE iid=?',i)],'担当・協力部署を指定してください')
                        d['状態']='依頼'
                    if k in ('tree','element'):check(rows[i]['state'] in (0,1,3),'再開が必要です',409)
                    insert(a,c,i,k,d)
                    if k in ('talk','ask'):notify(a,i,forms[k][0]+' '+str(d.get('優先度',''))+' '+(d.get('担当部署') or d['宛先']))
            elif k=='panel' and not i:
                name=f('name',True,50)
                pw=f('password',True,256)
                stop=a.date(f('stop',True))
                check(stop>=day and len(pw)>=12 and not one('SELECT 1 FROM users WHERE name=?',name))
                uid=run("INSERT INTO users(name,dept,admin,pw) VALUES(?,'模擬審査',0,?)",name,a.password(pw)).lastrowid
                run('INSERT INTO panel VALUES(?,?,?,?)',uid,c,f('round',True),stop)

            elif k=='replace':
                notify(a,i,'差替依頼 #'+str(x['id'])+' '+f('reason',True))
            elif k=='purge':
                check(x['removed'] and '廃棄検討' in x['flags'] and not x['series'] and f('confirm')=='廃棄' and not one('SELECT 1 FROM released WHERE did=?',x['id']),'廃棄条件外です')
                run("UPDATE docs SET body=NULL,url='',filename='',title='廃棄済' WHERE id=?",x['id'])
                a.log('廃棄 #'+str(x['id']),i)
            elif k=='improve' and i:
                source=f('source',True)
                if source.startswith('r'):
                    text=next((x['note'] for x in scores if str(x['uid'])==source[1:] and x['iid']==i),None)
                else:
                    text=next((x['d']['依頼内容']+' '+x['d'].get('回答','') for x in data.get((i,'ask'),[]) if str(x['id'])==source),None)
                check(text and rows[i]['state']!=4,'完了項目は再開してください')
                check(not any(t['d']['source']==source for t in data.get((i,'converted'),[])),'登録済みです')
                run("INSERT INTO actions(iid,category,note,owner,due) VALUES(?,'指摘',?,?,?)",i,text,f('owner',True),a.date(f('due',True)))
                run('UPDATE signoff SET first_uid=NULL WHERE iid=?',i)
                insert(a,c,i,'converted',dict(source=source))
            else:
                n=next((n for n in allnotes.values() if str(n['id'])==f('nid') and n['iid']==i),None)
                check(n)
                d=n['d']
                expect={'answer':'ask','review':'ask','show':'ask','reply':'talk','learn':'quiz','check':'element','finish':'annual'}
                check(expect.get(k)==n['kind'])
                if k=='learn':
                    ok=f('answer',True)==d['正答']
                    insert(a,c,i,'result',{'設問ID':n['id'],'判定':'正解' if ok else '復習','解説':d['解説']})
                elif k=='reply':insert(a,c,i,'talk',{'宛先':n['author'],'相談内容':f('answer',True,4000),'返信先':n['id']})
                else:
                    if k=='check':
                        check(rows[i]['state'] in (0,1,3),'再開が必要です',409)
                        d['確認']='未確認' if d.get('確認')=='済' else '済'
                    elif k=='finish':
                        check(not d.get('実績'))
                        d['実績']=f('answer',True)
                        if int(d['周期月']):insert(a,c,None,'annual',dict(d,期限=shift(d['期限'],int(d['周期月'])),実績=''))
                    else:
                        old,new={'answer':('依頼','確認待ち'),'review':('確認待ち','提示可'),'show':('提示可','提示済')}[k]
                        check(d['状態']==old,'状態を再確認してください',409)
                        if k=='answer':
                            check(admin or u['dept']==d['担当部署'],'担当外です',403)
                            d['回答']=f('answer',True,4000)
                            upload=a.req.files.get('file')
                            if upload:
                                name,b=filedata(a,upload)

                                run('INSERT INTO extra5 VALUES(?,?,?)',n['id'],name,b)
                                d['添付']=name
                        d['状態']=new
                        notify(a,i,'追加依頼 #'+str(n['id'])+' '+new)
                    d['更新']=a.stamp()+' '+u['name']
                    run('UPDATE notes5 SET data=? WHERE id=?',json.dumps(d,ensure_ascii=False),n['id'])
            if i and k!='ai':run('UPDATE items SET rev=rev+1 WHERE id=?',i)
            a.log('拡張 '+k,i)
            if not output:a.redirect(path)

        cert=last(None,'cert')
        areas={}
        report=[]
        copies={}
        for x in docs.values():
            if not x['removed'] and not i:
                digest=x['url'] or hashlib.sha256(one('SELECT body FROM docs WHERE id=?',x['id'])[0] or b'').hexdigest()
                copies.setdefault(digest,[]).append(x['id'])
        for j,r in rows.items():
            t=last(j,'tree')
            group=t.get('領域','未分類')
            area=areas.setdefault(group,[0,0,''])
            area[0]+=1
            area[1]+=int(r['state']==4)
            m=last(j,'mid')
            g=r['result']
            current=m.get('現在評価','未入力')
            miss=[]
            if t.get('主副')!='副' and g!='対象外':
                if not g:miss.append('認定時未登録')
                if current=='未入力':miss.append('現在評価')
                if g in ('B','C') and not m.get('改善状況'):miss.append('改善状況')
            issues=[]
            if r['missing'] or (not r['evidence'] and r['grade']!='対象外'):issues.append('資料不足')
            if r['pending']:issues.append('改善中')
            if any(n['d'].get('確認')!='済' for n in data.get((j,'element'),[])):issues.append('要素未確認')
            if any(x['flags'] and not x['removed'] and x['iid']==j for x in docs.values()):issues.append('資料要確認')
            report.append([r['code'],r['title'],r['dept'],group,t.get('大項目',''),t.get('中項目',''),g,current,m.get('改善状況',''),'・'.join(miss),'・'.join(issues),j])
        for n in data.get((None,'area'),[]):
            d=n['d']
            if d['領域'] in areas:areas[d['領域']][2]=d['責任者']
        def pts(unit):
            def point(h,v):
                angle=2*math.pi*h/len(areas)
                radius=94*(1 if unit else v[1]/v[0])
                return f'{110+radius*math.sin(angle):.1f},{110-radius*math.cos(angle):.1f}'
            return ' '.join(point(h,v) for h,v in enumerate(areas.values()))
        q=a.req.query
        if q.xlsx:
            head=['番号','項目名','担当','領域','大項目','中項目','認定時','現在','改善状況','記載漏れ','準備課題']
            out=[head]+[v[:-1] for v in report]
            if q.xlsx=='items':out=[a.HEADER]+[[r[k] for k in a.FIELDS] for r in rows.values()]
            if q.xlsx=='case':
                keys=forms['case'][1].replace('*','').replace('+','').replace(':','').split()
                out=[keys]+[[n['d'][k] for k in keys] for n in data.get((None,'case'),[])]
            return sheets.download(a,out)
        diff=[]
        if q.compare:
            check(one('SELECT id FROM cycles WHERE id=?',q.compare))
            a.admin()
            old={r['code']:r for r in a.operations.active_rows(a,q.compare)}
            new={r['code']:r for r in rows.values()}
            def desc(r):
                if not r:return '—'
                v=one("SELECT data FROM notes5 WHERE iid=? AND kind='tree' ORDER BY id DESC",r['id'])
                return r['title']+' '+' / '.join(json.loads(v[0]).values() if v else [])+' '+' / '.join(json.loads(x[0])['確認事項'] for x in run("SELECT data FROM notes5 WHERE iid=? AND kind='element' ORDER BY id",r['id']))
            for code in sorted(old.keys()|new.keys()):
                l,r=desc(old.get(code)),desc(new.get(code))
                if l!=r:diff.append((code,l,r))
        return a.render('hub',c=cycle,i=i,rows=rows,items=report,areas=areas,pts=pts,cert=cert,warning=alert(cert,day) if cert else '',docs=docs,duplicates=[v for v in copies.values() if len(v)>1],scores=scores,output=output,options=options,forms=forms,data=data,last=last,diff=diff,cycles=list(run('SELECT * FROM cycles WHERE id<>?',c)),closed=a.operations.locked(a,c),bc=q.bc,compare=q.compare)
    @get('/additional/<nid:int>')
    def extra(nid):
        n=one("SELECT * FROM notes5 WHERE id=? AND kind='ask'",nid)
        check(n and not a.user()['viewer'])
        a.item(n['iid'])
        x=one('SELECT * FROM extra5 WHERE nid=?',nid)
        check(x)
        a.res.content_type='application/octet-stream'
        a.res.set_header('Content-Disposition',"attachment; filename*=UTF-8''"+a.quote(x['name'],safe=''))
        return x['body']

