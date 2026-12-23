# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 MONOU (https://monou.jp)
"""Local release diagnostics. No live database, SMTP or network required."""
import os
import sys
import tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
import time
import statistics
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import csv
import io
import zipfile

def run():
    with tempfile.TemporaryDirectory() as folder:
        os.environ['MEDEVAL_DATA']=folder
        for k in ('MEDEVAL_HTTPS','MEDEVAL_PUBLIC_DEMO','MEDEVAL_SMTP_HOST','MEDEVAL_API_KEY'):
            os.environ.pop(k,None)
        import app
        import webtest
        import restore
        if app.DATA!=Path(folder).resolve() or app.PUBLIC:
            raise RuntimeError('Run diagnostics in a new Python process')
        app.initialize('local-only-temporary')
        with closing(app.connect()) as c,c:
            c.execute("INSERT INTO cycles(title,kind,version,visit) VALUES('負荷試験','試験','院内','')")
        t=webtest.TestApp(app.application)
        f=t.get('/login').form
        f['name']='admin'
        f['pw']='local-only-temporary'
        token=f.submit().follow().html.select_one('[name=csrf]')['value']
        buf=io.StringIO(newline='')
        writer=csv.writer(buf)
        writer.writerow(app.HEADER)
        for i in range(2000):
            writer.writerow([f'A-{i:04}',f'架空の評価項目 {i}',f'部署{i%25:02}','','2030-01-01','B'])
        start=time.monotonic()
        t.post('/cycle/1/add',dict(csrf=token),upload_files=[('csv','sample.csv',buf.getvalue().encode('utf8'))],status=303)
        print('Import 2000 rows / 25 teams: %.3fs'%(time.monotonic()-start))
        with closing(app.connect()) as c,c:
            c.executemany("INSERT INTO docs(iid,title,url,filename,body) VALUES(?,'架空資料','','sample.txt',?)",
                ((x,b'A'*65536) for x in range(1,201)))
            c.executemany("INSERT INTO requirements(iid,label) VALUES(?,'必要書類')",((i,) for i in range(1,2001)))
        for path in ['/?c=1','/?c=1&page=25','/report/1','/?c=1&csv=1','/plan/1']:
            times=[]
            for _ in range(3):
                start=time.monotonic()
                response=t.get(path,status=200)
                times.append(time.monotonic()-start)
            if 'csv=1' in path:
                if len(list(csv.reader(io.StringIO(response.body.decode('utf-8-sig')))))!=2001:
                    raise RuntimeError('CSV row count mismatch')
            print(path,'median %.3fs / %d bytes'%(statistics.median(times),len(response.body)))
        start=time.monotonic()
        bundle=t.post('/bundle/1',dict(csrf=token,scope='all'))
        with zipfile.ZipFile(io.BytesIO(bundle.body)) as z:
            if z.testzip() or len(z.namelist())!=204:
                raise RuntimeError('Evidence ZIP mismatch')
        print('ZIP 200 files, 12.5 MiB synthetic repeated text: %.3fs'%(time.monotonic()-start))
        def request(idx):
            client=webtest.TestApp(app.application)
            for k,v in t.cookies.items():
                client.set_cookie(k,v)
            if idx<8:
                return client.get('/?c=1').status_int
            return client.post('/item/1',dict(csrf=token,rev='0',op='save',reason='entry '+str(idx)),expect_errors=True).status_int
        with ThreadPoolExecutor(max_workers=8) as pool:
            outcomes=list(pool.map(request,range(16)))
        print('8 reads + 8 competing writes:',outcomes)
        if sorted(outcomes)!=[200]*8+[303]+[409]*7:
            raise RuntimeError('Conflicting edits were not rejected as expected')
        with closing(app.connect()) as c,closing(app.sqlite3.connect(Path(folder)/'backup.db')) as b:
            c.backup(b)
        print('Isolated restore',restore.restore(Path(folder)/'backup.db',Path(folder)/'restored'))
        print('Python',sys.version.split()[0],'/ SQLite',app.sqlite3.sqlite_version)
if __name__=='__main__':
    run()
