# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 MONOU (https://monou.jp)
import unittest,runpy,sys,webtest,app
from unittest.mock import patch

class Direct(unittest.TestCase):
    def test_launch(self):
        def server(application,host,port,**kwargs):
            self.assertEqual((host,port),('127.0.0.1',8891))
            def client():return webtest.TestApp(application,extra_environ={'HTTP_HOST':'127.0.0.1:8891'})
            self.assertTrue(client().get('/').location.endswith('/admin/'))
            page=client().get('/admin/')
            self.assertNotIn('medeval_demo=',str(page.headers))
            self.assertIn(app.VERSION,page.text)
            webtest.TestApp(application,extra_environ={'HTTP_HOST':'attacker.example:8891'}).get('/admin/',status=400)
            self.assertIn('/admin/item/5',page.text)
            client().get('/admin/style.css')
            client().get('/admin/control')
            client().get('/nurse/control',status=403)
            client().get('/nurse/item/1',status=403)
            client().get('/review/').follow(status=200)
            client().get('/review/item/5',status=403)
            client().get('/manual/login')
            page=client().get('/nurse/item/5')
            data={key:page.html.select_one('[name='+key+']')['value'] for key in ['csrf','rev']}
            data.update(op='save',reason='demo-save',grade='B')
            client().post('/admin/item/5',data,status=403)
            client().post('/nurse/item/5',dict(data,csrf=''),status=403)
            self.assertIn('demo-save',client().post('/nurse/item/5',data,status=303).follow().text)
        with patch.object(sys,'argv',['app.py','--demo','--direct']),patch('waitress.serve',side_effect=server) as serve:
            scope=runpy.run_path('app.py',run_name='__main__')
            serve.assert_called_once()
            scope['tmp'].cleanup()
