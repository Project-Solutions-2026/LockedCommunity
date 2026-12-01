#!/usr/bin/env python3
"""Locked Community Channel, Lite edition: a small community server that needs NO JavaScript.

Read-only channels (only admins and moderators post), support tickets, invite codes.
Pure Python standard library: nothing to install.

    python3 lcc_lite.py                    start the server (reads config.json next to this file)
    python3 lcc_lite.py create-admin       add an admin account from the command line

See README.md for HTTPS and onion-service setup.
"""
import base64, colorsys, getpass, hashlib, hmac, html, http.cookies, http.server, json, os, random, re, secrets, sqlite3, sys, threading, time, urllib.parse
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
CFG_PATH = os.environ.get("LCC_CONFIG", os.path.join(HERE, "config.json"))
ITER = int(os.environ.get("LCC_ITER", "600000"))
CFG = {"name": "Locked Community Channel", "admin_path": "admin", "host": "127.0.0.1", "port": 8080, "db": "lcc.db",
       "onion_address": "", "secure_cookies": "auto", "allow_images": True}
if os.path.exists(CFG_PATH):
    with open(CFG_PATH, encoding="utf-8") as _f:
        CFG.update(json.load(_f))
if not re.match(r"^[a-z0-9-]{3,40}$", str(CFG["admin_path"]).strip("/")):
    sys.exit("config.json: admin_path must be 3-40 lowercase letters, numbers or hyphens")
ADM = "/" + str(CFG["admin_path"]).strip("/")
DB = CFG["db"] if os.path.isabs(CFG["db"]) else os.path.join(HERE, CFG["db"])

SCHEMA = """
create table if not exists users(id integer primary key autoincrement, username text unique not null, pw text not null,
  role text not null default 'member', banned integer not null default 0, invite_code text, support integer not null default 0, created integer not null);
create table if not exists channels(id integer primary key autoincrement, name text unique not null, writable integer not null default 0);
create table if not exists messages(id integer primary key autoincrement, channel_id integer not null references channels(id) on delete cascade,
  user_id integer not null references users(id), body text not null, created integer not null);
create index if not exists msg_ch on messages(channel_id, id);
create table if not exists invites(code text primary key, max_uses integer not null, uses integer not null default 0, label text not null default '', created integer not null);
create table if not exists tickets(id integer primary key autoincrement, user_id integer not null references users(id) on delete cascade,
  subject text not null, status text not null default 'open', assigned_to integer references users(id) on delete set null, created integer not null, updated integer not null);
create table if not exists ticket_messages(id integer primary key autoincrement, ticket_id integer not null references tickets(id) on delete cascade,
  user_id integer not null references users(id), body text not null, created integer not null);
create index if not exists tm_t on ticket_messages(ticket_id, id);
create table if not exists sessions(tok text primary key, user_id integer not null references users(id) on delete cascade, csrf text not null, expires integer not null);
"""


def _hex(h, s, l):
    r, g, b = colorsys.hls_to_rgb(h / 360, l, s)
    return "#%02x%02x%02x" % (int(r * 255), int(g * 255), int(b * 255))


def lowpoly(w, h, cols, rows, h0, h1, sat, lmin, lmax, accent, seed):
    """Procedural low-poly artwork (triangles). Plain SVG: no scripts, no outside resources."""
    r = random.Random(seed)
    P = [[(i * w / cols + (0 if i in (0, cols) else r.uniform(-.38, .38) * w / cols),
           j * h / rows + (0 if j in (0, rows) else r.uniform(-.38, .38) * h / rows)) for i in range(cols + 1)] for j in range(rows + 1)]
    out = []
    for j in range(rows):
        for i in range(cols):
            a, b, c, d = P[j][i], P[j][i + 1], P[j + 1][i + 1], P[j + 1][i]
            for tri in (((a, b, c), (a, c, d)) if (i + j) % 2 else ((a, b, d), (b, c, d))):
                hue = h0 + (h1 - h0) * (((i + .5) / cols + (j + .5) / rows) / 2)
                col = _hex(185, sat, r.uniform(lmin, lmax)) if r.random() < accent else _hex(hue + r.uniform(-8, 8), sat, r.uniform(lmin, lmax))
                out.append("<polygon points='%s' fill='%s' stroke='%s' stroke-width='.8'/>" % (" ".join("%d,%d" % (x, y) for x, y in tri), col, col))
    return "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 %d %d' preserveAspectRatio='xMidYMid slice'>%s</svg>" % (w, h, "".join(out))


FAVICON = ("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'><polygon points='10,1 22,1 31,10 31,22 22,31 10,31 1,22 1,10' fill='#6e7bff'/>"
           "<rect x='9' y='15' width='14' height='10' fill='#fff'/><path d='M12 15v-3a4 4 0 0 1 8 0v3' stroke='#fff' stroke-width='2.4' fill='none'/></svg>")
ART = {"/bg.svg": lowpoly(1200, 700, 10, 6, 236, 276, .42, .10, .22, .07, 11),
       "/banner.svg": lowpoly(300, 90, 7, 2, 220, 282, .55, .30, .46, .14, 5), "/favicon.svg": FAVICON}


USER_RE = re.compile(r"^[a-z0-9_]{3,20}$")
IMG_RE = re.compile(r'<img\s+src="(https://[^"\s<>]{4,500})"(?:\s+alt="([^"<>]{0,100})")?\s*/?>', re.I)


def render_body(text, staff):
    """Escape everything. Only STAFF posts may contain <img src="https://..." alt="...">, rebuilt by us (no other HTML)."""
    if not (staff and CFG.get("allow_images")):
        return esc(text)
    out, pos = "", 0
    for m in IMG_RE.finditer(text):
        out += esc(text[pos:m.start()])
        out += '<img class="pic" src="%s" alt="%s" loading="lazy" referrerpolicy="no-referrer">' % (esc(m.group(1)), esc(m.group(2) or "image"))
        pos = m.end()
    return out + esc(text[pos:])


CHAN_RE = re.compile(r"^[a-z0-9-]{1,30}$")
now = lambda: int(time.time())
ts = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
esc = lambda s: html.escape(str(s), quote=True)
sha = lambda s: hashlib.sha256(s.encode()).hexdigest()


def db():
    c = sqlite3.connect(DB, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute("pragma foreign_keys=on")
    return c


def make_hash(pw, iters=None):
    iters = iters or ITER
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, iters)
    return "pbkdf2_sha256$%d$%s$%s" % (iters, base64.b64encode(salt).decode(), base64.b64encode(dk).decode())


def verify(pw, stored):
    try:
        algo, it, salt, h = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), base64.b64decode(salt), int(it))
        return hmac.compare_digest(base64.b64encode(dk).decode(), h)
    except Exception:
        return False


DUMMY = make_hash("x", 1000)
fails, flock = {}, threading.Lock()


def locked(name):
    with flock:
        n, t = fails.get(name, (0, 0))
        return n >= 5 and now() - t < 300


def note_fail(name):
    with flock:
        n, t = fails.get(name, (0, now()))
        fails[name] = (n + 1, now())


def init():
    c = db()
    c.execute("pragma journal_mode=wal")
    c.executescript(SCHEMA)
    if "writable" not in [r[1] for r in c.execute("pragma table_info(channels)")]:
        c.execute("alter table channels add column writable integer not null default 0")
    if c.execute("select count(*) from users").fetchone()[0] == 0 and CFG.get("admin_username") and CFG.get("admin_hash"):
        c.execute("insert into users(username,pw,role,created) values(?,?,'admin',?)", (CFG["admin_username"].lower(), CFG["admin_hash"], now()))
        c.execute("insert into channels(name) values('general')")
    c.commit()
    c.close()


def av(name):
    return '<span class="av c%d">%s</span>' % (sum(map(ord, name)) % 7, esc(name[:1].upper()))


CSS = """
:root{--bg:#1d2033;--panel:#242842;--rail:#14162a;--input:#2d3254;--hover:#30365c;--ink:#e6e8ff;--mute:#9aa0cf;--line:#3a4070;--acc:#6e7bff;--acc2:#4f5ce0;--bad:#ff5a6a;--c:6px}
*{box-sizing:border-box}
html,body{margin:0;min-height:100%}
body{color:var(--ink);font:15px/1.45 "Segoe UI",system-ui,-apple-system,Helvetica,Arial,sans-serif;
 background:url(/bg.svg) center/cover fixed,linear-gradient(120deg,rgba(110,123,255,.08) 0 35%,transparent 35% 100%),linear-gradient(60deg,transparent 0 55%,rgba(53,208,165,.06) 55% 100%),linear-gradient(170deg,#161831 0 40%,#1b1e3b 40% 70%,#15172e 70%) fixed}
a{color:var(--acc)}
button,input,select,textarea,.card,.menu,.panel,.badge{clip-path:polygon(var(--c) 0,calc(100% - var(--c)) 0,100% var(--c),100% calc(100% - var(--c)),calc(100% - var(--c)) 100%,var(--c) 100%,0 calc(100% - var(--c)),0 var(--c))}
.card,.panel{--c:16px}.badge{--c:3px}
input,select,textarea{width:100%;padding:.6rem .8rem;border:0;background:var(--input);color:var(--ink);font:inherit}
textarea{min-height:7rem;resize:vertical}
button,.btn{display:inline-block;padding:.5rem .95rem;border:0;color:var(--ink);font:inherit;cursor:pointer;text-decoration:none;background:linear-gradient(135deg,#565b86 0 50%,#4a4f78 50% 100%)}
button.p,.btn.p{background:linear-gradient(135deg,var(--acc) 0 50%,var(--acc2) 50% 100%);color:#fff}
button.d{background:linear-gradient(135deg,#5b2b45 0 50%,#4f2339 50% 100%);color:#ff8e9b}
:focus-visible{outline:2px solid var(--acc);outline-offset:-3px}
label{display:block;margin:.5rem 0 .2rem;color:var(--mute);font-size:.85rem}
.card{max-width:26rem;margin:8vh auto;padding:1.6rem;background:linear-gradient(160deg,#2a2f52 0 60%,#262a49 60% 100%)}
.card h1{margin:0 0 .4rem;font-size:1.5rem}.card p{color:var(--mute)}
.err{color:var(--bad);margin:.4rem 0}
.warn{border:1px solid var(--bad);padding:.5rem .7rem;font-size:.9rem;color:var(--ink);margin:.6rem 0}
details{margin:.8rem 0}summary{cursor:pointer;color:var(--acc)}
.small{font-size:.8rem;color:var(--mute)}
.app{display:grid;grid-template-columns:4.5rem 15rem minmax(0,1fr) 15rem;min-height:100vh}
.rail{background:var(--rail);padding:.8rem 0;display:flex;justify-content:center;align-items:flex-start}
.logo{width:3rem;height:3rem;display:grid;place-items:center;font-weight:700;font-size:1.25rem;color:#fff;background:linear-gradient(135deg,var(--acc) 0 50%,var(--acc2) 50% 100%);clip-path:polygon(30% 0,70% 0,100% 30%,100% 70%,70% 100%,30% 100%,0 70%,0 30%)}
.side{background:var(--panel);display:flex;flex-direction:column;position:sticky;top:0;height:100vh;overflow:auto}
.banner{min-height:5.6rem;display:flex;align-items:flex-end;padding:.8rem 1rem 1.1rem;font-weight:700;font-size:1.05rem;text-shadow:0 1px 4px #000c;overflow-wrap:anywhere;
 background:url(/banner.svg) center/cover,linear-gradient(115deg,#3a45c4 0 28%,#5b3fb0 28% 52%,#2f7f9b 52% 70%,#6a3fa8 70%);clip-path:polygon(0 0,100% 0,100% 80%,0 100%)}
.nav{flex:1;padding:.2rem .6rem}
.lbl{padding:.9rem .4rem .3rem;font-size:.7rem;font-weight:700;letter-spacing:.06em;color:var(--mute);text-transform:uppercase}
.ch{display:flex;align-items:center;gap:.5rem;padding:.4rem .6rem;color:var(--mute);text-decoration:none}
.ch:hover{background:var(--hover);color:var(--ink)}.ch.on{background:linear-gradient(135deg,#3d4686 0 50%,#343c74 50% 100%);color:#fff}
.spbar{padding:.3rem .6rem .5rem}
.cnt{margin-left:auto;background:var(--acc);color:#fff;font-size:.7rem;padding:0 .5rem;clip-path:polygon(4px 0,100% 0,calc(100% - 4px) 100%,0 100%)}
.me{display:flex;align-items:center;gap:.5rem;padding:.7rem .6rem .6rem;background:#181a30}
.me div{flex:1;min-width:0;line-height:1.15}.me small{color:var(--mute)}.me form{margin:0}.me button{padding:.3rem .55rem;font-size:.75rem}
.main{min-width:0;display:flex;flex-direction:column}
.top{display:flex;align-items:center;gap:.8rem;padding:.8rem 1rem;background:#20243f;box-shadow:0 2px 0 #14162a;position:sticky;top:0}
.top h1{margin:0;font-size:1rem;flex:1}.top small{color:var(--mute);font-weight:400;border-left:2px solid var(--line);padding-left:.7rem;margin-left:.7rem}
.content{padding:1rem;background:linear-gradient(rgba(22,24,46,.88),rgba(22,24,46,.88)),url(/bg.svg) center/cover;flex:1}
.m{display:flex;gap:1rem;padding:.5rem .3rem;position:relative}.m:hover{background:#242848}
.av{width:2.4rem;height:2.4rem;display:grid;place-items:center;color:#fff;font-weight:700;flex:none;background-image:linear-gradient(135deg,rgba(255,255,255,.24) 0 50%,rgba(0,0,0,.16) 50% 100%);clip-path:polygon(25% 0,75% 0,100% 50%,75% 100%,25% 100%,0 50%)}
.c0{background-color:#5865f2}.c1{background-color:#3ba55d}.c2{background-color:#eb459e}.c3{background-color:#d98a1c}.c4{background-color:#ed4245}.c5{background-color:#1abc9c}.c6{background-color:#9b59b6}
.mb{flex:1;min-width:0}.mb b{margin-right:.5rem}.mb time{color:var(--mute);font-size:.75rem}.body{white-space:pre-wrap;overflow-wrap:anywhere}
.m form{margin:0}.m .x{font-size:.75rem;padding:.15rem .6rem}
.mems{background:var(--panel);padding:.4rem .6rem;position:sticky;top:0;height:100vh;overflow:auto}
.mr{display:flex;align-items:center;gap:.6rem;padding:.3rem .4rem}.mr .av{width:2rem;height:2rem;font-size:.85rem}
.r-admin{color:#ffc857}.r-moderator{color:#35d0a5}
.tk{display:flex;gap:.8rem;align-items:center;padding:.7rem .9rem;margin-bottom:.5rem;background:var(--panel);color:var(--ink);text-decoration:none}
.pic{display:block;max-width:100%;max-height:420px;margin-top:.4rem;border-radius:6px}code{overflow-wrap:anywhere}.row select{flex:0 0 auto;width:auto}
.tk:hover{background:var(--hover)}.tk.closed{opacity:.6}.tk .t{flex:1;min-width:0;overflow-wrap:anywhere}.tk small{display:block;color:var(--mute)}
.pill{font-size:.65rem;padding:.1rem .5rem;background:var(--acc);color:#fff;text-transform:uppercase;letter-spacing:.04em}.pill.closed{background:#4a4f78}
.row{display:flex;gap:.5rem;align-items:center;flex-wrap:wrap}.row>*{margin:0}.row input[type=text]{flex:1;min-width:9rem}.row input[type=number]{width:5rem}
.muted{color:var(--mute)}
.panel{background:linear-gradient(160deg,#2a2f52 0 60%,#262a49 60% 100%);padding:1.1rem;margin-bottom:1rem}.panel h2{margin:0 0 .6rem;font-size:1.05rem}
.item{display:flex;gap:.6rem;align-items:center;padding:.55rem 0;border-top:1px solid var(--line);flex-wrap:wrap}.item>div{flex:1;min-width:10rem;overflow-wrap:anywhere}.item small{display:block;color:var(--mute)}
.item form{margin:0}.badge{font-size:.65rem;padding:.08rem .4rem;background:var(--acc);color:#fff;margin-left:.4rem}.badge.b{background:var(--bad)}
.ahead{display:flex;gap:.8rem;align-items:center;padding:1.3rem 1rem 2.2rem;background:url(/banner.svg) center/cover,linear-gradient(115deg,#3a45c4 0 28%,#5b3fb0 28% 52%,#2f7f9b 52% 70%,#6a3fa8 70%);clip-path:polygon(0 0,100% 0,100% 72%,0 100%);text-shadow:0 1px 4px #000c}
.ahead strong{flex:1;font-size:1.1rem}.ahead a{color:#fff}.ahead form{margin:0}
.amain{max-width:48rem;margin:-1.2rem auto 0;padding:0 1rem 1.5rem}
.morelink{display:none}
@media(max-width:860px){.app{display:block}.rail,.mems{display:none}.side{position:static;height:auto}.morelink{display:inline}.top{position:static}}
.top .tm{margin:0 0 0 auto;color:var(--ink);padding:.35rem .8rem;font-size:.8rem;cursor:pointer;background:linear-gradient(135deg,#565b86 0 50%,#4a4f78 50% 100%);clip-path:polygon(6px 0,calc(100% - 6px) 0,100% 6px,100% calc(100% - 6px),calc(100% - 6px) 100%,6px 100%,0 calc(100% - 6px),0 6px)}
.tmcb{position:absolute;width:1px;height:1px;padding:0;opacity:0;pointer-events:none;clip-path:none}
.tmcb:checked+.app{grid-template-columns:4.5rem 15rem minmax(0,1fr)}.tmcb:checked+.app .mems{display:none}
.tmcb:focus-visible+.app .tm{outline:2px solid var(--acc)}
.brand{display:flex;justify-content:center;margin-bottom:.6rem}.brand .logo{width:3.4rem;height:3.4rem}
.card h1{text-align:center}.card>p:first-of-type{text-align:center}
.foot{text-align:center;margin-top:1rem}
.m:hover .x{opacity:1}
.comp{margin:0 0 1rem}
@media(max-width:860px){.top .tm{display:none}}
"""


class H(http.server.BaseHTTPRequestHandler):
    server_version = "LockedCommunityChannel"
    sys_version = ""

    def log_message(self, *a):  # no access logs: no IP addresses are kept
        pass

    def do_GET(self):
        self.route("GET")

    def do_POST(self):
        self.route("POST")

    # ---------- plumbing ----------
    def cookie(self, name):
        try:
            return http.cookies.SimpleCookie(self.headers.get("Cookie", "")).get(name).value
        except Exception:
            return None

    def secure_cookie(self):
        s = CFG["secure_cookies"]
        return self.headers.get("X-Forwarded-Proto") == "https" if s == "auto" else bool(s)

    def setcookie(self, tok, clear=False):
        return "lcc=%s; Path=/; HttpOnly; SameSite=Strict; Max-Age=%d%s" % (tok, 0 if clear else 604800, "; Secure" if self.secure_cookie() else "")

    def headers_out(self, ctype, n, extra, cache):
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(n))
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'self'; img-src 'self'%s; form-action 'self'; base-uri 'none'; frame-ancestors 'none'" % (" https:" if CFG.get("allow_images") else ""))
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Permissions-Policy", "interest-cohort=(), geolocation=(), camera=(), microphone=()")
        self.send_header("Cache-Control", cache)
        if self.headers.get("X-Forwarded-Proto") == "https":
            self.send_header("Strict-Transport-Security", "max-age=31536000")
        onion = (CFG.get("onion_address") or "").strip()
        host = (self.headers.get("Host") or "").split(":")[0].lower()
        if onion and not host.endswith(".onion"):
            self.send_header("Onion-Location", "http://" + onion + self.path)
        for k, v in extra:
            self.send_header(k, v)

    def send(self, code, body, ctype="text/html; charset=utf-8", extra=(), cache="no-store"):
        b = body.encode()
        self.send_response(code)
        self.headers_out(ctype, len(b), extra, cache)
        self.end_headers()
        self.wfile.write(b)

    def redirect(self, to, extra=()):
        self.send_response(303)
        self.send_header("Location", to)
        self.headers_out("text/plain", 0, extra, "no-store")
        self.end_headers()

    def route(self, method):
        self.db = None
        try:
            u = urllib.parse.urlsplit(self.path)
            self.p = u.path
            self.q = urllib.parse.parse_qs(u.query)
            self.form = {}
            if method == "POST":
                n = int(self.headers.get("Content-Length") or 0)
                if n > 65536:
                    return self.page_err(413, "That request is too large.")
                raw = self.rfile.read(n).decode("utf-8", "replace")
                self.form = {k: v[0] for k, v in urllib.parse.parse_qs(raw, keep_blank_values=True).items()}
            self.db = db()
            self.user = None
            tok = self.cookie("lcc")
            if tok:
                self.user = self.db.execute("select u.*, s.csrf as csrf from sessions s join users u on u.id=s.user_id where s.tok=? and s.expires>? and u.banned=0", (sha(tok), now())).fetchone()
            self.dispatch(method)
        except Exception as e:
            sys.stderr.write("error: %r\n" % (e,))
            try:
                self.page_err(500, "Something went wrong.")
            except Exception:
                pass
        finally:
            if self.db:
                self.db.close()

    def dispatch(self, method):
        p = self.p
        if method == "GET" and p == "/style.css":
            return self.send(200, CSS, "text/css; charset=utf-8", cache="max-age=3600")
        if method == "GET" and p in ART:
            return self.send(200, ART[p], "image/svg+xml", cache="max-age=86400")
        for m, pat, fn in ROUTES:
            if m == method:
                mt = re.match(pat, p)
                if mt:
                    return fn(self, *mt.groups())
        self.page_err(404, "Page not found.")

    def need_user(self):
        if not self.user:
            self.redirect("/")
            return False
        return True

    def need_post(self):
        if not self.user:
            self.page_err(403, "Please log in first.")
            return False
        if not hmac.compare_digest(self.form.get("csrf", ""), self.user["csrf"]):
            self.page_err(403, "That form expired. Go back, reload the page and try again.")
            return False
        return True

    # ---------- roles ----------
    def staff(self):
        return bool(self.user) and self.user["role"] in ("admin", "moderator")

    def admin(self):
        return bool(self.user) and self.user["role"] == "admin"

    def support_all(self):
        return self.admin() or (bool(self.user) and self.user["role"] == "moderator" and self.user["support"])

    def can_handle(self, t):
        return self.support_all() or (self.staff() and t["assigned_to"] == self.user["id"])

    def can_see(self, t):
        return t["user_id"] == self.user["id"] or self.can_handle(t)

    # ---------- html helpers ----------
    def form_(self, action, inner, cls=""):
        return '<form method="post" action="%s"%s><input type="hidden" name="csrf" value="%s">%s</form>' % (action, ' class="%s"' % cls if cls else "", esc(self.user["csrf"]), inner)

    def doc(self, title, body):
        return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
                '<meta name="robots" content="noindex,nofollow,noarchive"><meta name="referrer" content="no-referrer"><title>%s</title>'
                '<link rel="stylesheet" href="/style.css"><link rel="icon" href="/favicon.svg" type="image/svg+xml"></head><body>%s</body></html>' % (esc(title), body))

    def page_err(self, code, msg):
        self.send(code, self.doc("Error", '<div class="card"><h1>%s</h1><p>%s</p><p><a href="/">Back to the start</a></p></div>' % (code, esc(msg))), cache="no-store")

    def members_html(self):
        rows = self.db.execute("select username, role from users where banned=0 order by username").fetchall()
        out = ""
        for role, label in (("admin", "Admin"), ("moderator", "Moderators"), ("member", "Members")):
            L = [r for r in rows if r["role"] == role]
            if L:
                out += '<div class="lbl">%s - %d</div>' % (label, len(L)) + "".join('<div class="mr">%s<span class="r-%s">%s</span></div>' % (av(r["username"]), role, esc(r["username"])) for r in L)
        return out

    def shell(self, title, header, content, active=None, code=200):
        chans = self.db.execute("select id, name from channels order by id").fetchall()
        links = "".join('<a class="ch%s" href="/c/%d"># %s</a>' % (" on" if active == c["id"] else "", c["id"], esc(c["name"])) for c in chans)
        count = ""
        if self.staff():
            n = sum(1 for t in self.visible_tickets() if t["status"] == "open" and t["user_id"] != self.user["id"])
            if n:
                count = '<span class="cnt">%d</span>' % n
        u = self.user
        side = ('<div class="banner">%s</div><div class="nav"><div class="lbl">Channels</div>%s</div>'
                '<div class="spbar"><a class="ch%s" href="/support">Support%s</a><a class="ch morelink" href="/members">Members</a></div>'
                '<div class="me">%s<div><b>%s</b><br><small>%s</small></div>%s</div>') % (
            esc(CFG["name"]), links or '<span class="small">No channels yet</span>', " on" if active == "support" else "", count, av(u["username"]), esc(u["username"]), u["role"].capitalize(), self.form_("/logout", '<button>Log out</button>'))
        body = ('<input type="checkbox" id="tm" class="tmcb" aria-label="Hide the member list"><div class="app"><div class="rail"><div class="logo">%s</div></div><nav class="side">%s</nav>'
                '<main class="main"><div class="top">%s<label class="tm" for="tm">Members</label></div><div class="content">%s</div></main><aside class="mems">%s</aside></div>') % (
            esc(CFG["name"][:1].upper()), side, header, content, self.members_html())
        self.send(code, self.doc(title + " - " + CFG["name"], body))

    def login_page(self, nxt="", err="", jerr="", openj=False, vals=None):
        v = vals or {}
        return self.doc(CFG["name"], (
            '<div class="card"><div class="brand"><div class="logo">%s</div></div><h1>%s</h1><p>Log in to continue.</p>%s'
            '<form method="post" action="/login"><input type="hidden" name="next" value="%s">'
            '<label for="lu">Username</label><input id="lu" name="username" autocomplete="username" maxlength="20" required value="%s">'
            '<label for="lp">Password</label><input id="lp" name="password" type="password" autocomplete="current-password" required>'
            '<p><button class="p">Log in</button></p></form>'
            '<details%s><summary>Got an invite code?</summary>%s'
            '<form method="post" action="/join"><label for="ji">Insert invite code</label><input id="ji" name="invite" autocomplete="off" required value="%s">'
            '<label for="ju">Create username</label><input id="ju" name="username" autocomplete="off" maxlength="20" required value="%s">'
            '<label for="jp">Create password (8 or more characters)</label><input id="jp" name="password" type="password" autocomplete="new-password" required>'
            '<p class="warn"><b>Don\'t lose your password.</b> There is no password reset, so if you forget it your account can\'t be recovered. Save it somewhere safe.</p>'
            '<p><button class="p">Create account</button></p></form></details>'
            '<p class="small">This site works without JavaScript, so you can keep it turned off.</p><p class="small foot">Locked Community Channel &middot; open source &middot; private by design</p></div>') % (
            esc(CFG["name"][:1].upper()), esc(CFG["name"]), '<p class="err">%s</p>' % esc(err) if err else "", esc(nxt), esc(v.get("lu", "")), " open" if openj else "",
            '<p class="err">%s</p>' % esc(jerr) if jerr else "", esc(v.get("ji", "")), esc(v.get("ju", ""))))

    # ---------- auth ----------
    def home(self):
        if self.user:
            c = self.db.execute("select id from channels order by id limit 1").fetchone()
            return self.redirect("/c/%d" % c["id"] if c else "/support")
        self.send(200, self.login_page())

    def do_login(self):
        name = self.form.get("username", "").strip().lower()
        pw = self.form.get("password", "")
        nxt = self.form.get("next", "")
        if locked(name):
            return self.send(429, self.login_page(nxt, "Too many failed attempts. Please wait a few minutes and try again."))
        row = self.db.execute("select * from users where username=?", (name,)).fetchone()
        ok = verify(pw, row["pw"] if row else DUMMY) and row is not None
        if not ok:
            note_fail(name)
            time.sleep(0.5)
            return self.send(401, self.login_page(nxt, "Invalid username or password.", vals={"lu": name}))
        if row["banned"]:
            return self.send(403, self.login_page(nxt, "You are banned from this community."))
        with flock:
            fails.pop(name, None)
        tok = secrets.token_urlsafe(32)
        self.db.execute("insert into sessions values(?,?,?,?)", (sha(tok), row["id"], secrets.token_urlsafe(24), now() + 7 * 86400))
        self.db.commit()
        dest = nxt if re.match(r"^/[A-Za-z0-9_\-/]*$", nxt) and not nxt.startswith("//") else "/"
        self.redirect(dest, [("Set-Cookie", self.setcookie(tok))])

    def do_join(self):
        code = self.form.get("invite", "").strip().lower()
        name = self.form.get("username", "").strip().lower()
        pw = self.form.get("password", "")
        vals = {"ji": code, "ju": name}
        if not USER_RE.match(name):
            return self.send(400, self.login_page("", "", "Username must be 3-20 letters, numbers or underscores.", True, vals))
        if not (8 <= len(pw) <= 200):
            return self.send(400, self.login_page("", "", "Password needs at least 8 characters.", True, vals))
        c = self.db
        try:
            c.execute("begin immediate")
            if c.execute("update invites set uses=uses+1 where code=? and uses<max_uses", (code,)).rowcount != 1:
                c.execute("rollback")
                time.sleep(1)
                return self.send(400, self.login_page("", "", "Invite code is invalid or used up.", True, vals))
            cur = c.execute("insert into users(username,pw,invite_code,created) values(?,?,?,?)", (name, make_hash(pw), code, now()))
            uid = cur.lastrowid
            tok = secrets.token_urlsafe(32)
            c.execute("insert into sessions values(?,?,?,?)", (sha(tok), uid, secrets.token_urlsafe(24), now() + 7 * 86400))
            c.execute("commit")
        except sqlite3.IntegrityError:
            c.execute("rollback")
            return self.send(400, self.login_page("", "", "That username is already taken. Please choose a different one.", True, vals))
        self.redirect("/", [("Set-Cookie", self.setcookie(tok))])

    def do_logout(self):
        if self.need_post():
            self.db.execute("delete from sessions where tok=?", (sha(self.cookie("lcc") or ""),))
            self.db.commit()
            self.redirect("/", [("Set-Cookie", self.setcookie("", True))])

    # ---------- channels ----------
    def channel(self, cid, notice=""):
        if not self.need_user():
            return
        ch = self.db.execute("select * from channels where id=?", (cid,)).fetchone()
        if not ch:
            return self.page_err(404, "That channel doesn't exist.")
        try:
            before = int(self.q.get("before", ["0"])[0])
        except ValueError:
            before = 0
        rows = self.db.execute("select m.*, u.username, u.role from messages m join users u on u.id=m.user_id where m.channel_id=? and (?=0 or m.id<?) order by m.id desc limit 31", (cid, before, before)).fetchall()
        more = len(rows) > 30
        rows = rows[:30]
        comp = ""
        can = self.staff() or bool(ch["writable"])
        if can:
            comp = self.form_("/c/%d/post" % cid, '<label for="mb">Post to #%s</label><div class="row"><input type="text" id="mb" name="body" maxlength="2000" autocomplete="off" required><button class="p">Post</button></div>' % esc(ch["name"]), "comp")
        else:
            comp = '<p class="muted">This channel is read-only. Only admins and moderators can post here. To contact them, use <a href="/support">Support</a>.</p>'
        msgs = ""
        for m in rows:
            dele = self.form_("/c/%d/delete/%d" % (cid, m["id"]), '<button class="d x">Delete</button>') if self.staff() else ""
            msgs += '<div class="m">%s<div class="mb"><b class="r-%s">%s</b><time>%s</time><div class="body">%s</div></div>%s</div>' % (av(m["username"]), m["role"], esc(m["username"]), ts(m["created"]), render_body(m["body"], m["role"] in ("admin", "moderator")), dele)
        if not rows:
            msgs = '<p class="muted">Nothing here yet.</p>'
        nav = '<p><a href="/c/%d">Refresh</a>%s</p>' % (cid, ' &middot; <a href="/c/%d?before=%d">Older messages</a>' % (cid, rows[-1]["id"]) if more else "")
        head = '<h1># %s%s</h1>' % (esc(ch["name"]), "" if can else "<small>Read-only</small>")
        self.shell("# " + ch["name"], head, comp + msgs + nav, active=cid)

    def post_msg(self, cid):
        if not self.need_post():
            return
        body = self.form.get("body", "").strip()
        ch = self.db.execute("select * from channels where id=?", (cid,)).fetchone()
        if not ch:
            return self.page_err(404, "That channel doesn't exist.")
        if not (self.staff() or ch["writable"]):
            return self.page_err(403, "Only admins and moderators can post here.")
        if not (1 <= len(body) <= 2000):
            return self.page_err(400, "A post must be between 1 and 2000 characters.")
        self.db.execute("insert into messages(channel_id,user_id,body,created) values(?,?,?,?)", (cid, self.user["id"], body, now()))
        self.db.commit()
        self.redirect("/c/%d" % cid)

    def del_msg(self, cid, mid):
        if not self.need_post():
            return
        if not self.staff():
            return self.page_err(403, "Only admins and moderators can delete posts.")
        self.db.execute("delete from messages where id=? and channel_id=?", (mid, cid))
        self.db.commit()
        self.redirect("/c/%d" % cid)

    def members_page(self):
        if self.need_user():
            self.shell("Members", "<h1>Members</h1>", self.members_html())

    # ---------- support tickets ----------
    def visible_tickets(self):
        if self.support_all():
            rows = self.db.execute("select t.*, u.username from tickets t join users u on u.id=t.user_id").fetchall()
        else:
            rows = self.db.execute("select t.*, u.username from tickets t join users u on u.id=t.user_id where t.user_id=? or (t.assigned_to=? and ?=1)", (self.user["id"], self.user["id"], 1 if self.staff() else 0)).fetchall()
        return sorted(rows, key=lambda t: (t["status"] != "open", -t["updated"]))

    def asg(self, t):
        if t["assigned_to"] == self.user["id"]:
            return "assigned to you"
        if t["assigned_to"]:
            r = self.db.execute("select username from users where id=?", (t["assigned_to"],)).fetchone()
            return "assigned to " + (r["username"] if r else "unknown")
        return "unassigned"

    def support(self):
        if not self.need_user():
            return
        tk = self.visible_tickets()
        inbox = self.support_all() or any(t["user_id"] != self.user["id"] for t in tk)
        if self.support_all():
            intro = "Tickets from members. Only the admin, moderators the admin has given ticket access to, and the moderator a ticket is assigned to can see them."
        elif inbox:
            intro = "Tickets the admin has assigned to you appear here, along with any of your own."
        else:
            intro = "This is how you contact the admin. Open a ticket and only the admin and the moderators they have chosen can see it. Tickets are not end-to-end encrypted, so never include your password."
        out = '<p class="muted">%s</p><p><a class="btn p" href="/support/new">New ticket</a></p>' % esc(intro)
        if not tk:
            out += '<p class="muted">%s</p>' % ("No tickets yet." if inbox else "You have no tickets yet.")
        for t in tk:
            who = ("from %s &middot; " % esc(t["username"])) if t["user_id"] != self.user["id"] else ""
            a = (self.asg(t) + " &middot; ") if (self.support_all() or t["assigned_to"] == self.user["id"]) else ""
            out += '<a class="tk%s" href="/support/%d"><div class="t"><b>%s</b><small>%s%supdated %s</small></div><span class="pill%s">%s</span></a>' % (
                " closed" if t["status"] == "closed" else "", t["id"], esc(t["subject"]), who, a, ts(t["updated"]), " closed" if t["status"] == "closed" else "", t["status"])
        self.shell("Support", "<h1>%s</h1>" % ("Support inbox" if inbox else "Support"), out, active="support")

    def ticket_new(self, err="", vals=None):
        if not self.need_user():
            return
        v = vals or {}
        f = self.form_("/support/new", '<p class="muted">Only the admin and moderators with ticket access can see this. It is not end-to-end encrypted, so do not include passwords.</p>%s'
                       '<label for="ts">Subject</label><input id="ts" name="subject" maxlength="100" required value="%s">'
                       '<label for="tb">Describe the problem</label><textarea id="tb" name="body" maxlength="2000" required>%s</textarea>'
                       '<p><button class="p">Send to support</button> <a class="btn" href="/support">Cancel</a></p>' % ('<p class="err">%s</p>' % esc(err) if err else "", esc(v.get("subject", "")), esc(v.get("body", ""))))
        self.shell("New ticket", "<h1>New ticket</h1>", f, active="support", code=400 if err else 200)

    def ticket_create(self):
        if not self.need_post():
            return
        sub, body = self.form.get("subject", "").strip()[:100], self.form.get("body", "").strip()
        if not sub or not body or len(body) > 2000:
            return self.ticket_new("Add a subject and a message (up to 2000 characters).", self.form)
        if self.db.execute("select count(*) from tickets where user_id=? and status='open'", (self.user["id"],)).fetchone()[0] >= 1:
            return self.ticket_new("You already have an open ticket. Please wait for a reply, or close it, before opening another.", self.form)
        cur = self.db.execute("insert into tickets(user_id,subject,created,updated) values(?,?,?,?)", (self.user["id"], sub, now(), now()))
        self.db.execute("insert into ticket_messages(ticket_id,user_id,body,created) values(?,?,?,?)", (cur.lastrowid, self.user["id"], body, now()))
        self.db.commit()
        self.redirect("/support/%d" % cur.lastrowid)

    def get_ticket(self, tid):
        t = self.db.execute("select t.*, u.username from tickets t join users u on u.id=t.user_id where t.id=?", (tid,)).fetchone()
        if not t or not self.can_see(t):
            self.page_err(404, "That ticket doesn't exist.")
            return None
        return t

    def ticket_view(self, tid, err=""):
        if not self.need_user():
            return
        t = self.get_ticket(int(tid))
        if not t:
            return
        msgs = self.db.execute("select m.*, u.username, u.role from ticket_messages m join users u on u.id=m.user_id where m.ticket_id=? order by m.id", (t["id"],)).fetchall()
        out = '<p><a href="/support">&larr; Back to tickets</a></p><div class="tk"><div class="t"><b>Ticket #%d</b><small>from %s</small>' % (t["id"], esc(t["username"]))
        if t["assigned_to"] and not self.admin() and self.can_handle(t):
            out += "<small>Assigned to %s</small>" % ("you" if t["assigned_to"] == self.user["id"] else esc(self.asg(t)[12:]))
        out += '</div><span class="pill%s">%s</span>' % (" closed" if t["status"] == "closed" else "", t["status"])
        if self.can_handle(t):
            out += self.form_("/support/%d/status" % t["id"], '<button class="%s">%s</button>' % ("d" if t["status"] == "open" else "p", "Close ticket" if t["status"] == "open" else "Reopen"))
        out += "</div>"
        if self.admin():
            mods = self.db.execute("select id, username from users where role='moderator' and banned=0 order by username").fetchall()
            opts = '<option value="">Unassigned</option>' + "".join('<option value="%d"%s>%s</option>' % (m["id"], " selected" if m["id"] == t["assigned_to"] else "", esc(m["username"])) for m in mods)
            out += self.form_("/support/%d/assign" % t["id"], '<div class="row"><label for="as">Assigned to</label><select id="as" name="to">%s</select><button>Assign</button></div>' % opts)
        for m in msgs:
            out += '<div class="m">%s<div class="mb"><b class="r-%s">%s</b><time>%s</time><div class="body">%s</div></div></div>' % (av(m["username"]), m["role"], esc(m["username"]), ts(m["created"]), esc(m["body"]))
        if err:
            out += '<p class="err">%s</p>' % esc(err)
        if t["status"] == "open":
            out += self.form_("/support/%d/reply#reply" % t["id"], '<label for="reply">Reply</label><textarea id="reply" name="body" maxlength="2000" required></textarea><p><button class="p">Send reply</button></p>')
        else:
            out += '<p class="muted">This ticket is closed.%s</p>' % (" Reopen it to reply." if self.can_handle(t) else "")
        self.shell("Ticket #%d" % t["id"], "<h1>%s</h1>" % esc(t["subject"]), out, active="support")

    def ticket_reply(self, tid):
        if not self.need_post():
            return
        t = self.get_ticket(int(tid))
        if not t:
            return
        body = self.form.get("body", "").strip()
        if t["status"] != "open":
            return self.ticket_view(tid, "This ticket is closed.")
        if not (1 <= len(body) <= 2000):
            return self.ticket_view(tid, "A reply must be between 1 and 2000 characters.")
        self.db.execute("insert into ticket_messages(ticket_id,user_id,body,created) values(?,?,?,?)", (t["id"], self.user["id"], body, now()))
        self.db.execute("update tickets set updated=? where id=?", (now(), t["id"]))
        self.db.commit()
        self.redirect("/support/%d" % t["id"])

    def ticket_status(self, tid):
        if not self.need_post():
            return
        t = self.get_ticket(int(tid))
        if not t:
            return
        if not self.can_handle(t):
            return self.page_err(403, "You can't change this ticket.")
        self.db.execute("update tickets set status=? where id=?", ("closed" if t["status"] == "open" else "open", t["id"]))
        self.db.commit()
        self.redirect("/support/%d" % t["id"])

    def ticket_assign(self, tid):
        if not self.need_post():
            return
        t = self.get_ticket(int(tid))
        if not t:
            return
        if not self.admin():
            return self.page_err(403, "Only the admin can assign tickets.")
        to = self.form.get("to", "")
        if to:
            m = self.db.execute("select id from users where id=? and role='moderator' and banned=0", (to if to.isdigit() else -1,)).fetchone()
            if not m:
                return self.page_err(400, "Tickets can only be assigned to moderators.")
            to = m["id"]
        else:
            to = None
        self.db.execute("update tickets set assigned_to=? where id=?", (to, t["id"]))
        self.db.commit()
        self.redirect("/support/%d" % t["id"])

    # ---------- admin ----------
    def admin_gate(self):
        if not self.user:
            self.send(200, self.login_page(nxt=ADM + "/"))
            return False
        if not self.admin():
            self.page_err(404, "Page not found.")
            return False
        return True

    def admin_post(self):
        if not self.user or not self.admin():
            self.page_err(404, "Page not found.")
            return False
        return self.need_post()

    def confirm_page(self, msg, action, yes):
        body = '<div class="card"><h1>Are you sure?</h1><p>%s</p>%s<p><a class="btn" href="%s/">Cancel</a></p></div>' % (
            esc(msg), self.form_(action, '<input type="hidden" name="confirm" value="1"><button class="d">%s</button>' % esc(yes)), ADM)
        self.send(200, self.doc("Confirm", body))

    def admin_page(self):
        if not self.admin_gate():
            return
        d = self.db
        chans = "".join('<div class="item"><div># %s<small>%s</small></div>%s%s</div>' % (esc(c["name"]), "Members can post" if c["writable"] else "Read-only (staff post)", self.form_("%s/channels/%d/mode" % (ADM, c["id"]), '<button>%s</button>' % ("Make read-only" if c["writable"] else "Let members post")), self.form_("%s/channels/%d/delete" % (ADM, c["id"]), '<button class="d">Delete</button>'))
                        for c in d.execute("select * from channels order by id"))
        invs = "".join('<div class="item"><div>%s (%s)<small>%d of %d used%s</small></div>%s</div>' % (
            esc(i["label"] or "No reference"), esc(i["code"]), i["uses"], i["max_uses"], " - used up" if i["uses"] >= i["max_uses"] else "",
            self.form_("%s/invites/%s/delete" % (ADM, esc(i["code"])), '<button class="d">Delete</button>')) for i in d.execute("select * from invites order by created desc"))
        labels = {i["code"]: i["label"] or "no reference" for i in d.execute("select code,label from invites")}
        mem = ""
        for m in d.execute("select * from users order by username"):
            badges = ""
            if m["role"] != "member":
                badges += '<span class="badge">%s</span>' % m["role"].capitalize()
            if m["role"] == "moderator" and m["support"]:
                badges += '<span class="badge">Tickets</span>'
            if m["banned"]:
                badges += '<span class="badge b">Banned</span>'
            sub = ("Joined with invite: %s (%s)" % (esc(labels.get(m["invite_code"], "deleted invite")), esc(m["invite_code"]))) if m["invite_code"] else ""
            acts = ""
            if m["role"] != "admin":
                acts += self.form_("%s/members/%d/role" % (ADM, m["id"]), '<button>%s</button>' % ("Remove moderator" if m["role"] == "moderator" else "Make moderator"))
                if m["role"] == "moderator":
                    acts += self.form_("%s/members/%d/support" % (ADM, m["id"]), '<button>%s</button>' % ("Remove ticket access" if m["support"] else "Give ticket access"))
                acts += self.form_("%s/members/%d/%s" % (ADM, m["id"], "unban" if m["banned"] else "ban"), '<button class="%s">%s</button>' % ("" if m["banned"] else "d", "Unban" if m["banned"] else "Ban"))
            mem += '<div class="item"><div>%s%s<small>%s</small></div>%s</div>' % (esc(m["username"]), badges, sub, acts)
        tk = d.execute("select status, assigned_to from tickets").fetchall()
        op = [t for t in tk if t["status"] == "open"]
        info = "%d open ticket%s, %d unassigned (%d in total). Open the community page and use Support to answer tickets or assign one to a moderator. Only you, moderators with ticket access, and the moderator a ticket is assigned to can see tickets." % (len(op), "" if len(op) == 1 else "s", sum(1 for t in op if not t["assigned_to"]), len(tk))
        body = ('<div class="ahead"><strong>%s admin</strong><a href="/">Open community</a>%s</div><div class="amain">'
                '<div class="panel"><h2>Channels</h2>%s<div class="item"><div>%s</div></div>%s</div>'
                '<div class="panel"><h2>Invite codes</h2>%s<p class="small">The number is how many people can use the code (1 to 100). The reference is just for you, so you can tell whose code it is.</p>%s</div>'
                '<div class="panel"><h2>Support tickets</h2><p class="muted">%s</p></div><div class="panel"><h2>Members</h2>%s</div></div>') % (
            esc(CFG["name"]), self.form_("/logout", '<button>Log out</button>'), chans or '<p class="muted">No channels yet. Add one below.</p>',
            self.form_(ADM + "/channels/add", '<div class="row"><input type="text" name="name" placeholder="new-channel" maxlength="30" required aria-label="New channel name"><select name="mode" aria-label="Who can post"><option value="0">Read-only</option><option value="1">Members can post</option></select><button class="p">Add channel</button></div>'), "",
            self.form_(ADM + "/invites/create", '<div class="row"><input type="text" name="label" placeholder="Reference, e.g. Sam\'s friends" maxlength="60" aria-label="Reference"><input type="number" name="uses" value="1" min="1" max="100" aria-label="Number of uses"><button class="p">Create invite</button></div>'),
            invs or '<p class="muted">No invites yet.</p>', esc(info), mem)
        self.send(200, self.doc("Admin - " + CFG["name"], body))

    def adm_chan_add(self):
        if not self.admin_post():
            return
        name = self.form.get("name", "").strip().lower().replace(" ", "-")
        if not CHAN_RE.match(name):
            return self.page_err(400, "Channel names use 1-30 lowercase letters, numbers or hyphens.")
        try:
            self.db.execute("insert into channels(name,writable) values(?,?)", (name, 1 if self.form.get("mode") == "1" else 0))
            self.db.commit()
        except sqlite3.IntegrityError:
            return self.page_err(400, "A channel with that name already exists.")
        self.redirect(ADM + "/")

    def adm_chan_mode(self, cid):
        if not self.admin_post():
            return
        self.db.execute("update channels set writable = 1 - writable where id=?", (cid,))
        self.db.commit()
        self.redirect(ADM + "/")

    def adm_chan_del(self, cid):
        if not self.admin_post():
            return
        c = self.db.execute("select name from channels where id=?", (cid,)).fetchone()
        if not c:
            return self.redirect(ADM + "/")
        if self.form.get("confirm") != "1":
            return self.confirm_page("Delete #%s and all its posts? This can't be undone." % c["name"], "%s/channels/%s/delete" % (ADM, cid), "Yes, delete it")
        self.db.execute("delete from channels where id=?", (cid,))
        self.db.commit()
        self.redirect(ADM + "/")

    def adm_inv_create(self):
        if not self.admin_post():
            return
        try:
            n = max(1, min(100, int(self.form.get("uses", "1"))))
        except ValueError:
            n = 1
        code = "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(8))
        self.db.execute("insert into invites(code,max_uses,label,created) values(?,?,?,?)", (code, n, self.form.get("label", "").strip()[:60], now()))
        self.db.commit()
        self.redirect(ADM + "/")

    def adm_inv_del(self, code):
        if self.admin_post():
            self.db.execute("delete from invites where code=?", (code,))
            self.db.commit()
            self.redirect(ADM + "/")

    def member_row(self, uid):
        r = self.db.execute("select * from users where id=?", (uid,)).fetchone()
        return r if r and r["role"] != "admin" else None

    def adm_role(self, uid):
        if not self.admin_post():
            return
        m = self.member_row(uid)
        if m:
            if m["role"] == "moderator":
                self.db.execute("update users set role='member', support=0 where id=?", (uid,))
                self.db.execute("update tickets set assigned_to=null where assigned_to=?", (uid,))
            else:
                self.db.execute("update users set role='moderator' where id=?", (uid,))
            self.db.commit()
        self.redirect(ADM + "/")

    def adm_support(self, uid):
        if not self.admin_post():
            return
        m = self.member_row(uid)
        if m and m["role"] == "moderator":
            self.db.execute("update users set support=? where id=?", (0 if m["support"] else 1, uid))
            self.db.commit()
        self.redirect(ADM + "/")

    def adm_ban(self, uid):
        if not self.admin_post():
            return
        m = self.member_row(uid)
        if not m:
            return self.redirect(ADM + "/")
        if self.form.get("confirm") != "1":
            return self.confirm_page("Ban %s? They will be logged out and can't log in again until you unban them." % m["username"], "%s/members/%s/ban" % (ADM, uid), "Yes, ban them")
        self.db.execute("update users set banned=1 where id=?", (uid,))
        self.db.execute("delete from sessions where user_id=?", (uid,))
        self.db.commit()
        self.redirect(ADM + "/")

    def adm_unban(self, uid):
        if self.admin_post():
            if self.member_row(uid):
                self.db.execute("update users set banned=0 where id=?", (uid,))
                self.db.commit()
            self.redirect(ADM + "/")


A = re.escape(ADM)
ROUTES = [
    ("GET", r"^/$", H.home), ("POST", r"^/login$", H.do_login), ("POST", r"^/join$", H.do_join), ("POST", r"^/logout$", H.do_logout),
    ("GET", r"^/c/(\d+)$", lambda s, c: s.channel(int(c))), ("POST", r"^/c/(\d+)/post$", lambda s, c: s.post_msg(int(c))),
    ("POST", r"^/c/(\d+)/delete/(\d+)$", lambda s, c, m: s.del_msg(int(c), int(m))), ("GET", r"^/members$", H.members_page),
    ("GET", r"^/support$", H.support), ("GET", r"^/support/new$", H.ticket_new), ("POST", r"^/support/new$", H.ticket_create),
    ("GET", r"^/support/(\d+)$", H.ticket_view), ("POST", r"^/support/(\d+)/reply$", H.ticket_reply),
    ("POST", r"^/support/(\d+)/status$", H.ticket_status), ("POST", r"^/support/(\d+)/assign$", H.ticket_assign),
    ("GET", r"^" + A + r"/?$", H.admin_page), ("POST", r"^" + A + r"/channels/add$", H.adm_chan_add),
    ("POST", r"^" + A + r"/channels/(\d+)/delete$", H.adm_chan_del), ("POST", r"^" + A + r"/channels/(\d+)/mode$", lambda s, c: s.adm_chan_mode(int(c))), ("POST", r"^" + A + r"/invites/create$", H.adm_inv_create),
    ("POST", r"^" + A + r"/invites/([a-z0-9]+)/delete$", H.adm_inv_del), ("POST", r"^" + A + r"/members/(\d+)/role$", H.adm_role),
    ("POST", r"^" + A + r"/members/(\d+)/support$", H.adm_support), ("POST", r"^" + A + r"/members/(\d+)/ban$", H.adm_ban),
    ("POST", r"^" + A + r"/members/(\d+)/unban$", H.adm_unban),
]


def create_admin():
    init()
    name = input("Admin username: ").strip().lower()
    if not USER_RE.match(name):
        sys.exit("Usernames use 3-20 lowercase letters, numbers or underscores.")
    pw = getpass.getpass("Password (8+ characters): ")
    if len(pw) < 8 or pw != getpass.getpass("Repeat password: "):
        sys.exit("Passwords must match and be at least 8 characters.")
    c = db()
    try:
        c.execute("insert into users(username,pw,role,created) values(?,?,'admin',?)", (name, make_hash(pw), now()))
        c.execute("insert or ignore into channels(name) values('general')")
        c.commit()
    except sqlite3.IntegrityError:
        sys.exit("That username already exists.")
    print("Admin created. Log in at the site, then open %s/" % ADM)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "create-admin":
        return create_admin()
    init()
    srv = http.server.ThreadingHTTPServer((CFG["host"], int(CFG["port"])), H)
    print("Locked Community Channel (Lite) is running on http://%s:%s (admin page: %s/)" % (CFG["host"], CFG["port"], ADM))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
