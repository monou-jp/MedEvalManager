# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 MONOU (https://monou.jp)
import tempfile
from pathlib import Path
import unittest
import webtest
import app
from demo import seed

class Flow(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        app.DATA=Path(tmp.name)
        app.initialize('demo-local-only')
        with app.closing(app.connect()) as c, c:
            seed(c,app.now().date())
        self.a=self.login('admin')
        self.n=self.login('nurse')

    def login(self,name):
        t=webtest.TestApp(app.application)
        form=t.get('/login').form
        form['name']=name
        form['pw']='demo-local-only'
        form.submit(status=303).follow()
        return t

    def post(self,t,path,op,status=303,files=None,**params):
        page=t.get(path)
        data={k:page.html.select_one(f'input[name={k}]')['value'] for k in ['csrf','rev'] if page.html.select_one(f'input[name={k}]')}
        data.update(op=op,**params)
        return t.post(path,data,upload_files=files,status=status)

    def test_cycle(self):
        self.a.get('/settings')
        self.post(self.a,'/settings','cycle',title='次回',version='1',kind='一般',source='1')
        self.assertIn('転倒防止',self.a.get('/?c=2').text)
        self.a.get('/?csv=1&dept=看護部')
        self.n.get('/settings',status=403)
        self.n.get('/item/1',status=403)
        self.n.get('/doc/1',status=403)
        self.n.post('/item/5',{},status=403)
        self.post(self.n,'/item/3','approve',403)

    def test_submit(self):
        path='/item/5'
        page=self.post(self.n,path,'submit',grade='B',reason='実績あり').follow()
        self.assertIn('まだ提出されていません',page.text)
        self.assertIn('作業中',page.text)
        self.post(self.n,path,'doc',title='根拠資料',files=[('file','test.txt',b'example')])
        self.assertIn('根拠資料',self.n.get(path).text)
        self.post(self.n,path,'submit',grade='B',reason='実績あり')
        self.post(self.a,path,'return',note='追記')
        self.post(self.n,path,'submit',grade='A',reason='追記済')
        self.post(self.a,path,'approve')
        self.post(self.n,path,'save',409)
        self.post(self.a,path,'result',result='B')
        self.assertIn('審査結果　B',self.a.get(path).text)

    def test_improve(self):
        p='/item/2'
        self.post(self.n,p,'submit',grade='B',reason='報告')
        self.post(self.a,p,'approve',400)
        self.post(self.n,p,'report',id='1',report='実施')
        self.post(self.a,p,'verify',id='1',note='再確認')
        self.post(self.a,p,'approve')
        self.assertIn('改善確認済み',self.n.get(p).text)

    def test_import(self):
        data=self.a.get('/template.csv').body
        csrf=self.a.get('/').html.select_one('[name=csrf]')['value']
        for content,status in [(data+data.splitlines(True)[1],409),(data,303)]:
            self.a.post('/cycle/1/add',dict(csrf=csrf),upload_files=[('csv','data.csv',content)],status=status)
        self.assertIn('文書改訂の確認',self.n.get('/').text)


    def test_forms_and_search(self):
        form=next(f for f in self.a.get('/').forms.values() if 'key' in f.fields)
        form['key']='転倒'
        result=form.submit()
        self.assertEqual(len(result.html.select('tbody tr')),1)
        self.assertIn('転倒防止',result.text)
        form=next(f for f in self.a.get('/item/5').forms.values() if 'file' in f.fields)
        form['title']='添付テスト'
        form['file']=webtest.Upload('note.txt',b'checked')
        doc=form.submit().follow()
        link=doc.html.select_one('a[href^="/doc/"]')['href']
        self.assertEqual(self.n.get(link).body,b'checked')
        form=next(v for v in doc.forms.values() if 'grade' in v.fields)
        form['grade']='B'
        form['reason']='現場で確認済み'
        self.assertIn('確認待ち',form.submit('op',value='submit').follow().text)
        form.submit('op',value='save',status=409)

    def test_permissions(self):
        self.post(self.a,'/item/5','doc',400,title='invalid',url='javascript:alert(1)')
        self.post(self.a,'/item/5','doc',title='運用規程',url='https://hospital.example/doc')
        self.post(self.n,'/item/5','seen',id='1')
        self.post(self.a,'/settings','toggle',uid='2')
        self.assertTrue(self.n.get('/',status=303).location.endswith('/login'))

    def test_clean_setup(self):
        app.DATA=app.DATA/'clean'
        app.initialize('demo-local-only')
        a=self.login('admin')
        form=next(f for f in a.get('/settings').forms.values() if 'source' in f.fields)
        form['title']='初回'
        form['kind']='一般'
        form['version']='院内版'
        home=form.submit('op',value='cycle').follow()
        form=next(f for f in home.forms.values() if 'code' in f.fields)
        form['code']='1.1'
        form['title']='テスト項目'
        form['dept']='看護部'
        self.assertIn('テスト項目',form.submit().follow().text)

if __name__=='__main__':
    unittest.main()
