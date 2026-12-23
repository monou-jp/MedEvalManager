# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 MONOU (https://monou.jp)
import unittest
from unittest.mock import patch
import webtest
import app
from tests import test_workflow
import reminders

class Operations(unittest.TestCase):
    for name in ['setUp','post','login','send','helper','set_rule']:
        locals()[name]=getattr(test_workflow.Workflow,name)

    def test_close(self):
        c=self.a.get('/manage/1')
        self.assertIn('受審の管理',c.text)
        title=c.html.select_one('main > a').text[2:].strip()
        self.send('/manage/1',400,op='close',confirm='wrong',note='実績確定')
        self.send('/manage/1',op='close',confirm=title,note='実績確定')
        self.assertIn('締め済み',self.n.get('/item/5').text)
        self.post(self.n,'/item/5','save',409,grade='A')
        self.send('/cycle/1/add',409,code='ABC',dept='総務課',title='追加')
        self.send('/office',409,op='viewer',name='x',cid=1,pw='demo-local-only')
        self.send('/office',op='contact',uid='2',email='test@example.org')
        with patch.dict('os.environ',MEDEVAL_URL='https://hospital.example'),patch.object(reminders,'deliver') as mock:
            reminders.send(app,True)
            mock.assert_not_called()
        self.send('/manage/1',op='open',confirm=title,note='確認')
        self.post(self.n,'/item/5','save',grade='A')

    def test_route(self):
        self.set_rule('3')
        final=self.helper('last','総務課','1')
        self.send('/manage/1',op='route',dept='看護部',first='1',final='3')
        self.post(final,'/item/3','submit',409,grade='A',reason='準備完了')
        self.post(self.n,'/item/3','submit',grade='A',reason='準備完了')
        self.post(final,'/item/3','approve',403)
        self.post(self.a,'/item/3','approve')
        self.post(final,'/item/3','approve')
        self.assertIn('転倒防止',self.a.get('/review/1').text)

    def test_bulk_atomic(self):
        self.send('/batch/1',409,chosen=['5:0','1:0'],op='due',value='2030-12-31')
        self.assertNotIn('2030-12-31',self.a.get('/item/5').text)
        self.send('/batch/1',chosen=['5:0','6:0'],op='due',value='2030-12-31')
        self.send('/batch/1',chosen=['5:1','6:1'],op='notice',value='書類確認')
        self.send('/batch/1',chosen=['5:2','6:2'],op='need',value='試行報告')
        for i in (5,6):
            content=self.a.get('/item/'+str(i)).text
            for value in ('2030-12-31','書類確認','試行報告'):
                self.assertIn(value,content)

    def test_exclude(self):
        self.send('/exclude/2',400,rev=0,op='exclude',note='試験')
        self.send('/exclude/5',rev=0,op='exclude',note='誤登録')
        self.n.get('/item/5',status=403)
        self.assertNotIn('外来での本人確認',self.n.get('/?csv=1').body.decode('utf8'))
        self.assertNotIn('外来での本人確認',self.a.get('/plan/1').text)
        self.assertIn('誤登録',self.a.get('/manage/1').text)
        self.post(self.a,'/settings','cycle',title='2回',kind='一般',version='A',source='1')
        self.assertNotIn('外来での本人確認',self.a.get('/?c=2').text)
        self.send('/exclude/5',rev=1,op='restore')
        self.n.get('/item/5')

    def test_expiry_and_assignment(self):
        self.send('/person/2',dept='薬剤部')
        self.n.get('/',status=303)
        t=self.login('nurse')
        t.get('/item/5',status=403)
        t.get('/item/9')

    def test_password(self):
        self.post(self.a,'/settings','user',name='temp',dept='対象',pw='demo-local-only',rotate=1)
        t=self.login('temp')
        self.assertTrue(t.get('/',status=303).location.endswith('/account'))
        f=next(f for f in t.get('/account').forms.values() if 'old' in f.fields)
        f['old']='demo-local-only'
        f['new']=f['again']='changed-only-test'
        f.submit(status=303)
        t.get('/',status=303)
        f=t.get('/login').form
        f['name']='temp'
        f['pw']='changed-only-test'
        f.submit().follow()

    def test_reporting(self):
        self.send('/reschedule/2',rev=0,aid=1,owner='病棟師長',due='2020-04-01',note='院内調整')
        self.post(self.n,'/item/2','report',id=1,report='調整済')
        self.assertIn('病棟師長',self.n.get('/report/1?show=late').text)
        self.assertNotIn('救急カート',self.helper('other','無関係').get('/report/1?csv=tasks').body.decode('utf8'))
        self.post(self.a,'/item/2','verify',id=1,note='効果あり')
        self.assertIn('効果あり',self.a.get('/report/1?csv=tasks').body.decode('utf8'))
        self.assertNotIn('調整済',self.n.get('/report/1?show=open').text)
        self.assertIn('外来での本人確認',self.n.get('/report/1?csv=gaps').body.decode('utf8'))

    def test_paging(self):
        with app.closing(app.connect()) as c,c:
            c.executemany("INSERT INTO items(cid,code,title,dept,sub,due,prev) VALUES(1,?,?,'看護部','','','')",[(f'Z{n:03}',f'試験{n}') for n in range(105)])
        self.assertEqual(len(self.n.get('/?key=試験').html.select('tbody tr')),80)
        self.assertEqual(len(self.n.get('/?key=試験&page=2').html.select('tbody tr')),25)
        self.assertEqual(len(self.n.get('/?key=試験&page=2&csv=1').body.decode('utf8').splitlines()),106)

    def test_revision(self):
        self.post(self.n,'/item/5','save',reason='初回の記載')
        self.post(self.n,'/item/5','save',reason='修正した記載')
        page=self.a.get('/item/5')
        self.assertIn('初回の記載',page.text)
        self.assertIn('修正した記載',page.text)

if __name__=='__main__':
    unittest.main()
