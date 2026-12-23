# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 MONOU (https://monou.jp)
"""Credential recovery by coordinators and the searchable audit log."""
import csv
import io
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import webtest
import app
import control
from tests import test_app

PW='demo-local-only'


class Credentials(unittest.TestCase):
    setUp=test_app.Flow.setUp
    login=test_app.Flow.login

    def uid(self,name):
        with app.closing(app.connect()) as c:
            return c.execute('SELECT id FROM users WHERE name=?',(name,)).fetchone()[0]

    def token(self,t):
        return t.get('/settings').html.select_one('[name=csrf]')['value']

    def issue(self,name,pw=PW,status=200,op='password'):
        return self.a.post(f'/credential/{self.uid(name)}',dict(csrf=self.token(self.a),pw=pw,op=op),status=status)

    def try_login(self,name,pw,otp=''):
        t=webtest.TestApp(app.application)
        f=t.get('/login').form
        f['name']=name
        f['pw']=pw
        f['otp']=otp
        return t,f.submit()

    def test_temporary_password_forces_change(self):
        self.issue('nurse','wrong-password-here',status=403)
        self.n.get('/',status=200)
        page=self.issue('nurse')
        temp=page.html.select_one('.issued code').text
        self.assertGreaterEqual(len(temp),12)
        self.assertIn('次回ログイン時',page.text)
        # Existing sessions end and the old password stops working.
        self.assertEqual(self.n.get('/',status=303).headers['Location'],'/login')
        self.assertNotEqual(self.try_login('nurse',PW)[1].status_int,303)
        t,r=self.try_login('nurse',temp)
        self.assertEqual(r.status_int,303)
        self.assertEqual(t.get('/',status=303).headers['Location'],'/account')
        f=[x for x in t.get('/account').forms.values() if 'old' in x.fields][0]
        f['old']=temp
        f['new']=f['again']='a-brand-new-password'
        f.submit(status=303)
        t,r=self.try_login('nurse','a-brand-new-password')
        t.get('/',status=200)
        # The temporary password is never shown again.
        self.assertNotIn(temp,self.a.get('/settings').text)
        self.assertIn('仮パスワード発行 nurse',self.a.get('/settings').text)

    def test_limits(self):
        self.a.post(f'/credential/{self.uid("admin")}',dict(csrf=self.token(self.a),pw=PW,op='password'),status=400)
        self.n.post(f'/credential/{self.uid("admin")}',dict(csrf=self.n.get('/').html.select_one('[name=csrf]')['value'],pw=PW,op='password'),status=403)
        self.a.post(f'/credential/{self.uid("nurse")}',dict(pw=PW,op='password'),status=403)
        self.a.post('/credential/999',dict(csrf=self.token(self.a),pw=PW,op='password'),status=404)
        self.issue('nurse',op='otp',status=409)
        with patch.object(app,'DEMO',True):
            self.issue('nurse',status=403)

    def test_viewer_keeps_issued_password(self):
        with app.closing(app.connect()) as c,c:
            vid=c.execute("INSERT INTO users(name,dept,admin,pw) VALUES('surveyor','審査閲覧',0,'')").lastrowid
            c.execute('INSERT INTO viewers VALUES(?,1)',(vid,))
            c.execute('INSERT INTO expiry VALUES(?,?)',(vid,'2999-12-31'))
        page=self.issue('surveyor')
        self.assertIn('変更を求めません',page.text)
        t,r=self.try_login('surveyor',page.html.select_one('.issued code').text)
        self.assertEqual(r.status_int,303)
        self.assertEqual(t.get('/',status=303).headers['Location'],'/review/1')

    def test_remove_lost_authenticator(self):
        secret='JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP'
        with app.closing(app.connect()) as c,c:
            c.execute('INSERT INTO otp5 VALUES(?,?,-1)',(self.uid('nurse'),secret))
        self.assertNotEqual(self.try_login('nurse',PW)[1].status_int,303)
        self.assertIn('二要素認証を解除',self.a.get('/settings').text)
        self.issue('nurse',op='otp',status=303)
        self.assertEqual(self.try_login('nurse',PW)[1].status_int,303)
        self.assertIn('二要素認証の解除 nurse',self.a.get('/settings').text)

    def test_cli_reset_otp(self):
        with app.closing(app.connect()) as c,c:
            c.execute('INSERT INTO otp5 VALUES(?,?,-1)',(self.uid('nurse'),'JBSWY3DPEHPK3PXP'))
        root=Path(app.__file__).parent
        env=dict(os.environ,MEDEVAL_DATA=str(app.DATA))
        out=subprocess.run([sys.executable,'app.py','--reset-otp'],cwd=root,env=env,input='nurse\n',capture_output=True,text=True,timeout=60)
        self.assertEqual(out.returncode,0,out.stderr)
        self.assertIn('removed',out.stdout)
        with app.closing(app.connect()) as c:
            self.assertFalse(c.execute('SELECT 1 FROM otp5').fetchone())
            self.assertTrue(c.execute("SELECT 1 FROM logs WHERE actor='CLI' AND event='二要素認証の解除 nurse'").fetchone())


class AuditLog(unittest.TestCase):
    setUp=test_app.Flow.setUp
    login=test_app.Flow.login
    post=test_app.Flow.post

    def test_search_and_export(self):
        self.post(self.n,'/item/5','save',grade='B',reason='100%_done')
        page=self.a.get('/logs')
        self.assertIn('下書き保存',page.text)
        self.assertIn('ログイン',page.text)
        self.assertIn('下書き保存',self.a.get('/logs',{'key':'下書き','actor':'nur'}).text)
        self.assertIn('該当する操作履歴はありません',self.a.get('/logs',{'key':'下書き','actor':'admin'}).text)
        # LIKE wildcards in the search term are literal.
        self.assertIn('該当する操作履歴はありません',self.a.get('/logs',{'key':'%'}).text)
        by_item=self.a.get('/logs',{'iid':'5','cid':'1'}).text
        self.assertIn('A-05',by_item)
        self.assertNotIn('>ログイン<',by_item)
        today=app.now().date().isoformat()
        self.assertIn('下書き保存',self.a.get('/logs',{'since':today,'until':today}).text)
        self.assertIn('該当する操作履歴はありません',self.a.get('/logs',{'since':'2000-01-01','until':'2000-01-02'}).text)
        self.a.get('/logs',{'since':'2026-13-01'},status=400)
        self.a.get('/logs',{'since':'2026-02-01','until':'2026-01-01'},status=400)
        self.a.get('/logs',{'iid':'x'},status=400)
        data=self.a.get('/logs',{'key':'下書き','csv':'1'})
        rows=list(csv.reader(io.StringIO(data.body.decode('utf-8-sig'))))
        self.assertEqual(rows[0][:3],['ID','日時 JST','利用者'])
        self.assertEqual(len(rows),2)
        self.assertIn('A-05',rows[1])
        self.assertIn('検索条件付き 1件',self.a.get('/logs',{'key':'CSV'}).text)
        self.n.get('/logs',status=403)

    def test_pagination(self):
        with app.closing(app.connect()) as c,c:
            c.executemany("INSERT INTO logs(at,actor,iid,event) VALUES('2026-01-01 09:00','batch',NULL,?)",[('記録 '+str(n),) for n in range(250)])
        page=self.a.get('/logs',{'actor':'batch'})
        self.assertIn('250 件',page.text)
        self.assertIn('古い100件',page.text)
        last=self.a.get('/logs',{'actor':'batch','page':'3'})
        self.assertIn('記録 0<',last.text)
        self.assertEqual(len(last.html.select('tbody tr')),50)
        self.a.get('/logs',{'page':'99999'},status=200)


if __name__=='__main__':
    unittest.main()
