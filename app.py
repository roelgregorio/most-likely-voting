import secrets, threading, hashlib, time, io, re, qrcode, json, random
from pathlib import Path
CARDS=json.loads(Path(__file__).with_name('cards.json').read_text())
from flask import Flask, request, jsonify, send_from_directory, send_file, abort
app=Flask(__name__)
rooms={}; lock=threading.Lock()
avatars=list("😀😎🤠👻🤖👽🐶🐱🦊🐸🐵🦄🐼🐯🐙🦖")
def pid(t): return hashlib.sha256(t.encode()).hexdigest()[:24]
def reveal(r):
 if r['phase']!='open': return
 counts={t:list(r['votes'].values()).count(t) for t in r['players']}
 top=max(counts.values(),default=0)
 for t,n in counts.items():
  r['players'][t]['score']+=n
  if n==top and top>0:r['players'][t]['wins']+=1
 r['phase']='revealed'
 r['history'].append(dict(round=r['round'],category=r['category'],question=r['question'],reader=r['reader'],results=[dict(id=pid(t),name=r['players'][t]['name'],votes=n) for t,n in counts.items()],total=sum(counts.values())))
 r['defend']=0
def tick(r):
 if r['phase']=='open' and not r['paused'] and ((r['deadline'] and time.time()>=r['deadline']) or (r['settings']['auto'] and len(r['votes'])>=len(r['players']))):reveal(r)
@app.get('/')
def home():return send_from_directory('.', 'index.html')
@app.get('/qr/<code>')
def qr(code):
 if not re.fullmatch(r'[A-F0-9]{6}',code):abort(404)
 img=qrcode.make('https://most-likely-voting.onrender.com/?room='+code)
 buf=io.BytesIO();img.save(buf,format='PNG');buf.seek(0)
 return send_file(buf,mimetype='image/png',max_age=86400)
@app.post('/api')
def api():
 d=request.get_json(silent=True) or {}; a=d.get('action');code=str(d.get('code','')).upper();token=d.get('token')
 with lock:
  if a=='create':
   code=secrets.token_hex(3).upper()
   while code in rooms:code=secrets.token_hex(3).upper()
   token=secrets.token_urlsafe(24); pin=secrets.token_hex(4).upper()
   rooms[code]=dict(host=token,pin=pin,players={},votes={},phase='lobby',round=0,deadline=0,history=[],category='ICEBREAKERS',question='',reader='',used=[],reactions=[],paused=False,pauseleft=0,defend=0,intro=-1,digital=False,settings=dict(seconds=30,auto=True,selfvote=True,anonymous=True))
   return jsonify(code=code,token=token,role='host')
  r=rooms.get(code)
  if not r:return jsonify(error='Room not found. Create or join a new room.'),404
  tick(r);p=r['players'];host=token==r['host'];screen=token=='screen'
  if a=='claim':
   if not secrets.compare_digest(str(d.get('pin','')).upper(),r['pin']):return jsonify(error='Invalid host PIN'),403
   return jsonify(code=code,token=r['host'],role='host')
  if a=='join':
   name=str(d.get('name','')).strip()[:30];avatar=d.get('avatar')
   if not name or any(x['name'].casefold()==name.casefold() for x in p.values()):return jsonify(error='Choose a unique name.'),400
   if r['phase']=='open':return jsonify(error='Wait until the next round.'),400
   token=secrets.token_urlsafe(24);p[token]=dict(name=name,avatar=avatar if avatar in avatars else '😀',score=0,wins=0,fact=str(d.get('fact',''))[:120])
   return jsonify(code=code,token=token,role='player')
  if not host and not screen and token not in p:return jsonify(error='Please join again.'),403
  if a=='react' and token in p and d.get('emoji') in ['😂','💀','🔥','😱','👏','❤️']:
   now=time.time()
   if not any(x['by']==pid(token) and now-x['time']<1 for x in r['reactions']):r['reactions'].append(dict(id=secrets.token_hex(6),emoji=d['emoji'],by=pid(token),time=now))
  r['reactions']=[x for x in r['reactions'] if time.time()-x['time']<8][-40:]
  if host:
   if a=='intro' and r['phase']=='lobby':r['intro']=(r['intro']+1)%max(1,len(p))
   if a=='category' and r['phase']!='open':
    r['category']=str(d.get('category','ICEBREAKERS'))[:50];r['digital']=bool(d.get('digital'));r['question']=''
   if a=='defend' and r['phase']=='revealed':r['defend']=time.time()+20
   if a=='pause' and r['phase']=='open':
    if r['paused']:
     r['deadline']=time.time()+r['pauseleft'] if r['settings']['seconds'] else 0;r['paused']=False
    else:
     r['pauseleft']=max(0,r['deadline']-time.time());r['paused']=True
   if a=='undo' and r['phase']=='revealed' and r['history']:
    prev=r['history'].pop();top=max((x['votes'] for x in prev['results']),default=0)
    for t,x in p.items():
     n=next((z['votes'] for z in prev['results'] if z['id']==pid(t)),0);x['score']-=n;x['wins']-=int(n==top and top>0)
    r['round']-=1;r['phase']='lobby' if not r['round'] else 'revealed';r['votes']={};r['defend']=0
  if a=='settings' and host and r['phase']!='open':
   for k in ['auto','selfvote','anonymous']:
    if k in d:r['settings'][k]=bool(d[k])
   if d.get('seconds') in [0,10,15,30,60]:r['settings']['seconds']=d['seconds']
  if a=='remove' and host and r['phase']!='open':
   target=next((t for t in p if pid(t)==d.get('target')),None)
   if target:del p[target];r['votes']={t:v for t,v in r['votes'].items() if t!=target and v!=target}
  if a=='open' and host and r['phase'] in ['lobby','revealed'] and len(p)>=2:
   r['round']+=1;r['votes']={};r['phase']='open';r['paused']=False;r['defend']=0;r['intro']=-1
   choices=[x['name'] for x in p.values() if x['name']!=r['reader']];r['reader']=random.choice(choices or [x['name'] for x in p.values()]);r['question']=''
   if r['digital']:
    pool=[c for c in CARDS if c['id'] not in r['used'] and (r['category']=='ALL' or c['category']==r['category'] or (r['category']=='ICEBREAKERS' and c['id']>=201))]
    if pool:
     c=random.choice(pool);r['used'].append(c['id']);r['question']='Who is most likely to '+c['question'][0].lower()+c['question'][1:]
   r['deadline']=time.time()+r['settings']['seconds'] if r['settings']['seconds'] else 0
  if a=='reveal' and host:reveal(r)
  if a=='end' and host:
   if r['phase']=='open':reveal(r)
   r['phase']='ended'
  if a=='cast' and token in p and r['phase']=='open' and not r['paused'] and token not in r['votes']:
   target=next((t for t in p if pid(t)==d.get('target')),None)
   if target and (target!=token or r['settings']['selfvote']):r['votes'][token]=target
   tick(r)
  visible=r['phase'] in ['revealed','ended']
  return jsonify(history=r['history'],category=r['category'],categories=['ICEBREAKERS','ALL']+sorted(set(c['category'] for c in CARDS)),digital=r['digital'],question=r['question'],reader=r['reader'],intro=r['intro'],paused=r['paused'],defend=max(0,int(r['defend']-time.time())),reactions=r['reactions'],phase=r['phase'],round=r['round'],count=len(r['votes']),voted=token in r['votes'],remaining=r['pauseleft'] if r['paused'] else max(0,r['deadline']-time.time()) if r['deadline'] and r['phase']=='open' else None,settings=r['settings'],pin=r['pin'] if host else None,me=pid(token) if token in p else None,players=[dict(id=pid(t),**x,votes=list(r['votes'].values()).count(t) if visible else None,voters=[p[v]['name'] for v,z in r['votes'].items() if z==t and v in p] if visible and not r['settings']['anonymous'] else []) for t,x in p.items()])
