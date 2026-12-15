# Locked Community Channel

A private, open-source community you host yourself. Members join with an invite code, read and (where the admin allows) post in channels, and contact staff through support tickets. **Members cannot message each other**, and nothing is stored on any central service: you own the backend.

It was designed as an alternative to chat platforms where messages can end up public or indexed by search engines.

- **No public pages.** Everything sits behind a login. Search engines see only a login form (Standard edition also ships a `robots.txt`).
- **Per-channel posting.** The admin marks each channel **read-only** (only admin and moderators post) or **members can post**, and can switch it at any time. Posting is never open to the public: everyone must be a logged-in member.
- **Support tickets.** The only way a member talks to staff. Mandatory in every community, and each member can have **one open ticket at a time**.
- **No direct messages.** Members cannot message each other or staff privately.
- **Images.** Admins and moderators can embed pictures with an `<img>` tag. See [Images](#images-in-posts).
- **Two editions**, chosen in the builder:
  - **Standard**: static site + a free Supabase database. Needs JavaScript.
  - **Lite**: one Python file, no dependencies, **works with JavaScript turned off**.

> **Status: not independently audited.** Read [Known limitations](#known-limitations-and-what-has-not-been-tested) before trusting it with anything sensitive.

---

## Open source. Public. Nobody owns it.

- **Open source.** All of it is in this repository: the builder, both editions, the database rules and the tests. Anyone can read it, check it, run it, change it or share it.
- **Free for anyone, for any community.** It's released under the [MIT licence](LICENSE): use it, copy it, change it and build on it, free of charge. The only condition is keeping the licence notice with copies.
- **Nobody controls it.** There's no company behind it, no central server, no account with this project and no off switch. The builder runs in your browser and your community runs on your own hosting. Once you've built it, **it's yours**: this project can't see it, change it or shut it down.
- **No tracking.** No analytics and no ads. The Lite edition makes no outside requests at all, apart from pictures your staff choose to embed. The Standard edition loads one script from a CDN (see [Known limitations](#known-limitations-and-what-has-not-been-tested)).
- **Nothing personal needed.** Members join with an invite code, a username and a password. No email, no phone number, no real name.

To be clear about what "nobody owns it" means: nobody owns the *software*. Your community's messages are still readable by its admin and by whoever runs the hosting, because Locked Community Channel is not end-to-end encrypted. See [How privacy works](#how-privacy-works).

---

## Contents

1. [Open source. Public. Nobody owns it.](#open-source-public-nobody-owns-it)
2. [How it works](#how-it-works)
3. [Roles and features](#roles-and-features)
4. [Quick start](#quick-start)
5. [How privacy works](#how-privacy-works) (images are covered just before Quick start)
6. [How security works](#how-security-works)
7. [Why open source does not weaken security](#why-open-source-does-not-weaken-security)
8. [Verify it yourself](#verify-it-yourself)
9. [Known limitations and what has not been tested](#known-limitations-and-what-has-not-been-tested)
10. [Repository layout](#repository-layout)
11. [Upgrading](#upgrading)
12. [Feedback and reporting problems](#feedback-and-reporting-problems)
13. [License](#license)

---

## How it works

There is no central server run by the project. `builder.html` is a page that runs **entirely in your browser** and produces files for you to download. You put those files on your own hosting.

Every download from the builder includes its own full `README.md` (setup, running the community, privacy, limits, troubleshooting, upgrades), written for the person who runs that community. The source of those guides is `standard/README.template.md` and `lite/README.template.md`.

### Standard edition

```
Browser  ──►  your static site (GitHub Pages etc.)  ──►  your Supabase project
              index.html, admin/<name>/index.html        Postgres + Auth + Realtime
```

1. In the builder you enter your Supabase project URL and **public (anon / publishable)** key, an admin username and password, and an admin page path.
2. The builder generates `index.html`, the admin page, `robots.txt`, a README and **`setup.sql`**. The SQL creates the tables, rules and your admin account.
3. You paste `setup.sql` into the Supabase SQL editor and run it, then upload the site files to any static host.
4. Rules (who can read, who can post, who can see tickets) are enforced **inside the database** with Row Level Security and database functions. The web pages are just a client; changing them in browser dev tools does not grant extra access.

Usernames are mapped to internal addresses of the form `<username>@chat.local`, so members never provide an email. For this reason **Confirm email must be off** in Supabase Auth, and there is **no password recovery by design**: a lost password means that account is gone. The member needs a new invite and a new username, and the admin bans the old account.

The builder refuses `service_role` and `sb_secret` keys. Only the public key belongs in a site.

### Lite edition

```
Browser (JavaScript may be off)  ──►  lcc_lite.py  ──►  lcc.db (SQLite file)
```

`lcc_lite.py` is one Python file using only the standard library (about 880 lines). It serves plain HTML forms, with no JavaScript at all, and stores data in a local SQLite file. Run it with `python3 lcc_lite.py`. Settings live in `config.json`. Create or reset the admin with `python3 lcc_lite.py create-admin <username> <password>`.

This edition suits browsers and networks where JavaScript is disabled, such as Tor Browser at its Safest level. Setting it up behind an onion service is possible (set `onion_address` and the server advertises it with an `Onion-Location` header), **but that has not been tested here**.

---

## Roles and features

| | Member | Moderator | Admin |
|---|---|---|---|
| Read channels | yes | yes | yes |
| Post in read-only channels | no | yes | yes |
| Post in members-can-post channels | yes | yes | yes |
| Post images (`<img>`) | no | yes | yes |
| Open a ticket (1 open at a time) | yes | yes | yes |
| Answer tickets | no | only with **ticket access**, or a ticket delegated to them | all |
| Delegate a ticket to a moderator | no | no | yes |
| Create channels, delete channels, switch a channel between read-only and members-can-post | no | no | yes |
| Create invite codes (1 to 100 uses, with a reference label) | no | no | yes |
| Promote or demote moderators, grant ticket access, ban members | no | no | yes |

- **Invite codes**: 8 characters from a 31-symbol alphabet (roughly 39.6 bits). Each has a use count from 1 to 100 and a label so you can track who it was given to. Use counts are checked and incremented in a single atomic update, so a code cannot be over-used by racing requests.
- **Admin page** at a path you choose (default `admin`). In Lite, admin routes return a plain 404 to anyone who is not the admin.
- **Bans** remove access immediately. In Lite, a ban also revokes the person's sessions.
- Destructive actions (ban, delete, channel delete) ask for confirmation.

---

## Images in posts

Admins and moderators can show a picture in a post by typing this into the message box:

```html
<img src="https://example.com/picture.png" alt="a short description">
```

How it behaves, exactly:

- Only posts written by an **admin or moderator** can contain pictures. A member's post is always shown as plain text, even in a members-can-post channel, so members cannot use images as tracking pixels.
- The address must start with `https://`. Only `src` and an optional `alt` are understood; any other attribute, other HTML tag, `javascript:` address or `http://` address is shown as plain text and never runs.
- The picture is created by the site itself (never copied HTML), with `loading="lazy"` and `referrerpolicy="no-referrer"`.
- **Privacy trade-off:** the picture is fetched by each reader's browser directly from the site that hosts it, so that site can see the reader's IP address and when they looked. Host images somewhere you trust.
- To switch the feature off, untick **Allow admins and moderators to post images** in the builder (or set `"allow_images": false` in Lite's `config.json`). In Lite, turning it off also narrows the content security policy back to `img-src 'self'`.
- Lite sends `img-src 'self' https:` only while images are enabled. The Standard edition is a static site, so it cannot set response headers and relies on the code above instead.

---

## Quick start

### Lite

```bash
python3 lcc_lite.py create-admin Admin "a-long-password"
python3 lcc_lite.py            # serves on 127.0.0.1:8080
python3 tests/test_lite.py     # optional: run the test suite
```

Put it behind a reverse proxy that provides HTTPS if it will be reachable beyond your own machine. Keep it bound to `127.0.0.1` (see [limitations](#known-limitations-and-what-has-not-been-tested)).

### Standard

1. Open `builder.html`, pick **Standard**, follow the numbered steps (they include where to find the Supabase URL, the key and the SQL editor).
2. Run the generated `setup.sql` in Supabase; upload the generated site to your static host.
3. In Supabase Auth settings, turn **Confirm email** off.

---

## How privacy works

**What the design does:**

- **No central service.** The project operates no server that your community talks to. The builder runs locally in your browser and sends nothing anywhere; what you type goes only into the files you download.
- **You choose the host.** Messages live in your own Supabase project or your own SQLite file.
- **Login-only content.** Channels, members and tickets are not served to anonymous visitors, so there is nothing for a crawler to index.
- **No member-to-member messaging.** There is no direct message feature to leak or moderate.
- **No email, no phone number.** Members hold only a username, a password and the invite code they were given.
- **Lite edition specifics**: no JavaScript, no analytics, no third-party requests except pictures that staff deliberately embed (see Images; the content policy otherwise forbids them, and you can switch images off), no cookies other than the session cookie, no access logs written by the server, `Referrer-Policy: no-referrer`, and `Cache-Control: no-store`.

**What it does not do (be clear about this):**

- **It is not end-to-end encrypted.** The admin, and whoever controls the hosting or database, can read every channel and every ticket. Pick a host you trust, and tell members that tickets are visible to staff.
- Standard edition uses Supabase and a CDN, which can see connection metadata such as IP addresses.
- Lite does not hide your IP address by itself; use Tor or a VPN if that matters.
- The SQLite database in Lite is **not encrypted at rest**. Use disk encryption.

---

## How data is encrypted

| Layer | Standard edition | Lite edition |
|---|---|---|
| Browser to backend | TLS (HTTPS). Supabase documents that its project APIs accept only TLS 1.2 or 1.3. | Only if you put an HTTPS reverse proxy in front. The program itself speaks plain HTTP on your machine. |
| Stored data | Encrypted at rest by Supabase (it states AES-256 for all customer data). Automatic. | **Not encrypted by this program.** Use full-disk encryption. |
| Passwords | Hashed (bcrypt) by Supabase Auth. Never stored in plain text. | PBKDF2-SHA256, 600,000 iterations, random salt. |
| Message contents | Readable by the project owner and by Supabase. | Readable by the server owner. |

**Encrypted does not mean end-to-end encrypted.** Encryption in transit and at rest protects against outsiders, stolen disks and stolen backups. It does not protect against the people who run the service, because the database has to read the messages to serve them. If you need messages that even the host cannot read, this software does not provide that.

The Supabase claims come from Supabase's own security page (supabase.com/security) and documentation, and can change. Check them for your own situation.

**No password recovery.** Because passwords are only ever stored as hashes and there is no email, nothing can send or reveal a lost password. A lost password means a lost account. This is deliberate: a recovery route is also an attack route.

## How security works

### Lite edition

| Area | What the code does |
|---|---|
| Password storage | PBKDF2-HMAC-SHA256, 600,000 iterations, random 16-byte salt per password |
| Login | Constant-time comparison; a dummy hash is checked for unknown usernames so timing does not reveal valid names; a short delay after each failed login or bad invite |
| Brute force | 5 failed logins on a username locks it for 300 seconds (kept in memory) |
| Sessions | 32 random bytes; only a SHA-256 hash is stored; expire after 7 days; cookie is `HttpOnly`, `SameSite=Strict`, and `Secure` (plus HSTS) when the request arrives via HTTPS |
| CSRF | Per-session token required on every POST form |
| Injection / XSS | All SQL is parameterised; all output is HTML-escaped; request bodies over 64 KB are rejected |
| Browser hardening | CSP `default-src 'none'; style-src 'self'; img-src 'self' (plus `https:` only when images are enabled); form-action 'self'; base-uri 'none'; frame-ancestors 'none'`, plus `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, COOP `same-origin`, `Permissions-Policy`, `Cache-Control: no-store` |
| Authorisation | Role checks on the server for every action; admin routes 404 for non-admins |

### Standard edition

- **Row Level Security** on every table; posting policies allow only staff; tickets are visible only to their owner, the admin, moderators with ticket access, or a moderator the ticket was delegated to.
- Security-definer functions handle joining with an invite, opening tickets (limit of 1 open per member), and the rule that members may post only in channels marked writable (an RLS policy on `messages`) and claiming the admin account; invite use counts are updated atomically.
- Auth is Supabase's: password hashing and sessions are handled by Supabase, not by this project.
- The public (anon) key is meant to be visible. That is safe **only because** of the RLS rules; never put a `service_role` key in a site.

---

## Why open source does not weaken security

Secrets are things like passwords, session tokens and database credentials. None of those are in the code. Reading the source tells an attacker how the system works, not how to get in, in the same way that publicly known algorithms like AES are still safe because the key is secret. Security that depends on hiding the code is weaker, because it cannot be checked.

Open source also helps users:

- Anyone can read the rules and look for mistakes, rather than trusting a claim.
- You can run the tests and confirm the behaviour yourself.
- You can check that the file you deploy is the file in the repository.
- There is no hidden telemetry: the code is small enough to read.

---

## Verify it yourself

1. **Read the server.** `lite/lcc_lite.py` is a single file of about 880 lines using only the standard library.
2. **Run the tests.** `python3 tests/test_lite.py` starts a throwaway server and runs 78 checks covering: headers, the CSP, no scripts, login, invites, read-only and members-can-post channels, image handling, tickets (including the one-ticket limit), delegation, bans, throttling and persistence across restarts.
3. **Compare files.** The copy of `lcc_lite.py` the builder packs into a Lite download is byte-identical to the one in this repo. Compare checksums: `sha256sum lite/lcc_lite.py`.
4. **Watch the network.** In your browser's developer tools, a Lite page should make requests only to its own address. Standard loads one script from a CDN (see below).
5. **Read the SQL.** `setup.sql` is the complete Standard rule set (about 9 KB).

---

## Known limitations and what has not been tested

Stated plainly:

- **Not audited.** No independent security review has been done.
- **Standard SQL has not been run against a live Supabase project.** It was tested only against a simulated backend. Run it on a throwaway project first and test with several accounts.
- **Not end-to-end encrypted**; staff and hosts can read everything, including tickets.
- **Third-party scripts without integrity hashes.** The Standard site loads `supabase-js` 2.45.4 from `cdn.jsdelivr.net`; the builder page loads JSZip from `cdnjs.cloudflare.com`. Neither has a Subresource Integrity hash. For stricter setups, self-host these files.
- **Account lockout can be abused.** Because lockout is per username, someone who knows a username can lock it out for five minutes. The counter also resets when the Lite server restarts.
- **Reverse proxy trust.** Lite trusts `X-Forwarded-Proto` to decide whether to set `Secure` cookies and HSTS. Bind to `127.0.0.1` so only your proxy can reach it. HTTPS behind a reverse proxy has not been tested here.
- **Invite guessing in Standard** is limited only by Supabase's own rate limits. Anyone can create a bare Supabase auth account, but without a valid invite it gets no access.
- **Tor / Safest mode and onion services have not been tested.** The Lite edition avoids JavaScript and outside resources, which is the precondition, but real-world testing is still needed.
- **Python 3.8 compatibility is untested**; it was developed and tested on a current Python 3.
- **No password recovery**, no email, no two-factor authentication. Lose a password and that account is gone.
- **Single-process server.** Lite is meant for small communities, not large deployments.

---

## Repository layout

| Path | Purpose |
|---|---|
| `index.html` | Introduction page (the front door on GitHub Pages) |
| `builder.html` | Browser-based builder that generates either edition |
| `lite/lcc_lite.py` | Lite edition server (also embedded in the builder, byte for byte) |
| `standard/index.html` | Standard community page (template the builder fills in) |
| `standard/admin.html` | Standard admin page (template) |
| `standard/setup.sql` | Standard database schema, rules and functions |
| `standard/README.template.md` | The full guide the builder puts inside every Standard download |
| `lite/README.template.md` | The full guide the builder puts inside every Lite download |
| `standard/migrations/migrate-v*.sql` | Upgrade scripts for older Standard deployments |
| `tests/test_lite.py` | Test suite for Lite (`python3 tests/test_lite.py`) |
| `.nojekyll` | Tells GitHub Pages to serve the files as they are |
| `LICENSE` | MIT license |
| `CHANGELOG.md` | What changed in each release |

The builder contains its own copies of the files in `lite/` and `standard/`, so it works as a single page. Keep them in step when you change either.

## Hosting this repository (the intro page and builder)

1. Create a GitHub repository and upload everything in this folder.
2. In the repository go to **Settings, Pages**, choose **Deploy from a branch**, pick `main` and the `/ (root)` folder, and save.
3. After a minute your site is at `https://<your-username>.github.io/<repository-name>/`. People land on the introduction page and click through to the builder.

Communities that people build with the builder are separate: each one is its own site (Standard) or its own server (Lite).

---

## Upgrading

- **Lite**: replace `lcc_lite.py` (from `lite/` in this repository); `lcc.db` and `config.json` carry over (the new channel setting is added automatically; existing channels stay read-only). Back up `lcc.db` first.
- **Standard**: regenerate the site in the builder. For an existing database, run the relevant `standard/migrations/migrate-v*.sql` files in order (`v2`, `v5`, `v6`, `v7`, `v8`; v8 adds members-can-post channels and the one-ticket limit), only the ones newer than your deployment. Back up first.

---

## Feedback and reporting problems

This is a spare-time project. Replies are not guaranteed, but every report is read.

- **Feedback, questions, test results:** open a post in the repository's **Discussions** tab, or an **Issue** for a bug. These are public, so never post passwords, community addresses, invite codes or personal details.
- **Security problems:** please **do not post them publicly**. Use the **Report a vulnerability** button under the repository's **Security** tab. Reports there are private. Please include what you did, what you expected, and what happened instead.

---

## License

MIT, see [`LICENSE`](LICENSE). In plain terms: anyone may use, copy, change, share and even sell copies of this software, for any purpose, as long as the licence notice stays with it. It comes with no warranty. Nobody owns your community: once you've built it, it runs on your hosting and belongs to you.
