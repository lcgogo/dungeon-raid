#!/usr/bin/env python3
import json, os, sqlite3, subprocess, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

DB = os.environ.get('SEED_POOL_DB', '/var/lib/dungeonraid/seed-pool.db')
UPSTREAM = os.environ.get('SEED_UPSTREAM', 'https://api.dungeonraid.win/seed')
LOCK = threading.Lock()

def init():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    with sqlite3.connect(DB) as c:
        c.execute('CREATE TABLE IF NOT EXISTS seeds (id INTEGER PRIMARY KEY, seed INTEGER NOT NULL, token TEXT NOT NULL UNIQUE, weekday INTEGER, version TEXT, created INTEGER NOT NULL, issued INTEGER NOT NULL DEFAULT 0)')
        c.execute('CREATE INDEX IF NOT EXISTS seeds_available ON seeds(issued, created)')

def fill(count=20):
    version = os.environ.get('SEED_VERSION', 'v1.105.0')
    rows=[]
    for _ in range(count):
        try:
            raw=subprocess.check_output(['curl','-fsS','-X','POST',f'{UPSTREAM}?race=human&version={version}'],timeout=10)
            d=json.loads(raw)
            if isinstance(d.get('seed'), int) and d.get('token'): rows.append((d['seed'] & 0xffffffff,d['token'],d.get('weekday'),version,int(time.time())))
        except Exception: pass
    if rows:
        with LOCK, sqlite3.connect(DB) as c:
            c.executemany('INSERT OR IGNORE INTO seeds(seed,token,weekday,version,created) VALUES(?,?,?,?,?)',rows)
    return len(rows)

def take(query):
    version=(query.get('version') or [''])[0]
    with LOCK, sqlite3.connect(DB) as c:
        c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT id,seed,token,weekday,version FROM seeds WHERE issued=0 AND (?="" OR version=?) ORDER BY created LIMIT 1',(version,version)).fetchone()
        if row: c.execute('UPDATE seeds SET issued=1 WHERE id=?',(row[0],))
        c.commit()
    return row

class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        if urlparse(self.path).path != '/seed': self.send_error(404); return
        q=parse_qs(urlparse(self.path).query); row=take(q)
        if row: self.reply({'seed':row[1],'token':row[2],'weekday':row[3],'debug_bypass':False}); return
        try: fill(1)
        except Exception: pass
        row=take(q)
        if row: self.reply({'seed':row[1],'token':row[2],'weekday':row[3],'debug_bypass':False}); return
        self.send_error(503, 'seed pool empty')
    def reply(self,d):
        b=json.dumps(d).encode(); self.send_response(200); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b)
    def log_message(self,*args): pass

if __name__ == '__main__':
    init(); fill(20); ThreadingHTTPServer(('127.0.0.1',8765),Handler).serve_forever()
