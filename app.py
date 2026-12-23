# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 MONOU (https://monou.jp)
"""MedEval Manager: hospital accreditation preparation and improvement tracking."""
import suite,control,sheets
import integrity
import operations
import features
import workflow
import csv
import datetime as dt
import getpass
import hashlib
import hmac
import io
import tempfile
import os
from pathlib import Path
import secrets
import sqlite3
import sys
import time
import threading
from urllib.parse import urlsplit, quote

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'vendor'))
from bottle import BaseRequest, Bottle, HTTPResponse, request as req, response as res, abort
from jinja2 import Environment, FileSystemLoader, StrictUndefined

from contextlib import closing

VERSION = '1.2.0-rc1'
# AGPL-3.0 section 13: users interacting over a network must be offered the source.
# Operators who modify MedEval should point this to their own published source.
SOURCE_URL = os.getenv('MEDEVAL_SOURCE_URL', 'https://github.com/monou-jp/MedEvalManager')
STATIC = ROOT / 'static'

def redirect(url):
    # Relative Location so that Host / X-Forwarded-Host are never reflected.
    out=res.copy(cls=HTTPResponse)
    out.status=303
    out.body=''
    out.set_header('Location',req.environ.get('SCRIPT_NAME','').rstrip('/')+url)
    raise out

# Bound the parser to the same limit as the request gate, including multipart fields.
BaseRequest.MEMFILE_MAX=10*1024**2
app = Bottle()
env = Environment(loader=FileSystemLoader(ROOT/'templates'), autoescape=True, undefined=StrictUndefined)
DATA = Path(os.getenv('MEDEVAL_DATA', Path.home()/'.medeval')).resolve()
PUBLIC = os.getenv('MEDEVAL_PUBLIC_DEMO')=='1'
DEMO = PUBLIC
_direct_root=None
_direct_keys={}
# Hosted demo (deploy/index.py): writable fictitious data, rebuilt on the first
# request of each day (JST). Roles are chosen by URL prefix, no login.
HOSTED=False
_hosted_root=None
_hosted_secret=b''
HOSTED_MAX_BYTES=int(os.getenv('MEDEVAL_DEMO_MAX_MB','30'))*1024*1024
DEMO_ROLES=('admin','nurse','pharmacy','review','mock')
DEMO_ROLE_LABELS={'admin':'事務局','nurse':'看護部','pharmacy':'薬剤部','review':'審査閲覧','mock':'模擬審査'}
DEMO_ROLE_NOTES={'admin':'全体の進捗確認・承認・設定','nurse':'部署担当として入力・提出','pharmacy':'別の部署担当の見え方',
    'review':'審査当日の閲覧専用ID','mock':'模擬審査員の独立採点'}
SECURE = os.getenv('MEDEVAL_HTTPS') == '1'
# Optional Host header allow list (comma separated, e.g. "medeval.example.local").
# Local launches from __main__ restrict this to 127.0.0.1/localhost automatically.
ALLOWED_HOSTS = {h.strip().lower() for h in os.getenv('MEDEVAL_ALLOWED_HOSTS','').split(',') if h.strip()}
PUBLIC_PATHS = ('/style.css','/forms.js','/favicon.svg','/favicon.ico','/robots.txt')
COOKIE = 'medeval_sid'
JST = dt.timezone(dt.timedelta(hours=9))
STATES = ['未着手', '作業中', '確認待ち', '差戻し', '完了']
GRADES = ['', 'S', 'A', 'B', 'C', '対象外']
HEADER = ['番号','項目名','主担当','副担当','提出期限','前回評価']
FIELDS = ['code','title','dept','sub','due','prev']
SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT UNIQUE, dept TEXT,
 admin INTEGER, pw TEXT, active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, uid INTEGER, csrf TEXT, expires INTEGER);
CREATE TABLE IF NOT EXISTS failures(name TEXT, at INTEGER);
CREATE TABLE IF NOT EXISTS cycles(id INTEGER PRIMARY KEY, title TEXT UNIQUE, kind TEXT, version TEXT, visit TEXT);
CREATE TABLE IF NOT EXISTS items(id INTEGER PRIMARY KEY, cid INTEGER REFERENCES cycles,
 code TEXT,title TEXT,dept TEXT,sub TEXT,due TEXT,prev TEXT,grade TEXT DEFAULT '',
 result TEXT DEFAULT '',state INTEGER DEFAULT 0,reason TEXT DEFAULT '',qa TEXT DEFAULT '',
 rev INTEGER DEFAULT 0, UNIQUE(cid,code));
CREATE TABLE IF NOT EXISTS docs(id INTEGER PRIMARY KEY,iid INTEGER REFERENCES items,
 title TEXT,url TEXT,filename TEXT,body BLOB,removed INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS actions(id INTEGER PRIMARY KEY,iid INTEGER REFERENCES items,
 category TEXT,note TEXT,owner TEXT,due TEXT,report TEXT DEFAULT '',verified INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS logs(id INTEGER PRIMARY KEY,at TEXT,actor TEXT,iid INTEGER,event TEXT);
CREATE TABLE IF NOT EXISTS notices(id INTEGER PRIMARY KEY,iid INTEGER REFERENCES items,
 message TEXT,at TEXT,seen INTEGER DEFAULT 0);
"""
def now():
    return dt.datetime.now(JST)

def connect():
    if PUBLIC:
        # No public request can reach a hospital database.
        c=sqlite3.connect(':memory:')
        c.row_factory=sqlite3.Row
        c.executescript(SCHEMA)
        features.migrate(c)
        c.execute("INSERT INTO users(name,dept,admin,pw) VALUES('admin','事務局',1,'')")
        features.populate(c,now().date())
        c.commit()
    else:
        c = sqlite3.connect(DATA/'medeval.db', timeout=10)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    return c

def password(p, salt=None):
    salt = salt or secrets.token_hex(16)
    return salt + ':' + hashlib.pbkdf2_hmac('sha256',p.encode(),salt.encode(),600000).hex()

def initialize(p):
    DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(connect()) as c, c:
        c.executescript(SCHEMA)
        features.migrate(c)
        c.execute("INSERT INTO users(name,dept,admin,pw) VALUES('admin','事務局',1,?)",(password(p),))

def db():
    return req.environ['med.db']

def run(sql,*params):
    return db().execute(sql,params)

def one(sql,*params):
    return run(sql,*params).fetchone()

def user():
    return req.environ.get('med.user')

def stamp():
    return now().strftime('%Y-%m-%d %H:%M')

def log(event,iid=None):
    run('INSERT INTO logs(at,actor,iid,event) VALUES(?,?,?,?)',stamp(),user()['name'],iid,event)

def check(ok,msg='入力内容を確認してください',status=400):
    if not ok:
        abort(status,msg)

def admin():
    check(user()['admin'],'事務局専用です',403)

def field(k,required=False,size=200):
    v=req.forms.getunicode(k,'').strip()
    check((v or not required) and len(v)<=size and '\0' not in v)
    return v

def date(v):
    if v:
        try:
            check(dt.date.fromisoformat(v).isoformat()==v)
        except ValueError:
            abort(400,'日付は YYYY-MM-DD で指定してください')
    return v

def render(template_name,**data):
    return env.get_template(template_name+'.html').render(version=VERSION,source_url=SOURCE_URL,direct=bool(req.environ.get('med.direct')),hosted=HOSTED,demo_root=req.environ.get('med.demo_root',''),role=req.environ.get('med.direct'),roles=DEMO_ROLE_LABELS,role_notes=DEMO_ROLE_NOTES,u=user(),demo=DEMO,public=PUBLIC,base=req.environ.get('SCRIPT_NAME','').rstrip('/'),today=now().date().isoformat(),
        states=STATES,grades=GRADES,fields=FIELDS,header=HEADER,**data)

@app.hook('before_request')
def before():
    if req.path in PUBLIC_PATHS:
        return
    if PUBLIC:
        check(req.method in ('GET','HEAD'),'公開デモは閲覧専用です',403)
        req.environ['med.user']=dict(id=1,name='公開デモ',dept='事務局',admin=1,csrf='',viewer=None)
        if req.path=='/login':
            redirect('/')
        return
    if (req.method=='POST' and req.path not in ('/login','/api/v1/evidence') and
            not req.environ.get('med.direct') and not req.get_cookie(COOKIE)):
        # Do not parse bodies or take the write lock for requests without a session.
        redirect('/login')
    if DEMO and req.method=='POST' and req.path=='/settings':
        check(req.content_length<=1024*1024,'入力が大きすぎます',413)
    if req.method=='POST':
        check(0<=req.content_length<=10*1024*1024,'送信サイズは合計10MBまでです',413)
        if HOSTED:
            # Anyone can write to the hosted demo: never store visitors' files.
            check(not any(getattr(v,'filename','') for k,v in req.files.allitems() if k!='csv'),
                  '公開デモではファイルを添付できません。院内リンク（例 https://example.org/manual）で試してください。',403)
            check((DATA/'medeval.db').stat().st_size<=HOSTED_MAX_BYTES,
                  '本日の公開デモの書き込み量が上限に達しました。翌日（日本時間）に初期状態へ戻ります。',503)
        if req.path=='/api/v1/evidence':
            check(req.content_length<=16384,'Payload too large',413)
            _ = req.body
            db().execute('BEGIN IMMEDIATE')
            return
        _ = req.forms
        db().execute('BEGIN IMMEDIATE')
    token=hashlib.sha256(req.get_cookie(COOKIE,'').encode()).hexdigest()
    req.environ['med.token']=token
    u=one('SELECT u.id,name,dept,admin,csrf,(SELECT cid FROM viewers WHERE uid=u.id) viewer FROM users u JOIN sessions s ON s.uid=u.id WHERE active=1 AND token=? AND expires>?',token,time.time())
    if u:u=control.session(sys.modules[__name__],u,token)
    role=req.environ.get('med.direct')
    if role and DEMO and _direct_root and _within(DATA,_direct_root):
        if req.path=='/login':redirect('/')
        u=one('SELECT u.id,name,dept,admin,? csrf,(SELECT cid FROM viewers WHERE uid=u.id) viewer FROM users u WHERE name=? AND active=1',_direct_keys[role],role)
        check(u,'このデモ利用者は停止中です。事務局画面へ戻ってください。',403)
    if u and u['viewer']:
        expired=one('SELECT uid FROM expiry WHERE uid=? AND until_day<?',u['id'],now().date().isoformat())
        if expired:
            u=None
    req.environ['med.user']=u
    if req.path=='/login':
        return
    if not u:
        redirect('/login')
    panel=one('SELECT uid FROM panel WHERE uid=?',u['id'])
    if panel and req.path not in ('/panel','/logout'):
        if req.path=='/':redirect('/panel')
        abort(403,'模擬審査専用です')
    if u['viewer'] and req.path!='/logout':
        if req.path=='/':
            redirect('/review/'+str(u['viewer']))
        check(req.method in ('GET','HEAD') and (req.path=='/review/'+str(u['viewer']) or req.path.startswith('/doc/')),'当日閲覧専用です',403)
    if req.path not in ('/logout','/account') and one('SELECT uid FROM people_changes WHERE uid=? AND rotation=1',u['id']):
        redirect('/account')
    if req.method=='POST':
        check(secrets.compare_digest(field('csrf').encode(),u['csrf'].encode()),'画面を開き直してください',403)

_demo_lock = threading.RLock()
_demo_until = 0

def enable_hosted_demo(root):
    """Turn this process into the hosted demo. root holds only demo data."""
    global DEMO,HOSTED,COOKIE,_hosted_root,_direct_root,_hosted_secret
    root=Path(root).resolve()
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    try:
        os.chmod(str(root),0o700)
    except OSError:
        pass
    guard=root/'.htaccess'
    if not guard.exists():
        # Rental servers may place the folder under the web root.
        guard.write_text('<IfModule mod_authz_core.c>\nRequire all denied\n</IfModule>\n'
                         '<IfModule !mod_authz_core.c>\nDeny from all\n</IfModule>\n')
    key=root/'demo.key'
    if not key.exists():
        fd=os.open(str(key),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'w') as out:
            out.write(secrets.token_hex(32))
    _hosted_secret=key.read_text().strip().encode()
    DEMO=HOSTED=True
    COOKIE='medeval_demo'
    _hosted_root=_direct_root=root
    _hosted_prepare()

def _hosted_prepare():
    """Use today's demo database, building it on the first request of the day."""
    global DATA,_direct_keys
    import shutil
    today=now().date()
    tag=today.strftime('%Y%m%d')
    target=_hosted_root/('day-'+tag)
    if not (target/'medeval.db').is_file():
        work=Path(tempfile.mkdtemp(prefix='build-',dir=str(_hosted_root)))
        try:
            DATA=work
            initialize('demo-local-only')
            with closing(connect()) as c, c:
                features.populate(c,today)
            try:
                os.rename(str(work),str(target))
            except OSError:
                # Another process built it first; use theirs.
                if not (target/'medeval.db').is_file():
                    raise
        finally:
            shutil.rmtree(str(work),ignore_errors=True)
        for old in _hosted_root.iterdir():
            stale=old.name.startswith('day-') and old.name!=target.name
            stale=stale or (old.name.startswith('build-') and time.time()-old.stat().st_mtime>3600)
            if old.is_dir() and stale:
                shutil.rmtree(str(old),ignore_errors=True)
    DATA=target
    _direct_keys={r:hmac.new(_hosted_secret,(tag+r).encode(),'sha256').hexdigest() for r in DEMO_ROLES}

def _within(path,root):
    # Path.is_relative_to needs Python 3.9; keep 3.7 compatible for CGI hosts.
    # Resolve both sides: Windows may give 8.3 short names (RUNNER~1) for one of them.
    path=Path(path).resolve()
    root=Path(root).resolve()
    return path==root or root in path.parents

def cookie_path():
    # Scope cookies to the application (e.g. /med/index.cgi) so other programs on a
    # shared domain never receive them.
    return req.environ.get('SCRIPT_NAME','').rstrip('/') or '/'

def host_allowed(environ):
    if not ALLOWED_HOSTS:
        return True
    host=(environ.get('HTTP_HOST') or '').strip().lower()
    for suffix in (':80',':443'):
        if host.endswith(suffix) and host[:-len(suffix)] in ALLOWED_HOSTS:
            return True
    return host in ALLOWED_HOSTS

def application(environ,start_response):
    if not host_allowed(environ):
        # Blocks DNS rebinding against local launches and unexpected virtual hosts.
        start_response('400 Bad Request',[('Content-Type','text/plain; charset=utf-8'),('Cache-Control','no-store')])
        return [b'Host not allowed. Set MEDEVAL_ALLOWED_HOSTS.']
    if not DEMO or PUBLIC:
        return dispatch(environ,start_response)
    # Only the temporary --demo store may be reset. Never touch MEDEVAL_DATA.
    global _demo_until
    with _demo_lock:
        if HOSTED:
            _hosted_prepare()
        elif _demo_until and time.monotonic()>=_demo_until:
            global DATA
            DATA=Path(tmp.name)/secrets.token_hex(16)
            initialize('demo-local-only')
            with closing(connect()) as c,c:
                features.populate(c,now().date())
            _demo_until=time.monotonic()+demo_minutes*60
        if _direct_root and _within(DATA,_direct_root):
            # Isolated local fixture only. Each tab has its own role in the URL.
            path=environ.get('PATH_INFO','') or '/'
            script=environ.get('SCRIPT_NAME','').rstrip('/')
            prefix,_,tail=path.lstrip('/').partition('/')
            if prefix in DEMO_ROLES+(() if HOSTED else ('manual',)) and path.startswith('/'+prefix+'/'):
                environ['med.demo_root']=script
                environ['SCRIPT_NAME']=script+'/'+prefix
                environ['PATH_INFO']='/'+tail
                if prefix!='manual':environ['med.direct']=prefix
            elif path in ('/','/login') or (path.lstrip('/') in DEMO_ROLES):
                start_response('303 See Other',[('Location',script+'/'+(path.strip('/') if path.strip('/') in DEMO_ROLES else 'admin')+'/'),('Cache-Control','no-store')])
                return [b'']
            else:
                start_response('404 Not Found',[('Content-Type','text/plain')])
                return [b'Not found']
        return dispatch(environ,start_response)

def dispatch(environ,start_response):
    if not PUBLIC and not (DATA/'medeval.db').is_file():
        start_response('503 Service Unavailable',[('Content-Type','text/plain')])
        return [b'Run app.py to initialize MedEval first.']
    c=connect()
    try:
        features.migrate(c)
    except Exception:
        c.close()
        raise
    environ['med.db']=c
    def respond(status,headers,exc_info=None):
        if int(status[:3])<400:
            c.commit()
        else:
            c.rollback()
        headers.extend([('Cache-Control','no-store'),('X-Content-Type-Options','nosniff'),
          ('Referrer-Policy','no-referrer'),('X-Frame-Options','DENY'),('Content-Security-Policy',
           "default-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")])
        if SECURE:
            headers.append(('Strict-Transport-Security','max-age=31536000'))
        if HOSTED or PUBLIC:
            headers.append(('X-Robots-Tag','noindex, nofollow'))
        return start_response(status,headers,exc_info)
    try:
        return app(environ,respond)
    finally:
        c.close()

@app.error(400)
@app.error(403)
@app.error(404)
@app.error(405)
@app.error(409)
@app.error(413)
@app.error(500)
@app.error(503)
def issue(e):
    base=req.environ.get('SCRIPT_NAME','').rstrip('/')
    back=''
    try:
        ref=urlsplit(req.headers.get('Referer',''))
        if ref.netloc and ref.netloc==req.headers.get('Host') and ref.path.startswith(base+'/') and not ref.path.startswith('//'):
            back=ref.path+('?'+ref.query if ref.query else '')
    except ValueError:
        pass
    return env.get_template('error.html').render(base=base,back=back if back not in (base+'/','/login') else '',code=e.status_code,msg=e.body if e.status_code!=500 else '処理できませんでした。変更は保存されていません。')

@app.get('/forms.js')
def forms_js():
    res.content_type='application/javascript; charset=utf-8'
    return (STATIC/'forms.js').read_text('utf8')

@app.get('/style.css')
def css():
    res.content_type='text/css; charset=utf-8'
    return (STATIC/'style.css').read_text('utf8')

@app.get('/favicon.svg')
def favicon():
    res.content_type='image/svg+xml'
    return (STATIC/'favicon.svg').read_text('utf8')

@app.get('/favicon.ico')
def favicon_legacy():
    # Browsers request this automatically. Answering here keeps the request from
    # being redirected to /login, which used to replace the login nonce (403 on sign-in).
    res.status=204
    return ''

@app.get('/robots.txt')
def robots():
    res.content_type='text/plain; charset=utf-8'
    return 'User-agent: *\nDisallow: /\n'

@app.route('/login',method=['GET','POST'])
def login():
    key='medeval_demo_login' if DEMO else 'med_nonce'
    nonce=req.get_cookie(key,'')
    well_formed=len(nonce)==48 and all(ch in '0123456789abcdef' for ch in nonce)
    sso_name=req.environ.get('REMOTE_USER','') if SECURE and os.getenv('MEDEVAL_SSO')=='1' and not DEMO else ''
    def form(error=None):
        # Reuse a well formed nonce so that other tabs, prefetches or automatic
        # requests do not invalidate a login form that is already open.
        value=nonce if well_formed else secrets.token_hex(24)
        res.set_cookie(key,value,path=cookie_path(),httponly=True,samesite='Strict',secure=SECURE and not DEMO)
        extra={} if error is None else {'error':error}
        return render('login',nonce=value,sso=sso_name,**extra)
    if req.method=='GET':
        return form()
    if not well_formed or not secrets.compare_digest(nonce.encode(),field('nonce').encode()):
        res.status=403
        return form('ログイン画面の有効期限が切れたか、Cookie が無効です。もう一度ログインしてください。'
                    +('繰り返す場合は 127.0.0.1 の Cookie 設定を確認してください。' if DEMO else ''))
    name=field('name',True,50)
    t=int(time.time())
    run('DELETE FROM failures WHERE at<?',t-300)
    run('DELETE FROM sessions WHERE expires<=?',t)
    if one('SELECT count(*) FROM failures WHERE name=?',name)[0]>=8:
        return form('5分ほど待ってからお試しください。')
    account=one('SELECT * FROM users WHERE name=? AND active=1',name)
    pw=req.forms.getunicode('pw','')[:1024]
    hashed=password(pw,account['pw'].split(':')[0] if account else None)
    if not account or not (control.sso(sys.modules[__name__],name) or secrets.compare_digest(hashed,account['pw'])) or not control.verify(sys.modules[__name__],account['id'],t):
        run('INSERT INTO failures VALUES(?,?)',name,t)
        return form('利用者名またはパスワードが違います。認証コードも確認してください。')
    if one('SELECT uid FROM expiry WHERE uid=? AND until_day<?',account['id'],now().date().isoformat()):
        return form('閲覧期限が終了しました。')
    req.environ['med.user']=account
    run('DELETE FROM failures WHERE name=?',name)
    run('DELETE FROM sessions WHERE token=?',req.environ['med.token'])
    raw=secrets.token_hex(32)
    run('INSERT INTO sessions VALUES(?,?,?,?)',hashlib.sha256(raw.encode()).hexdigest(),account['id'],secrets.token_hex(24),t+28800)
    run('INSERT INTO idle5 VALUES(?,?)',hashlib.sha256(raw.encode()).hexdigest(),t)
    res.set_cookie(COOKIE,raw,path=cookie_path(),httponly=True,samesite='Lax',secure=SECURE and not DEMO)
    log('ログイン')
    redirect('/')

@app.post('/logout')
def logout():
    a_user=user()
    if a_user:
        log('ログアウト')
    run('DELETE FROM sessions WHERE token=?',req.environ['med.token'])
    res.delete_cookie(COOKIE,path=cookie_path())
    redirect('/login')

@app.route('/settings',method=['GET','POST'])
def settings():
    admin()
    if req.method=='POST':
        op=field('op')
        if op=='user':
            pw=req.forms.getunicode('pw','')
            check(12<=len(pw)<=256,'パスワードは12〜256文字です')
            name=field('name',True,50)
            check(not one('SELECT id FROM users WHERE name=?',name),'登録済みです')
            uid=run('INSERT INTO users(name,dept,admin,pw) VALUES(?,?,?,?)',name,field('dept',True),int(field('admin')=='1'),password(pw)).lastrowid
            if field('rotate') and not DEMO:
                run('INSERT INTO people_changes VALUES(?,1)',uid)
            log('利用者登録 '+name)
        elif op=='toggle':
            target=one('SELECT * FROM users WHERE id=?',field('uid'))
            check(target and target['id']!=user()['id'])
            if target['active']:
                check(not one('SELECT 1 FROM routes WHERE (first_uid=? OR final_uid=?) AND cid NOT IN (SELECT cid FROM closed)',target['id'],target['id']),'先に承認者を変更してください',409)
            else:
                check(not one('SELECT uid FROM viewers JOIN closed USING(cid) WHERE uid=?',target['id']),'締め済みです',409)
            run('UPDATE users SET active=1-active WHERE id=?',target['id'])
            run('DELETE FROM sessions WHERE uid=?',target['id'])
            log(('利用停止 ' if target['active'] else '利用再開 ')+target['name'])
        elif op=='cycle':
            title=field('title',True)
            check(not one('SELECT id FROM cycles WHERE title=?',title),'同じ受審名があります')
            source=field('source')
            check(not source or (source.isascii() and source.isdigit() and one('SELECT id FROM cycles WHERE id=?',source)),'引き継ぎ元の受審を確認してください')
            cid=run('INSERT INTO cycles(title,kind,version,visit) VALUES(?,?,?,?)',title,field('kind',True),field('version',True),date(field('visit'))).lastrowid
            if field('source'):
                run("""INSERT INTO items(cid,code,title,dept,sub,due,prev)
                    SELECT ?,code,title,dept,sub,'',result FROM items WHERE cid=? AND id NOT IN (SELECT iid FROM item_exclusions) ORDER BY id""",cid,field('source'))
            if field('source'):
                suite.carry(sys.modules[__name__],cid,field('source'))
                workflow.copy_cycle(sys.modules[__name__],field('source'),cid,field('carry')=='1')
            log('受審登録 '+title)
            if field('source'):
                run('''INSERT INTO requirements(iid,label)
                       SELECT n.id,r.label FROM requirements r JOIN items o ON o.id=r.iid
                       JOIN items n ON n.code=o.code AND n.cid=? WHERE o.cid=?''',cid,field('source'))
            redirect('/?c='+str(cid))
        else:
            abort(400)
        redirect('/settings')
    return settings_page()

def setup_status():
    """Setup progress and department-name mismatches for the coordinator."""
    item_depts=set()
    for (d,) in run("SELECT dept FROM items UNION SELECT sub FROM items UNION SELECT dept FROM teams"):
        if d:
            item_depts.add(d)
    staff=run('''SELECT name,dept FROM users u WHERE active=1 AND admin=0
        AND id NOT IN (SELECT uid FROM viewers) AND id NOT IN (SELECT uid FROM panel) ORDER BY name''').fetchall()
    login_depts={s['dept'] for s in staff}
    return dict(nitems=one('SELECT count(*) FROM items')[0],staff=len(staff),
        viewers=one('SELECT count(*) FROM viewers v JOIN users u ON u.id=v.uid WHERE u.active=1')[0],
        depts=sorted(item_depts),missing=sorted(item_depts-login_depts),
        stray=[s for s in staff if s['dept'] not in item_depts])

def settings_page(**extra):
    return render('settings',setup=setup_status(),policies=dict(run('SELECT cid,mode FROM policy')),cycles=run('SELECT * FROM cycles ORDER BY id DESC').fetchall(),
      users=run('''SELECT u.id,name,dept,admin,active,email,v.cid viewer,(SELECT until_day FROM expiry WHERE uid=u.id) until_day,
        EXISTS(SELECT 1 FROM otp5 WHERE uid=u.id) otp,EXISTS(SELECT 1 FROM panel WHERE uid=u.id) panel,
        EXISTS(SELECT 1 FROM people_changes WHERE uid=u.id AND rotation=1) rotation
        FROM users u LEFT JOIN contacts m ON m.uid=u.id LEFT JOIN viewers v ON v.uid=u.id''').fetchall(),
      logs=run('SELECT * FROM logs ORDER BY id DESC LIMIT 30').fetchall(),**extra)

def allowed(row):
    if user()['viewer']:
        return row['cid']==user()['viewer'] and row['state']==4
    return user()['admin'] or user()['dept'] in (row['dept'],row['sub']) or bool(one(
        'SELECT iid FROM teams WHERE iid=? AND dept=?',row['id'],user()['dept']))

BLOCKED={'self':'自己評価（S〜C または対象外）と評価理由を入力してください。',
    'docs':'根拠資料を1件以上登録してください。',
    'needs':'必要資料チェックリストの「未対応」に、登録した資料を対応付けてください。'}

def submit_blocker(i,grade,reason):
    """Why an item cannot be submitted yet ('' when it can)."""
    if not (grade and reason):
        return 'self'
    if grade!='対象外' and not one('SELECT id FROM docs WHERE iid=? AND removed=0',i):
        return 'docs'
    if grade!='対象外' and features.pending(db(),i):
        return 'needs'
    return ''

def next_step(r):
    """The next thing a department has to do on a list row ('' when nothing)."""
    step=''
    if r['state']==3:
        step='差戻し　理由を確認して再提出'
    elif r['state'] in (0,1):
        step=('根拠資料を登録' if r['grade']!='対象外' and not r['evidence'] else
              '必要資料を対応付け' if r['missing'] else
              '自己評価を入力' if not (r['grade'] and r['reason']) else '事務局に提出')
    elif r['unreported']:
        step='改善報告を入力'
    if r['alerts']:
        step='督促を確認'+('・'+step if step else '')
    return step

def valid(vals):
    code,title,dept,sub,due,prev=vals
    check(code and title and dept and all(len(v)<=200 and '\0' not in v for v in vals) and prev in GRADES and dept!=sub,'番号・項目名・担当・前回評価を確認してください')
    date(due)

@app.post('/cycle/<cid:int>/add')
def add(cid):
    admin()
    check(one('SELECT id FROM cycles WHERE id=?',cid))
    operations.editable(sys.modules[__name__],cid)
    upload=req.files.get('csv')
    if upload and upload.raw_filename.lower().endswith('.xlsx'):
        raw=upload.file.read()
        control.scan(sys.modules[__name__],raw)
        try:book=sheets.read(raw)
        except Exception:abort(400,'Excel形式を確認してください')
        check(book and book[0]==HEADER,'見出しが違います')
        rows=book[1:]
    elif upload:
        raw=upload.file.read()
        control.scan(sys.modules[__name__],raw)
        try:
            reader=csv.reader(io.StringIO(raw.decode('utf-8-sig')),strict=True)
            check(next(reader,None)==HEADER,'CSV見出しが違います。ひな形を利用してください')
            rows=[[v.strip() for v in row] for row in reader if row]
        except (UnicodeError,csv.Error):
            abort(400,'UTF-8のCSVを指定してください')
    else:
        rows=[[field(k) for k in FIELDS]]
    check(1<=len(rows)<=2000,'一度に1〜2000項目を登録できます')
    seen=set()
    for n,vals in enumerate(rows,2):
        check(len(vals)==6,f'{n}行目の列数が違います')
        valid(vals)
        check(vals[0] not in seen and not one('SELECT id FROM items WHERE cid=? AND code=?',cid,vals[0]),f'番号重複 {vals[0]}。全件取り消しました',409)
        seen.add(vals[0])
    if upload and field('preview')=='1':
        return render('preview',c=one('SELECT * FROM cycles WHERE id=?',cid),rows=rows)
    for vals in rows:
        run('INSERT INTO items(cid,code,title,dept,sub,due,prev) VALUES(?,?,?,?,?,?,?)',cid,*vals)
    log(f'受審 #{cid} に{len(rows)}件登録')
    redirect('/?c='+str(cid))

def export(name,rows):
    out=io.StringIO(newline='')
    w=csv.writer(out)
    for row in rows:
        w.writerow([("'"+str(x) if str(x).lstrip().startswith(('=','+','-','@')) else x) for x in row])
    res.content_type='text/csv; charset=utf-8'
    res.set_header('Content-Disposition','attachment; filename='+name+'.csv')
    return out.getvalue().encode('utf-8-sig')

@app.get('/template.csv')
def sample():
    return export('template',[HEADER,['EX-01','文書改訂の確認','総務課','看護部','','B']])

@app.get('/')
def home():
    cycles=run('SELECT * FROM cycles ORDER BY id DESC').fetchall()
    if not cycles:
        if user()['admin']:
            redirect('/settings')
        return render('message',title='受審の登録待ち',msg='事務局が受審を登録するまでお待ちください。')
    from urllib.parse import parse_qsl
    q=dict(parse_qsl(req.query_string,keep_blank_values=True))
    cycle=next((c for c in cycles if str(c['id'])==q.get('c')),cycles[0])
    allrows=operations.active_rows(sys.modules[__name__],cycle['id'])
    today=now().date().isoformat()
    stats={}
    rows=[]
    for r in allrows:
        r['owner']=dict(uid=r['owner_id'],name=r['owner_name'],active=r['owner_active']) if r['owner_id'] else None
        r['mine']=r['owner_id']==user()['id']
        r['late']=bool((r['due'] and r['due']<today and r['state']!=4) or (r['nextdate'] and r['nextdate']<today))
        a=stats.setdefault(r['dept'],[0,0])
        a[0]+=1
        a[1]+=int(r['state']==4)
        if q.get('dept') and q['dept']!=r['dept']: continue
        if q.get('state') and q['state']!=str(r['state']): continue
        if q.get('flag') in ('late','pending','alerts','missing','mine') and not r[q['flag']]: continue
        if q.get('key','').lower() not in (' '.join(r[k] for k in ('code','title','dept','sub','reason','qa','teams'))+' '+(r['owner_name'] or '')).lower(): continue
        rows.append(r)
    if q.get('csv'):
        return export('medeval',[HEADER+['協力部署','担当者','自己評価','審査結果','進捗','根拠資料数','未解決','自己評価理由','想定問答']]+
            [[r[k] for k in FIELDS]+[r['teams'],r['owner']['name'] if r['owner'] else '',r['grade'],r['result'],STATES[r['state']],r['evidence'],r['pending'],r['reason'],r['qa']] for r in rows])
    todo=None
    if user()['admin'] and not PUBLIC and not operations.locked(sys.modules[__name__],cycle['id']):
        todo=[]
        for r in allrows:
            step=('提出内容を確認（確認完了・差戻し）' if r['state']==2 else '')
            if r['reported']:
                step=(step+'・' if step else '')+'改善報告の効果を確認'
            if step:
                todo.append(dict(r,step=step,role=r['dept']))
        todo.sort(key=lambda r:(r['state']!=2,r['due'] or '9999',r['code']))
    elif not user()['admin'] and not user()['viewer'] and not operations.locked(sys.modules[__name__],cycle['id']):
        todo=[]
        for r in allrows:
            step=next_step(r)
            if step:
                role='主担当' if r['dept']==user()['dept'] else '副担当' if r['sub']==user()['dept'] else '協力部署'
                todo.append(dict(r,step=step,role=role))
        todo.sort(key=lambda r:(r['state']!=3,not r['late'],not r['alerts'],r['due'] or '9999',r['code']))
    from urllib.parse import urlencode
    page=int(q['page']) if q.get('page','').isascii() and q.get('page','').isdigit() and len(q['page'])<8 else 1
    per=80
    pages=max(1,(len(rows)+per-1)//per)
    page=min(max(page,1),pages)
    path=urlencode({k:v for k,v in q.items() if k in ('key','dept','state','flag')})
    return render('home',todo=todo,closed=operations.locked(sys.modules[__name__],cycle['id']),path=path,page=page,pages=pages,matched=len(rows),cycles=cycles,c=cycle,rows=rows[(page-1)*per:page*per],stats=stats,q=q,total=len(allrows),
        done=sum(x['state']==4 for x in allrows),waiting=sum(x['state']==2 for x in allrows),
        late=sum(x['late'] for x in allrows),pending=sum(x['pending'] for x in allrows),
        alerts=sum(x['alerts'] for x in allrows))

def item(i):
    r=one('SELECT * FROM items WHERE id=?',i)
    check(r and not one('SELECT iid FROM item_exclusions WHERE iid=?',i) and allowed(r),'担当外または存在しない項目です',403)
    if req.method=='POST':
        operations.editable(sys.modules[__name__],r['cid'])
    return r

@app.get('/doc/<d:int>')
def download(d):
    doc=one('SELECT * FROM docs WHERE id=? AND removed=0',d)
    check(doc and doc['body'] is not None)
    item(doc['iid'])
    check(not user()['viewer'] or one('SELECT did FROM released WHERE did=?',d),'審査提示対象外です',403)
    log('資料取得 '+doc['title'],doc['iid'])
    res.content_type='application/octet-stream'
    res.set_header('Content-Disposition',"attachment; filename*=UTF-8''"+quote(doc['filename'],safe=''))
    return bytes(doc['body'])

@app.get('/item/<i:int>')
def detail(i):
    r=item(i)
    last_return=one("SELECT event FROM logs WHERE iid=? AND event LIKE '差戻し・再開%' ORDER BY id DESC LIMIT 1",i)
    steps=dict(docs=one('SELECT count(*) FROM docs WHERE iid=? AND removed=0',i)[0],needs=features.pending(db(),i),
        grade=r['grade'],self=bool(r['grade'] and r['reason']))
    return render('item',steps=steps,blocked=BLOCKED.get(req.query.get('blocked','')),closed=operations.locked(sys.modules[__name__],r['cid']),
        route=operations.route(sys.modules[__name__],r),
        history=run('SELECT * FROM revisions WHERE iid=? ORDER BY rev DESC',i).fetchall(),
        wf=workflow.details(sys.modules[__name__],r),needs=run('SELECT * FROM requirements WHERE iid=? ORDER BY id',i).fetchall(),
        start=one("SELECT start FROM planning WHERE iid=?",i),last_return=last_return,r=dict(r),c=one('SELECT * FROM cycles WHERE id=?',r['cid']),
        docs=run('SELECT id,title,url,filename FROM docs WHERE iid=? AND removed=0',i).fetchall(),
        actions=run('SELECT actions.*,origin FROM actions LEFT JOIN carried ON actions.id=aid WHERE iid=? ORDER BY verified,due',i).fetchall(),
        logs=run('SELECT * FROM logs WHERE iid=? ORDER BY id DESC',i).fetchall(),
        notices=run('SELECT * FROM notices WHERE iid=? AND seen=0',i).fetchall())

@app.post('/item/<i:int>')
def update(i):
    r=item(i)
    check(str(r['rev'])==field('rev'),'他の更新があります。項目を開き直してください',409)
    op=field('op',True)
    state=r['state']
    blocked=''
    if op in ('approve','return','meta','notice','verify','result','reopen'):
        admin()
    if op in ('save','submit','doc','remove','meta'):
        check(state in (0,1,3),'先に差戻しまたは再開してください',409)
        state=1
    if op=='meta':
        vals=[field(k) for k in FIELDS]
        valid(vals)
        start=one('SELECT start FROM planning WHERE iid=?',i)
        check(not start or not vals[4] or start[0]<=vals[4],'開始日を先に変更してください')
        check(not one('SELECT id FROM items WHERE cid=? AND code=? AND id<>?',r['cid'],vals[0],i),'番号重複')
        run('UPDATE items SET code=?,title=?,dept=?,sub=?,due=?,prev=? WHERE id=?',*vals,i)
        run('DELETE FROM teams WHERE iid=? AND dept IN (?,?)',i,vals[2],vals[3])
        run('DELETE FROM owners WHERE iid=? AND uid NOT IN (SELECT id FROM users WHERE dept IN (?,?) OR dept IN (SELECT dept FROM teams WHERE iid=?))',i,vals[2],vals[3],i)
        event='項目情報変更 '+ ' / '.join(vals)
    elif op in ('save','submit'):
        grade=field('grade')
        check(grade in GRADES)
        reason=field('reason',False,8000)
        if op=='submit':
            # Keep what was typed: an incomplete submission is saved as a draft
            # and the item page explains what is still missing.
            blocked=submit_blocker(i,grade,reason)
            if blocked:
                op='save'
        if op=='submit':
            route=operations.route(sys.modules[__name__],r)
            if route and workflow.mode(sys.modules[__name__],r['cid'])>=2:
                check(user()['id'] not in (route['first_uid'],route['final_uid']),'指定承認者は提出できません。別の担当者が提出してください',409)
            run('INSERT OR REPLACE INTO signoff(iid,submitted) VALUES(?,?)',i,user()['id'])
            state=2
        run('UPDATE items SET grade=?,reason=?,qa=? WHERE id=?',grade,reason,field('qa',False,8000),i)
        event=('提出 ' if state==2 else '下書き保存 ')+grade
    elif op=='doc':
        title=field('title',True)
        url=field('url',False,2000)
        f=req.files.get('file')
        check(bool(url)!=bool(f),'リンクまたはファイルの片方を指定してください')
        body=None
        filename=''
        if f:
            filename=f.raw_filename.replace('\\','/').split('/')[-1]
            check(filename.lower().endswith(('.pdf','.xlsx','.docx','.pptx','.png','.jpg','.jpeg','.txt','.csv')),'非対応の拡張子です')
            body=f.file.read()
            check(body and len(body)<=8*1024**2,'ファイルは空でない8MB以下のものを指定してください')
            control.scan(sys.modules[__name__],body)
            check(integrity.admitted(filename,body),'形式と拡張子、文字コード、保護設定を確認してください。マクロ付きファイルは利用できません')
        else:
            try:
                part=urlsplit(url)
                check(part.scheme in ('http','https') and part.hostname and not part.username and '\\' not in url and not any(ch.isspace() for ch in url),'有効なHTTP(S)リンクを指定してください')
            except ValueError:
                abort(400,'URLが不正です')
        run('INSERT INTO docs(iid,title,url,filename,body) VALUES(?,?,?,?,?)',i,title,url,filename,body)
        event='根拠資料登録 '+title
    elif op=='remove':
        check(run('UPDATE docs SET removed=1 WHERE id=? AND iid=? AND removed=0',field('id'),i).rowcount)
        run('UPDATE requirements SET doc=NULL WHERE doc=? AND iid=?',field('id'),i)
        event='資料の紐付け解除 #'+field('id')
    elif op=='approve':
        check(state==2)
        check(not one('SELECT id FROM actions WHERE iid=? AND verified=0',i),'未解決の改善を確認してください')
        operations.check_approver(sys.modules[__name__],r)
        state,event=workflow.approve(sys.modules[__name__],i,r['cid'])
    elif op in ('return','reopen'):
        check(state==(2 if op=='return' else 4))
        state=3
        event='差戻し・再開 '+field('note',True,2000)
    elif op=='result':
        check(field('result') in GRADES)
        run('UPDATE items SET result=? WHERE id=?',field('result'),i)
        event='審査結果登録 '+field('result')
    elif op=='notice':
        message=field('message',True,1000)
        run('INSERT INTO notices(iid,message,at) VALUES(?,?,?)',i,message,stamp())
        event='院内督促 '+message
    elif op=='seen':
        check(run('UPDATE notices SET seen=1 WHERE id=? AND iid=? AND seen=0',field('id'),i).rowcount)
        event='督促確認'
    elif op=='action':
        check(state!=4 or user()['admin'],'完了した項目への指摘の追加は事務局が行います',403)
        note=field('note',True,2000)
        category=field('category',True)
        run('INSERT INTO actions(iid,category,note,owner,due) VALUES(?,?,?,?,?)',i,category,note,field('owner',True),date(field('due',True)))
        if state==4: state=1
        event=category+' 登録 '+note
    elif op=='report':
        report=field('report',True,3000)
        check(run('UPDATE actions SET report=? WHERE id=? AND iid=? AND verified=0',report,field('id'),i).rowcount)
        event='改善報告 #'+field('id')+' '+report
    elif op=='verify':
        check(run("UPDATE actions SET verified=1 WHERE id=? AND iid=? AND verified=0 AND report<>''",field('id'),i).rowcount)
        run('INSERT OR REPLACE INTO followup VALUES(?,?,?,?)',field('id'),field('note',True,1000),user()['name'],stamp())
        event='改善確認 #'+field('id')+' '+field('note',True,1000)
    else:
        abort(400)
    if r['state'] in (2,4) and state not in (2,4):
        workflow.clear(sys.modules[__name__],i)
    if op in ('action','report','verify') and state==2:
        run('UPDATE signoff SET first_uid=NULL WHERE iid=?',i)
    run('UPDATE items SET rev=rev+1,state=? WHERE id=?',state,i)
    if op in ('save','submit','approve','return','reopen'):
        operations.snapshot(sys.modules[__name__],one('SELECT * FROM items WHERE id=?',i))
    log(event,i)
    redirect('/item/'+str(i)+('?blocked='+blocked+'#steps' if blocked else ''))

features.register(sys.modules[__name__])
workflow.register(sys.modules[__name__])
suite.register(sys.modules[__name__])
operations.register(sys.modules[__name__])

USAGE = """MedEval Manager {version}

  python app.py [--open] [--port N] [--host ADDR]   通常版（初回は admin のパスワードを設定）
  python app.py --demo --direct --open              体験版（一時DB・ログイン不要・127.0.0.1のみ）
  python app.py --demo --open                       体験版（一時DB・ログイン画面あり）
  python app.py --public-demo --open                閲覧専用デモ（メモリDB）
  python app.py --backup                            DBのバックアップを作成
  python app.py --reset-password                    利用者のパスワードを再設定
  python app.py --reset-otp                         利用者の二要素認証を解除（認証アプリ紛失時）
  python app.py --remind [--send]                   督促メールの対象を表示（--send で送信）
  python app.py --archive DIR                       操作履歴を JSON Lines で書き出し
  python app.py --version

Data directory: MEDEVAL_DATA (default ~/.medeval). See docs/INSTALL.md.
"""

def _option(name,default=None):
    if name not in sys.argv:
        return default
    at=sys.argv.index(name)
    if at+1>=len(sys.argv) or sys.argv[at+1].startswith('--'):
        sys.exit(name+' requires a value')
    return sys.argv[at+1]

def _local_hosts(port):
    return {f'127.0.0.1:{port}',f'localhost:{port}'}

if __name__=='__main__':
    import tempfile
    import threading
    import webbrowser
    from waitress import serve
    if '--version' in sys.argv:
        print('MedEval Manager',VERSION)
        sys.exit()
    if '--help' in sys.argv or '-h' in sys.argv:
        print(USAGE.format(version=VERSION))
        sys.exit()
    if '--public-demo' in sys.argv:
        PUBLIC=True
        DEMO=True
    if PUBLIC:
        if set(sys.argv[1:])-{'--public-demo','--open'}:
            sys.exit('Public demo cannot run admin commands')
        if not ALLOWED_HOSTS:
            ALLOWED_HOSTS=_local_hosts(8880)
        print('http://127.0.0.1:8880/',flush=True)
        if '--open' in sys.argv:
            threading.Timer(1,webbrowser.open,args=('http://127.0.0.1:8880/',)).start()
        from wsgiref.simple_server import make_server
        with make_server('127.0.0.1',8880,application) as server:
            server.serve_forever()
    DEMO='--demo' in sys.argv
    if DEMO:
        from features import populate
        tmp=tempfile.TemporaryDirectory()
        demo_minutes=max(1,int(os.getenv('MEDEVAL_DEMO_MINUTES','60')))
        _demo_until=time.monotonic()+demo_minutes*60
        DATA=Path(tmp.name)
        if '--direct' in sys.argv:
            _direct_root=DATA.resolve()
            _direct_keys={name:secrets.token_hex(32) for name in DEMO_ROLES}
        COOKIE='medeval_demo'
        initialize('demo-local-only')
        with closing(connect()) as conn, conn:
            populate(conn,now().date())
    elif '--archive' in sys.argv:
        print(workflow.archive(sys.modules[__name__],sys.argv[sys.argv.index('--archive')+1]))
        sys.exit()
    elif '--remind' in sys.argv:
        from reminders import send
        sys.exit(send(sys.modules[__name__],'--send' in sys.argv))
    elif '--reset-password' in sys.argv:
        if not (DATA/'medeval.db').exists():
            sys.exit('No database')
        name=input('User name: ').strip()
        p=getpass.getpass('New password (12-256 characters): ')
        if not 12<=len(p)<=256 or p!=getpass.getpass('repeat password: '):
            sys.exit('Password mismatch or invalid length')
        with closing(connect()) as c, c:
            row=c.execute('SELECT id FROM users WHERE name=?',(name,)).fetchone()
            if not row:
                sys.exit('Unknown account')
            c.execute('UPDATE users SET pw=? WHERE id=?',(password(p),row[0]))
            c.execute('DELETE FROM sessions WHERE uid=?',(row[0],))
            c.execute('DELETE FROM failures WHERE name=?',(name,))
            if c.execute("SELECT name FROM sqlite_master WHERE name='people_changes'").fetchone():
                c.execute('DELETE FROM people_changes WHERE uid=?',(row[0],))
            c.execute('INSERT INTO logs(at,actor,event) VALUES(?,?,?)',(stamp(),'CLI','パスワード変更 '+name))
        sys.exit()
    elif '--reset-otp' in sys.argv:
        if not (DATA/'medeval.db').exists():
            sys.exit('No database')
        name=input('User name: ').strip()
        with closing(connect()) as c, c:
            features.migrate(c)
            row=c.execute('SELECT id FROM users WHERE name=?',(name,)).fetchone()
            if not row:
                sys.exit('Unknown account')
            removed=c.execute('DELETE FROM otp5 WHERE uid=?',(row[0],)).rowcount
            c.execute('DELETE FROM config5 WHERE key=?',('pending-'+str(row[0]),))
            c.execute('DELETE FROM sessions WHERE uid=?',(row[0],))
            c.execute('INSERT INTO logs(at,actor,event) VALUES(?,?,?)',(stamp(),'CLI','二要素認証の解除 '+name))
        print('Two-factor authentication removed' if removed else 'Two-factor authentication was not enabled')
        sys.exit()
    elif '--backup' in sys.argv:
        if not (DATA/'medeval.db').exists():
            sys.exit('No database')
        target=DATA/now().strftime('backup-%Y%m%d-%H%M%S-%f.db')
        with closing(connect()) as source, closing(sqlite3.connect(target)) as dest:
            source.backup(dest)
            dest.execute('DELETE FROM sessions')
            dest.commit()
        print(target)
        sys.exit()
    elif not (DATA/'medeval.db').exists():
        p=getpass.getpass('admin password (12-256 characters): ')
        if not 12<=len(p)<=256 or p!=getpass.getpass('repeat password: '):
            sys.exit('Password mismatch or invalid length')
        initialize(p)
    port=_option('--port')
    if port is not None and not (port.isascii() and port.isdigit() and 1<=int(port)<=65535):
        sys.exit('--port must be 1-65535')
    port=int(port) if port else (8891 if _direct_root else (8879 if DEMO else 8878))
    host=_option('--host','127.0.0.1')
    if host!='127.0.0.1':
        if DEMO:
            sys.exit('Demo modes listen on 127.0.0.1 only')
        if not ALLOWED_HOSTS:
            sys.exit('Set MEDEVAL_ALLOWED_HOSTS (e.g. medeval.example.local) before using --host')
        if not SECURE:
            print('WARNING: serve through an HTTPS reverse proxy and set MEDEVAL_HTTPS=1',flush=True)
    elif not ALLOWED_HOSTS:
        # Local launches only answer to loopback names (DNS rebinding protection).
        ALLOWED_HOSTS=_local_hosts(port)
    url=f'http://127.0.0.1:{port}/'
    if _direct_root:url+='admin/'
    print(url,flush=True)
    if '--open' in sys.argv:
        threading.Timer(1,webbrowser.open,args=(url,)).start()
    try:
        serve(application,host=host,port=port,max_request_body_size=11*1024**2)

    except PermissionError:
        from wsgiref.simple_server import make_server
        print('Local single-user server',flush=True)
        with make_server(host,port,application) as server:
            server.serve_forever()
