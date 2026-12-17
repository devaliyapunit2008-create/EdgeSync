# Upgrade an existing EdgeSync installation

## Back up first

1. Stop the three EdgeSync processes.
2. Save a PostgreSQL backup with pgAdmin’s **Backup** action or `pg_dump`. Preserve your original ZIP and back up each original `node1\storage`, `node2\storage` and `node3\storage` directory. The provided source archive contains legacy storage files but no PostgreSQL dump.
3. Extract the updated project to a new directory. Create the virtual environment and `.env` as in [README.md](README.md). Point `DATABASE_URL` to the **existing** database with a role that owns the EdgeSync tables or can alter them. Treat the credentials bundled in the original source as exposed. Change those credentials at their source and use fresh Node and JWT secrets.
4. Apply the migration while the application is stopped.

   ```powershell
   .\.venv\Scripts\python.exe migrate_files.py
   ```

This transaction creates missing tables and adds nullable storage-key, checksum, folder, and deletion fields to existing file metadata. It adds invitation token and expiry fields and creates the session and folder tables. The migration can be run repeatedly. Existing user accounts and memberships remain in PostgreSQL. Existing bcrypt hashes remain usable. Previous login tokens expire at cutover. Resend outstanding legacy invitations to enable link-based acceptance.

## Recover legacy files with known ownership

The old build stored files by display name and could overwrite one group’s copy with another group’s file. It also stored one row per successful replica, so the database can contain several rows for one file. The migration preserves these rows without serving their bytes. Review the mapping locally before recovering any file. Use the original upload or an independently verified backup if you have it. File size alone cannot prove the contents.

In pgAdmin’s Query Tool, review potential recovery records.

```sql
SELECT id, filename, node_name, file_size, group_id, uploaded_by
FROM file_metadata
WHERE storage_key IS NULL
ORDER BY group_id, filename, id;
```

Pick one metadata row per logical file, then use your verified copy. The following example reuses row 42 and grants access to group 7. The specified owner must already be a member. For personal access, omit `--group-id` and use a legacy row without an assigned group.

```powershell
.\.venv\Scripts\python.exe import_legacy.py 'C:\EdgeSyncBackup\report.pdf' --legacy-id 42 --owner-email owner@example.com --group-id 7
```

For a trusted file without a database row, omit `--legacy-id` to create one. The import writes a private Node 1 copy and records a new digest. After the nodes start, maintenance copies it to Nodes 2 and 3. Sign in as both the owner and an authorized recipient to verify the intended access. Leave ambiguous or duplicate legacy rows and their backup files untouched until you can verify them. To roll back, stop the new processes and restore the database and node storage from the same pre-upgrade backup.
