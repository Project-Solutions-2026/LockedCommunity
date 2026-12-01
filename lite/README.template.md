# __NAME__ (Lite edition)

A private, invite-only community, built with **Locked Community Channel** (Lite edition).

- Works with **JavaScript turned off**, and uses no outside services.
- Members join with an invite code, read channels, and post only where the admin allows it.
- Members cannot message each other. To reach staff they open a **support ticket** (one open ticket at a time).
- Everything sits behind a login. Nothing is public.
- It is one Python file using only the standard library, with your data in one SQLite file. Nothing to install.

> Test release: this software has not been independently security-audited. Read "Limits" before trusting it with anything sensitive.

---

## What is in this folder

| File | What it is |
|---|---|
| `lcc_lite.py` | The whole server (about 880 lines). You can read it. |
| `config.json` | Your settings, including the admin username and a **scrambled** version of the admin password. Keep this folder private. |
| `README.md` | This guide. |
| `lcc.db` | Created the first time you run the server. All your data. |

---

## Run it
1. Install Python 3.8 or newer (developed and tested on a current Python 3). Nothing else is needed.
2. In this folder run:  `python3 lcc_lite.py`
3. Open `http://127.0.0.1:8080` and log in with the admin username and password you chose in the builder.
4. Open `http://127.0.0.1:8080/__AP__/` to manage everything. Nothing on the community page links to it, so bookmark it.

Stop the server with Ctrl+C. To run it in the background you can use a service manager of your choice (for example a systemd service). Keep it bound to `127.0.0.1` and put a reverse proxy in front of it for anything beyond your own computer.

### Settings (`config.json`)

| Setting | Meaning | Default |
|---|---|---|
| `name` | Community name shown on pages | what you typed in the builder |
| `admin_path` | The admin page address, 3 to 40 lowercase letters, numbers or hyphens | `admin` |
| `host`, `port` | Where the server listens | `127.0.0.1`, `8080` |
| `db` | Database file | `lcc.db` |
| `allow_images` | Let admins and moderators post pictures (see below) | `true` |
| `onion_address` | Your .onion address, if you have one (see below) | empty |
| `secure_cookies` | `auto` marks cookies Secure when the proxy says the request was HTTPS | `auto` |
| `admin_username`, `admin_hash` | Creates the first admin the first time the database is empty | from the builder |

Restart the server after changing `config.json`.

---

## Put it on the internet (HTTPS)
Run it behind a reverse proxy that handles HTTPS, for example Caddy:

    example.com {
        reverse_proxy 127.0.0.1:8080
    }

The proxy must pass `X-Forwarded-Proto` (Caddy does). The program then marks cookies Secure and sends HSTS. The program trusts that header, so **do not expose port 8080 directly to the internet**.
This setup has not been tested with every proxy. Check it works for you.

## Optional: an onion address (Tor)
Install Tor, then add this to its `torrc` file:

    HiddenServiceDir /var/lib/tor/lcc/
    HiddenServicePort 80 127.0.0.1:8080

Restart Tor. Your address is in `/var/lib/tor/lcc/hostname`. Put it in `config.json` as `onion_address` (without `http://`) and restart the program. The normal website then offers the onion address to Tor Browser visitors through an `Onion-Location` header.
Onion use has not been tested with this software yet.

---

## Running your community
All of this is done on the admin page (`/__AP__/`).

- **Channels:** add a channel and choose **Read-only** (only you and moderators post) or **Members can post**. Switch it later with one button. Deleting a channel deletes its posts (you are asked to confirm).
- **Invite codes:** create a code that works 1 to 100 times, with a reference label such as the name of the person you give it to. The list shows how many uses are left, and you can delete a code.
- **Members:** see everyone and the invite they joined with, make someone a **moderator**, give a moderator **ticket access**, and **ban** or unban (you are asked to confirm). A ban logs the person out immediately.
- **Support tickets:** the only way members contact staff. Each member can have **one open ticket at a time**. Answer tickets from the community page's **Support** area. Moderators see tickets only if you give them ticket access, or if you **assign** one ticket to them (an assign control on the ticket, admin only, moderators only). Assignments are released if someone stops being a moderator.
- **Posting:** admins and moderators can post anywhere. Members can post only in channels marked **Members can post**.
- **Pictures:** admins and moderators can show a picture by typing `<img src="https://example.com/picture.png" alt="description">` in a post. The address must start with `https://`. Members' posts, and any other HTML, show as plain text. Because the reader's browser loads the picture directly from the site hosting it, that site can see the reader's IP address. For strict privacy set `"allow_images": false`, which also tightens the page's content security policy back to its own files only.

### What members do
1. Open your address, choose **Got an invite code?**, enter the code, pick a username (3 to 20 lowercase letters, numbers or underscores) and a password (8 or more characters), and join.
2. **There is no password recovery, by design.** There is no email, no reset link and no "forgot password" button. If a member loses their password, that account is gone. They need a new invite code and a new username, and the admin should ban the old account. Tell members to save their password in a password manager before they finish joining.
3. As the owner of the server you can still make another admin from the command line with  `python3 lcc_lite.py create-admin`  (this is owner access, not a feature members can use).

---

## Your data
- Everything is in `lcc.db`. **Back it up by copying it while the server is stopped.**
- **The file is not encrypted.** Use full-disk encryption on the machine if that matters to you.
- The server writes **no access logs** and stores no IP addresses. Your reverse proxy or host may log them, so check its settings.

## How the data is protected (and what is not encrypted)

- **Passwords: hashed, not stored.** Only a PBKDF2-SHA256 hash (600,000 iterations, random salt) is kept. Nobody, including you, can read a member's password, which is also why a lost one cannot be recovered.
- **Between the browser and your server: encrypted only if you set up HTTPS.** The program itself speaks plain HTTP on your own machine. Put a reverse proxy with HTTPS in front of it for anything beyond your own computer (see above).
- **On disk: not encrypted by this program.** `lcc.db` is an ordinary file, and `config.json` holds your admin password hash. Use full-disk encryption on the machine, and protect backups the same way.
- **Not end-to-end encrypted.** The server must read messages to show them, so you and anyone with access to the machine can read every channel and every ticket.

## How it stays private and secure
- **No JavaScript, no analytics, no third-party requests** (apart from pictures staff deliberately embed). Pages send no referrer and are not cached.
- **Passwords:** PBKDF2-SHA256 with 600,000 iterations and a random salt. Unknown usernames take the same time as known ones.
- **Login throttling:** 5 failed logins on a username locks it for 5 minutes. This is kept in memory, per username (over Tor many people share exit addresses), and resets when the server restarts.
- **Sessions:** random tokens stored only as hashes, 7-day expiry, `HttpOnly` and `SameSite=Strict` cookies, and a CSRF token on every form.
- **Strict content policy:** no scripts, no frames, forms only to this site. All output is escaped and all database queries are parameterised.
- **Invite codes** are 8 random characters, and their use count is updated atomically.
- **Admin pages return "not found"** to anyone who is not the admin.
- **Members cannot message each other.**

## Limits (please read)
- **Not end-to-end encrypted.** The admin, moderators with ticket access, and anyone with access to the server can read every channel and every ticket. Tell members that tickets are visible to staff.
- **Not audited.** There is a test suite in the project repository, and the server is one short file you can read.
- **Hiding your IP is not built in.** Use Tor or a VPN for that.
- **Locking out a username can be abused** by someone who knows the username.
- **It is a single-process server** meant for small communities.
- No password recovery and no two-factor sign-in. Lose a password and that account is gone.
- Untested so far: Tor Browser's Safest mode, onion services, several reverse proxies, and Python 3.8.

## Troubleshooting

| Symptom | What to check |
|---|---|
| "Address already in use" | Another program uses that port. Change `port` in `config.json`. |
| Admin cannot log in | Check the username and password from the builder. To make another admin run `python3 lcc_lite.py create-admin`. |
| "Too many attempts" | Wait 5 minutes, or restart the server. |
| Logged out on every page behind a proxy | The proxy must pass `X-Forwarded-Proto: https`, or set `"secure_cookies": false` for plain-HTTP testing only. |
| "You already have an open ticket" | Each member can have one open ticket. Close it before opening another. |
| A member cannot post | The channel is read-only. Change it on the admin page. |
| Pictures do not show | Check the address starts with `https://`, that the post was written by an admin or moderator, and that `allow_images` is not `false`. |

## Upgrading
Replace `lcc_lite.py` with a newer copy and keep `config.json` and `lcc.db`. New settings are added to the database automatically. Back up `lcc.db` first.

## Licence
Locked Community Channel is open source under the MIT licence.
