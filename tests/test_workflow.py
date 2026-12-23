# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 MONOU (https://monou.jp)
"""Release 0.3 regression tests with temporary hospital data."""
import io
import json
from pathlib import Path
import tempfile
import unittest
import zipfile
import app
import workflow
from tests import test_app
import webtest

class Workflow(unittest.TestCase):
    login=test_app.Flow.login
    post=test_app.Flow.post
    setUp=test_app.Flow.setUp

    def send(self,path,status=303,**fields):
        fields['csrf']=self.a.get('/').html.select_one('[name=csrf]')['value']
        return self.a.post(path,fields,status=status)

    def change(self,i,op,status=303,**fields):
        rev=self.a.get(f'/item/{i}').html.select_one('[name=rev]')['value']
        return self.send(f'/workflow/{i}',status,op=op,rev=rev,**fields)

    def helper(self,name,dept,admin=''):
        self.post(self.a,'/settings','user',name=name,dept=dept,pw='demo-local-only',admin=admin)
        return self.login(name)

    def test_collaborators(self):
        helper=self.helper('co','検査部')
        helper.get('/item/5',status=403)
        self.change(5,'team',deps='検査部\n総務課')
        self.change(5,'owner',uid='3')
        self.assertIn('外来での本人確認',helper.get('/?flag=mine').text)
        self.post(helper,'/item/5','save',grade='B',reason='確認しました')
        self.change(5,'team',deps='総務課')
        helper.get('/item/5',status=403)
        self.assertIn('未指定',self.a.get('/item/5').text)
        self.change(5,'owner',400,uid='3')

    def set_rule(self,mode):
        self.send('/rule/1',409,mode=mode)
        for i in (3,7):
            self.post(self.a,f'/item/{i}','return',note='追加資料')
        self.send('/rule/1',mode=mode)

    def test_two_stage(self):
        self.set_rule('3')
        second=self.helper('final','事務局','1')
        self.post(self.n,'/item/3','submit',grade='A',reason='現場確認')
        self.post(self.a,'/item/3','approve')
        self.assertIn('最終確認',second.get('/item/3').text)
        self.post(self.a,'/item/3','approve',403)
        self.post(second,'/item/3','approve')
        self.assertIn('転倒防止',self.a.get('/review/1').text)

    def test_independent(self):
        self.set_rule('2')
        self.post(self.a,'/item/3','submit',grade='A',reason='現場確認')
        self.post(self.a,'/item/3','approve',403)
        second=self.helper('second','事務局','1')
        self.post(second,'/item/3','approve')

    def test_scope(self):
        self.send('/office',op='viewer',name='guest',cid='1',pw='demo-local-only',until='2099-01-01')
        t=webtest.TestApp(app.application)
        f=t.get('/login').form
        f['name']='guest'
        f['pw']='demo-local-only'
        f.submit().follow().follow()
        t.get('/doc/1',status=403)
        self.change(1,'release',400,doc='2')
        z=zipfile.ZipFile(io.BytesIO(self.send('/bundle/1',200,scope='approved').body))
        self.assertFalse(any('doc-' in name for name in z.namelist()))
        self.assertNotIn('委員会で共有',z.read('01-items.csv').decode('utf8'))
        self.change(1,'release',doc='1',reason='1')
        t.get('/doc/1')
        self.assertIn('委員会で共有',t.get('/review/1').text)
        self.change(1,'release')
        t.get('/doc/1',status=403)
        self.assertNotIn('委員会で共有',t.get('/review/1').text)
        self.send('/expiry/3',until='2000-01-01')
        t.get('/review/1',status=303)
        f=t.get('/login').form
        f['name']='guest'
        f['pw']='demo-local-only'
        self.assertIn('閲覧期限',f.submit().text)

    def test_copy(self):
        self.change(2,'team',deps='検査部')
        self.post(self.n,'/item/2','report',id='1',report='過去の報告')
        self.post(self.a,'/settings','cycle',title='次回',version='2',kind='一般',source='1',carry='1')
        page=self.a.get('/item/14').text
        self.assertIn('前回改善 #1',page)
        self.assertIn('検査部',page)
        self.assertNotIn('過去の報告',page)
        self.assertIn('過去の報告',self.a.get('/item/2').text)
        self.post(self.a,'/settings','cycle',title='次々回',version='3',kind='一般',source='1')
        self.assertNotIn('前回改善',self.a.get('/item/26').text)

    def test_restore(self):
        import restore,sqlite3
        from contextlib import closing
        out=app.DATA/'private'
        counts=restore.restore(app.DATA/'medeval.db',out)
        self.assertEqual(counts['items'],12)
        with closing(sqlite3.connect(out/'medeval.db')) as c:
            self.assertEqual(c.execute('SELECT count(*) FROM sessions').fetchone()[0],0)
        self.assertRaises(FileExistsError,restore.restore,app.DATA/'medeval.db',out)
        self.a.get('/settings')

    def test_audit(self):
        self.assertIn('ログイン',self.send('/history.csv',200).body.decode('utf8'))
        with tempfile.TemporaryDirectory() as folder:
            archive=workflow.archive(app,Path(folder))
            events=[json.loads(x) for x in archive.read_text('utf8').splitlines()]
            self.assertEqual(events[-1]['actor'],'admin')
            self.assertTrue(all('pw' not in e for e in events))
        token=self.n.get('/').html.select_one('[name=csrf]')['value']
        self.n.post('/history.csv',dict(csrf=token),status=403)

if __name__=='__main__':
    unittest.main()
