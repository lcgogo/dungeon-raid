#!/usr/bin/env python3
import json, os, sqlite3, subprocess, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

DB = os.environ.get('SEED_POOL_DB', '/var/lib/dungeonraid/seed-pool.db')
UPSTREAM = os.environ.get('SEED_UPSTREAM', 'https://api.dungeonraid.win/seed')
LOCK = threading.Lock()
REFILL_WAKE = threading.Event()
POOL_TARGET = 20
POOL_LOW_WATERMARK = 5
RELEASE_PAGE = os.environ.get('RELEASE_PAGE', 'https://dungeonraid.cn/dungeon-raid.html')
version_cache = ('', 0)

def current_version():
    global version_cache
    if time.time() - version_cache[1] < 60 and version_cache[0]: return version_cache[0]
    try:
        raw = subprocess.check_output(['curl', '-fsS', '--max-time', '10', RELEASE_PAGE], timeout=15).decode()
        import re
        m = re.search(r"const VERSION='(v\d+\.\d+\.\d+)'", raw)
        if not m: raise ValueError('release version not found')
        version_cache = (m.group(1), time.time())
        return version_cache[0]
    except Exception:
        return version_cache[0] or os.environ.get('SEED_VERSION', '')

def init():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    with sqlite3.connect(DB) as c:
        c.execute('CREATE TABLE IF NOT EXISTS seeds (id INTEGER PRIMARY KEY, seed INTEGER NOT NULL, token TEXT NOT NULL UNIQUE, weekday INTEGER, version TEXT, created INTEGER NOT NULL, issued INTEGER NOT NULL DEFAULT 0)')
        c.execute('CREATE INDEX IF NOT EXISTS seeds_available ON seeds(issued, created)')

def weekday():
    return (time.gmtime(time.time() + 8 * 3600).tm_wday + 1) % 7

def refill():
    while True:
        try:
            with sqlite3.connect(DB) as c:
                c.execute('DELETE FROM seeds WHERE created < ?', (int(time.time()) - 86400,))
                version = current_version()
                if not version: raise RuntimeError('release version unavailable')
                available = c.execute('SELECT COUNT(*) FROM seeds WHERE issued=0 AND weekday=? AND version=?', (weekday(), version)).fetchone()[0]
            if available < POOL_LOW_WATERMARK:
                fill(POOL_TARGET - available)
        except sqlite3.Error:
            print('Seed pool database error', flush=True)
        REFILL_WAKE.wait(300)
        REFILL_WAKE.clear()

def fill(count=20):
    version = current_version()
    if not version: return 0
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
        row=c.execute('SELECT id,seed,token,weekday,version FROM seeds WHERE issued=0 AND weekday=? AND created>=? AND (?="" OR version=?) ORDER BY created LIMIT 1',(weekday(), int(time.time()) - 86400, version, version)).fetchone()
        if row:
            c.execute('UPDATE seeds SET issued=1 WHERE id=?',(row[0],))
            remaining = c.execute('SELECT COUNT(*) FROM seeds WHERE issued=0 AND weekday=? AND version=?', (weekday(), version)).fetchone()[0]
            if remaining < POOL_LOW_WATERMARK:
                REFILL_WAKE.set()
        c.commit()
    return row

class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        if urlparse(self.path).path != '/seed': self.send_error(404); return
        q=parse_qs(urlparse(self.path).query); row=take(q)
        if row: self.reply({'seed':row[1],'token':row[2],'weekday':row[3],'debug_bypass':False}); return
        try:
            raw = subprocess.check_output(
                ['curl', '-fsS', '-X', 'POST', UPSTREAM + '?' + urlparse(self.path).query],
                timeout=5,
            )
            self.reply(json.loads(raw), source='cloudflare')
        except (subprocess.SubprocessError, ValueError):
            self.send_error(503, 'seed upstream unavailable')
    def reply(self,d,source="tencent-pool"):
        b=json.dumps(d).encode(); self.send_response(200); self.send_header('Access-Control-Allow-Origin','*'); self.send_header('X-Seed-Source',source); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b)
    def log_message(self,*args): pass

if __name__ == '__main__':
    init()
    threading.Thread(target=refill, daemon=True).start()
    ThreadingHTTPServer(('127.0.0.1',8765),Handler).serve_forever()
