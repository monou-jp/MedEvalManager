# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 MONOU (https://monou.jp)
"""Run a CGI request in a separate process for each step, without network or Apache."""
import os
import subprocess
import sys
from http.cookies import SimpleCookie
from urllib.parse import urlencode
from bs4 import BeautifulSoup
from tests import test_app

class CGI(test_app.unittest.TestCase):
    setUp=test_app.Flow.setUp
    login=test_app.Flow.login

    def test_cgi_roundtrip(self):
        import app
        cookie=SimpleCookie()
        script='/qa/med/index.cgi'
        def call(path,post=None):
            data=urlencode(post).encode() if post else b''
            env=dict(os.environ,MEDEVAL_ROOT=str(app.ROOT),MEDEVAL_DATA=str(app.DATA),
                 REQUEST_METHOD='POST' if post else 'GET',SCRIPT_NAME=script,PATH_INFO=path,
                 SERVER_NAME='localhost',SERVER_PORT='80',SERVER_PROTOCOL='HTTP/1.1',
                 GATEWAY_INTERFACE='CGI/1.1',QUERY_STRING='',CONTENT_LENGTH=str(len(data)),
                 CONTENT_TYPE='application/x-www-form-urlencoded',HTTP_COOKIE=cookie.output(header='',sep='; ').strip())
            raw=subprocess.check_output([sys.executable,'-S','deploy/index.cgi'],cwd=app.ROOT,env=env,input=data)
            headers,html=raw.split(b'\r\n\r\n',1)
            for line in headers.decode('latin1').splitlines():
                if line.lower().startswith('set-cookie:'):
                    cookie.load(line.split(':',1)[1].strip())
            self.assertNotIn(b'Status: 500',headers)
            return headers,BeautifulSoup(html.decode('utf8'),'html.parser')
        _,page=call('/login')
        headers,_=call('/login',dict(name='nurse',pw='demo-local-only',nonce=page.select_one('[name=nonce]')['value']))
        self.assertIn(b'303',headers)
        self.assertIn((script+'/').encode(),headers)
        _,page=call('/')
        self.assertTrue(page.select_one('a[href="/qa/med/index.cgi/item/5"]'))
        _,page=call('/item/5')
        headers,_=call('/item/5',dict(csrf=page.select_one('[name=csrf]')['value'],
            rev=page.select_one('[name=rev]')['value'],op='save',grade='B',reason='院内確認結果'))
        self.assertIn((script+'/item/5').encode(),headers)
        _,page=call('/item/5')
        self.assertEqual(page.select_one('textarea[name=reason]').text,'院内確認結果')
        self.assertIn(b'403',call('/item/1')[0])

