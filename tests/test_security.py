# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 MONOU (https://monou.jp)
"""Regression tests for the OSS release hardening (1.2.0-rc1)."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import webtest
import app
from demo import seed
from tests import test_app


class Fresh(unittest.TestCase):
    """Normal (non-demo) profile with only the initial administrator."""
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        app.DATA=Path(tmp.name)
        app.initialize('local-only-temporary')
        self.t=webtest.TestApp(app.application)

    def login(self,t=None,name='admin',pw='local-only-temporary'):
        t=t or self.t
        f=t.get('/login').form
        f['name']=name
        f['pw']=pw
        return f

    def test_favicon_does_not_invalidate_login(self):
        form=self.login()
        # Browsers fetch this automatically while the login page is open.
        self.t.get('/favicon.ico',status=204)
        self.t.get('/favicon.svg',status=200)
        self.assertEqual(form.submit(status=303).headers['Location'],'/')
        self.t.get('/settings',status=200)

    def test_login_tabs_share_nonce(self):
        first=self.login()
        second=self.login()
        self.assertEqual(first['nonce'].value,second['nonce'].value)
        second['nonce']='0'*48
        page=second.submit(status=403)
        self.assertTrue(page.html.select_one('input[name=nonce]'))
        first.submit(status=303)

    def test_login_without_cookie_is_rejected(self):
        form=self.login()
        self.t.reset()
        form.submit(status=403)

    def test_relative_redirect_ignores_forwarded_host(self):
        r=self.t.get('/',headers={'X-Forwarded-Host':'evil.example','Host':'evil.example'},status=303)
        self.assertEqual(r.headers['Location'],'/login')

    def test_unauthenticated_post_is_not_processed(self):
        r=self.t.post('/settings',{'op':'cycle','title':'x'},status=303)
        self.assertEqual(r.headers['Location'],'/login')
        with app.closing(app.connect()) as c:
            self.assertFalse(c.execute('SELECT 1 FROM cycles').fetchone())

    def test_host_allow_list(self):
        with patch.object(app,'ALLOWED_HOSTS',{'medeval.example.local'}):
            webtest.TestApp(app.application,extra_environ={'HTTP_HOST':'other.example'}).get('/login',status=400)
            webtest.TestApp(app.application,extra_environ={'HTTP_HOST':'medeval.example.local'}).get('/login',status=200)
            webtest.TestApp(app.application,extra_environ={'HTTP_HOST':'medeval.example.local:443'}).get('/login',status=200)

    def test_headers_and_public_files(self):
        r=self.t.get('/login')
        for name in ('Content-Security-Policy','X-Frame-Options','X-Content-Type-Options','Referrer-Policy'):
            self.assertIn(name,r.headers)
        self.assertNotIn('Strict-Transport-Security',r.headers)
        with patch.object(app,'SECURE',True):
            self.assertIn('Strict-Transport-Security',self.t.get('/login').headers)
        self.assertIn('Disallow: /',self.t.get('/robots.txt').text)
        self.t.get('/style.css',status=200)
        self.t.get('/forms.js',status=200)

    def test_source_link_for_agpl(self):
        self.assertIn('https://github.com/monou-jp/MedEvalManager',self.t.get('/login').text)
        with patch.object(app,'SOURCE_URL','https://example.org/fork'):
            self.assertIn('https://example.org/fork',self.t.get('/login').text)

    def test_member_waits_for_cycle(self):
        with app.closing(app.connect()) as c,c:
            c.execute("INSERT INTO users(name,dept,admin,pw) VALUES('nurse','看護部',0,?)",(app.password('local-only-temporary'),))
        self.login(name='nurse').submit(status=303)
        page=self.t.get('/')
        self.assertIn('受審の登録待ち',page.text)
        self.assertTrue(page.html.select_one('footer'))

    def test_long_password_is_bounded(self):
        f=self.login(pw='x'*200000)
        self.assertIn('違います',f.submit(status=200).text)


class Admin(unittest.TestCase):
    setUp=test_app.Flow.setUp
    login=test_app.Flow.login

    def test_cycle_source_must_exist(self):
        token=self.a.get('/settings').html.select_one('[name=csrf]')['value']
        for source in ('abc','999'):
            self.a.post('/settings',dict(csrf=token,op='cycle',title='次回'+source,kind='一般',version='v',source=source),status=400)
        self.a.post('/settings',dict(csrf=token,op='cycle',title='次回',kind='一般',version='v',source='1'),status=303)


class PublicDemoCgi(unittest.TestCase):
    """Rental servers: no SetEnv, no MEDEVAL_ROOT, no database."""
    def call(self,method,path):
        import os
        root=Path(app.__file__).parent
        env={k:v for k,v in os.environ.items() if not k.startswith('MEDEVAL_')}
        env.update(REQUEST_METHOD=method,SCRIPT_NAME='/demo/public_demo.cgi',PATH_INFO=path,QUERY_STRING='',
                   SERVER_NAME='example.com',SERVER_PORT='443',HTTP_HOST='example.com',SERVER_PROTOCOL='HTTP/1.1',CONTENT_LENGTH='0')
        with tempfile.TemporaryDirectory() as home:
            env.update(HOME=home,USERPROFILE=home)
            out=subprocess.run([sys.executable,str(root/'deploy'/'public_demo.cgi')],cwd=home,env=env,capture_output=True,input=b'',timeout=60)
            self.assertFalse(list(Path(home).rglob('*.db')))
        return out.stdout.decode('utf8')

    def test_read_only_demo(self):
        page=self.call('GET','/item/5')
        self.assertTrue(page.startswith('Status: 200'),page[:200])
        self.assertIn('/demo/public_demo.cgi/style.css',page)
        self.assertIn('ソースコード',page)
        self.assertTrue(self.call('POST','/item/5').startswith('Status: 403'))


class Cli(unittest.TestCase):
    def test_version_and_help(self):
        root=Path(app.__file__).parent
        out=subprocess.run([sys.executable,'app.py','--version'],cwd=root,capture_output=True,text=True,timeout=60)
        self.assertEqual(out.returncode,0)
        self.assertIn(app.VERSION,out.stdout)
        out=subprocess.run([sys.executable,'app.py','--help'],cwd=root,capture_output=True,text=True,encoding='utf-8',timeout=60)
        self.assertIn('--demo',out.stdout)

    def test_demo_refuses_network_host(self):
        root=Path(app.__file__).parent
        out=subprocess.run([sys.executable,'app.py','--demo','--host','0.0.0.0'],cwd=root,capture_output=True,text=True,timeout=60)
        self.assertNotEqual(out.returncode,0)
        self.assertIn('127.0.0.1 only',out.stderr)


if __name__=='__main__':
    unittest.main()
