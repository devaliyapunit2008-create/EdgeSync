import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncio
import hashlib
import json
import secrets
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timedelta, timezone
from typing import Annotated
from urllib.parse import quote
from uuid import uuid4

from fastapi import Cookie, Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

import cluster
from auth import create_access_token, decode_access_token, hash_password, verify_password
from config import JWT_SECRET, MAX_BYTES, NODE_SECRET, NODE_URLS, PUBLIC_URL, ROOT, require_secret
from database import FileMetadata, Folder, Group, GroupInvitation, GroupMember, LoginSession, SessionLocal, User
from storage import RequestSizeLimit, object_path, write_atomic

COOKIE = "edgesync_session"
require_secret(JWT_SECRET, "EDGESYNC_JWT_SECRET")
require_secret(NODE_SECRET, "EDGESYNC_NODE_SECRET")
if JWT_SECRET == NODE_SECRET:
    raise RuntimeError("Use independent JWT and node secrets")
SECURE_COOKIE = PUBLIC_URL.startswith("https://")
DUMMY_PASSWORD = hash_password(secrets.token_urlsafe())


def now():
    return datetime.now(timezone.utc)


async def maintain_replicas():
    cursor = 0
    while True:
        await asyncio.sleep(15)
        try:
            cursor = await run_in_threadpool(cluster.repair_pass, cursor)
        except Exception:
            cluster.log.warning("Replica maintenance could not reach the database")


@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(maintain_replicas())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(title="EdgeSync", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.exception_handler(RequestValidationError)
async def validation_error(_request, error):
    # Validation details can include a copy of submitted credentials by default.
    details = [{"loc": item["loc"], "msg": item["msg"], "type": item["type"]}
               for item in error.errors()]
    return JSONResponse({"detail": details}, status_code=422)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        origin = request.headers.get("origin")
        trusted = {PUBLIC_URL}
        if not SECURE_COOKIE:
            trusted.update({"http://localhost:8001", "http://127.0.0.1:8001"})
        if (origin and origin not in trusted) or request.headers.get("sec-fetch-site") == "cross-site":
            return Response("Cross-origin request denied", status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    )
    return response


def get_db():
    with SessionLocal() as db:
        yield db


Database = Annotated[Session, Depends(get_db)]


def get_claims(
    authorization: Annotated[str | None, Header()] = None,
    edgesync_session: Annotated[str | None, Cookie()] = None,
):
    token = edgesync_session
    if authorization is not None:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer":
            raise HTTPException(401, "Invalid authorization scheme")
    claims = decode_access_token(token) if token else None
    if claims is None:
        raise HTTPException(401, "Sign in to continue")
    return claims


Claims = Annotated[tuple, Depends(get_claims)]


def authenticated(db, claims):
    user_id, session_id = claims
    user = db.scalar(select(User).join(LoginSession).where(
        User.id == user_id, LoginSession.id == session_id, LoginSession.expires_at > now()
    ))
    if user is None:
        raise HTTPException(401, "Session expired. Sign in again.")
    return user


def get_current_user(db: Database, claims: Claims):
    return authenticated(db, claims)


CurrentUser = Annotated[User, Depends(get_current_user)]


app.add_middleware(RequestSizeLimit)


@app.get("/")
@app.get("/dashboard")
def show_dashboard():
    return FileResponse(ROOT / "dashboard.html")


@app.get("/dashboard.js")
def dashboard_script():
    return FileResponse(ROOT / "dashboard.js", media_type="text/javascript")


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class SignupRequest(LoginRequest):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=8, max_length=256)


@app.post("/signup", status_code=201)
def signup(data: SignupRequest, db: Database):
    username = data.username.strip()
    email = data.email.lower()
    if not username:
        raise HTTPException(422, "Enter a name")
    if db.scalar(select(User.id).where(func.lower(User.email) == email)) is not None:
        raise HTTPException(409, "Email or username already registered")
    user = User(username=username, email=email, hashed_password=hash_password(data.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        raise HTTPException(409, "Email or username already registered") from None
    return {"user_id": user.id, "username": user.username}


@app.post("/login")
def login(data: LoginRequest, response: Response, db: Database):
    user = db.scalars(select(User).where(func.lower(User.email) == data.email.lower())).first()
    valid = verify_password(data.password, user.hashed_password if user else DUMMY_PASSWORD)
    if not user or not valid:
        raise HTTPException(401, "Invalid email or password")
    token, session_id, expires = create_access_token(user.id)
    db.execute(delete(LoginSession).where(LoginSession.user_id == user.id, LoginSession.expires_at <= now()))
    db.add(LoginSession(id=session_id, user_id=user.id, expires_at=expires))
    db.commit()
    response.set_cookie(COOKIE, token, httponly=True, secure=SECURE_COOKIE,
                        samesite="strict", max_age=3600)
    return {"access_token": token, "token_type": "bearer", "user_id": user.id, "username": user.username}


@app.post("/logout")
def logout(response: Response, db: Database, claims: Claims):
    db.execute(delete(LoginSession).where(LoginSession.id == claims[1], LoginSession.user_id == claims[0]))
    db.commit()
    response.delete_cookie(COOKIE, httponly=True, samesite="strict", secure=SECURE_COOKIE)
    return {"logged_out": True}


@app.get("/auth/me")
def account(user: CurrentUser):
    return {"id": user.id, "username": user.username, "email": user.email}


def group_ids(user_id):
    return select(GroupMember.group_id).where(GroupMember.user_id == user_id)


def require_member(db, user_id, group_id):
    if group_id is not None and db.scalar(group_ids(user_id).where(GroupMember.group_id == group_id)) is None:
        raise HTTPException(404, "Group not found")


class CreateGroupRequest(BaseModel):
    name: str = Field(min_length=1, max_length=150)


@app.post("/groups", status_code=201)
def create_group(data: CreateGroupRequest, db: Database, user: CurrentUser):
    name = data.name.strip()
    if not name:
        raise HTTPException(422, "Enter a group name")
    group = Group(name=name, created_by=user.id)
    db.add(group)
    db.flush()
    db.add(GroupMember(group_id=group.id, user_id=user.id, role="admin"))
    db.commit()
    return {"group_id": group.id, "group_name": group.name}


def groups_for(db, user_id):
    return [{"id": group.id, "name": group.name, "role": role}
            for group, role in db.execute(select(Group, GroupMember.role).join(GroupMember).where(
                GroupMember.user_id == user_id
            ).order_by(Group.id))]


@app.get("/groups")
def list_groups(db: Database, user: CurrentUser):
    return groups_for(db, user.id)


class InviteMemberRequest(BaseModel):
    group_id: int
    invited_email: EmailStr


@app.post("/groups/invite")
def invite_member(data: InviteMemberRequest, db: Database, user: CurrentUser):
    group = db.get(Group, data.group_id, with_for_update=True)
    if not group or group.created_by != user.id:
        raise HTTPException(404, "Group not found")
    email = data.invited_email.lower()
    recipient = db.scalar(
    select(User).where(func.lower(User.email) == email)
    )

    if recipient is None:
        raise HTTPException(404, "User is not registered on EdgeSync")
    if db.scalar(select(User.id).join(GroupMember).where(
        func.lower(User.email) == email, GroupMember.group_id == group.id
    )) is not None:
        raise HTTPException(409, "This address already belongs to a group member")
    invitation = db.scalars(select(GroupInvitation).where(
        GroupInvitation.group_id == group.id, func.lower(GroupInvitation.invited_email) == email,
        GroupInvitation.status == "pending",
    ).order_by(GroupInvitation.id.desc()).with_for_update()).first()
    if invitation is None:
        invitation = GroupInvitation(group_id=group.id, invited_by=user.id, invited_email=email, status="pending")
        db.add(invitation)
    token = secrets.token_urlsafe(32)
    invitation.token_hash = hashlib.sha256(token.encode()).hexdigest()
    invitation.expires_at = now() + timedelta(days=7)
    db.flush()
    invitation_id = invitation.id
    db.commit()
    return {
        "invitation_id": invitation_id,
        "delivery": "in_app",
        "message": "Invitation sent successfully"
    }



def invitations_for(db, email):
    return [{"id": invite_id, "group_name": name} for invite_id, name in db.execute(
        select(GroupInvitation.id, Group.name).join(Group).where(
            func.lower(GroupInvitation.invited_email) == email.lower(),
            GroupInvitation.status == "pending", GroupInvitation.expires_at > now()
        ).order_by(GroupInvitation.id)
    )]


@app.get("/groups/invitations")
def list_invitations(db: Database, user: CurrentUser):
    return invitations_for(db, user.email)


class AcceptInvitation(BaseModel):
   def get_pending_invitation(invitation_id, db, user):
    match = (
        GroupInvitation.id == invitation_id,
        func.lower(GroupInvitation.invited_email) == user.email.lower(),
        GroupInvitation.status == "pending",
        GroupInvitation.expires_at > now(),
    )

    invited_group = db.scalar(
        select(GroupInvitation.group_id).where(*match)
    )

    if invited_group is None:
        raise HTTPException(404, "Invitation is invalid or expired")

    group = db.get(Group, invited_group, with_for_update=True)

    if group is None:
        raise HTTPException(404, "Group not found")

    invitation = db.scalar(
        select(GroupInvitation).where(*match).with_for_update()
    )

    if invitation is None:
        raise HTTPException(404, "Invitation is no longer available")

    return invitation
def get_pending_invitation(invitation_id, db, user):
    match = (
        GroupInvitation.id == invitation_id,
        func.lower(GroupInvitation.invited_email) == user.email.lower(),
        GroupInvitation.status == "pending",
        GroupInvitation.expires_at > now(),
    )

    invited_group = db.scalar(
        select(GroupInvitation.group_id).where(*match)
    )

    if invited_group is None:
        raise HTTPException(404, "Invitation is invalid or expired")

    group = db.get(Group, invited_group, with_for_update=True)

    if group is None:
        raise HTTPException(404, "Group not found")

    invitation = db.scalar(
        select(GroupInvitation).where(*match).with_for_update()
    )

    if invitation is None:
        raise HTTPException(404, "Invitation is no longer available")

    return invitation


@app.post("/groups/invitations/{invitation_id}/accept")
def accept_invitation(
    invitation_id: int,
    db: Database,
    user: CurrentUser
):
    invitation = get_pending_invitation(
        invitation_id, db, user
    )

    group_id = invitation.group_id

    existing_member = db.scalar(
        group_ids(user.id).where(
            GroupMember.group_id == group_id
        )
    )

    if existing_member is None:
        db.add(
            GroupMember(
                group_id=group_id,
                user_id=user.id
            )
        )

    invitation.status = "accepted"
    invitation.token_hash = None

    db.commit()

    return {
        "group_id": group_id,
        "status": "accepted",
        "message": "Invitation accepted successfully"
    }


@app.post("/groups/invitations/{invitation_id}/decline")
def decline_invitation(
    invitation_id: int,
    db: Database,
    user: CurrentUser
):
    invitation = get_pending_invitation(
        invitation_id, db, user
    )

    invitation.status = "declined"
    invitation.token_hash = None

    db.commit()

    return {
        "status": "declined",
        "message": "Invitation declined successfully"
    }


def scope(model, user_id, owner):
    return or_(model.group_id.in_(group_ids(user_id)), (model.group_id.is_(None) & (owner == user_id)))


def file_query(user_id):
    return select(FileMetadata).where(
        FileMetadata.storage_key.is_not(None), FileMetadata.deleted_at.is_(None),
        scope(FileMetadata, user_id, FileMetadata.uploaded_by)
    )


def file_dto(item, user_id):
    return {
        "id": item.id, "filename": item.filename, "group_id": item.group_id,
        "folder_id": item.folder_id, "file_size": item.file_size,
        "uploaded_by": item.uploaded_by, "uploaded_at": item.uploaded_at.isoformat(),
        "can_delete": item.uploaded_by == user_id,
    }


@app.get("/files")
def get_files(db: Database, user: CurrentUser, q: str = ""):
    query = file_query(user.id)
    if q:
        query = query.where(FileMetadata.filename.icontains(q[:255], autoescape=True))
    return [file_dto(item, user.id) for item in db.scalars(query.order_by(FileMetadata.id.desc()))]


def folders_for(db, user_id):
    return [{"id": folder.id, "name": folder.name, "group_id": folder.group_id, "parent_id": folder.parent_id}
            for folder in db.scalars(select(Folder).where(scope(Folder, user_id, Folder.created_by)).order_by(Folder.id))]


@app.get("/folders")
def folders(db: Database, user: CurrentUser):
    return folders_for(db, user.id)


def check_folder(db, user_id, group_id, folder_id):
    if folder_id is None:
        return
    folder = db.get(Folder, folder_id)
    if not folder or folder.group_id != group_id or (group_id is None and folder.created_by != user_id):
        raise HTTPException(404, "Folder not found in this location")


class FolderRequest(CreateGroupRequest):
    group_id: int | None = None
    parent_id: int | None = None


@app.post("/folders", status_code=201)
def create_folder(data: FolderRequest, db: Database, user: CurrentUser):
    require_member(db, user.id, data.group_id)
    check_folder(db, user.id, data.group_id, data.parent_id)
    name = data.name.strip()
    if not name or "/" in name or "\\" in name:
        raise HTTPException(422, "Enter a folder name without slashes")
    folder = Folder(name=name, group_id=data.group_id, parent_id=data.parent_id, created_by=user.id)
    db.add(folder)
    db.commit()
    return {"id": folder.id, "name": folder.name}


@app.post("/upload-file", status_code=201)
def upload(db: Database, user: CurrentUser, file: Annotated[UploadFile, File()],
           group_id: Annotated[int | None, Form()] = None, folder_id: Annotated[int | None, Form()] = None):
    require_member(db, user.id, group_id)
    check_folder(db, user.id, group_id, folder_id)
    name = (file.filename or "").replace("\\", "/").split("/")[-1].strip()
    if not name or name in {".", ".."} or len(name) > 255 or any(ord(char) < 32 or ord(char) == 127 for char in name):
        raise HTTPException(422, "Invalid filename")
    content = file.file.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise HTTPException(413, "File exceeds the upload limit")
    key = uuid4().hex
    digest = hashlib.sha256(content).hexdigest()
    path = object_path("node1", key)
    try:
        write_atomic(path, content)
        item = FileMetadata(filename=name, file_size=len(content), node_name="node1",
                            file_path=f"node1/storage/objects/{key}", storage_key=key, sha256=digest,
                            group_id=group_id, folder_id=folder_id, uploaded_by=user.id)
        db.add(item)
        db.flush()
        metadata = file_dto(item, user.id)
        db.commit()
    except OSError:
        raise HTTPException(503, "Storage write failed") from None
    except Exception:
        # An uncertain commit may already be durable. Keep the private blob for recovery.
        raise HTTPException(503, "Could not confirm that file metadata was saved") from None
    with cluster.client() as connection:
        # Serialize initial replication with delete and background repair.
        saved = db.get(FileMetadata, metadata["id"], with_for_update=True, populate_existing=True)
        results = {"node1": "REPLICATED"}
        if saved and saved.deleted_at is None:
            for node in NODE_URLS:
                results[node] = "REPLICATED" if cluster.place(connection, node, key, content, digest) else "PENDING"
        db.commit()
    return {**metadata, "metadata_saved": True, "replication_status": results}


def get_file(db, user_id, file_id, lock=False):
    query = file_query(user_id).where(FileMetadata.id == file_id)
    item = db.scalar(query.with_for_update() if lock else query)
    if item is None:
        raise HTTPException(404, "File not found")
    return item


def download_item(item):
    key, digest = item.storage_key, item.sha256
    content = cluster.local_bytes(key, digest)
    served_by = "node1"
    if content is None:
        with cluster.client() as connection:
            for node in NODE_URLS:
                content = cluster.fetch(connection, node, key, digest)
                if content is not None:
                    served_by = node
                    break
    if content is None:
        raise HTTPException(503, "No verified copy is currently available")
    return Response(content, media_type="application/octet-stream", headers={
        "Content-Disposition": "attachment; filename*=UTF-8''" + quote(item.filename, safe=""),
        "X-Served-By": served_by,
    })


@app.get("/files/{file_id}/download")
def download(file_id: int, db: Database, user: CurrentUser):
    return download_item(get_file(db, user.id, file_id))


def lookup_name(db, user_id, filename, group_id):
    require_member(db, user_id, group_id)
    matches = db.scalars(file_query(user_id).where(
        FileMetadata.filename == filename, FileMetadata.group_id == group_id
    ).limit(2)).all()
    if not matches:
        raise HTTPException(404, "File not found")
    if len(matches) > 1:
        raise HTTPException(409, "Multiple files share this name. Select the file by ID.")
    return matches[0]


@app.get("/download/{filename}")
def download_by_name(filename: str, db: Database, user: CurrentUser, group_id: int | None = None):
    return download_item(lookup_name(db, user.id, filename, group_id))


@app.delete("/files/{file_id}")
def delete_file(file_id: int, db: Database, user: CurrentUser):
    item = get_file(db, user.id, file_id, lock=True)
    if item.uploaded_by != user.id:
        raise HTTPException(403, "Only the uploader can delete this file")
    item.deleted_at = now()
    key = item.storage_key
    db.commit()
    with cluster.client(timeout=2) as connection:
        complete = cluster.remove_copies(connection, key)
    if complete:
        db.execute(delete(FileMetadata).where(FileMetadata.storage_key == key))
        db.commit()
    return {"deleted": True, "cleanup_pending": not complete}


def integrity(item):
    key, digest = item.storage_key, item.sha256
    nodes = {"node1": "VERIFIED" if cluster.local_bytes(key, digest) is not None else "MISSING_OR_CORRUPT"}
    with cluster.client() as connection:
        for node in NODE_URLS:
            response = cluster.request(connection, node, "GET", "/hash/" + key)
            if response is None:
                nodes[node] = "NODE_UNAVAILABLE"
            elif response.status_code == 404:
                nodes[node] = "FILE_NOT_FOUND"
            elif response.is_success:
                nodes[node] = "VERIFIED" if cluster.response_hash(response) == digest else "INTEGRITY_MISMATCH"
            else:
                nodes[node] = "ERROR"
    status = "INTEGRITY VERIFIED" if all(state == "VERIFIED" for state in nodes.values()) else "DEGRADED"
    return {"filename": item.filename, "integrity_status": status, "nodes": nodes}


@app.get("/files/{file_id}/integrity")
def verify_integrity(file_id: int, db: Database, user: CurrentUser):
    return integrity(get_file(db, user.id, file_id))


@app.get("/verify-integrity/{filename}")
def verify_by_name(filename: str, db: Database, user: CurrentUser, group_id: int | None = None):
    return integrity(lookup_name(db, user.id, filename, group_id))


@app.get("/check-nodes")
def check_nodes(user: CurrentUser):
    results = {"node1": {"status": "UP"}}
    with cluster.client(timeout=2) as connection:
        for node in NODE_URLS:
            response = cluster.request(connection, node, "GET", "/health")
            results[node] = {"status": "UP" if response is not None and response.is_success else "DOWN"}
    return {"checked_by": "Node 1", "nodes": results}


@app.get("/active-node")
def active_node(user: CurrentUser):
    states = check_nodes(user)["nodes"]
    selected = next((node for node in NODE_URLS if states[node]["status"] == "UP"), None)
    return {"selected_node": selected, "status": "UP" if selected else "NO_NODE_AVAILABLE"}


@app.post("/send-data")
def send_data(user: CurrentUser):
    data = {"filename": "example.txt", "content": "Hello from Node 1"}
    states = {}
    with cluster.client(timeout=2) as connection:
        for node in NODE_URLS:
            response = cluster.request(connection, node, "POST", "/replicate", json=data)
            states[node] = "REPLICATED" if response is not None and response.is_success else "FAILED"
    return {"from": "Node 1", "replication_status": states}


def snapshot(db, user):
    return {
        "groups": groups_for(db, user.id),
        "invitations": invitations_for(db, user.email),
        "folders": folders_for(db, user.id),
        "files": get_files(db, user),
    }


@app.get("/workspace")
def workspace(db: Database, user: CurrentUser):
    return snapshot(db, user)


def event_payload(claims):
    with SessionLocal() as db:
        return json.dumps(snapshot(db, authenticated(db, claims)), ensure_ascii=True)


@app.get("/events")
async def events(claims: Claims):
    previous = await run_in_threadpool(event_payload, claims)

    async def updates():
        nonlocal previous
        yield f"event: workspace\ndata: {previous}\n\n"
        while True:
            await asyncio.sleep(2)
            try:
                payload = await run_in_threadpool(event_payload, claims)
            except HTTPException:
                yield "event: expired\ndata: {}\n\n"
                return
            if payload != previous:
                previous = payload
                yield f"event: workspace\ndata: {payload}\n\n"
            else:
                yield ": keepalive\n\n"

    return StreamingResponse(updates(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})
