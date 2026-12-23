# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 MONOU (https://monou.jp)
import unittest, tempfile, webtest
from unittest.mock import patch
import app

class DemoLogin(unittest.TestCase):
    def test_tabs(self):
        with tempfile.TemporaryDirectory() as root, patch.multiple(app, DATA=app.Path(root), DEMO=True, COOKIE='medeval_demo', SECURE=True):
            app.initialize('demo-local-only')
            with app.closing(app.connect()) as db,db:
                app.features.populate(db,app.now().date())
            t=webtest.TestApp(app.application)
            first=t.get('/login').form
            self.assertNotIn('otp',first.fields)
            second=t.get('/login').form
            self.assertEqual(first['nonce'].value,second['nonce'].value)
            second['nonce']='bad'
            second.submit(status=403)
            first.submit(status=303).follow(status=200)
