# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 MONOU (https://monou.jp)
"""CSV to MedEval evidence. No network use unless explicitly invoked with --send."""
import argparse
import csv
import json
import os
from pathlib import Path
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler
from urllib.parse import urlsplit
from urllib.error import HTTPError

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None

def convert(path,config):
    for key in ('cycle','source','code','remote_id','version','title','url'):
        if not config.get(key):
            raise ValueError('Missing mapping '+key)
    with Path(path).open(encoding=config.get('encoding','utf-8-sig'),newline='') as f:
        for row in csv.DictReader(f,strict=True):
            obj={'cycle':str(config['cycle']),'source':config['source']}
            for key in ('code','remote_id','version','title','url'):
                mapping=config[key]
                obj[key]=(mapping[1:] if mapping.startswith('=') else row[mapping]).strip()
                if not obj[key]:
                    raise ValueError('Empty field '+key)
            yield obj

def main():
    p=argparse.ArgumentParser()
    p.add_argument('csv')
    p.add_argument('mapping')
    p.add_argument('--send',action='store_true')
    args=p.parse_args()
    config=json.loads(Path(args.mapping).read_text('utf-8-sig'))
    rows=list(convert(args.csv,config))
    if not args.send:
        for obj in rows:
            print(json.dumps(obj,ensure_ascii=False))
        return
    base=os.environ['MEDEVAL_URL'].rstrip('/')
    parsed=urlsplit(base)
    if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.query or parsed.fragment:
        p.error('MEDEVAL_URL must be HTTPS without credentials, fragment or query')
    opener=build_opener(ProxyHandler({}),NoRedirect())
    for n,obj in enumerate(rows,2):
        req=Request(base+'/api/v1/evidence',data=json.dumps(obj).encode(),
                    headers={'Content-Type':'application/json','Authorization':'Bearer '+os.environ['MEDEVAL_API_KEY']})
        try:
            with opener.open(req,timeout=20) as r:
                print(n,json.load(r))
        except HTTPError as e:
            raise SystemExit(f'Row {n}: HTTP {e.code}. Prior rows may be committed.') from None

if __name__=='__main__':
    main()

