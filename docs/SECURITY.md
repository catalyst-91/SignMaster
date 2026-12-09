# Security

## Reporting a problem

Please report security problems privately through GitHub's **Security → Report a vulnerability**
on this repository, not as public issues.

## How Signmaster protects things

**Accounts**

- Passwords are hashed with Argon2id. New passwords need at least 10 characters with upper and
  lower case letters and a number.
- Repeated failed logins lock the account for 15 minutes (5 attempts in 5 minutes by default).
- **Two-factor sign-in** uses time-based codes (RFC 6238: 6 digits, 30 seconds, one step of clock
  drift either way). A code can't be used twice. The secret is encrypted in the database like
  integration secrets; recovery codes are stored only as SHA-256 hashes and work once. After a
  correct password the server issues a 5-minute challenge that allows 5 code attempts. Admins can
  require two-factor sign-in for administrators or for everyone; until someone sets it up, their
  session can only reach the set-up screens.
- **Single sign-on** (OpenID Connect) uses the authorisation code flow with PKCE, a one-time
  state bound to the browser by a cookie, and a nonce. The ID token's signature (RS256 or ES256)
  is checked against the provider's published keys, along with its issuer, audience and expiry.
  The client secret is encrypted and never sent back to the browser. Single sign-on users skip
  SIGNMASTER's own two-factor step, because their provider is expected to do it. Several providers
  can be set up; a sign-in is tied to the provider it started with, and each linked account is
  remembered by its issuer and subject, not by email.
- **Sign in with Apple** uses a client secret made fresh for each sign-in: a JWT signed (ES256)
  with the team's private key and valid for 5 minutes. The private key is encrypted like other
  secrets and never sent back to the browser. Apple replies with a form post, so its sign-in cookie
  is `SameSite=None; Secure` (other providers use `Lax`); it still holds only the one-time state and
  is limited to the sign-in path. Apple doesn't take PKCE; the state and nonce still apply.
- **Passkeys** (WebAuthn) are made with user verification required (fingerprint, face or PIN) and
  as discoverable credentials, so signing in needs no username. Only the public key, the credential
  ID and the signature counter are stored. Each challenge is random, lasts 5 minutes and works once,
  and the browser's origin must match the server's host name. A passkey sign-in counts as
  two-factor and skips the code step; it is rate limited like password sign-in and refused for
  deactivated or locked accounts.
- Sessions use an `HttpOnly`, `SameSite=Strict` cookie, valid for 12 hours. Set
  `SIGNMASTER_SECURE_COOKIES=true` when the dashboard is served over HTTPS.
- `X-Forwarded-For` is ignored unless the connection comes from an address listed in
  `SIGNMASTER_TRUSTED_PROXIES`, so clients can't fake their address to dodge rate limits.
- Roles: **Admin** (everything), **Editor** (content, schedules, publishing, display control),
  **Viewer** (read only). Users can be limited to particular sites.
- Every change is written to the audit log (**System → Audit log**).

**Players**

- A player gets its own random token at pairing. The server stores only its SHA-256 hash, and an
  administrator can revoke it at any time.
- Pairing codes expire after 15 minutes, use an alphabet without look-alike characters, and
  claim attempts are rate limited. Polling a pairing request needs a secret only that player
  knows.
- Enrolment keys can expire, have a use limit, and be limited to a list of device serial numbers.
- Players verify the SHA-256 of every downloaded file before playing it.
- Device endpoints accept cross-origin requests (packaged players run from `file://` and similar
  origins) but never with cookies, so a web page can't act as a signed-in dashboard user.

**Sharing downloads between players** (off unless turned on for a site) opens a read-only port
(8788 by default) on Windows and Linux players. It serves only files already in that player's
cache, by SHA-256, and only to requests carrying the site's key, which the server gives to players
at that site. It's plain HTTP on the local network: files are checked against their SHA-256 when
they arrive, but anyone who can watch the network could see the content, as with any LAN traffic.
Set `"peer_sharing": false` in `player.json` to stop a player from ever serving files.

**API keys** are stored hashed, are scoped to permissions, and can be revoked.

**Condition links** (for switches and sensors) work without signing in, so the link itself is the
secret: it holds 24 random bytes, only its SHA-256 hash is stored, it's shown once, and making a new
one stops the old one working. Requests are rate limited per address. A link can only change its
own condition's state.

**Writing help** (off until an admin saves an Anthropic API key) sends the words in the text box,
the request typed, the layout's name and other words on the same layout to Anthropic's API over
HTTPS. Nothing else, such as media, player details or user names, is sent. The key is encrypted like
other integration secrets, is checked before it's saved, and only `system.manage` can change it.
Requests need `content.write` and are rate limited per person (20 a minute, 200 an hour).

**Preview links** play one layout to anyone who has the link, without signing in. The link holds
24 random bytes, only its SHA-256 hash is stored, and it's shown once. It reaches only that layout
and the media, playlists and data the layout uses, expires after at most 30 days, and can be stopped
at any time. Opening it and leaving feedback are rate limited, and feedback goes in the audit log.

**QR codes that count scans** are public short links (`/q/<code>`). Only web addresses
(`http://` or `https://`) can be targets, and only `content.write` can make or change them. A scan
stores one number per link per day; the phone's address is held in memory for a few seconds to
avoid counting a repeat, and is never written down.

**Guest screen sharing** is off on every screen until someone with `display.control` turns it on
for a time (or until turned off). Joining needs the screen's 6-digit code, which changes each time
sharing is turned on (and on **Change the code**); tries are limited to 10 a minute per address, and
only one guest can share to a screen at a time. The server only passes the setup messages between
the guest's browser and the player, using a random session token; the picture goes directly between
them over the local network with WebRTC (encrypted with DTLS-SRTP), and no STUN or TURN servers are
used, so nothing is sent outside the network. Joins are in the audit log with the name the guest
typed. Anyone who can see the code on the screen can share to it while it's on, so turn sharing off
when it's not needed. The optional AirPlay receiver (UxPlay, Linux players) accepts any device on
the network while sharing is on.

**Backups** can be encrypted with a password: AES-256-GCM, with the key derived by scrypt.

## Things to know

- **Use HTTPS outside a trusted network.** Over plain HTTP, anyone on the network can read
  traffic, including player tokens.
- **Integration secrets** (API keys, client secrets, access and refresh tokens), webhook
  signing secrets, notification channel secrets (Teams and Slack webhook addresses, the Twilio auth
  token) and the email server password are encrypted in the database with AES-256-GCM. The key is in
  `secret.key` in the data folder (owner-only permissions), or in `SIGNMASTER_SECRET_KEY`
  (32 random bytes, base64) if you set it. A copy of the database alone doesn't reveal them.
  Secrets are never sent back to the dashboard after saving.
- **Backups contain the key** (`keys/secret.key`) so they restore on a new machine. Protect
  backups with a password. If you use `SIGNMASTER_SECRET_KEY`, the key isn't in backups: keep it
  safe separately, or credentials must be re-entered after a restore.
- **If the key is lost**, the server keeps running; affected integrations report a missing
  credential until you enter it again under **Integrations**.
- **Web page, HTML and Power BI elements** run third-party pages on your screens. Only use sources
  you trust.
- **Discovery** (UDP 8089) tells anyone on the local network that a Signmaster server exists and
  its port. Turn it off with `SIGNMASTER_DISCOVERY_ENABLED=false` if you don't need it.
- The Windows installer only opens the firewall for Domain and Private networks.
- No independent security audit has been done yet.
