# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 MONOU (https://monou.jp)
import unittest,webtest,tempfile,os,time,json
from unittest.mock import patch
import app,control,sheets,suite,maintenance,features
from tests import test_app
class Suite(unittest.TestCase):
    setUp=test_app.Flow.setUp
    login=test_app.Flow.login
    post=test_app.Flow.post
    h='/hub/1'
    p='/hub/1?i=5'
    def go(self,op,path=None,t=None,status=303,files=None,**kwargs):
        path=path or self.p
        t=t or self.a
        soup=t.get(path).html
        data={'csrf':soup.select_one('[name=csrf]')['value'],'op':op}
        if soup.select_one('[name=revision]'):data['revision']=soup.select_one('[name=revision]')['value']
        if op in suite.forms:
            for j,spec in enumerate(suite.forms[op][1].split()):
                k=spec.split('|')[0].strip('*+:')
                if k in kwargs:kwargs['field'+str(j)]=kwargs.pop(k)
        return t.post(path,dict(data,**kwargs),upload_files=files,status=status)
    def test_mid(self):
        self.go('cert',self.h,認定開始日='2024-02-09',有効期限='2029-02-08')
        self.assertIn('2026-02-28',self.a.get(self.h).text)
        self.post(self.a,'/item/5','result',result='B')
        self.go('mid',t=self.n,現在評価='A',改善状況='改善記録')
        self.assertIn('改善記録',self.n.get(self.h+'?bc=1').text)
        self.go('tree',領域='領域1',大項目='指標',中項目='手順',主副='主')
        self.go('element',確認事項='手順の確認')
        self.go('check',nid='4',t=self.n)
        self.post(self.a,'/settings','cycle',title='次回',version='2',kind='一般',source='1')
        self.assertIn('改善記録',self.a.get('/hub/2?i=17').text)
        self.a.get('/hub/2?compare=1')
        self.n.get('/hub/2?compare=1',status=403)
    def test_blind(self):
        self.go('panel',self.h,name='mock',password='demo-local-only',round='一回',stop='2099-01-01')
        t=self.login('mock')
        t.get('/item/5',status=403)
        t.get('/hub/1',status=403)
        self.assertNotIn('毎月の確認',t.get('/panel').text)
        self.go('score','/panel',t,iid='5',score='B',note='改善を提案')
        self.go('score','/panel',t,409,iid='5',score='S',note='重複')
        self.go('improve',source='r3',owner='担当',due='2030-02-02')
        self.assertIn('改善を提案',self.n.get('/item/5').text)
    def test_request(self):
        self.go('ask',優先度='緊急',担当部署='看護部',依頼内容='提示資料')
        self.go('answer',t=self.n,nid=1,answer='資料です',files=[('file','x.txt',b'hello')])
        self.assertEqual(self.a.get('/additional/1').body,b'hello')
        self.go('show',nid=1,status=409)
        self.go('review',nid=1,t=self.n,status=403)
        self.go('review',nid=1)
        self.go('show',nid=1)
        self.assertIn('提示済',self.a.get(self.h).text)
    def test_files(self):
        self.go('share','/hub/1?i=1',did=1,資料キー='研修',版='v1')
        self.go('use',資料キー='研修',ページ='pp.5')
        self.go('share','/hub/1?i=2',did=2,資料キー='研修',版='v2')
        self.assertIn('旧版',self.n.get(self.p).text)
        self.go('life','/hub/1?i=1',did=1,最終確認='2020-01-31',周期月='1',リンク確認='正常')
        maintenance.run(app)
        self.assertIn('2020-02-29',self.a.get(self.h).text)
        self.n.get('/hub/1?i=1',status=403)
        self.go('use',t=self.n,資料キー='研修',status=403)
    def test_quiz(self):
        self.go('quiz',設問='Q',正答='ABCD',解説='理由')
        self.assertNotIn('ABCD',self.n.get(self.p).text)
        self.go('learn',nid='1',answer='ABCD',t=self.n)
        self.assertIn('正解',self.n.get(self.p).text)
        self.go('talk',t=self.n,宛先='事務局',相談内容='質問')
        self.go('reply',nid=3,answer='回答')
        self.go('annual',self.h,活動名='点検',担当='看護部',期限='2026-12-01',周期月='3')
        self.go('finish',self.h,nid=5,answer='実施')
        self.assertIn('2027-03-01',self.a.get(self.h).text)
    def test_excel(self):
        b=self.a.get(self.h+'?xlsx=items').body
        self.assertEqual(sheets.read(b)[0],app.HEADER)
        for k in ['mid','case']:self.assertTrue(self.a.get(self.h+'?xlsx='+k).body.startswith(b'PK'))
        book=sheets.build([app.HEADER,['XX','試験','検査','','2029-02-03','']])
        data={'csrf':self.a.get('/').html.select_one('[name=csrf]')['value']}
        for blob,status in [(b'bad',400),(book,303),(book,409)]:
            self.a.post('/cycle/1/add',data,upload_files=[('csv','x.xlsx',blob)],status=status)
    def test_storage(self):
        self.n.get('/control',status=403)
        self.go('config','/control',idle=20,keep=1,quota=50)
        self.go('backup','/control',status=200)
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(control,'restore_target',return_value=app.Path(folder)/'restored'):
                self.go('restore','/control',file=next((app.DATA/'snapshots').glob('*.db')).name,confirm='別領域へ復元',status=200)
        maintenance.run(app,True)
        maintenance.run(app,True)
        self.assertEqual(len(list((app.DATA/'snapshots').glob('auto-*.db'))),1)
    def test_csv(self):
        b='利用者名,部署,初期パスワード\nnew,看護部,example-for-test\nnurse,新部署,\n'.encode()
        self.go('csv','/control',files=[('file','x.csv',b)])
        self.n.get('/',status=303)
        self.go('dept','/control',old='看護部',new='看護局')
        data=self.a.get('/control?site=site1&period=2027&c=1').body
        self.go('sites','/control',files=[('file','sites.csv',data)])
        self.assertIn('site1',self.a.get('/control').text)
    def test_otp(self):
        res=self.go('otp','/control',pw='demo-local-only',status=200)
        secret=res.html.code.text
        self.go('enroll','/control',pw='demo-local-only',otp=control.code(secret,int(time.time())//30))
        t=webtest.TestApp(app.application,extra_environ={'wsgi.url_scheme':'https'})
        form=t.get('/login').form
        form['name']='admin'
        form['pw']='demo-local-only'
        form.submit(status=200)
        with patch.object(control.time,'time',return_value=time.time()+35):
            form['otp']=control.code(secret,int(time.time())//30)
            form.submit(status=303)
            form.submit(status=200)
    def test_offline(self):
        self.go('ai',用途='自己評価',status=400)
        with patch.dict(os.environ,MEDEVAL_OLLAMA_MODEL='offline'),patch('http.client.HTTPConnection') as conn:
            resp=conn.return_value.getresponse.return_value
            resp.status=200
            resp.read.return_value=b'{"response":"demo-draft"}'
            self.assertIn('demo-draft',self.go('ai',用途='改善案',status=200).text)
        with patch.dict(os.environ,MEDEVAL_CLAMSCAN='missing'):
            self.post(self.n,'/item/5','doc',status=400,title='example',files=[('file','x.txt',b'file')])
        self.assertIsNone(maintenance.check_link('https://invalid.example/',set()))
    def test_schema4(self):
        import restore
        with app.closing(app.connect()) as c,c:
            for table in ['ratings','panel','extra5','notes5','delegate5','otp5','library5','sites5','dep5','config5','idle5']:c.execute('DROP TABLE '+table)
            c.execute('PRAGMA user_version=4')
        with app.closing(app.connect()) as c:
            features.migrate(c)
            features.migrate(c)
            self.assertEqual(c.execute('SELECT count(*) FROM items').fetchone()[0],12)
        self.assertEqual(len(list((app.DATA/'snapshots').glob('migration*db'))),1)

    def test_sso_idle(self):
        with patch.object(app,'SECURE',True),patch.dict(os.environ,MEDEVAL_SSO='1'):
            t=webtest.TestApp(app.application,extra_environ={'wsgi.url_scheme':'https'})
            form=t.get('/login').form
            form['name']='nurse'
            form.submit(extra_environ={'HTTP_REMOTE_USER':'nurse'},status=200)
            form.submit(extra_environ={'REMOTE_USER':'nurse'},status=303)
        with app.closing(app.connect()) as db,db:
            db.execute('UPDATE idle5 SET at=0')
        self.a.get('/',status=303)
    def test_delegate(self):
        for name in ['chief','deputy']:
            self.post(self.a,'/settings','user',name=name,admin='1',pw='demo-local-only',dept='事務局')
        with app.closing(app.connect()) as db,db:
            db.execute("INSERT INTO routes VALUES(1,'看護部',NULL,3)")
        t=self.login('deputy')
        self.post(t,'/item/3','approve',status=403)
        self.go('delegate','/control',cid=1,principal=3,agent=4,start='2020-01-01',stop='2099-01-01')
        self.post(t,'/item/3','approve')
    def test_retry(self):
        import reminders
        with app.closing(app.connect()) as db,db:
            db.execute("INSERT INTO contacts VALUES(1,'test@example.invalid')")
            db.execute("INSERT INTO sent VALUES(1,1,'2026-01-01','uncertain')")
        self.go('retry','/control',uid=1,cid=1,day='2026-01-01',confirm='未達確認済')
        with patch.dict(os.environ,MEDEVAL_URL='https://example.invalid'),patch.object(reminders,'deliver') as m:
            reminders.send(app,True)
            self.assertEqual(m.call_count,1)
    def test_pulse(self):
        self.go('ask','/hub/1?i=1',優先度='緊急',担当部署='総務課',依頼内容='追加')
        self.assertNotIn('A-01',self.n.get('/pulse').text)
        self.assertIn('A-01',self.a.get('/pulse').text)
        self.go('visit',self.h,日付='2027-01-02',時刻='11:00',場所='会議室',担当='看護',内容='質疑')
        self.go('case',self.h,活動名='改善',背景='目標',取組='活動',開始='2026-01-01',終了='2026-12-01',成果='実績')
        self.assertIn('質疑',self.a.get(self.h).text)
    def test_purge(self):
        self.go('life',self.h+'?i=2',did=2,保存期限='2001-01-01',周期月='0',リンク確認='正常')
        self.go('purge',self.h+'?i=2',did=2,confirm='廃棄',status=400)
        self.post(self.a,'/item/2','remove',id=2)
        self.go('purge',self.h+'?i=2',did=2,confirm='廃棄')
        with app.closing(app.connect()) as db:
            self.assertIsNone(db.execute('SELECT body FROM docs WHERE id=2').fetchone()[0])

