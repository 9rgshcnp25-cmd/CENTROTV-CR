"""Private opt-in favorite sharing, additive only. Run behind HTTPS."""
import hashlib, json, os, re, sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
DB=os.environ.get('SYNC_DB','favorites.sqlite3')
ORIGIN=os.environ.get('SYNC_ORIGIN','https://centrotv-cr.onrender.com')
def merge(token, urls):
    if not re.fullmatch(r'[0-9a-f]{64}',token): raise ValueError('Clave inválida')
    if not isinstance(urls,list) or len(urls)>5000 or any(not isinstance(u,str) or len(u)>2048 or not u.startswith(('https://','http://')) for u in urls): raise ValueError('Favoritos inválidos')
    key=hashlib.sha256(token.encode()).hexdigest()
    database_url=os.environ.get('SYNC_DATABASE_URL')
    if database_url:
        import psycopg
        with psycopg.connect(database_url,connect_timeout=10) as db:
            db.execute('CREATE TABLE IF NOT EXISTS centrotv_favorites (account TEXT, url TEXT, PRIMARY KEY(account,url))')
            db.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',(key,))
            old={r[0] for r in db.execute('SELECT url FROM centrotv_favorites WHERE account=%s',(key,))}
            result=old|set(urls)
            if len(result)>5000: raise ValueError('Límite de favoritos')
            with db.cursor() as cur:
                cur.executemany('INSERT INTO centrotv_favorites VALUES (%s,%s) ON CONFLICT DO NOTHING',((key,u) for u in result-old))
            return sorted(result)
    if os.environ.get('RENDER')=='true': raise RuntimeError('Configura almacenamiento persistente SYNC_DATABASE_URL')
    with sqlite3.connect(DB,timeout=10) as db:
        db.execute('CREATE TABLE IF NOT EXISTS favorites (account TEXT, url TEXT, PRIMARY KEY(account,url))')
        db.execute('BEGIN IMMEDIATE')
        old={r[0] for r in db.execute('SELECT url FROM favorites WHERE account=?',(key,))}
        result=old|set(urls)
        if len(result)>5000: raise ValueError('Límite de favoritos')
        db.executemany('INSERT OR IGNORE INTO favorites VALUES (?,?)',((key,u) for u in result-old))
        return sorted(result)
class Handler(BaseHTTPRequestHandler):
    def respond(self,status,data):
        b=json.dumps(data).encode(); self.send_response(status);self.send_header('Content-Type','application/json');self.send_header('Cache-Control','no-store');self.send_header('Access-Control-Allow-Origin',ORIGIN);self.send_header('Access-Control-Allow-Headers','Authorization, Content-Type');self.send_header('Access-Control-Allow-Methods','POST, OPTIONS');self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b)
    def do_GET(self):
        if self.path!='/health': return self.respond(404,{'error':'Ruta inválida'})
        if os.environ.get('RENDER')=='true' and not os.environ.get('SYNC_DATABASE_URL'): return self.respond(503,{'error':'Falta almacenamiento persistente'})
        self.respond(200,{'status':'ok'})
    def do_OPTIONS(self): self.respond(200,{})
    def do_POST(self):
        if self.path!='/favorites': return self.respond(404,{'error':'Ruta inválida'})
        try:
            n=int(self.headers.get('Content-Length','0'))
            if not 0<n<=2_000_000: raise ValueError('Tamaño inválido')
            token=self.headers.get('Authorization','').removeprefix('Bearer ')
            data=json.loads(self.rfile.read(n)); self.respond(200,{'favorites':merge(token,data['favorites'])})
        except (ValueError,KeyError,TypeError): self.respond(400,{'error':'Solicitud inválida'})
        except Exception: self.respond(503,{'error':'Servicio temporalmente no disponible'})
if __name__=='__main__': ThreadingHTTPServer(('0.0.0.0',int(os.environ.get('PORT','8080'))),Handler).serve_forever()
