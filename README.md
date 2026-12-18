
# EdgeSync – Distributed File Sharing System

![Python](https://img.shields.io/badge/Python-3.12-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Database-336791)
![JavaScript](https://img.shields.io/badge/JavaScript-Frontend-F7DF1E)
![Render](https://img.shields.io/badge/Render-Deployment-46E3B7)

## Project Overview

EdgeSync is a cloud-based distributed file-sharing platform designed for personal storage and private group collaboration.

The application uses a three-node architecture to replicate files, verify data integrity, and recover files from available replicas when a stored copy becomes unavailable or corrupted.

EdgeSync demonstrates practical concepts of distributed systems, full-stack development, authentication, database management, REST APIs, and cloud deployment.

## Live Demo

**Website:** https://edgesync-node1.onrender.com/

The application is hosted on Render and uses Neon PostgreSQL.

> This is an educational cloud demo. Free hosting may cause cold starts and temporary unavailability. Uploaded files may be lost after server restarts or redeployments. Use sample files only.

## Key Features

- User registration, login, and logout
- JWT-based authentication
- Personal file storage
- Private group-based file sharing
- Real-time in-app invitations
- Accept and decline group invitations
- File upload and download
- Nested folder management
- File search and deletion
- Three-node file replication
- SHA-256 file integrity verification
- Replica-based file recovery
- Automatic replica repair
- Real-time dashboard updates using SSE
- Cloud-hosted PostgreSQL database
- Responsive web interface

## System Architecture

```mermaid
flowchart TD
    U[User / Web Browser] -->|HTTPS| N1[Node 1 - Main Gateway]
    N1 -->|SQLAlchemy| DB[(Neon PostgreSQL)]
    N1 <-->|Replication and Recovery| N2[Node 2 - Replica]
    N1 <-->|Replication and Recovery| N3[Node 3 - Replica]
    N1 --> S1[(Node 1 Storage)]
    N2 --> S2[(Node 2 Storage)]
    N3 --> S3[(Node 3 Storage)]
```

| Component | Responsibility |
|---|---|
| Node 1 | Authentication, dashboard, file management and replication |
| Node 2 | Replica storage and file recovery |
| Node 3 | Replica storage and file recovery |
| PostgreSQL | Users, sessions, groups, invitations and file metadata |

## Technology Stack

| Category | Technologies |
|---|---|
| Frontend | HTML, CSS, JavaScript |
| Backend | Python, FastAPI |
| Database | PostgreSQL, SQLAlchemy |
| Authentication | JWT, Password Hashing |
| Real-Time Communication | Server-Sent Events (SSE) |
| Data Integrity | SHA-256 |
| API Communication | REST APIs, HTTPX |
| Cloud Hosting | Render |
| Cloud Database | Neon |
| Version Control | Git, GitHub |

## How EdgeSync Works

### File Replication

1. An authenticated user uploads a file.
2. Node 1 stores the file and saves its metadata in PostgreSQL.
3. A SHA-256 hash is generated.
4. The file is replicated to Node 2 and Node 3.
5. Replication status is displayed to the user.
6. Pending replicas are retried automatically.

### File Integrity and Recovery

EdgeSync compares stored file copies against their original SHA-256 hash.

If the primary file copy is missing or corrupted, Node 1 attempts to retrieve a verified copy from Node 2 or Node 3.

Background maintenance attempts to repair missing or corrupted replicas when a healthy copy is available.

### Private Group Collaboration

1. Create a private group.
2. Invite an existing registered user using their email address.
3. The recipient receives an in-app invitation.
4. The recipient accepts or declines the invitation.
5. Accepted members can access files shared within the group.
6. Connected dashboards receive automatic updates through SSE.

## Project Structure

```text
EdgeSync/
├── node1/
│   └── main.py
├── node2/
│   └── main.py
├── node3/
│   └── main.py
├── auth.py
├── cluster.py
├── config.py
├── database.py
├── storage.py
├── dashboard.html
├── dashboard.js
├── init_db.py
├── migrate_files.py
├── requirements.txt
├── .env.example
├── .gitignore
└── README.md
```

## Local Installation (Windows)

### Prerequisites

- Python 3.11 or 3.12
- PostgreSQL
- Git
- VS Code or another code editor

### 1. Clone the Repository

```bash
git clone https://github.com/devaliyapunit2008-create/EdgeSync.git
cd EdgeSync
```

### 2. Create a Virtual Environment

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

### 3. Configure PostgreSQL

Run the following statements separately using pgAdmin or psql.

```sql
CREATE ROLE edgesync LOGIN PASSWORD 'replace-db-password';
CREATE DATABASE edgesync OWNER edgesync;
```

### 4. Configure Environment Variables

Generate two independent secrets by running this command twice:

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
```

Update the `.env` file:

```env
DATABASE_URL=postgresql://edgesync:YOUR_PASSWORD@localhost:5432/edgesync
EDGESYNC_JWT_SECRET=YOUR_GENERATED_JWT_SECRET
EDGESYNC_NODE_SECRET=YOUR_GENERATED_NODE_SECRET
PUBLIC_URL=http://localhost:8001
NODE2_URL=http://127.0.0.1:8002
NODE3_URL=http://127.0.0.1:8003
MAX_UPLOAD_MB=25
```

URL-encode special characters in the database password.

Never commit actual credentials or secret keys to GitHub.

### 5. Initialize the Database

```powershell
.\.venv\Scripts\python.exe migrate_files.py
```

For an existing installation, refer to [MIGRATION.md](MIGRATION.md).

### 6. Start All Three Nodes

Open three separate PowerShell terminals in the project directory.

**Node 1**

```powershell
.\.venv\Scripts\python.exe -m uvicorn node1.main:app --host 127.0.0.1 --port 8001
```

**Node 2**

```powershell
.\.venv\Scripts\python.exe -m uvicorn node2.main:app --host 127.0.0.1 --port 8002
```

**Node 3**

```powershell
.\.venv\Scripts\python.exe -m uvicorn node3.main:app --host 127.0.0.1 --port 8003
```

### 7. Open the Application

Visit:

http://localhost:8001/dashboard

## Cloud Deployment

EdgeSync is deployed using three Render web services and a Neon PostgreSQL database.

| Service | Role |
|---|---|
| Render Node 1 | Main application gateway |
| Render Node 2 | Replica server |
| Render Node 3 | Replica server |
| Neon | PostgreSQL database |

## Security Features

- JWT-based user authentication
- Password hashing
- Session revocation on logout
- Private group access control
- Authenticated replica communication
- Secure cookies for HTTPS deployments
- File size limits
- Storage key validation
- SHA-256 integrity checks
- Environment-based secret management

## Testing

The project supports testing of:

- User registration and authentication
- File upload and download
- Three-node replication
- File integrity verification
- Private group sharing
- Invitation acceptance and rejection
- Real-time dashboard updates
- Replica recovery and repair

See [TESTING.md](TESTING.md) for additional testing guidance.

## Current Limitations

- Node 1 remains the main application gateway.
- Replica recovery requires an available gateway and a healthy file copy.
- Free Render storage is ephemeral.
- Free hosting has usage limits and cold starts.
- Email ownership verification is not yet implemented.
- Production-grade rate limiting and persistent storage are future improvements.

## Future Enhancements

- Persistent cloud object storage
- Email ownership verification
- Highly available application gateway
- File version history
- File sharing with configurable permissions
- Storage usage analytics
- Improved monitoring and logging
- Automated deployment and testing pipelines

## Learning Outcomes

This project provided practical experience in:

- Distributed system architecture
- Backend API development
- Database design and integration
- Authentication and authorization
- Data replication and recovery
- Real-time web applications
- Cloud deployment
- Full-stack software development

---

**EdgeSync – Distributed File Sharing System**

Built as a software engineering portfolio project demonstrating distributed systems and cloud-based application development.
