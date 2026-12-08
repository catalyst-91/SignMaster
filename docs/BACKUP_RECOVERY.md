# Backup and recovery

## What a backup holds

A backup (`.smbak`) is a ZIP file with a consistent copy of the SQLite database, a readable export
of settings and schedules, the key for encrypted credentials (`keys/secret.key`), and optionally
the media library. With a password, the whole file is encrypted with AES-256-GCM.

## Automatic backups

Every 24 hours by default, keeping the newest 14, in `backups` in the data folder. Change with
`SIGNMASTER_AUTO_BACKUP_HOURS` and `SIGNMASTER_BACKUP_RETENTION`. Copy them somewhere else
regularly: a backup on the same disk doesn't survive that disk failing.

## Restore

From the dashboard: **System → Backups → Restore**. The backup is checked first, then applied when
the server restarts. The current database is kept as `backups/pre-restore-<time>.db`, and a
replaced key as `backups/secret.key.pre-restore-<time>`.

From the command line, with the service stopped:

```bash
signmaster verify-backup <file>
```

```bash
signmaster restore <file>
```

Add `--password` for encrypted backups.

## PostgreSQL

The built-in backup supports SQLite. With PostgreSQL, back up the database with `pg_dump`, and
separately copy the data folder (media and `secret.key`), or keep `SIGNMASTER_SECRET_KEY` safe.
