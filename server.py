"""Local integration prototype. No production DOME credentials or saves are used."""
import hashlib,hmac,json,sqlite3,secrets,time,threading,os
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
from pathlib import Path
from contextlib import contextmanager
from urllib.parse import urlparse,parse_qs
ROOT=Path(__file__).parent
DB=Path(os.environ.get('DOME_DEMO_DB',str(ROOT/'demo.sqlite3')))
lock=threading.RLock(); players={}; invites={}; duels={}; parties={}; events={}
@contextmanager
def db():
 c=sqlite3.connect(DB);c.row_factory=sqlite3.Row
 try:
  with c: yield c
 finally: c.close()
with db() as c:
 c.executescript('''CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,name TEXT UNIQUE,salt TEXT,hash TEXT); CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,uid TEXT,expires REAL); CREATE TABLE IF NOT EXISTS posts(id INTEGER PRIMARY KEY,uid TEXT,title TEXT,body TEXT,ts REAL); CREATE TABLE IF NOT EXISTS comments(id INTEGER PRIMARY KEY,post INTEGER,uid TEXT,body TEXT,ts REAL); CREATE TABLE IF NOT EXISTS likes(post INTEGER,uid TEXT,PRIMARY KEY(post,uid)); CREATE TABLE IF NOT EXISTS blocks(uid TEXT,target TEXT,PRIMARY KEY(uid,target)); CREATE TABLE IF NOT EXISTS reports(id INTEGER PRIMARY KEY,uid TEXT,kind TEXT,target INTEGER,reason TEXT,ts REAL);''')
def password(p,s): return hashlib.pbkdf2_hmac('sha256',p.encode(),bytes.fromhex(s),210000).hex()
def fail(msg,status=400): raise ValueError((status,msg))
def clean(v,n):
 if not isinstance(v,str) or not v.strip() or len(v)>n: fail(f'1~{n}자로 입력해 줘.')
 return v.strip()
def notify(uid,msg): events.setdefault(uid,[]).append(msg);events[uid]=events[uid][-30:]
def blocked(c,a,b): return bool(c.execute('SELECT 1 FROM blocks WHERE (uid=? AND target=?) OR (uid=? AND target=?)',(a,b,b,a)).fetchone())
def online(uid): return uid in players and time.monotonic()-players[uid]['seen']<12
def partyof(uid): return next((k for k,p in parties.items() if uid in p['members']),None)
def duelof(uid): return next((k for k,p in duels.items() if uid in p['members'] and p['winner'] is None),None)
def public(p): return {k:p[k] for k in ('id','name','x','y','facing')}
def purge():
 for k,v in list(invites.items()):
  if time.monotonic()>v['expires']: del invites[k]
 for k,v in list(duels.items()):
  if v['winner'] is None and not all(online(u) for u in v['members']):
   v['winner']='cancelled'
   for u in v['members']:notify(u,'상대 연결이 끊겨 결투가 취소됐어.')
  if time.monotonic()-v['created']>600: del duels[k]
 for k,p in list(parties.items()):
  p['members']=[u for u in p['members'] if online(u)]
  if not p['members']:del parties[k]
  elif p['leader'] not in p['members']:p['leader']=p['members'][0]
 for u in list(players):
  if time.monotonic()-players[u]['seen']>60:del players[u];events.pop(u,None)
class H(BaseHTTPRequestHandler):
 def log_message(self,*a):pass
 def sendj(self,v,status=200):
  b=json.dumps(v,ensure_ascii=False).encode();self.send_response(status);self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b)
 def do_GET(self):self.run(False)
 def do_POST(self):self.run(True)
 def run(self,write):
  path=urlparse(self.path).path
  if not write and path=='/':
   b=(ROOT/'index.html').read_bytes();self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b);return
  try:
   data={}
   if write:
    if self.headers.get('Content-Type','').split(';')[0]!='application/json':fail('JSON 요청만 허용해.',415)
    size=int(self.headers.get('Content-Length','0'))
    if not 0<size<=20000:fail('요청 크기 제한',413)
    data=json.loads(self.rfile.read(size));
    if not isinstance(data,dict):fail('잘못된 요청')
   with lock,db() as c: result=self.route(c,path,data,write)
   self.sendj(result)
  except ValueError as e:
   a=e.args[0] if e.args else ''; status,msg=a if isinstance(a,tuple) and len(a)==2 else (400,'잘못된 입력이야.');self.sendj({'error':msg},status)
  except (TypeError,KeyError,OverflowError):self.sendj({'error':'잘못된 입력이야.'},400)
  except Exception as e: print(type(e).__name__,str(e));self.sendj({'error':'서버 오류'},500)
 def route(self,c,path,d,w):
  if path in ('/api/signup','/api/login') and w:
   name=clean(d.get('name'),24);pw=clean(d.get('password'),128)
   if len(pw)<8:fail('비밀번호는 8자 이상으로 정해 줘.')
   row=c.execute('SELECT * FROM users WHERE name=?',(name,)).fetchone()
   if path.endswith('signup'):
    if row:fail('이미 있는 닉네임이야.',409)
    uid=secrets.token_hex(12);salt=secrets.token_hex(16);c.execute('INSERT INTO users VALUES(?,?,?,?)',(uid,name,salt,password(pw,salt)))
   else:
    if not row or not hmac.compare_digest(row['hash'],password(pw,row['salt'])):fail('로그인 정보가 맞지 않아.',401)
    uid=row['id']
   token=secrets.token_urlsafe(32);c.execute('INSERT INTO sessions VALUES(?,?,?)',(hashlib.sha256(token.encode()).hexdigest(),uid,time.time()+86400));return {'token':token,'id':uid,'name':name}
  tok=self.headers.get('Authorization','').removeprefix('Bearer ')
  user=c.execute('SELECT users.* FROM users JOIN sessions ON users.id=sessions.uid WHERE token=? AND expires>?',(hashlib.sha256(tok.encode()).hexdigest(),time.time())).fetchone()
  if not user:fail('로그인이 필요해.',401)
  u=user['id'];name=user['name'];now=time.monotonic();purge()
  if path=='/api/logout' and w:
   c.execute('DELETE FROM sessions WHERE token=?',(hashlib.sha256(tok.encode()).hexdigest(),));players.pop(u,None);return {'ok':True}
  if path=='/api/blog' and not w:
   rows=c.execute('SELECT p.*,users.name FROM posts p JOIN users ON p.uid=users.id ORDER BY p.id DESC LIMIT 100').fetchall();out=[]
   for r in rows:
    if blocked(c,u,r['uid']):continue
    a=dict(r);a['likes']=c.execute('SELECT COUNT(*) FROM likes WHERE post=?',(r['id'],)).fetchone()[0];a['liked']=bool(c.execute('SELECT 1 FROM likes WHERE post=? AND uid=?',(r['id'],u)).fetchone());a['comments']=[dict(x) for x in c.execute('SELECT comments.*,users.name FROM comments JOIN users ON users.id=comments.uid WHERE post=? ORDER BY comments.id DESC LIMIT 100',(r['id'],)) if not blocked(c,u,x['uid'])];out.append(a)
   return {'posts':out}
  if path=='/api/post' and w:
   c.execute('INSERT INTO posts(uid,title,body,ts) VALUES(?,?,?,?)',(u,clean(d.get('title'),100),clean(d.get('body'),4000),time.time()));return {'ok':True}
  if path in ('/api/comment','/api/like','/api/delete','/api/report') and w:
   pid=int(d.get('post',0));r=c.execute('SELECT * FROM posts WHERE id=?',(pid,)).fetchone()
   if not r or blocked(c,u,r['uid']):fail('게시글이 없어.',404)
   if path.endswith('comment'):c.execute('INSERT INTO comments(post,uid,body,ts) VALUES(?,?,?,?)',(pid,u,clean(d.get('body'),500),time.time()))
   elif path.endswith('like'):
    if c.execute('DELETE FROM likes WHERE post=? AND uid=?',(pid,u)).rowcount==0:c.execute('INSERT INTO likes VALUES(?,?)',(pid,u))
   elif path.endswith('delete'):
    if r['uid']!=u:fail('작성자만 삭제할 수 있어.',403)
    for t in ('comments','likes'):c.execute(f'DELETE FROM {t} WHERE post=?',(pid,))
    c.execute('DELETE FROM posts WHERE id=?',(pid,))
   else:c.execute('INSERT INTO reports(uid,kind,target,reason,ts) VALUES(?,?,?,?,?)',(u,'post',pid,clean(d.get('reason'),300),time.time()))
   return {'ok':True}
  if path=='/api/block' and w:
   target=str(d.get('target',''))
   if target==u or not c.execute('SELECT 1 FROM users WHERE id=?',(target,)).fetchone():fail('잘못된 대상')
   c.execute('INSERT OR IGNORE INTO blocks VALUES(?,?)',(u,target))
   for k,v in list(invites.items()):
    if {v['from'],v['to']}=={u,target}:del invites[k]
   k=duelof(u)
   if k and target in duels[k]['members']:duels[k]['winner']='cancelled'
   k=partyof(u)
   if k and target in parties[k]['members']:parties[k]['members'].remove(u)
   purge();return {'ok':True}
  if path=='/api/join' and w:
   if not online(u):players[u]={'id':u,'name':name,'x':160,'y':0,'facing':1,'seen':now,'move':now,'attack':0}
   return {'ok':True}
  if path=='/api/leave' and w:players.pop(u,None);return {'ok':True}
  if not online(u):fail('광장에 먼저 입장해 줘.',409)
  p=players[u]
  if path=='/api/world' and w:
   p['seen']=now
   # Server limits movement speed. A small jump state is visual only in this demo.
   x=float(d.get('x',p['x']));y=float(d.get('y',0))
   import math
   if not math.isfinite(x) or not math.isfinite(y):fail('좌표 오류')
   delta=min(0.7,max(0,now-p['move']))*330+3;p['x']=max(24,min(1576,p['x']+max(-delta,min(delta,x-p['x']))));p['y']=max(0,min(145,y));p['facing']=1 if d.get('facing',1)==1 else -1;p['move']=now
   pk=partyof(u);dk=duelof(u);last=next((v for v in reversed(list(duels.values())) if u in v['members']),None)
   return {'self':public(p),'players':[public(v) for k,v in players.items() if k!=u and online(k) and not blocked(c,u,k)],'invites':[{'id':k,'from':players[v['from']]['name'],'kind':v['kind']} for k,v in invites.items() if v['to']==u and online(v['from']) and not blocked(c,u,v['from'])],'party':parties.get(pk),'duel':duels.get(dk) or last,'events':events.pop(u,[])}
  if path=='/api/invite' and w:
   target=d.get('target');kind=d.get('kind')
   if target==u or not online(target) or blocked(c,u,target) or kind not in ('duel','party'):fail('초대할 수 없는 상대야.')
   if any(v['from']==u and v['to']==target and v['kind']==kind for v in invites.values()):fail('이미 초대했어.')
   if sum(v['from']==u for v in invites.values())>=5:fail('초대가 너무 많아.')
   invites[secrets.token_hex(8)]={'from':u,'to':target,'kind':kind,'expires':now+30};return {'ok':True}
  if path=='/api/reply' and w:
   v=invites.get(d.get('id'))
   if not v or v['to']!=u:fail('초대가 만료됐어.')
   a=v['from'];del invites[d['id']]
   if not d.get('accept'):notify(a,'초대가 거절됐어.');return {'ok':True}
   if not online(a) or blocked(c,u,a):fail('상대가 접속 중이 아니야.')
   if v['kind']=='duel':
    if duelof(a) or duelof(u):fail('이미 결투 중이야.')
    k=secrets.token_hex(8);duels[k]={'members':[a,u],'hp':{a:100,u:100},'winner':None,'created':now};players[a]['x']=650;p['x']=750;notify(a,'결투 시작!');notify(u,'결투 시작!')
   else:
    if partyof(u):fail('이미 파티에 속해 있어.')
    k=partyof(a)
    if not k:k=secrets.token_hex(8);parties[k]={'leader':a,'members':[a],'hp':240,'maxHp':240,'round':1,'cleared':False}
    if len(parties[k]['members'])>=4:fail('파티가 가득 찼어.')
    parties[k]['members'].append(u);notify(a,'파티원이 합류했어.');notify(u,'파티에 합류했어.')
   return {'ok':True}
  if path=='/api/party-leave' and w:
   k=partyof(u)
   if k:parties[k]['members'].remove(u)
   purge();return {'ok':True}
  if path=='/api/party-reset' and w:
   k=partyof(u);v=parties.get(k)
   if not v or v['leader']!=u or not v['cleared']:fail('완료 후 파티장만 재도전할 수 있어.')
   v['round']+=1;v['maxHp']=240+60*(v['round']-1);v['hp']=v['maxHp'];v['cleared']=False;return {'ok':True}
  if path=='/api/attack' and w:
   if now-p['attack']<0.55:fail('공격 대기 중',429)
   p['attack']=now;k=duelof(u)
   if k:
    v=duels[k];other=next(i for i in v['members'] if i!=u)
    if not online(other) or abs(players[other]['x']-p['x'])>125:fail('상대가 공격 범위 밖이야.')
    v['hp'][other]=max(0,v['hp'][other]-12)
    if v['hp'][other]==0:v['winner']=u;notify(u,'결투 승리!');notify(other,'결투 패배. 모험 기록은 안전해.')
   else:
    k=partyof(u);v=parties.get(k)
    if not v or v['cleared']:fail('진행 중인 파티 보스가 없어.')
    if abs(p['x']-1100)>135:fail('파티 보스에게 가까이 가 줘.')
    if len(v['members'])<2:fail('파티원 두 명 이상이 필요해.')
    v['hp']=max(0,v['hp']-18)
    if v['hp']==0:
     v['cleared']=True
     for member in v['members']:notify(member,'협동 보스 격파!')
   return {'ok':True}
  fail('없는 기능이야.',404)
if __name__=='__main__':
 port=int(os.environ.get('PORT','8766'));print(f'DOME 온라인 테스트: http://127.0.0.1:{port}',flush=True);ThreadingHTTPServer(('127.0.0.1',port),H).serve_forever()
