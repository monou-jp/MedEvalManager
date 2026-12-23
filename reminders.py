# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 MONOU (https://monou.jp)
"""Run from cron or Task Scheduler. Never sends without --send."""
from contextlib import closing
from email.message import EmailMessage
import datetime
import os
import smtplib
import ssl
from urllib.parse import urlsplit
import features,suite,json

def deliver(address,body):
    mode=os.getenv('MEDEVAL_SMTP_MODE','starttls')
    if mode not in ('ssl','starttls'):
        raise ValueError('Use ssl or starttls')
    host=os.environ['MEDEVAL_SMTP_HOST']
    port=int(os.getenv('MEDEVAL_SMTP_PORT','465' if mode=='ssl' else '587'))
    msg=EmailMessage()
    msg['From']=os.environ['MEDEVAL_FROM']
    msg['To']=address
    msg['Subject']='MedEval Manager | 受審準備の確認'
    msg.set_content(body)
    context=ssl.create_default_context()
    with (smtplib.SMTP_SSL(host,port,timeout=20,context=context) if mode=='ssl'
          else smtplib.SMTP(host,port,timeout=20)) as server:
        if mode=='starttls':
            server.starttls(context=context)
        if os.getenv('MEDEVAL_SMTP_USER'):
            server.login(os.environ['MEDEVAL_SMTP_USER'],os.environ['MEDEVAL_SMTP_PASSWORD'])
        if server.send_message(msg):
            raise RuntimeError('SMTP rejected recipient')

def send(a,live=False):
    if a.DEMO or not (a.DATA/'medeval.db').is_file():
        raise RuntimeError('Only available on an initialized non-demo database')
    base=os.getenv('MEDEVAL_URL','').rstrip('/')
    if live and (urlsplit(base).scheme!='https' or not urlsplit(base).hostname):
        raise ValueError('MEDEVAL_URL must be HTTPS')
    today=a.now().date()
    day=today.isoformat()
    limit=(today+datetime.timedelta(days=int(os.getenv('MEDEVAL_DAYS','7')))).isoformat()
    errors=0
    with closing(a.connect()) as c:
        features.migrate(c)
        people=c.execute('''SELECT u.*,m.email FROM users u JOIN contacts m ON m.uid=u.id
            WHERE active=1 AND u.id NOT IN (SELECT uid FROM panel) AND u.id NOT IN (SELECT uid FROM viewers)''').fetchall()
        for person in people:
            for cycle in c.execute('SELECT id FROM cycles WHERE id NOT IN (SELECT cid FROM closed)').fetchall():
                cid=cycle['id']
                ids=(person['id'],cid,day)
                totals=c.execute("""SELECT count(*) FROM items i WHERE cid=? AND state!=4 AND i.id NOT IN (SELECT iid FROM item_exclusions)
                    AND (?=1 OR dept=? OR sub=? OR i.id IN (SELECT iid FROM teams WHERE dept=?)) AND (
                      (due!='' AND due<=? AND state!=2) OR state=3 OR (state=2 AND ?=1)
                      OR EXISTS(SELECT 1 FROM actions WHERE iid=i.id AND verified=0 AND due<=?)
                      OR EXISTS(SELECT 1 FROM notices WHERE iid=i.id AND seen=0))""",
                    (cid,person['admin'],person['dept'],person['dept'],person['dept'],limit,person['admin'],limit)).fetchone()[0]
                if person['admin']:
                    cert=c.execute("SELECT data FROM notes5 WHERE cid=? AND kind='cert' ORDER BY id DESC LIMIT 1",(cid,)).fetchone()
                    if cert:
                        level=suite.alert(json.loads(cert[0]),day)
                        if level and not c.execute("SELECT 1 FROM logs WHERE actor='scheduler' AND event=?",('期中 '+str(ids[:2])+level,)).fetchone():
                            totals+=1
                        else:level=''
                    else:level=''
                    plans={}
                    for n in c.execute("SELECT data FROM notes5 WHERE cid=? AND kind='annual'",(cid,)):
                        d=json.loads(n[0])
                        if not d.get('実績') and d['期限']<=limit:totals+=1
                else:level=''
                totals+=c.execute('''SELECT count(*) FROM items i WHERE cid=? AND state=4 AND i.id NOT IN (SELECT iid FROM item_exclusions)
                    AND (?=1 OR dept=? OR sub=? OR i.id IN (SELECT iid FROM teams WHERE dept=?))
                    AND EXISTS (SELECT 1 FROM notices WHERE iid=i.id AND seen=0)''',(cid,person['admin'],person['dept'],person['dept'],person['dept'])).fetchone()[0]
                retry=c.execute("SELECT day FROM sent WHERE uid=? AND cid=? AND status='retry' ORDER BY day LIMIT 1",ids[:2]).fetchone()
                if retry:ids=(*ids[:2],retry[0])
                if not totals and not retry:
                    continue
                print('SEND' if live else 'PREVIEW','uid / cycle / date / items',*ids,totals)
                if not live:
                    continue
                with c:
                    changed=c.execute("INSERT OR IGNORE INTO sent VALUES(?,?,?,'reserved')",ids).rowcount
                    if retry:changed=c.execute("UPDATE sent SET status='reserved' WHERE uid=? AND cid=? AND day=? AND status='retry'",ids).rowcount
                if not changed:
                    print('Already reserved or sent')
                    continue
                try:
                    deliver(person['email'],f'{level} 期限・差戻し・確認依頼などの対象が {totals} 項目あります。\n院内システムでご確認ください。\n{base}/?c={cid}\n')
                    status='sent'
                except Exception as e:
                    errors+=1
                    status='uncertain'
                    print('Check SMTP before retry:',type(e).__name__)
                with c:
                    if status=='sent' and level:c.execute("INSERT INTO logs(at,actor,event) VALUES(?,'scheduler',?)",(a.stamp(),'期中 '+str(ids[:2])+level))
                    c.execute("UPDATE sent SET status=? WHERE uid=? AND cid=? AND day=?",(status,*ids))
                    c.execute("INSERT INTO logs(at,actor,event) VALUES(?,?,?)",(a.stamp(),'scheduler',f'通知 uid={ids[0]} 受審 #{cid} {status}'))
    return int(errors>0)

