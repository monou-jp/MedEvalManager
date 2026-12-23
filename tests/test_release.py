# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 MONOU (https://monou.jp)
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile
import integrity
import workflow
from tests import test_app
import app

class Release(unittest.TestCase):
    setUp=test_app.Flow.setUp
    login=test_app.Flow.login
    post=test_app.Flow.post

    def test_csv_dry_run(self):
        data=self.a.get('/template.csv').body
        token=self.a.get('/').html.select_one('[name=csrf]')['value']
        page=self.a.post('/cycle/1/add',dict(csrf=token,preview=1),upload_files=[('csv','data.csv',data)])
        self.assertIn('検査結果',page.text)
        self.assertNotIn('EX-01',self.a.get('/').text)
        self.a.post('/cycle/1/add',dict(csrf=token),upload_files=[('csv','data.csv',data)],status=303)
        self.assertIn('EX-01',self.a.get('/').text)

    def test_file_limits(self):
        self.post(self.a,'/item/5','doc',files=[('file','allowed.txt',b'a'*(8*1024*1024))],title='上限')
        self.post(self.a,'/item/5','doc',400,files=[('file','large.txt',b'b'*(8*1024*1024+1))],title='超過')

    def test_archive(self):
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,MEDEVAL_AUDIT_KEY='local-testing-value-never-deploy-this'):
            f=workflow.archive(app,folder)
            self.assertTrue(integrity.verify(f))
            with f.open('ab') as stream:
                stream.write(b'\n')
            self.assertFalse(integrity.verify(f))

    def test_file_validation(self):
        self.post(self.n,'/item/5','doc',400,title='確認',files=[('file','wrong.pdf',b'not a pdf')])
        self.post(self.n,'/item/5','doc',title='確認',files=[('file','file.csv','例,部署'.encode('cp932'))])
        self.assertTrue(integrity.admitted('a.pdf',b'%PDF-1.7\n%%EOF\n'))
        self.assertFalse(integrity.admitted('a.xlsx',b'example'))
        z=io.BytesIO()
        with zipfile.ZipFile(z,'w') as doc:
            doc.writestr('[Content_Types].xml','<Types><Override PartName="/word/document.xml"/></Types>')
            doc.writestr('word/document.xml','<document/>')
        self.assertTrue(integrity.admitted('a.docx',z.getvalue()))
        self.assertFalse(integrity.admitted('a.xlsx',z.getvalue()))

    def test_forms_and_paths(self):
        for url in ('/','/item/2','/manage/1','/settings','/account','/report/1','/plan/1','/review/1'):
            page=self.a.get(url)
            self.assertFalse(page.html.select('form form'))
            self.assertTrue(page.html.select_one('script[src="/forms.js"]'))
            for f in page.html.select('form[method=post]'):
                self.assertTrue(f.select_one('[name=csrf]'),url)
        self.a.get('/forms.js')

    def test_history_no_viewer_access(self):
        self.post(self.n,'/item/5','save',grade='B',reason='initial_reason_private')
        self.post(self.n,'/item/5','doc',title='根拠',url='https://example.org/doc')
        self.post(self.n,'/item/5','submit',grade='A',reason='new_reason_private')
        self.post(self.a,'/item/5','approve')
        for text in ('initial_reason_private','new_reason_private'):
            self.assertNotIn(text,self.a.get('/review/1').text)
        self.assertIn('initial_reason_private',self.a.get('/item/5').text)
        self.post(self.a,'/item/5','reopen',note='追加確認')
        self.assertNotIn('外来での本人確認',self.a.get('/review/1').text)

if __name__=='__main__':
    unittest.main()
