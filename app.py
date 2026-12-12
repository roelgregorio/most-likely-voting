import secrets,threading,hashlib
from flask import Flask,request,jsonify,send_from_directory
app=Flask(__name__); rooms={}; lock=threading.Lock()
@app.get('/')
def home(): return send_from_directory('.', 'index.html')
@app.post('/api')
def api():
 d=request.get_json(); a=d.get('action'); code=str(d.get('code','')).upper(); token=d.get('token')
 with lock:
  if a=='create':
   code=secrets.token_hex(3).upper(); token=secrets.token_urlsafe(24); rooms[code]=dict(host=token,players={},votes={},scores={},phase='lobby',round=0); return jsonify(code=code,token=token)
  r=rooms.get(code)
  if not r:return jsonify(error='Room not found. Ask the host for a new code.'),404
  host=token==r['host']; p=r['players']; v=r['votes']; s=r['scores']
  if a=='join':
   name=str(d.get('name','')).strip()[:30]
   if not name or any(n.casefold()==name.casefold() for n in p.values()):return jsonify(error='Choose a unique name.'),400
   if r['phase']=='open':return jsonify(error='Wait until the next round.'),400
   token=secrets.token_urlsafe(24);p[token]=name;s[token]=0;return jsonify(token=token,code=code)
  if not host and token not in p:return jsonify(error='Please join again.'),403
  if a=='open' and host and r['phase']!='open':r['round']+=1;r['votes']={};r['phase']='open'
  if a=='reveal' and host and r['phase']=='open':
   for target in v.values():s[target]+=1
   r['phase']='revealed'
  def pid(t):return hashlib.sha256(t.encode()).hexdigest()[:24]
  if a=='cast' and token in p and r['phase']=='open' and token not in r['votes']:
   target=next((t for t in p if pid(t)==d.get('target')),None)
   if target:r['votes'][token]=target
  return jsonify(phase=r['phase'],round=r['round'],count=len(r['votes']),voted=token in r['votes'],players=[dict(id=pid(t),name=n,score=s[t],votes=list(r['votes'].values()).count(t) if r['phase']=='revealed' else None) for t,n in p.items()])

@app.get('/qr/<code>')
def qr(code):
 import io,qrcode,re
 from flask import send_file,abort
 if not re.fullmatch(r'[A-F0-9]{6}',code):abort(404)
 img=qrcode.make('https://most-likely-voting.onrender.com/?room='+code)
 buf=io.BytesIO();img.save(buf,format='PNG');buf.seek(0)
 return send_file(buf,mimetype='image/png',max_age=86400)
