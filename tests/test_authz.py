# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 MONOU (https://monou.jp)
"""Authorization matrix: who may read, change or download what.

Roles
  anon      no session
  admin     事務局
  nurse     看護部 (primary/secondary on some items)
  outsider  検査科 (no items at all)
  surveyor  review-day viewer of cycle 1
  surveyor2 review-day viewer of cycle 2
  expired   viewer of cycle 1 whose period ended
  mock      mock-review panel member of cycle 1
  gone      deactivated 看護部 user
"""
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
import webtest
import app
from demo import seed

PW='demo-local-only'
SKIP={'logs','sessions','idle5','failures'}


def fingerprint():
    """Hash of every business table (logs/sessions excluded)."""
    h=hashlib.sha256()
    with app.closing(app.connect()) as c:
        for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
            if t in SKIP:
                continue
            for row in sorted(repr(tuple(r)) for r in c.execute(f'SELECT * FROM "{t}"')):
                h.update((t+row).encode())
    return h.hexdigest()


class Base(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        app.DATA=Path(tmp.name)
        app.initialize(PW)
        with app.closing(app.connect()) as c,c:
            seed(c,app.now().date())
            same=lambda name,dept,admin=0:c.execute("INSERT INTO users(name,dept,admin,pw) SELECT ?,?,?,pw FROM users WHERE name='admin'",(name,dept,admin)).lastrowid
            same('outsider','検査科')
            gone=same('gone','看護部')
            c.execute('UPDATE users SET active=0 WHERE id=?',(gone,))
            # cycle 2 with an item of 看護部
            c.execute("INSERT INTO cycles VALUES(2,'別の受審','一般','v2','')")
            c.execute("INSERT INTO items(id,cid,code,title,dept,sub,due,prev,grade,state,reason) VALUES(100,2,'B-01','第二受審の項目','看護部','','','','A',4,'第二受審の理由')")
            self.doc_c2=c.execute("INSERT INTO docs(iid,title,filename,body) VALUES(100,'第二受審の資料','c2.txt',?)",('cycle2-secret'.encode(),)).lastrowid
            c.execute('INSERT INTO released VALUES(?,1,?)',(self.doc_c2,'2026-01-01'))
            # item 1 (総務課, completed): one released and one internal attachment
            self.doc_released=c.execute("SELECT id FROM docs WHERE iid=1").fetchone()[0]
            c.execute('INSERT INTO released VALUES(?,1,?)',(self.doc_released,'2026-01-01'))
            self.doc_internal=c.execute("INSERT INTO docs(iid,title,filename,body) VALUES(1,'院内限り','internal.txt',?)",('internal-only'.encode(),)).lastrowid
            # item 3 (看護部, 確認待ち) attachment: not completed, never visible to viewers
            self.doc_pending=c.execute("SELECT id FROM docs WHERE iid=3").fetchone()[0]
            # item 2 (薬剤部 primary, 看護部 secondary)
            self.doc_item2=c.execute("SELECT id FROM docs WHERE iid=2").fetchone()[0]
            # viewers and panel
            v=same('surveyor','審査閲覧');c.execute('INSERT INTO viewers VALUES(?,1)',(v,));c.execute("INSERT INTO expiry VALUES(?,'2999-12-31')",(v,))
            v=same('surveyor2','審査閲覧');c.execute('INSERT INTO viewers VALUES(?,2)',(v,));c.execute("INSERT INTO expiry VALUES(?,'2999-12-31')",(v,))
            v=same('expired','審査閲覧');c.execute('INSERT INTO viewers VALUES(?,1)',(v,));c.execute("INSERT INTO expiry VALUES(?,'2000-01-01')",(v,))
            p=same('mock','模擬審査');c.execute("INSERT INTO panel VALUES(?,1,'第1回','2999-12-31')",(p,))
            # additional-request attachment and a notice on item 1 (総務課)
            self.note=c.execute("INSERT INTO notes5(cid,iid,kind,data,author,at) VALUES(1,1,'ask',?,'admin','2026-01-01 09:00')",
                                (json.dumps({'優先度':'通常','担当部署':'総務課','依頼内容':'総務の依頼','状態':'確認待ち','添付':'ask.txt'},ensure_ascii=False),)).lastrowid
            c.execute("INSERT INTO extra5 VALUES(?,'ask.txt',?)",(self.note,'ask-secret'.encode()))
            c.execute("INSERT INTO notices(iid,message,at) VALUES(1,'総務課だけの督促','2026-01-01 09:00')")
        self.c={n:self.login(n) for n in ('admin','nurse','outsider','surveyor','surveyor2','mock')}
        self.c['anon']=webtest.TestApp(app.application)

    def login(self,name,pw=PW):
        t=webtest.TestApp(app.application)
        f=t.get('/login').form
        f['name']=name
        f['pw']=pw
        r=f.submit()
        self.assertEqual(r.status_int,303,name)
        return t

    def csrf(self,t,path='/'):
        page=t.get(path,expect_errors=True)
        node=page.html.select_one('[name=csrf]') if page.status_int==200 else None
        return node['value'] if node else 'none'

    def rev(self,i):
        with app.closing(app.connect()) as c:
            return str(c.execute('SELECT rev FROM items WHERE id=?',(i,)).fetchone()[0])


# Every mutating endpoint with plausible parameters.
def posts(t):
    return [
        ('/settings',dict(op='cycle',title='不正な受審',kind='x',version='x')),
        ('/settings',dict(op='user',name='intruder',dept='看護部',pw='p'*12,admin='1')),
        ('/cycle/1/add',dict(code='Z-01',title='不正',dept='看護部',sub='',due='',prev='')),
        ('/office',dict(op='viewer',cid='1',name='spy',pw='p'*12)),
        ('/bundle/1',dict(scope='all')),
        ('/workflow/1',dict(op='release',rev=t.rev(1),doc=str(t.doc_internal),reason='1')),
        ('/rule/1',dict(mode='1')),
        ('/expiry/9',dict(until='2999-12-31')),
        ('/history.csv',{}),
        ('/control',dict(op='config',idle='480',quota='0',keep='7')),
        ('/person/2',dict(dept='事務局',admin='1')),
        ('/credential/2',dict(pw=PW,op='password')),
        ('/manage/1',dict(op='close',confirm='青葉記念病院　受審準備',note='x')),
        ('/exclude/5',dict(op='exclude',rev=t.rev(5),note='x')),
        ('/reschedule/2',dict(aid='1',owner='x',due='2030-01-01',note='x',rev=t.rev(2))),
        ('/batch/1',dict(op='notice',value='x',chosen='5:'+t.rev(5))),
        ('/item/1',dict(op='save',rev=t.rev(1),grade='C',reason='改ざん')),
        ('/item/1',dict(op='doc',rev=t.rev(1),title='x',url='https://example.org/')),
        ('/item/5',dict(op='approve',rev=t.rev(5))),
        ('/item/5',dict(op='meta',rev=t.rev(5),code='A-05',title='x',dept='検査科',sub='',due='',prev='')),
        ('/item/5',dict(op='result',rev=t.rev(5),result='S')),
        ('/item/5',dict(op='notice',rev=t.rev(5),message='x')),
        ('/prepare/5',dict(op='require',rev=t.rev(5),label='不正な要件')),
        ('/prepare/1',dict(op='plan',rev=t.rev(1),start='',due='2030-01-01')),
        ('/hub/1',dict(op='cert',field0='2025-04-01',field1='2030-03-31',field2='',field3='')),
        ('/hub/1?i=1',dict(op='mid',revision=t.rev(1),field0='C',field1='x')),
        ('/hub/1?i=5',dict(op='tree',revision=t.rev(5),field0='a',field1='b',field2='c',field3='',field4='',field5='主')),
        ('/panel',dict(iid='1',score='S',note='x')),
        ('/account',dict(old=PW,new='q'*12,again='q'*12)),
    ]


class Anonymous(Base):
    def test_every_route_requires_login(self):
        t=self.c['anon']
        for path in ('/','/settings','/control','/logs','/item/1','/doc/1','/plan/1','/review/1','/report/1',
                     '/hub/1','/hub/1?i=1','/additional/1','/pulse','/account','/panel','/manage/1','/template.csv','/?csv=1'):
            r=t.get(path,status=303)
            self.assertEqual(r.headers['Location'],'/login',path)
        before=fingerprint()
        for path,data in posts(self):
            r=t.post(path,dict(data,csrf='x'),expect_errors=True)
            self.assertIn(r.status_int,(303,403),path)
            if r.status_int==303:
                self.assertEqual(r.headers['Location'],'/login',path)
        self.assertEqual(before,fingerprint())

    def test_forged_cookie(self):
        t=webtest.TestApp(app.application)
        t.set_cookie('medeval_sid','0'*64)
        self.assertEqual(t.get('/',status=303).headers['Location'],'/login')

    def test_deactivated_user_cannot_login(self):
        t=webtest.TestApp(app.application)
        f=t.get('/login').form
        f['name']='gone';f['pw']=PW
        self.assertEqual(f.submit().status_int,200)


class Department(Base):
    """看護部 must only reach 看護部 items (primary, secondary or team)."""

    def test_admin_screens_forbidden(self):
        for name in ('nurse','outsider'):
            t=self.c[name]
            for path in ('/settings','/control','/logs','/manage/1','/review/1','/review/2','/control?site=x&period=y&c=1'):
                t.get(path,status=403)

    def test_no_mutation_outside_permission(self):
        for name in ('nurse','outsider'):
            t=self.c[name]
            token=self.csrf(t)
            before=fingerprint()
            for path,data in posts(self):
                if path=='/account':   # changing one's own password is allowed
                    continue
                r=t.post(path,dict(data,csrf=token),expect_errors=True)
                self.assertIn(r.status_int,(400,403,409),(name,path,data.get('op'),r.status_int))
            self.assertEqual(before,fingerprint(),name)

    def test_other_department_items_hidden(self):
        t=self.c['nurse']
        # 総務課 item 1 and its files
        for path in ('/item/1','/doc/%d'%self.doc_released,'/doc/%d'%self.doc_internal,'/hub/1?i=1','/additional/%d'%self.note,'/item/100'):
            if path=='/item/100':
                t.get(path,status=200)   # 看護部 item in cycle 2 is fine
                continue
            t.get(path,status=403)
        for path in ('/?c=1','/?c=1&csv=1','/report/1','/report/1?csv=tasks','/report/1?csv=gaps','/plan/1','/hub/1','/hub/1?xlsx=items','/pulse'):
            body=t.get(path).body.decode('utf-8-sig','replace') if not path.endswith('xlsx=items') else self.xlsx_text(t.get(path).body)
            for secret in ('院内規程の改訂と周知','総務課だけの督促','総務の依頼','診療録の記載点検'):
                self.assertNotIn(secret,body,(path,secret))
        # own items are visible
        self.assertIn('外来での本人確認',t.get('/?c=1').text)
        # outsider sees nothing at all
        o=self.c['outsider']
        self.assertIn('該当する項目がありません',o.get('/?c=1').text)
        for i in (1,2,3,5):
            o.get('/item/%d'%i,status=403)
        for d in (self.doc_released,self.doc_internal,self.doc_pending,self.doc_item2,self.doc_c2):
            o.get('/doc/%d'%d,status=403)

    @staticmethod
    def xlsx_text(raw):
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            return z.read('xl/worksheets/sheet1.xml').decode()

    def test_secondary_and_team_access(self):
        t=self.c['nurse']
        t.get('/item/2',status=200)                 # 看護部 is secondary
        t.get('/doc/%d'%self.doc_item2,status=200)
        a=self.c['admin']
        page=a.get('/item/1')
        form=[f for f in page.forms.values() if f.action.endswith('/workflow/1') and 'deps' in f.fields][0]
        form['deps']='看護部'
        form.submit(status=303)
        t.get('/item/1',status=200)                 # team member now
        page=a.get('/item/1')
        form=[f for f in page.forms.values() if f.action.endswith('/workflow/1') and 'deps' in f.fields][0]
        form['deps']=''
        form.submit(status=303)
        t.get('/item/1',status=403)                 # revoked immediately

    def test_admin_only_operations_on_own_item(self):
        t=self.c['nurse']
        token=self.csrf(t,'/item/3')
        before=fingerprint()
        for op,extra in [('approve',{}),('return',{'note':'x'}),('reopen',{'note':'x'}),('verify',{'id':'1','note':'x'}),
                         ('result',{'result':'S'}),('notice',{'message':'x'}),('meta',dict(code='A-03',title='x',dept='看護部',sub='',due='',prev=''))]:
            t.post('/item/3',dict(extra,op=op,rev=self.rev(3),csrf=token),status=403)
        for op in ('plan','require','drop'):
            t.post('/prepare/5',dict(op=op,rev=self.rev(5),csrf=token,label='x',rid='1',start='',due=''),status=403)
        for op in ('team','owner','release'):
            t.post('/workflow/5',dict(op=op,rev=self.rev(5),csrf=token),status=403)
        for op in ('tree','element','ask','quiz','share','use','improve','purge'):
            r=t.post('/hub/1?i=5',dict(op=op,revision=self.rev(5),csrf=token,nid='',did='1'),expect_errors=True)
            self.assertIn(r.status_int,(400,403),op)
        self.assertEqual(before,fingerprint())

    def test_cannot_reopen_completed_item_with_action(self):
        t=self.c['nurse']
        token=self.csrf(t,'/item/10')               # 夜勤帯の申し送り: 看護部, completed
        self.assertNotIn('改善を追加',t.get('/item/10').text)
        before=fingerprint()
        t.post('/item/10',dict(op='action',rev=self.rev(10),csrf=token,category='自主点検',note='x',owner='x',due='2030-01-01'),status=403)
        self.assertEqual(before,fingerprint())
        self.c['admin'].post('/item/10',dict(op='action',rev=self.rev(10),csrf=self.csrf(self.c['admin']),category='本審査',note='指摘',owner='看護部',due='2030-01-01'),status=303)

    def test_hub_post_cannot_target_other_cycle_or_item(self):
        t=self.c['nurse']
        token=self.csrf(t)
        before=fingerprint()
        # item 100 belongs to cycle 2; posting through cycle 1 must fail
        t.post('/hub/1?i=100',dict(op='mid',revision=self.rev(100),csrf=token,field0='A',field1=''),status=403)
        t.post('/hub/1?i=1',dict(op='mid',revision=self.rev(1),csrf=token,field0='A',field1=''),status=403)
        # answering another department's request
        t.post('/hub/1?i=1',dict(op='answer',revision=self.rev(1),csrf=token,nid=str(self.note),answer='x'),status=403)
        self.assertEqual(before,fingerprint())


class Viewer(Base):
    def test_only_released_files_of_own_cycle(self):
        t=self.c['surveyor']
        page=t.get('/review/1')
        self.assertIn('院内規程の改訂と周知',page.text)
        self.assertNotIn('院内限り',page.text)
        self.assertNotIn('第二受審',page.text)
        self.assertEqual(t.get('/doc/%d'%self.doc_released).headers['Content-Disposition'][:10],'attachment')
        for d in (self.doc_internal,self.doc_pending,self.doc_item2,self.doc_c2):
            t.get('/doc/%d'%d,status=403)
        t.get('/additional/%d'%self.note,status=403)
        # cycle 2 viewer cannot see cycle 1 at all
        t2=self.c['surveyor2']
        t2.get('/review/1',status=403)
        t2.get('/doc/%d'%self.doc_released,status=403)
        t2.get('/doc/%d'%self.doc_c2,status=200)

    def test_everything_else_is_closed(self):
        for name in ('surveyor','surveyor2'):
            t=self.c[name]
            for path in ('/','/?csv=1','/?c=1&csv=1'):
                self.assertTrue(t.get(path,status=303).headers['Location'].startswith('/review/'))
            for path in ('/item/1','/item/100','/report/1','/plan/1','/hub/1','/hub/1?i=1','/pulse','/account','/settings','/control',
                         '/logs','/template.csv','/manage/1','/panel'):
                t.get(path,status=403)
            token=self.csrf(t,'/review/'+('1' if name=='surveyor' else '2'))
            self.assertNotEqual(token,'none')
            before=fingerprint()
            for path,data in posts(self):
                t.post(path,dict(data,csrf=token),status=403)
            self.assertEqual(before,fingerprint())
            t.post('/logout',dict(csrf=token),status=303)

    def test_release_is_revoked_on_reopen(self):
        t=self.c['surveyor']
        t.get('/doc/%d'%self.doc_released,status=200)
        a=self.c['admin']
        a.post('/item/1',dict(op='reopen',note='再確認',rev=self.rev(1),csrf=self.csrf(a)),status=303)
        t.get('/doc/%d'%self.doc_released,status=403)
        self.assertNotIn('院内規程の改訂と周知',t.get('/review/1').text)

    def test_expired_and_closed(self):
        t=webtest.TestApp(app.application)
        f=t.get('/login').form
        f['name']='expired';f['pw']=PW
        self.assertIn('閲覧期限が終了しました',f.submit().text)
        # an active session stops when the period is shortened
        s=self.c['surveyor']
        with app.closing(app.connect()) as c,c:
            c.execute("UPDATE expiry SET until_day='2000-01-01' WHERE uid=(SELECT id FROM users WHERE name='surveyor')")
        self.assertEqual(s.get('/review/1',status=303).headers['Location'],'/login')
        s.get('/doc/%d'%self.doc_released,status=303)


class Panel(Base):
    def test_panel_is_isolated(self):
        t=self.c['mock']
        page=t.get('/panel')
        self.assertIn('院内規程の改訂と周知',page.text)
        self.assertNotIn('毎月の確認結果',page.text)        # reasons are not shown
        for path in ('/','/item/1','/doc/%d'%self.doc_released,'/review/1','/report/1','/hub/1','/pulse','/account','/settings','/logs'):
            r=t.get(path,expect_errors=True)
            self.assertIn(r.status_int,(303,403),path)
            if r.status_int==303:
                self.assertEqual(r.headers['Location'],'/panel')
        token=self.csrf(t,'/panel')
        t.post('/panel',dict(iid='100',score='S',note='x',csrf=token),status=400)   # other cycle
        t.post('/panel',dict(iid='1',score='S',note='所見',csrf=token),status=303)
        t.post('/panel',dict(iid='1',score='C',note='上書き',csrf=token),status=409)  # only once
        before=fingerprint()
        for path,data in posts(self):
            if path=='/panel':
                continue
            t.post(path,dict(data,csrf=token),status=403)
        self.assertEqual(before,fingerprint())


class Csrf(Base):
    def test_admin_posts_need_token(self):
        a=self.c['admin']
        before=fingerprint()
        for path,data in posts(self):
            for token in (None,'','x'*48):
                payload=dict(data) if token is None else dict(data,csrf=token)
                r=a.post(path,payload,expect_errors=True)
                self.assertEqual(r.status_int,403,(path,token))
        self.assertEqual(before,fingerprint())

    def test_token_is_per_session(self):
        other=self.csrf(self.c['nurse'])
        a=self.c['admin']
        a.post('/settings',dict(op='cycle',title='x',kind='x',version='x',csrf=other),status=403)


class ClosedCycle(Base):
    def test_closed_cycle_is_read_only(self):
        a=self.c['admin']
        a.post('/manage/1',dict(op='close',confirm='青葉記念病院　受審準備',note='受審終了',csrf=self.csrf(a)),status=303)
        token=self.csrf(a)
        before=fingerprint()
        for path,data in posts(self):
            # Read-only exports and settings that are not tied to the cycle stay available.
            if path in ('/settings','/control','/person/2','/credential/2','/expiry/9','/history.csv','/account','/panel','/bundle/1'):
                continue
            r=a.post(path,dict(data,csrf=token),expect_errors=True)
            self.assertIn(r.status_int,(400,403,409),path)
        self.assertEqual(before,fingerprint())
        # viewers of the closed cycle are stopped
        self.assertEqual(self.c['surveyor'].get('/review/1',status=303).headers['Location'],'/login')


class Content(Base):
    def test_markup_is_escaped(self):
        a=self.c['admin']
        token=self.csrf(a)
        a.post('/cycle/1/add',dict(csrf=token,code='X<1>',title='<script>alert(1)</script>',dept='看護部',sub='',due='',prev=''),status=303)
        for path in ('/?c=1','/report/1','/plan/1','/hub/1'):
            text=a.get(path).text
            self.assertNotIn('<script>alert(1)</script>',text,path)
        self.assertNotIn('<script>alert(1)</script>',self.c['nurse'].get('/?c=1').text)

    def test_dangerous_links_and_files_rejected(self):
        n=self.c['nurse']
        page=n.get('/item/5')
        token=page.html.select_one('[name=csrf]')['value']
        for url in ('javascript:alert(1)','data:text/html,x','file:///etc/passwd','https://user:pw@example.org/','//example.org/x','https://exa mple.org/'):
            n.post('/item/5',dict(op='doc',rev=self.rev(5),csrf=token,title='x',url=url),status=400)
        for name,body in [('a.html',b'<script>'),('a.svg',b'<svg/>'),('a.exe',b'MZ'),('a.js',b'x'),('a.pdf',b'<html>'),
                          ('a.txt',b'MZ\x90\x00'),('a.docx',b'PK\x03\x04broken'),('a.txt',b'')]:
            n.post('/item/5',dict(op='doc',rev=self.rev(5),csrf=token,title='x'),upload_files=[('file',name,body)],status=400)

    def test_download_headers(self):
        a=self.c['admin']
        token=self.csrf(a)
        a.post('/item/5',dict(op='doc',rev=self.rev(5),csrf=token,title='x'),upload_files=[('file','..\\..\\evil"name;.txt',b'hello')],expect_errors=True)
        with app.closing(app.connect()) as c:
            row=c.execute("SELECT id,filename FROM docs WHERE iid=5 ORDER BY id DESC").fetchone()
        r=a.get('/doc/%d'%self.doc_released)
        self.assertEqual(r.content_type,'application/octet-stream')
        self.assertEqual(r.headers['X-Content-Type-Options'],'nosniff')
        self.assertTrue(r.headers['Content-Disposition'].startswith("attachment; filename*=UTF-8''"))
        if row:
            self.assertNotIn('\\',row['filename'])
            self.assertNotIn('/',row['filename'])
            disp=a.get('/doc/%d'%row['id']).headers['Content-Disposition']
            self.assertNotIn('"',disp[len("attachment; filename*=UTF-8''"):])
            self.assertNotIn(';',disp[len("attachment; filename*=UTF-8''"):])

    def test_excluded_item_is_unreachable(self):
        a=self.c['admin']
        a.post('/exclude/5',dict(op='exclude',rev=self.rev(5),note='誤登録',csrf=self.csrf(a)),status=303)
        for name in ('admin','nurse'):
            self.c[name].get('/item/5',status=403)
        self.assertNotIn('外来での本人確認',self.c['nurse'].get('/?c=1').text)

    def test_approved_zip_contains_only_released(self):
        a=self.c['admin']
        r=a.post('/bundle/1',dict(scope='approved',csrf=self.csrf(a)))
        with zipfile.ZipFile(io.BytesIO(r.body)) as z:
            blob=b''.join(z.read(n) for n in z.namelist())
        self.assertNotIn(b'internal-only',blob)
        self.assertNotIn('院内限り'.encode(),blob)
        self.assertNotIn(b'cycle2-secret',blob)

    def test_cookies_are_scoped_and_flagged(self):
        t=webtest.TestApp(app.application,extra_environ={'SCRIPT_NAME':'/med/index.cgi'})
        r=t.get('/login')
        cookie=r.headers['Set-Cookie']
        self.assertIn('Path=/med/index.cgi',cookie)
        self.assertIn('HttpOnly',cookie)
        self.assertIn('samesite=strict',cookie.lower())
        f=r.form
        f['name']='admin';f['pw']=PW
        session=[v for k,v in f.submit().headerlist if k=='Set-Cookie' and v.startswith('medeval_sid=')][0]
        self.assertIn('Path=/med/index.cgi',session)
        self.assertIn('HttpOnly',session)
        self.assertNotIn('Secure',session)
        with patch.object(app,'SECURE',True):
            self.assertIn('Secure',webtest.TestApp(app.application).get('/login').headers['Set-Cookie'])

    def test_logout_ends_session_everywhere_used(self):
        t=self.login('nurse')
        token=self.csrf(t)
        cookie=t.cookies['medeval_sid']
        t.post('/logout',dict(csrf=token),status=303)
        replay=webtest.TestApp(app.application)
        replay.set_cookie('medeval_sid',cookie)
        self.assertEqual(replay.get('/',status=303).headers['Location'],'/login')

    def test_coordinator_credentials_not_resettable_on_web(self):
        a=self.c['admin']
        with app.closing(app.connect()) as c,c:
            uid=c.execute("INSERT INTO users(name,dept,admin,pw) SELECT 'admin2','事務局',1,pw FROM users WHERE name='admin'").lastrowid
        before=fingerprint()
        for op in ('password','otp'):
            a.post('/credential/%d'%uid,dict(op=op,pw=PW,csrf=self.csrf(a)),status=403)
        self.assertEqual(before,fingerprint())
        self.assertNotIn('/credential/%d"'%uid,a.get('/settings').text)


class Api(Base):
    PATH='/api/v1/evidence'
    BODY=dict(cycle='1',source='MedDoc',code='A-05',remote_id='D-1',version='1',title='手順書',url='https://docs.hospital.example/d/1')
    ENV=dict(MEDEVAL_API_KEY='k'*40,MEDEVAL_API_HOSTS='docs.hospital.example',MEDEVAL_API_DEPT='看護部')

    def test_key_and_scope(self):
        t=webtest.TestApp(app.application)
        before=fingerprint()
        with patch.dict(os.environ,self.ENV):
            for header in ('','Bearer '+'k'*39,'Bearer '+'x'*40,'Basic '+'k'*40,'bearer '+'k'*40):
                t.post_json(self.PATH,self.BODY,headers={'Authorization':header} if header else {},status=403)
            # a logged-in session is not an API credential
            self.c['admin'].post_json(self.PATH,self.BODY,status=403)
            good={'Authorization':'Bearer '+'k'*40}
            t.post_json(self.PATH,dict(self.BODY,url='http://docs.hospital.example/d/1'),headers=good,status=400)
            t.post_json(self.PATH,dict(self.BODY,url='https://evil.example/d/1'),headers=good,status=400)
            t.post_json(self.PATH,dict(self.BODY,code='A-01'),headers=good,status=404)      # 総務課
            t.post_json(self.PATH,dict(self.BODY,cycle='2',code='B-01'),headers=good,status=409)  # completed
        with patch.dict(os.environ,dict(self.ENV,MEDEVAL_API_KEY='short')):
            t.post_json(self.PATH,self.BODY,headers={'Authorization':'Bearer short'},status=403)
        with patch.dict(os.environ,self.ENV),patch.object(app,'DEMO',True):
            t.post_json(self.PATH,self.BODY,headers={'Authorization':'Bearer '+'k'*40},status=403)
        self.assertEqual(before,fingerprint())

    def test_closed_cycle(self):
        a=self.c['admin']
        a.post('/manage/1',dict(op='close',confirm='青葉記念病院　受審準備',note='終了',csrf=self.csrf(a)),status=303)
        before=fingerprint()
        with patch.dict(os.environ,self.ENV):
            webtest.TestApp(app.application).post_json(self.PATH,self.BODY,headers={'Authorization':'Bearer '+'k'*40},status=409)
        self.assertEqual(before,fingerprint())


class CgiDataLocation(unittest.TestCase):
    def test_refuses_database_under_document_root(self):
        root=Path(app.__file__).parent
        with tempfile.TemporaryDirectory() as web:
            data=Path(web)/'private'
            data.mkdir()
            (data/'medeval.db').write_bytes(b'')
            env=dict(os.environ,MEDEVAL_ROOT=str(root),MEDEVAL_DATA=str(data),DOCUMENT_ROOT=web,REQUEST_METHOD='GET',
                     SCRIPT_NAME='/index.cgi',PATH_INFO='/login',SERVER_NAME='x',SERVER_PORT='80',SERVER_PROTOCOL='HTTP/1.1')
            env.pop('MEDEVAL_PUBLIC_DEMO',None)
            out=subprocess.run([sys.executable,str(root/'deploy'/'index.cgi')],env=env,capture_output=True,timeout=60)
            self.assertNotEqual(out.returncode,0)
            self.assertIn(b'outside DOCUMENT_ROOT',out.stderr)


if __name__=='__main__':
    unittest.main()
