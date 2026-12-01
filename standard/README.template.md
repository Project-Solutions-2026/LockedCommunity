# __NAME__

A private, invite-only community, built with **Locked Community Channel** (Standard edition).

- Members join with an invite code, read channels, and post only where the admin allows it.
- Members cannot message each other. To reach staff they open a **support ticket** (one open ticket at a time).
- Everything sits behind a login. Nothing is public and nothing is stored on the builder website.
- Your messages live in **your own Supabase database**. This site is just static files.

> Test release: this software has not been independently security-audited. Read "Limits" at the end before trusting it with anything sensitive.

---

## What is in this folder

| File | What it is |
|---|---|
| `index.html` | The community page members use. It already contains your database address and public key. |
| `__AP__/index.html` | The admin page. Open it at `your-site-address/__AP__/`. Nothing links to it, so bookmark it. |
| `setup.sql` | The database script. You run it once in Supabase. It creates the tables, the rules, and (if you filled in step 1 of the builder) your admin login. **It contains your admin password, so do not upload it to GitHub or share it.** |
| `robots.txt` | Asks search engines not to index the site. |
| `README.md` | This guide. |

Upload `index.html`, the `__AP__` folder and `robots.txt` to your host. Keep `setup.sql` private.

---

## Setting it up

### 1. Create the database (Supabase)
1. Create a free project at supabase.com and wait a couple of minutes for it to finish setting up.
2. In the left sidebar open **SQL Editor**, click **New query**, paste the whole of `setup.sql`, and click **Run**. You should see "Success. No rows returned."
3. In the left sidebar open **Authentication**, then **Sign In / Providers** (just **Providers** in older versions). Open **Email**, switch **off** "Confirm email", and save. This is required: members sign up with a username, not a real email address, so confirmation emails can never arrive.

Menu names change now and then. If something has moved, look for the same words nearby.

Run `setup.sql` **once**. Running it again on the same project fails with "already exists". To start over, use a new project or delete the tables first.

### 2. Put the site online
Any static host works. For GitHub Pages:
1. Create a repository and upload `index.html`, the `__AP__` folder and `robots.txt`.
2. Go to **Settings, Pages**, choose **Deploy from a branch**, pick `main` and the root folder, and save.
3. After a minute your site is at `https://<username>.github.io/<repository>/`.

A public GitHub repository makes your site files visible. That is fine: they contain only the public key, never a secret. If you would rather not publish them, use a private repository with a host that supports it, or another static host.

### 3. Log in as the admin
Open `your-site-address/__AP__/` and log in with the admin username and password you chose in the builder.
If you left those blank in the builder, the page offers **First-time setup**: create the admin there. Only the first admin can be created this way.

---

## Running your community

All of this is done on the admin page.

- **Channels:** add a channel and choose **Read-only** (only you and moderators post) or **Members can post**. Switch it later with one button. Channel names are 1 to 30 lowercase letters, numbers or hyphens. Deleting a channel deletes its messages.
- **Invite codes:** create a code that works 1 to 100 times, with a reference label (for example the name of the person you are giving it to). The list shows how many uses are left, and you can delete a code. People join by entering the code with a new username and password.
- **Members:** see everyone, make a member a **moderator** (or remove that), give a moderator **ticket access**, and **ban** or unban someone. A banned person loses access straight away.
- **Support tickets:** the only way members contact staff. Each member can have **one open ticket at a time**. You can see every ticket. Moderators see tickets only if you give them ticket access, or if you hand them a single ticket (an **Assign** control on the ticket, moderators only). Close and reopen tickets from the community page's **Support** area.
- **Posting:** admins and moderators can post anywhere. Members can post only in channels marked **Members can post**.
- **Pictures:** admins and moderators can show a picture by typing `<img src="https://example.com/picture.png" alt="description">` in a post. The address must start with `https://`. Members' posts, and any other HTML, always show as plain text. The picture loads from the site that hosts it, so that site can see the reader's IP address. Host pictures somewhere you trust.

### What members do
1. Open your site, choose **Got an invite code?**, enter the code, pick a username and a password, and join.
2. **There is no password recovery, by design.** There is no email, no reset link and no "forgot password" button. If a member loses their password, that account is gone. They need a new invite code and a new username, and the admin should ban the old account. Tell members to save their password in a password manager before they finish joining.
3. Read channels, post where allowed, and use **Support** to contact staff.

---

## How it stays private and secure

- **Nothing public:** channels, members and tickets are only served to logged-in members.
- **Rules live in the database:** who can read, post and see tickets is enforced by Row Level Security in Postgres, not by the web page. Editing the page in developer tools does not grant extra access.
- **Only the public key is in the site.** The builder rejects secret keys. Never put a `service_role` or `sb_secret_` key anywhere in these files.
- **No email or phone:** a member is a username (stored as `<username>@chat.local`), a password and the invite code they used. Passwords are handled by Supabase Auth.
- **Invite codes** are 8 random characters, and their use count is updated atomically so a code cannot be over-used.
- **Members cannot message each other.**

## How the data is encrypted

There are three separate layers. It matters which one is which.

1. **Between the browser and Supabase: encrypted (TLS).** Every request from the site to your Supabase project uses HTTPS. Supabase documents that its APIs accept only TLS 1.2 or 1.3. Host your own site over HTTPS too (GitHub Pages does this).
2. **On Supabase's disks: encrypted at rest.** Supabase states that all customer data is encrypted at rest with AES-256 and in transit with TLS. This protects against someone stealing a disk or a backup. It happens automatically and you do not configure it.
3. **Passwords: hashed, not stored.** Supabase Auth stores a salted hash of each password (bcrypt), never the password itself. Neither you nor Supabase can read a member's password. This is also why a lost password cannot be recovered.

**What this does not mean:** the messages are **not end-to-end encrypted**. Supabase encrypts the disks, but the database itself can read the data in order to use it. So you (the project owner), anyone you give access to your Supabase project, and Supabase as a company can read every channel and every ticket. The encryption protects against outsiders and stolen hardware, not against the people who run the service. If that is not acceptable for your community, do not put sensitive material in it.

Supabase's security details can change, so check supabase.com/security for the current statement.

## Limits (please read)

- **Not end-to-end encrypted.** You (the admin), anyone with access to your Supabase project, and Supabase itself can read every channel and every ticket. Tell members that tickets are visible to staff.
- **Not audited.** The database script has been tested against a simulated backend, not yet against many live projects. Try it on a throwaway project first and test with several accounts.
- **Third-party script:** the site loads the Supabase library from `cdn.jsdelivr.net` without an integrity hash. Self-host that file if you need a stricter setup.
- **Connection details:** your host and Supabase can see visitors' IP addresses.
- **Anyone can create a bare Supabase account** against your public key, but without a valid invite code they get no access. Online guessing of invite codes is limited only by Supabase's own rate limits.
- **No password recovery and no two-factor sign-in.** Lose a password and that account is gone. (You, as the owner of the Supabase project, can still edit accounts in your own dashboard. That is owner access, not a feature members can use.)
- Needs JavaScript. If you need a site that works with JavaScript turned off, build the **Lite edition** instead.

---

## Troubleshooting

| Symptom | What to check |
|---|---|
| "Invalid API key" | Rebuild using the other kind of public key (the legacy **anon** key, or the **publishable** key). Never the secret key. |
| "Failed to fetch" | The project URL is wrong, or the project is paused. Open the Supabase dashboard and check that it is running. |
| "relation ... does not exist" or "Could not find the function" | `setup.sql` has not been run on this project. Run it. |
| New members cannot sign up, or are asked to confirm email | "Confirm email" is still on. Switch it off (step 1.3). |
| Admin cannot log in | Check the username and password from the builder. If you skipped step 1, use **First-time setup** on the admin page. |
| "You already have an open ticket" | Each member can have one open ticket. Close it (or ask staff to) before opening another. |
| A member cannot post | The channel is read-only. Change it on the admin page. |

## Backups and upgrades
- **Backups:** your data is in Supabase. Use its backup or export tools, and test a restore before you rely on it.
- **Upgrades:** rebuild the site with the latest builder and upload the new files. If your database was created from an older version, run the newer `migrate-v*.sql` scripts from the project repository (in order, only the ones newer than your setup) in the SQL Editor. Back up first.

## Licence
Locked Community Channel is open source under the MIT licence.
