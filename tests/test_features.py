# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 MONOU (https://monou.jp)
import io
import os
import sqlite3
import sys
import subprocess
import unittest
from unittest.mock import patch
import zipfile
import webtest
import app
import bridge
import features
import reminders
from tests import test_app

class Extended(unittest.TestCase):
    login=test_app.Flow.login
    post=test_app.Flow.post
    setUp=test_app.Flow.setUp

    def submit(self,url,op,status=303,**data):
        tag=self.a.get('/item/5').html
        data['rev']=tag.select_one('[name=rev]')['value']
        data['csrf']=tag.select_one('[name=csrf]')['value']
        return self.a.post(url,dict(data,op=op),status=status)

    def test_checklist(self):
        self.submit('/prepare/5','require',label='月報')
        self.post(self.n,'/item/5','doc',title='月報',url='https://docs.example/test')
        self.assertIn('blocked=needs',self.post(self.n,'/item/5','submit',grade='B',reason='実施').location)
        page=self.n.get('/item/5')
        f=next(f for f in page.forms.values() if 'rid' in f.fields)
        f['doc']=f['doc'].options[-1][0]
        f.submit('op',value='bind').follow()
        self.post(self.n,'/item/5','submit',grade='B',reason='実施')
        self.post(self.a,'/settings','cycle',title='次回',version='2',kind='一般',source='1')
        self.assertIn('外来での本人確認',self.n.get('/?c=2&flag=missing').text)

    def test_plan(self):
        self.submit('/prepare/5','plan',400,start='2028-05-15',due='2028-02-01')
        self.submit('/prepare/5','plan',start='2028-01-01',due='2028-02-01')
        html=self.n.get('/plan/1').text
        self.assertIn('2028-01-01',html)
        self.assertNotIn('院内規程の改訂',html)

    def test_zip(self):
        form=next(f for f in self.a.get('/item/1').forms.values() if 'doc' in f.fields and 'rid' not in f.fields)
        form['doc'].checked=True
        form.submit()
        csrf=self.a.get('/').html.select_one('[name=csrf]')['value']
        for scope in ('approved','all'):
            out=self.a.post('/bundle/1',dict(csrf=csrf,scope=scope))
            with zipfile.ZipFile(io.BytesIO(out.body)) as z:
                self.assertIsNone(z.testzip())
                self.assertTrue(any(p.startswith('item-00001/') for p in z.namelist()))
                self.assertEqual('03-checklist.csv' in z.namelist(),scope=='all')
                self.assertEqual('救急カート' in z.read('01-items.csv').decode('utf8'),scope=='all')
        self.post(self.n,'/item/5','notice',403,message='test')
        csrf=self.n.get('/').html.select_one('[name=csrf]')['value']
        self.n.post('/bundle/1',dict(csrf=csrf,scope='all'),status=403)

    def test_view(self):
        form=next(f for f in self.a.get('/item/1').forms.values() if 'doc' in f.fields and 'rid' not in f.fields)
        form['doc'].checked=True
        form.submit()
        self.post_viewer()
        t=webtest.TestApp(app.application)
        f=t.get('/login').form
        f['name']='guest'
        f['pw']='demo-local-only'
        view=f.submit().follow().follow()
        self.assertIn('院内規程の改訂',view.text)
        self.assertNotIn('救急カート',view.text)
        t.get('/doc/1')
        for path in ['/doc/2','/item/1','/plan/1','/review/2','/settings','/template.csv']:
            t.get(path,status=403)
        t.post('/item/1',{},status=403)
        self.post(self.a,'/item/1','reopen',note='確認')
        t.get('/doc/1',status=403)

    def post_viewer(self):
        csrf=self.a.get('/settings').html.select_one('[name=csrf]')['value']
        self.a.post('/office',dict(csrf=csrf,op='viewer',name='guest',pw='demo-local-only',cid=1),status=303)

    def test_public(self):
        with patch.object(app,'PUBLIC',True),patch.object(app,'DEMO',True):
            t=webtest.TestApp(app.application)
            self.assertIn('公開デモ',t.get('/').text)
            t.get('/item/5')
            t.get('/review/1')
            t.get('/plan/1')
            t.post('/office',{},status=403)
            with app.closing(app.connect()) as c:
                c.execute("UPDATE items SET title='DIFFERENT'")
                c.commit()
            self.assertNotIn('DIFFERENT',t.get('/').text)

    def test_timed_reset(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d, patch.object(app,'DATA',app.DATA), patch.object(app,'DEMO',True), patch.object(app,'_demo_until',-1), patch.object(app,'tmp',type('Tmp',(),{'name':d}),create=True), patch.object(app,'demo_minutes',60,create=True):
            self.a.get('/',status=303)
            self.assertEqual(app.DATA.parent,app.Path(d))
            self.assertIn('直近の点検記録',self.login('admin').get('/item/5').text)
        self.a.get('/settings')

    def test_migrate(self):
        with app.closing(sqlite3.connect(':memory:')) as c:
            c.executescript(app.SCHEMA)
            c.execute("INSERT INTO cycles(title) VALUES('前回')")
            features.migrate(c)
            features.migrate(c)
            self.assertEqual(c.execute('SELECT title FROM cycles').fetchone()[0],'前回')
            self.assertEqual(c.execute('PRAGMA user_version').fetchone()[0],5)

    def test_mail(self):
        token=self.a.get('/settings').html.select_one('[name=csrf]')['value']
        self.a.post('/office',dict(op='contact',uid=2,email='test@example.org',csrf=token),status=303)
        with patch.dict(os.environ,MEDEVAL_URL='https://hospital.example'),patch.object(reminders,'deliver') as deliver:
            reminders.send(app)
            deliver.assert_not_called()
            reminders.send(app,True)
            reminders.send(app,True)
            deliver.assert_called_once()
            self.assertNotIn('外来での本人確認',deliver.call_args[0][1])

    def test_bridge(self):
        import json
        path=app.ROOT/'examples'
        config=json.loads((path/'meddoc.json').read_text('utf8'))
        data=next(bridge.convert(path/'meddoc.csv',config))
        path='/api/v1/evidence'
        t=webtest.TestApp(app.application)
        t.post_json(path,data,status=403)
        hdr={'Authorization':'Bearer '+'x'*32}
        with patch.dict(os.environ,MEDEVAL_API_KEY='x'*32,MEDEVAL_API_HOSTS='docs.hospital.example',MEDEVAL_API_DEPT='看護部'):
            t.post_json(path,dict(data,code='A-01'),headers=hdr,status=404)
            t.post_json(path,dict(data,url='https://not.example/'),headers=hdr,status=400)
            self.assertTrue(t.post_json(path,data,headers=hdr,status=201).json['created'])
            self.assertFalse(t.post_json(path,data,headers=hdr).json['created'])
            t.post_json(path,dict(data,title='他'),headers=hdr,status=409)
            self.assertIn('第3版',self.n.get('/item/5').text)

    def test_cgi(self):
        env=dict(os.environ,MEDEVAL_ROOT=str(app.ROOT),MEDEVAL_DATA=str(app.DATA),REQUEST_METHOD='GET',
                 SCRIPT_NAME='/med/index.cgi',PATH_INFO='/login',SERVER_NAME='localhost',SERVER_PORT='80',
                 SERVER_PROTOCOL='HTTP/1.1',GATEWAY_INTERFACE='CGI/1.1',QUERY_STRING='')
        out=subprocess.check_output([sys.executable,'-S','deploy/index.cgi'],cwd=app.ROOT,env=env)
        self.assertIn(b'/med/index.cgi/style.css',out)
        env['PATH_INFO']='/'
        out=subprocess.check_output([sys.executable,'-S','deploy/index.cgi'],cwd=app.ROOT,env=env)
        self.assertIn(b'/med/index.cgi/login',out)

if __name__=='__main__':
    unittest.main()

