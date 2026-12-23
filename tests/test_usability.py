# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 MONOU (https://monou.jp)
"""Department staff can find their work and submit without losing input."""
import tempfile
import unittest
from pathlib import Path

import webtest

import app
from demo import seed


class Usability(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        app.DATA = Path(tmp.name)
        app.initialize('demo-local-only')
        with app.closing(app.connect()) as c, c:
            seed(c, app.now().date())
        self.a = self.login('admin')
        self.n = self.login('nurse')

    def login(self, name):
        t = webtest.TestApp(app.application, extra_environ={'HTTP_HOST': 'localhost:80'})
        form = t.get('/login').form
        form['name'] = name
        form['pw'] = 'demo-local-only'
        form.submit(status=303).follow()
        return t

    def self_form(self, path):
        page = self.n.get(path)
        return next(f for f in page.forms.values() if 'reason' in f.fields and 'grade' in f.fields)

    def test_home_lists_department_tasks(self):
        page = self.n.get('/')
        todo = page.html.select_one('#todo')
        self.assertIsNotNone(todo)
        self.assertIn('看護部の対応が必要な項目', todo.text)
        links = [a['href'] for a in todo.select('a.task')]
        self.assertTrue(links)
        text = todo.text
        self.assertIn('根拠資料を登録', text)     # A-05 has no evidence yet
        self.assertIn('差戻し', text)             # returned item comes first
        self.assertTrue(todo.select('a.task')[0].select_one('.urgent'))
        self.assertNotIn('夜勤帯の申し送り', text)  # completed items are not tasks
        # Only items the department may open are listed.
        for href in links:
            self.n.get(href, status=200)
        # Coordinators get their own review queue instead.
        self.assertIn('事務局の確認が必要な項目', self.a.get('/').html.select_one('#todo').text)

    def test_incomplete_submit_keeps_text(self):
        f = self.self_form('/item/5')
        f['grade'] = 'B'
        f['reason'] = '長文の評価理由（消えてはいけない）'
        f['qa'] = '想定問答の下書き'
        res = f.submit('op', value='submit', status=303)
        self.assertIn('blocked=docs', res.location)
        page = res.follow()
        self.assertIn('まだ提出されていません', page.text)
        self.assertIn('根拠資料を1件以上登録してください', page.text)
        self.assertIn('長文の評価理由（消えてはいけない）', page.text)
        self.assertIn('想定問答の下書き', page.text)
        with app.closing(app.connect()) as c:
            self.assertEqual(c.execute('SELECT state FROM items WHERE id=5').fetchone()[0], 1)
            self.assertFalse(c.execute("SELECT id FROM logs WHERE iid=5 AND event LIKE '提出%'").fetchone())

    def test_missing_grade_is_explained(self):
        f = self.self_form('/item/5')
        f['grade'] = ''
        f['reason'] = '理由だけ'
        page = f.submit('op', value='submit', status=303).follow()
        self.assertIn('自己評価（S〜C または対象外）と評価理由を入力してください', page.text)
        self.assertIn('理由だけ', page.text)

    def test_steps_turn_green_and_submit(self):
        page = self.n.get('/item/5')
        steps = page.html.select('#steps li')
        self.assertEqual(len(steps), 4)
        self.assertNotIn('ok', steps[0].get('class', []))
        form = next(f for f in page.forms.values() if f.fields.get('op') and f['op'].value == 'doc')
        form['title'] = '点検記録'
        form['url'] = 'https://docs.example/check'
        form.submit(status=303)
        page = self.n.get('/item/5')
        self.assertIn('ok', page.html.select('#steps li')[0].get('class', []))
        f = self.self_form('/item/5')
        f['grade'] = 'B'
        f['reason'] = '実施'
        res = f.submit('op', value='submit', status=303)
        self.assertNotIn('blocked', res.location)
        page = res.follow()
        self.assertIn('提出済みです。事務局の確認をお待ちください', page.text)
        self.assertIsNone(page.html.select_one('#steps'))

    def test_not_applicable_skips_evidence(self):
        f = self.self_form('/item/5')
        f['grade'] = '対象外'
        f['reason'] = '当院では該当業務なし'
        res = f.submit('op', value='submit', status=303)
        self.assertNotIn('blocked', res.location)

    def test_blocked_param_is_not_reflected(self):
        page = self.n.get('/item/5?blocked=<script>x</script>')
        self.assertNotIn('<script>x', page.text)
        self.assertNotIn('まだ提出されていません', page.text)

    def test_grade_labels(self):
        page = self.n.get('/item/5')
        self.assertIn('B　一定の水準に達している', page.text)
        self.assertEqual(self.self_form('/item/5')['grade'].options[3][0], 'B')

    def test_error_page_links_back_same_origin_only(self):
        res = self.n.get('/item/1', status=403, headers={'Referer': 'http://localhost:80/item/5?x=1'})
        self.assertIn('href="/item/5?x=1"', res.text)
        for ref in ('http://evil.example/item/5', 'http://localhost:80//evil.example/', 'not a url'):
            res = self.n.get('/item/1', status=403, headers={'Referer': ref})
            self.assertNotIn('元の画面を開き直す', res.text)
            self.assertNotIn('evil', res.text)


    # ---- coordinator (事務局) ----
    def test_coordinator_queue(self):
        todo = self.a.get('/').html.select_one('#todo')
        text = todo.text
        self.assertIn('転倒防止の取り組み', text)          # A-03 is waiting for review
        self.assertIn('提出内容を確認', text)
        self.assertNotIn('外来での本人確認', text)          # not submitted yet
        first = todo.select_one('a.task')['href']
        self.assertTrue(first.endswith('/item/3'))

    def test_coordinator_item_guidance(self):
        page = self.a.get('/item/3')
        self.assertIn('部署から提出されています', page.text)
        self.assertNotIn('事務局の確認をお待ちください', page.text)
        self.assertIsNotNone(page.html.select_one('form#review'))
        note = page.html.select_one('form#review input[name=note]')
        self.assertTrue(note.has_attr('required'))
        self.assertTrue(page.html.select_one('form#review button[value=approve]').has_attr('formnovalidate'))
        # The department still sees the waiting message.
        self.assertIn('事務局の確認をお待ちください', self.n.get('/item/3').text)

    def test_setup_steps_and_department_mismatch(self):
        page = self.a.get('/settings')
        setup = page.html.select_one('#setup')
        self.assertEqual(len(setup.select('li')), 4)
        self.assertIn('ok', setup.select('li')[0]['class'])
        # 総務課 etc. have items but no login in the demo data.
        self.assertIn('ログインできる部署担当がいません', setup.text)
        self.assertIn('総務課', setup.text)
        self.assertIn('<option value="看護部">', page.text)   # datalist of department names
        csrf = page.html.select_one('input[name=csrf]')['value']
        self.a.post('/settings', dict(csrf=csrf, op='user', name='typo_user', dept='看護科',
                                      pw='long-enough-password'), status=303)
        text = self.a.get('/settings').html.select_one('#setup').text
        self.assertIn('typo_user（看護科）', text)
        self.assertIn('どの評価項目の担当部署とも一致しない', text)

    # ---- mock reviewer (模擬審査) ----
    def test_panel_progress_and_required_score(self):
        with app.closing(app.connect()) as c, c:
            c.execute("INSERT INTO users(name,dept,admin,pw,active) VALUES('mock','外部',0,?,1)", (app.password('demo-local-only'),))
            uid = c.execute("SELECT id FROM users WHERE name='mock'").fetchone()[0]
            c.execute("INSERT INTO panel VALUES(?,?,?,?)", (uid, 1, '一回', '2099-01-01'))
        t = self.login('mock')
        page = t.get('/panel')
        self.assertIn('採点済み', page.text)
        form = page.html.select_one('form[data-confirm]')
        self.assertIsNotNone(form)
        self.assertTrue(form.select_one('select[name=score]').has_attr('required'))
        f = next(f for f in page.forms.values() if 'score' in f.fields)
        f['score'] = 'B'
        f['note'] = '所見'
        res = f.submit(status=303)
        self.assertIn('/panel#i', res.location)
        self.assertIn('採点済み <b>1 /', t.get('/panel').text)


if __name__ == '__main__':
    unittest.main()
