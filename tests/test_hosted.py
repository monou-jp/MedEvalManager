# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 MONOU (https://monou.jp)
"""Hosted demo for rental servers (deploy/index.py)."""
import datetime as dt
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import webtest

import app

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = '/medeval/index.py'
SAVED = ('DATA', 'DEMO', 'HOSTED', 'COOKIE', '_direct_root', '_direct_keys', '_hosted_root',
         '_hosted_secret', 'HOSTED_MAX_BYTES')


class Hosted(unittest.TestCase):
    def setUp(self):
        before = {k: getattr(app, k) for k in SAVED}
        self.addCleanup(lambda: [setattr(app, k, v) for k, v in before.items()])
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'demo-data'
        app.enable_hosted_demo(self.root)

    def client(self):
        return webtest.TestApp(app.application, extra_environ={'SCRIPT_NAME': SCRIPT, 'HTTP_HOST': 'demo.example'})

    def save(self, t, role, item, reason):
        page = t.get('/%s/item/%d' % (role, item))
        form = next(f for f in page.forms.values() if 'reason' in f.fields)
        form['grade'] = 'B'
        form['reason'] = reason
        return form.submit('op', value='save', status=303)

    def test_entry_and_banner(self):
        t = self.client()
        self.assertEqual(t.get('/').location, SCRIPT + '/admin/')
        self.assertEqual(t.get('/nurse').location, SCRIPT + '/nurse/')
        page = t.get('/admin/')
        self.assertIn('体験版 ' + app.VERSION, page.text)
        self.assertIn('毎日（日本時間）最初のアクセス時に初期状態へ戻ります', page.text)
        self.assertIn('動作イメージで、実際に運用するシステムではありません', page.text)
        banner = page.html.select_one('details.demo-banner')
        self.assertFalse(banner.has_attr('open'))          # folded by default
        self.assertIn('実際のシステムではありません', banner.select_one('summary').text)
        self.assertIn('個人情報は入力しないでください', banner.select_one('summary').text)
        self.assertIn('ご自身の環境にインストールしてお試しください', page.text)
        self.assertIn('href="%s"' % app.SOURCE_URL, page.text)
        self.assertEqual(page.headers['X-Robots-Tag'], 'noindex, nofollow')
        for role in ('admin', 'nurse', 'pharmacy', 'review', 'mock'):
            self.assertIn('href="%s/%s/"' % (SCRIPT, role), page.text)
        self.assertNotIn('別IDで試す', page.text)
        menu = page.html.select_one('details.role-menu')
        self.assertIn('表示する立場', menu.select_one('summary').text)
        self.assertIn('事務局', menu.select_one('summary').text)
        self.assertEqual(len(menu.select('.role-list a')), 5)
        self.assertEqual(menu.select_one('a.current')['href'], SCRIPT + '/admin/')
        self.assertIn(SCRIPT + '/admin/style.css', page.text)
        t.get('/admin/style.css')
        t.get('/manual/login', status=404)
        t.get('/login', status=303)

    def test_roles(self):
        t = self.client()
        self.assertIn('看護部の対応が必要な項目', t.get('/nurse/').text)
        self.assertIn('薬剤部の対応が必要な項目', t.get('/pharmacy/').text)
        self.assertIn('救急カートの定数点検', t.get('/pharmacy/').text)
        t.get('/pharmacy/item/5', status=403)               # 看護部 only
        t.get('/nurse/settings', status=403)
        self.assertIn('審査当日ビュー', t.get('/review/').follow().text)
        t.get('/review/item/5', status=403)
        self.assertIn('独立採点', t.get('/mock/').follow().text)
        t.get('/mock/item/5', status=403)
        self.assertIn('事務局の確認が必要な項目', t.get('/admin/').text)
        # A role cannot post with another role's form.
        page = t.get('/nurse/item/5')
        data = {k: page.html.select_one('[name=%s]' % k)['value'] for k in ('csrf', 'rev')}
        t.post('/admin/item/5', dict(data, op='save', grade='B', reason='x'), status=403)

    def test_daily_reset(self):
        t = self.client()
        self.save(t, 'nurse', 5, 'visitor-edit')
        self.assertIn('visitor-edit', t.get('/nurse/item/5').text)
        first = app.DATA
        tomorrow = app.now() + dt.timedelta(days=1)
        with patch.object(app, 'now', return_value=tomorrow):
            self.assertNotIn('visitor-edit', t.get('/nurse/item/5').text)
            self.assertNotEqual(app.DATA, first)
            self.assertFalse(first.exists())                  # yesterday's data removed
            self.assertTrue(app._within(app.DATA, self.root))
        days = [p.name for p in self.root.iterdir() if p.name.startswith('day-')]
        self.assertEqual(len(days), 1)

    def test_files_refused_and_links_allowed(self):
        t = self.client()
        page = t.get('/nurse/item/5')
        self.assertIn('公開デモではファイルの添付はできません', page.text)
        self.assertIsNone(page.html.select_one('input[type=file][name=file]'))
        csrf = page.html.select_one('[name=csrf]')['value']
        rev = page.html.select_one('[name=rev]')['value']
        res = t.post('/nurse/item/5', dict(csrf=csrf, rev=rev, op='doc', title='x', id=''),
                     upload_files=[('file', 'a.txt', b'hello')], status=403)
        self.assertIn('ファイルを添付できません', res.text)
        with app.closing(app.connect()) as c:
            self.assertEqual(c.execute('SELECT count(*) FROM docs WHERE iid=5').fetchone()[0], 0)
        t.post('/nurse/item/5', dict(csrf=csrf, rev=rev, op='doc', title='手順書', url='https://example.org/manual', id=''), status=303)

    def test_write_cap(self):
        t = self.client()
        app.HOSTED_MAX_BYTES = 1
        page = t.get('/nurse/item/5')
        form = next(f for f in page.forms.values() if 'reason' in f.fields)
        form['reason'] = 'over'
        self.assertIn('上限', form.submit('op', value='save', status=503).text)

    def test_data_folder_is_guarded(self):
        self.assertIn('Require all denied', (self.root / '.htaccess').read_text())
        self.assertTrue((self.root / 'demo.key').is_file())
        self.assertTrue((app.DATA / 'medeval.db').is_file())
        if os.name == 'posix':
            self.assertEqual(self.root.stat().st_mode & 0o777, 0o700)
            self.assertEqual((self.root / 'demo.key').stat().st_mode & 0o777, 0o600)


class HostedCgi(unittest.TestCase):
    """Run deploy/index.py as a real CGI process (one process per request)."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = tmp.name

    def cgi(self, path, method='GET', body=b'', script=SCRIPT):
        env = {k: v for k, v in os.environ.items() if not k.startswith('MEDEVAL_')}
        env.update(MEDEVAL_DEMO_DATA=self.data, REQUEST_METHOD=method, SCRIPT_NAME=script,
                   PATH_INFO=path, QUERY_STRING='', SERVER_NAME='demo.example', SERVER_PORT='443',
                   HTTP_HOST='demo.example', SERVER_PROTOCOL='HTTP/1.1', GATEWAY_INTERFACE='CGI/1.1',
                   CONTENT_LENGTH=str(len(body)), CONTENT_TYPE='application/x-www-form-urlencoded',
                   PYTHONIOENCODING='utf-8')
        out = subprocess.run([sys.executable, str(ROOT / 'deploy' / 'index.py')], input=body, env=env,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
        self.assertEqual(out.returncode, 0, out.stderr.decode('utf-8', 'replace'))
        return out.stdout.decode('utf-8', 'replace')

    def test_cgi_roles_and_csrf_across_processes(self):
        out = self.cgi('')
        self.assertIn('Status: 303', out)
        self.assertIn('Location: ' + SCRIPT + '/admin/', out)
        self.assertIn('Location: /medeval/index.py/admin/', self.cgi('', script='/medeval/'))
        page = self.cgi('/nurse/item/5')
        self.assertIn('Status: 200', page)
        self.assertIn('公開デモ', page)
        import re
        csrf = re.search(r'name="csrf" value="([0-9a-f]+)"', page).group(1)
        rev = re.search(r'name="rev" value="(\d+)"', page).group(1)
        from urllib.parse import urlencode
        body = urlencode(dict(csrf=csrf, rev=rev, op='save', grade='B', reason='cgi-edit', id='')).encode()
        self.assertIn('Status: 303', self.cgi('/nurse/item/5', 'POST', body))
        self.assertIn('cgi-edit', self.cgi('/nurse/item/5'))
        self.assertIn('Status: 200', self.cgi('/pharmacy/'))
        self.assertIn('Status: 303', self.cgi('/mock/'))


if __name__ == '__main__':
    unittest.main()
