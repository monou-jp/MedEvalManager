# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 MONOU (https://monou.jp)
"""Non-destructive deployment checklist. Does not connect to a mail server or external URL."""
import argparse
import os
from pathlib import Path
import sqlite3
import sys
from contextlib import closing
import shutil

def check():
    import app
    import restore
    bad=[]
    def status(label,value,required=False):
        print(('OK    ' if value else 'ERROR ' if required else 'CHECK ')+label)
        if required and not value:
            bad.append(label)
    print('MedEval Manager',app.VERSION,'| Python',sys.version.split()[0],'| SQLite',sqlite3.sqlite_version)
    status('Python >= 3.11',sys.version_info>=(3,11),True)
    for item in app.env.list_templates():
        app.env.get_template(item)
    status('HTML / CSS / JS',all((app.ROOT/p).exists() for p in ['static/forms.js','static/style.css','templates/home.html']),True)
    if app.PUBLIC:
        print('Public demo: no hospital data accessed.')
        return int(bool(bad))
    folder=app.DATA
    status('Data directory outside application',folder!=app.ROOT and app.ROOT not in folder.parents,True)
    status('HTTPS cookie enabled (network deployments)',app.SECURE)
    status('Host allow list set (network deployments)',bool(app.ALLOWED_HOSTS))
    status('Optional SMTP settings present',all(os.getenv('MEDEVAL_'+key) for key in ['SMTP_HOST','FROM','URL']))
    status('Optional API fully configured',bool(os.getenv('MEDEVAL_API_HOSTS') and os.getenv('MEDEVAL_API_DEPT') and len(os.getenv('MEDEVAL_API_KEY',''))>=32))
    status('Optional HMAC key configured',len(os.environ.get('MEDEVAL_AUDIT_KEY','').encode())>=32)
    db=folder/'medeval.db'
    if not db.is_file():
        print('No database in this profile. Run app.py to initialize.')
        return int(bool(bad))
    status('Data directory writable',os.access(folder,os.W_OK),True)
    status('Free disk exceeds twice database size and 256 MiB',shutil.disk_usage(folder).free>max(db.stat().st_size*2,256*1024**2))
    with closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as c:
        c.execute('PRAGMA trusted_schema=OFF')
        print('Records',restore.validate(c))
        v=c.execute('PRAGMA user_version').fetchone()[0]
        status('Schema version 5 (run normal migration after backup)',v==5)
        if v==5:
            def cnt(sql):
                return c.execute(sql).fetchone()[0]
            status('No active viewers without expiry',not cnt('SELECT count(*) FROM viewers v JOIN users u ON u.id=v.uid WHERE u.active=1 AND v.uid NOT IN (SELECT uid FROM expiry)'))
            status('All routes have active staff',not cnt("""SELECT count(*) FROM routes r
              JOIN users u ON u.id=r.final_uid LEFT JOIN users b ON b.id=r.first_uid
              WHERE (u.active=0 OR b.active=0) AND cid NOT IN (SELECT cid FROM closed)"""))
            status('No uncertain or pending deliveries',not cnt("SELECT count(*) FROM sent WHERE status!='sent'"))
    status('Local backup present',any(folder.glob('backup-*.db')))
    return int(bool(bad))

if __name__=='__main__':
    sys.exit(check())

