# EdgeSync

EdgeSync is a FastAPI and PostgreSQL application for personal cloud storage and private group workspaces. Node 1 serves the dashboard and authenticates users. Nodes 2 and 3 hold replicas. Start with the Windows instructions below, or use [MIGRATION.md](MIGRATION.md) to upgrade an existing installation.

## Windows setup

1. Extract the ZIP to a local folder such as `C:\Projects\EdgeSync`. Install Python 3.11 or 3.12 and PostgreSQL with either pgAdmin or `psql`. Check that the PostgreSQL Windows service is running. Keep Node 1, Node 2, and Node 3 stopped while you set up the database.
2. Open PowerShell in the extracted folder. The commands below invoke the virtual environment directly, so you can use them without changing PowerShell execution policy.

   ```powershell
   cd C:\Projects\EdgeSync
   py -3.12 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   Copy-Item .env.example .env
   ```

   If you installed Python 3.11, use `py -3.11` in the first Python command.

3. For a new installation, in pgAdmin connect as your PostgreSQL administrator. Open the Query Tool on the `postgres` database. Run each statement separately. Choose your own database password in the first statement. To use the original EdgeSync database, follow [MIGRATION.md](MIGRATION.md) instead of creating a blank database.

   ```sql
   CREATE ROLE edgesync LOGIN PASSWORD 'replace-db-password';
   CREATE DATABASE edgesync OWNER edgesync;
   ```

4. Generate two different random values. Run this command twice and keep the outputs private.

   ```powershell
   .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
   notepad .env
   ```

   Set `DATABASE_URL` to your PostgreSQL role, password, host, port, and database. URL-encode any special characters in the password before inserting it into the connection URL. Set `EDGESYNC_JWT_SECRET` and `EDGESYNC_NODE_SECRET` to the two generated values. Each node reads the same `.env` from the project root when run on the same PC.

5. Initialize or upgrade the database.

   ```powershell
   .\.venv\Scripts\python.exe migrate_files.py
   ```

6. Open three PowerShell windows in the same project root. Run one command in each window and leave all three running. Use one Uvicorn worker per replica.

   **Window 1**

   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn node1.main:app --host 127.0.0.1 --port 8001
   ```

   **Window 2**

   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn node2.main:app --host 127.0.0.1 --port 8002
   ```

   **Window 3**

   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn node3.main:app --host 127.0.0.1 --port 8003
   ```

7. Open [EdgeSync](http://localhost:8001/dashboard). Create an account, check **Storage nodes** on the home page, and then upload a file into **Personal** or a group. Use **My files** to pick a workspace and folder. Select **New folder** inside an existing folder to create a subfolder. Delete permission belongs to the uploader. Sign out from the top bar.

## Invitations and sharing

- Create a group and select **Invite** on its card. The recipient can create an account after the invitation is sent.
- In the default local `EMAIL_MODE=outbox`, open the newest `.eml` in the project’s `.mail-outbox` directory. Copy its link into a private browser window or another browser profile. Sign in or sign up using the invited email address, then select **Accept invitation**.
- For real mail, set `EMAIL_MODE=smtp`, an authorized `SMTP_FROM` address, and your provider’s `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, and `SMTP_PASSWORD` in `.env`. Use port 587 with `SMTP_SSL=0` for STARTTLS, or port 465 with `SMTP_SSL=1` for implicit TLS when your provider specifies those settings. Restart Node 1 after changes.
- For invitations used on other devices, set `PUBLIC_URL` to the reachable HTTPS origin serving Node 1 before sending. The link is single-use and expires after seven days. Sending another invitation to the same pending address replaces the prior link.
- Upload a file with the group selected to share it with all accepted group members. A recipient can open the group folder or use **Shared with me**. Changes appear automatically in connected dashboards, usually within a few seconds.

## Replication and recovery

Node 1 durably saves the bytes and commits one metadata row per file before attempting backups. The dashboard reports how many copies were confirmed. If a replica is temporarily unavailable, Node 1 retries in the background. Downloads check the bytes against the original digest and try Node 2 and Node 3 if an earlier copy is missing or corrupt. The **Verify** button shows each copy’s status.

For a local failover demonstration, upload a test file and confirm all three copies. In a separate PowerShell window, locate its object key in PostgreSQL, temporarily move the Node 1 copy out of `node1\storage\objects`, and download again. Check the response’s `X-Served-By` header in browser developer tools. Replica maintenance may restore the local copy during the demonstration. Restart any stopped replica and use **Verify** again after maintenance has had time to run.

Node 1 remains the application gateway. Replica failover works for missing or damaged copies and unreachable replica nodes while Node 1 and PostgreSQL are reachable. A Node 1 process outage requires restarting it or recovering the gateway separately. PostgreSQL and replica storage still need backups.

For an internet-facing deployment, put Node 1 behind a TLS reverse proxy with SSE buffering disabled. Set `PUBLIC_URL` to the external HTTPS origin, keep database and replica ports off the public network, configure rate limits for signup and login, and keep the project and its storage accessible only to the service account. If replicas run on different machines, use private networking and TLS for node requests and copy only the shared node secret to the replica hosts. Store `.env` and the local mail outbox outside shared directories and source control.
