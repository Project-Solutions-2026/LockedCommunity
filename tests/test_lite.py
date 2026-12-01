#!/usr/bin/env python3
"""End-to-end tests for the Lite edition (lcc_lite.py). Standard library only.

Run from the project folder:   python3 tests/test_lite.py

It starts a throwaway server on a free port with a temporary database, then drives it over HTTP like a browser
would (cookies, forms, CSRF tokens) and checks the rules, the security headers and the refusals. Exit code 0 = all passed.
"""
import http.client, json, os, re, socket, subprocess, sys, tempfile, time, urllib.parse

sys.dont_write_bytecode = True
ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lite")
os.environ["LCC_ITER"] = "1000"  # fast password hashing for tests only
sys.path.insert(0, ROOT)
import lcc_lite as L

s = socket.socket(); s.bind(("127.0.0.1", 0)); PORT = s.getsockname()[1]; s.close()
TMP = tempfile.mkdtemp()
CFG = {"name": "Test Board", "admin_path": "backstage", "port": PORT, "db": TMP + "/t.db", "admin_username": "Boss",
       "admin_hash": L.make_hash("Password123", 1000), "onion_address": "exampleonion.onion"}
json.dump(CFG, open(TMP + "/config.json", "w"))
ENV = dict(os.environ, LCC_CONFIG=TMP + "/config.json", LCC_ITER="1000", PYTHONDONTWRITEBYTECODE="1")


def start():
    p = subprocess.Popen([sys.executable, os.path.join(ROOT, "lcc_lite.py")], env=ENV, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    for _ in range(80):
        try:
            c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=1); c.request("GET", "/style.css"); c.getresponse().read(); return p
        except Exception:
            time.sleep(.1)
    sys.exit("server did not start")


class Client:
    def __init__(self, host="127.0.0.1"):
        self.cookie, self.host = None, host

    def req(self, method, path, data=None, extra=None):
        c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
        h = {"Host": self.host}
        if self.cookie: h["Cookie"] = "lcc=" + self.cookie
        if extra: h.update(extra)
        body = None
        if data is not None:
            body = urllib.parse.urlencode(data); h["Content-Type"] = "application/x-www-form-urlencoded"
        c.request(method, path, body, h)
        r = c.getresponse(); b = r.read().decode(); hd = {k.lower(): v for k, v in r.getheaders()}
        sc = hd.get("set-cookie")
        if sc:
            m = re.match(r"lcc=([^;]*)", sc)
            if m: self.cookie = None if "Max-Age=0" in sc else m.group(1)
        return r.status, hd, b

    def get(self, p): return self.req("GET", p)

    def csrf(self):
        m = re.search(r'name="csrf" value="([^"]+)"', self.get("/support")[2]); return m.group(1) if m else ""

    def post(self, p, d=None, csrf=True):
        d = dict(d or {})
        if csrf: d["csrf"] = self.csrf()
        return self.req("POST", p, d)

    def login(self, u, pw, nxt=""): return self.req("POST", "/login", {"username": u, "password": pw, "next": nxt})


fails = 0
def ok(name, cond, extra=""):
    global fails
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(extra)) if extra != "" else ""))
    if not cond: fails += 1


srv = start()
try:
    A = Client()
    print("--- public pages, headers and artwork ---")
    st, h, b = A.get("/")
    ok("login page loads, branded with the product name", st == 200 and 'action="/login"' in b and "Got an invite code?" in b and "Locked Community Channel" in b)
    ok("no JavaScript and no outside resources in the page", "<script" not in b.lower() and not re.search(r'(src|href)="https?://', b) and "javascript:" not in b.lower())
    csp = h["content-security-policy"]
    ok("strict content policy: only its own CSS and images, no scripts", "default-src 'none'" in csp and "style-src 'self'" in csp and "img-src 'self'" in csp and "form-action 'self'" in csp and "script-src" not in csp)
    ok("no referrer is sent", h["referrer-policy"] == "no-referrer")
    ok("clearnet response offers the onion address", h.get("onion-location", "").startswith("http://exampleonion.onion"), h.get("onion-location"))
    ok("onion response does not", "onion-location" not in Client(host="exampleonion.onion").get("/")[1])
    ok("stylesheet is served", all(x in A.get("/style.css")[2] for x in ("clip-path", "/bg.svg")))
    for p in ("/bg.svg", "/banner.svg", "/favicon.svg"):
        st, hh, body = A.get(p)
        ok("artwork " + p + " is a plain SVG picture", st == 200 and "image/svg+xml" in hh["content-type"] and "<polygon" in body or p == "/favicon.svg" and "<svg" in body)
    ok("pages are not cached", h["cache-control"] == "no-store")
    st, _, b = A.get("/backstage/"); ok("admin page for a logged-out visitor is just a login form", st == 200 and 'action="/login"' in b and 'value="/backstage/"' in b)
    st, h, _ = A.get("/c/1"); ok("channels need a login", st == 303 and h["location"] == "/")
    print("--- admin ---")
    st, _, b = A.login("boss", "wrong"); ok("wrong password gets a neutral message", st == 401 and "Invalid username or password" in b)
    st, h, _ = A.login("Boss", "Password123", "/backstage/")
    ok("admin logs in (username is case-insensitive) and lands on the admin page", st == 303 and h["location"] == "/backstage/")
    sc = h["set-cookie"]; ok("session cookie is HttpOnly and SameSite=Strict", "HttpOnly" in sc and "SameSite=Strict" in sc, sc)
    ok("no Secure flag over plain http (needed for onion addresses)", "Secure" not in sc)
    ok("Secure flag when behind an https proxy", "Secure" in Client().req("POST", "/login", {"username": "boss", "password": "Password123"}, {"X-Forwarded-Proto": "https"})[1]["set-cookie"])
    st, _, b = A.get("/backstage/"); ok("admin page shows channels, invites, members and tickets", st == 200 and "general" in b and "Invite codes" in b and "Support tickets" in b)
    st, _, b = A.get("/c/1"); ok("admin sees the post box and the members toggle", st == 200 and "Post to #general" in b and 'id="tm"' in b and 'for="tm"' in b)
    A.post("/c/1/post", {"body": "Welcome <b>everyone</b>"}); st, _, b = A.get("/c/1")
    ok("admin posts an announcement, and HTML in it is escaped", "Welcome" in b and "&lt;b&gt;everyone&lt;/b&gt;" in b and "<b>everyone</b>" not in b)
    A.post("/backstage/channels/add", {"name": "Updates"}); ok("admin adds a channel", "# updates" in A.get("/backstage/")[2])
    ok("bad channel names are refused", A.post("/backstage/channels/add", {"name": "bad name!!"})[0] == 400)
    A.post("/backstage/invites/create", {"label": "Sam's friends", "uses": "2"}); b = A.get("/backstage/")[2]
    code = re.search(r"Sam&#x27;s friends \((\w+)\)", b).group(1); ok("admin creates an invite with a reference and 2 uses", bool(code) and "0 of 2 used" in b, code)
    print("--- joining ---")
    M = Client()
    ok("wrong invite is refused", (lambda r: r[0] == 400 and "invalid or used up" in r[2])(M.req("POST", "/join", {"invite": "nope1234", "username": "newbie", "password": "password99"})))
    ok("bad username is refused", (lambda r: r[0] == 400 and "Username must be" in r[2])(M.req("POST", "/join", {"invite": code, "username": "ab", "password": "password99"})))
    ok("short password is refused", (lambda r: r[0] == 400 and "at least 8" in r[2])(M.req("POST", "/join", {"invite": code, "username": "newbie", "password": "short"})))
    st, _, _ = M.req("POST", "/join", {"invite": code.upper(), "username": "Newbie", "password": "password99"}); ok("invite works in capitals and logs the new member in", st == 303 and M.cookie)
    ok("a taken username gets a clear message", (lambda r: r[0] == 400 and "already taken" in r[2])(Client().req("POST", "/join", {"invite": code, "username": "newbie", "password": "password99"})))
    N = Client(); ok("the 2-use invite works a second time", N.req("POST", "/join", {"invite": code, "username": "second", "password": "password99"})[0] == 303)
    ok("then it is used up", (lambda r: r[0] == 400 and "used up" in r[2])(Client().req("POST", "/join", {"invite": code, "username": "third", "password": "password99"})))
    ok("admin sees who joined with which invite", "Joined with invite: Sam&#x27;s friends" in A.get("/backstage/")[2])
    print("--- member is read-only ---")
    st, _, b = M.get("/c/1"); ok("member reads the announcement", st == 200 and "Welcome" in b)
    ok("no post box; it points to Support", "Post to" not in b and "read-only" in b.lower() and 'href="/support"' in b)
    ok("a member's post is refused", M.post("/c/1/post", {"body": "hello"})[0] == 403)
    mid = re.search(r"/c/1/delete/(\d+)", A.get("/c/1")[2]).group(1); ok("a member cannot delete", M.post("/c/1/delete/" + mid)[0] == 403)
    ok("members get a 404 for the admin page", M.get("/backstage/")[0] == 404)
    b = M.get("/c/1")[2]; ok("member list is shown, with no way to message other members", "newbie" in b and "boss" in b and "/dm" not in b and "Direct message" not in b)
    ok("a POST without a form token is refused", M.post("/c/1/post", {"body": "x"}, csrf=False)[0] == 403)
    print("--- tickets ---")
    st, h, _ = M.post("/support/new", {"subject": "<script>alert(1)</script>", "body": "The button <img src=x onerror=alert(1)> does nothing"}); tid = h["location"].split("/")[-1]
    b = M.get("/support/" + tid)[2]
    ok("member opens a ticket; script and HTML in it are escaped", "does nothing" in b and "<script>alert" not in b and "&lt;script&gt;" in b and "<img" not in b)
    ok("limit of 1 open ticket per account", (lambda r: r[0] == 400 and "already have an open ticket" in r[2])(M.post("/support/new", {"subject": "second", "body": "b"})))
    ok("a member sees only their own ticket", M.get("/support")[2].count('class="tk') == 1)
    b = A.get("/support")[2]; ok("the admin sees every ticket", b.count('class="tk') == 1 and "from newbie" in b and "unassigned" in b)
    uid = re.search(r"/backstage/members/(\d+)/role", A.get("/backstage/")[2].split("second")[1]).group(1)
    A.post("/backstage/members/%s/role" % uid); ok("admin makes a moderator", "Remove moderator" in A.get("/backstage/")[2])
    ok("a moderator with no access sees no one else's tickets", N.get("/support")[2].count('class="tk') == 0)
    ok("and cannot open one by its address", N.get("/support/" + tid)[0] == 404)
    b = A.get("/support/" + tid)[2]; ok("the admin has an assign control with moderators listed", 'name="to"' in b and ">second<" in b)
    A.post("/support/%s/assign" % tid, {"to": uid}); ok("admin assigns the ticket", ('value="%s" selected' % uid) in A.get("/support/" + tid)[2])
    b = N.get("/support")[2]; ok("the moderator now sees just that ticket, marked as theirs", b.count('class="tk') == 1 and "assigned to you" in b)
    b = N.get("/support/" + tid)[2]; ok("they can open it, and have no assign control", 'name="to"' not in b and "Assigned to you" in b)
    N.post("/support/%s/reply" % tid, {"body": "Looking into it"}); ok("they can reply", "Looking into it" in N.get("/support/" + tid)[2])
    N.post("/support/%s/status" % tid); b = N.get("/support/" + tid)[2]; ok("they can close it", 'class="pill closed"' in b and 'name="body"' not in b)
    ok("a closed ticket takes no replies", "closed" in N.post("/support/%s/reply" % tid, {"body": "late"})[2])
    N.post("/support/%s/status" % tid); ok("and they can reopen it", 'name="body"' in N.get("/support/" + tid)[2])
    ok("a moderator cannot reassign", N.post("/support/%s/assign" % tid, {"to": ""})[0] == 403)
    ok("a ticket cannot go to a non-moderator", A.post("/support/%s/assign" % tid, {"to": str(int(uid) - 1)})[0] == 400)
    ok("the member never sees assignment details", "ssigned" not in M.get("/support/" + tid)[2])
    A.post("/backstage/members/%s/support" % uid); ok('"ticket access" lets a moderator see all tickets', N.get("/support")[2].count('class="tk') == 1)
    A.post("/backstage/members/%s/role" % uid); ok("removing moderator clears access", N.get("/support")[2].count('class="tk') == 0)
    ok("and releases their assigned tickets", "unassigned" in A.get("/support")[2])
    print("--- writable channels, images ---")
    A.post("/backstage/channels/add", {"name": "chatter", "mode": "1"}); b = A.get("/backstage/")[2]
    ok("admin can add a channel that members may post in", "Members can post" in b and "Read-only (staff post)" in b)
    gid = re.search(r"/c/(\d+)\">\# chatter", M.get("/c/1")[2]).group(1)
    b = M.get("/c/" + gid)[2]; ok("members see a post box in it", "Post to #chatter" in b)
    ok("a member can post there", M.post("/c/%s/post" % gid, {"body": "hi all"})[0] == 303 and "hi all" in M.get("/c/" + gid)[2])
    ok("but still not in a read-only channel", M.post("/c/1/post", {"body": "hello"})[0] == 403)
    A.post("/backstage/channels/%s/mode" % gid); ok("admin can switch it to read-only", M.post("/c/%s/post" % gid, {"body": "no"})[0] == 403)
    A.post("/backstage/channels/%s/mode" % gid); ok("and back to members-can-post", M.post("/c/%s/post" % gid, {"body": "yes again"})[0] == 303)
    ok("members cannot change channel modes", M.post("/backstage/channels/%s/mode" % gid)[0] == 404)
    A.post("/c/%s/post" % gid, {"body": 'look <img src="https://example.com/a.png" alt="cat"> <b>bold</b> <img src="javascript:alert(1)"> <img src="https://example.com/x.png" onerror="alert(1)">'})
    b = M.get("/c/" + gid)[2]
    ok("a staff <img> with an https address becomes a real image", '<img class="pic" src="https://example.com/a.png" alt="cat"' in b)
    ok("any other HTML, javascript: links and extra attributes stay as plain text", "<b>bold</b>" not in b and "&lt;b&gt;" in b and 'src="javascript' not in b and "onerror=\"alert" not in b and b.count('class="pic"') == 1)
    M.post("/c/%s/post" % gid, {"body": 'sneaky <img src="https://tracker.example/p.gif">'}); b = M.get("/c/" + gid)[2]
    ok("a member's <img> is NOT turned into an image (no tracking pixels)", 'src="https://tracker.example' not in b and "&lt;img" in b)
    ok("the policy allows https images only because images are on", "img-src 'self' https:" in M.get("/c/1")[1]["content-security-policy"])
    print("--- bans and throttling ---")
    b = A.post("/backstage/members/%s/ban" % uid)[2]; ok("banning asks for confirmation first", "Are you sure" in b and 'name="confirm"' in b)
    A.post("/backstage/members/%s/ban" % uid, {"confirm": "1"}); ok("a banned person's session stops working immediately", N.get("/c/1")[0] == 303)
    st, _, b = Client().login("second", "password99"); ok("and they cannot log in", st == 403 and "banned" in b)
    A.post("/backstage/members/%s/unban" % uid); ok("unbanning lets them back in", Client().login("second", "password99")[0] == 303)
    T = Client()
    for i in range(5): T.login("newbie", "bad%d" % i)
    st, _, b = T.login("newbie", "password99"); ok("five wrong passwords lock the account for a few minutes", st == 429 and "Too many" in b)
    print("--- restart keeps data ---")
    srv.terminate(); srv.wait(); srv = start()
    ok("admin can log in after a restart", Client().login("boss", "Password123")[0] == 303)
    st, _, b = A.get("/c/1"); ok("the old session still works", st == 200 and "Welcome" in b)
finally:
    srv.terminate(); err = srv.stderr.read().decode(); srv.wait()
    if "Traceback" in err or "error:" in err:
        print("SERVER STDERR:\n" + err[-1500:]); fails += 1
print("\n" + ("ALL PASSED" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
