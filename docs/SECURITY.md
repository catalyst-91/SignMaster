# Security

## Reporting a problem

Please report security problems privately through GitHub's **Security → Report a vulnerability**
on this repository, not as public issues.

## How Signmaster protects things

**Accounts**

- Passwords are hashed with Argon2id. New passwords need at least 10 characters with upper and
  lower case letters and a number.
- Repeated failed logins lock the account for 15 minutes (5 attempts in 5 minutes by default).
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

**API keys** are stored hashed, are scoped to permissions, and can be revoked.

**Backups** can be encrypted with a password: AES-256-GCM, with the key derived by scrypt.

## Things to know

- **Use HTTPS outside a trusted network.** Over plain HTTP, anyone on the network can read
  traffic, including player tokens.
- **Integration secrets** (API keys, client secrets, access and refresh tokens) and webhook
  signing secrets are encrypted in the database with AES-256-GCM. The key is in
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
