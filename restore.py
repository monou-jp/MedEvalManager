# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 MONOU (https://monou.jp)
"""Restore a trusted, offline MedEval backup to a NEW directory only."""
import argparse
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import features

BASE={'users','sessions','failures','cycles','items','docs','actions','logs','notices'}
V2={'requirements','planning','viewers','contacts','sent','imports'}
V3={'teams','owners','policy','signoff','released','explanations','expiry','carried'}

V4={'closed','routes','revisions','followup','item_exclusions','people_changes'}

V5=set('notes5 panel ratings library5 delegate5 config5 otp5 idle5 dep5 sites5 extra5'.split())
def validate(db):
    version=db.execute('PRAGMA user_version').fetchone()[0]
    tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    required=BASE | (V5 if version>=5 else set()) | (V2 if version>=2 else set()) | (V3 if version>=3 else set()) | (V4 if version>=4 else set())
    if version not in (0,2,3,4,5) or not required.issubset(tables):
        raise ValueError('Unsupported or incomplete MedEval database')
    if db.execute('PRAGMA integrity_check').fetchall()!=[('ok',)] or db.execute('PRAGMA foreign_key_check').fetchone():
        raise ValueError('Database integrity error')
    if not db.execute('SELECT 1 FROM users WHERE admin=1 AND active=1').fetchone():
        raise ValueError('No active administrator')
    if db.execute("""SELECT 1 FROM docs WHERE removed=0 AND
              (url IS NULL OR url='') AND (body IS NULL OR length(body)=0)""").fetchone():
        raise ValueError('Missing evidence file')
    return {t:db.execute('SELECT count(*) FROM '+t).fetchone()[0] for t in ('users','cycles','items','docs','actions')}

def restore(source,folder):
    source=Path(source).resolve(strict=True)
    folder=Path(folder).resolve()
    if folder.exists():
        raise FileExistsError('Choose a new, unused directory')
    root=Path(__file__).resolve().parent
    if root in folder.parents:
        raise ValueError('Choose a private location outside the application')
    with closing(sqlite3.connect(source.as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('PRAGMA trusted_schema=OFF')
        counts=validate(db)
        folder.mkdir(parents=True,mode=0o700)
        tmp=folder/'restore.part'
        with closing(sqlite3.connect(tmp)) as dst:
            dst.execute('PRAGMA trusted_schema=OFF')
            db.backup(dst)
            features.migrate(dst)
            with dst:
                dst.execute('DELETE FROM sessions')
                dst.execute('DELETE FROM idle5')
            if counts!=validate(dst):
                raise ValueError('Record count changed')
        tmp.rename(folder/'medeval.db')
    return counts

if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('backup')
    cli.add_argument('--to',help='New directory. Omit for temporary verification.')
    args=cli.parse_args()
    if args.to:
        print('Restored',restore(args.backup,args.to))
    else:
        with tempfile.TemporaryDirectory() as tmp:
            print('Verified',restore(args.backup,Path(tmp)/'verify'))

