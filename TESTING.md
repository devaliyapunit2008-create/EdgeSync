# Verification

| Area | Checks performed |
| --- | --- |
| PostgreSQL 16.2 | Initialized a fresh schema, applied the migration repeatedly to an older schema with legacy metadata, signed in with a legacy bcrypt hash, and recovered a legacy file with explicitly assigned ownership. |
| API and access control | Exercised signup, normalization, invalid login, JWT and cookie logout, unauthorized requests to the gateway and replica routes, cross-origin rejection, private and group file isolation, uploader-only deletion, nested folders, and upload size limits. Checked that validation responses omit submitted field values. |
| Invitations and sharing | Invited an address before registration. Verified that the intended account could accept the mailed link once, that a different account or incorrect token failed, and that only the accepted member could read group files. |
| Replication and integrity | Verified three copies, same-name isolation across groups, SHA-256 integrity, and download from Node 3 after corrupting earlier copies. Stopped Node 2, uploaded while it was offline, and confirmed repair and deferred deletion after restart. Checked that an old replication request could not recreate a deleted replica. |
| Desktop and mobile browser | Used Chromium at 1440×900 and 390×844. Exercised login, signup, group creation, email link handling, folder creation, upload, search, download, integrity status, delete, and logout. Observed additions and deletions in a second browser session without refreshing it. |
| SMTP | Delivered an invitation to a local SMTP receiver using STARTTLS and checked the recipient and link in the received email. |
| Package | Checked Python compilation, JavaScript syntax, ZIP integrity, and archive contents. |

Windows execution, authentication with a live SMTP provider, delivery to a real mailbox, and production deployment were outside the verified environment. Node 1 and PostgreSQL remain required for serving the dashboard and authenticating downloads.
