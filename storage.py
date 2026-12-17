import hashlib
import json
import os
import re
import secrets
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock

from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from config import MAX_BYTES, NODE_SECRET, ROOT, require_secret

KEY = re.compile(r"[0-9a-f]{32}\Z")


def storage_dir(node):
    override = os.getenv("EDGESYNC_STORAGE_ROOT")
    root = Path(override).resolve() if override else ROOT
    return root / node / "storage" / "objects"


def object_path(node, key):
    if not KEY.fullmatch(key):
        raise HTTPException(400, "Invalid storage key")
    return storage_dir(node) / key


def write_atomic(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        temp_path = Path(temporary.name)
        try:
            temporary.write(content)
            temporary.flush()
            os.fsync(temporary.fileno())
            temporary.close()
            temp_path.replace(path)
        finally:
            temporary.close()
            temp_path.unlink(missing_ok=True)


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


class RequestSizeLimit:
    """Bound request bodies, including multipart requests without Content-Length."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in {"POST", "PUT", "PATCH"}:
            await self.app(scope, receive, send)
            return
        limit = MAX_BYTES + 1024 * 1024 if scope["path"] in {"/upload", "/upload-file"} else 64 * 1024
        content_length = dict(scope["headers"]).get(b"content-length", b"")
        if content_length.isdigit() and int(content_length) > limit:
            await JSONResponse({"detail": "Request too large"}, 413)(scope, receive, send)
            return
        size = 0
        exceeded = False

        async def limited_receive():
            nonlocal size, exceeded
            message = await receive()
            size += len(message.get("body", b""))
            if size > limit:
                exceeded = True
                from starlette.formparsers import MultiPartException
                raise MultiPartException("Request too large")
            return message

        async def limited_send(message):
            if exceeded and message["type"] == "http.response.start":
                await JSONResponse({"detail": "Request too large"}, 413)(scope, receive, send)
            if not exceeded:
                await send(message)

        await self.app(scope, limited_receive, limited_send)


def node_app(node):
    require_secret(NODE_SECRET, "EDGESYNC_NODE_SECRET")
    label = f"Node {node[-1]}"
    app = FastAPI(title=f"EdgeSync {label}", docs_url=None, redoc_url=None, openapi_url=None)

    app.add_middleware(RequestSizeLimit)
    locks = [Lock() for _ in range(64)]

    def delete_marker(path):
        return path.parent.parent / "deleted" / path.name

    def object_lock(path):
        return locks[int(path.name[:2], 16) % len(locks)]

    def authorize(x_node_secret: str = Header(default="")):
        if not secrets.compare_digest(x_node_secret.encode(), NODE_SECRET.encode()):
            raise HTTPException(403, "Replica access denied")

    @app.get("/", dependencies=[Depends(authorize)])
    @app.get("/health", dependencies=[Depends(authorize)])
    def health():
        return {"node": label, "status": "healthy"}

    @app.post("/replicate", dependencies=[Depends(authorize)])
    def replicate(data: dict):
        content = json.dumps(data, ensure_ascii=False).encode()
        if len(content) > MAX_BYTES:
            raise HTTPException(413, "Replication payload too large")
        write_atomic(storage_dir(node).parent / "data.json", content)
        return {"node": label, "received_data": data}

    @app.post("/upload", dependencies=[Depends(authorize)])
    def upload(file: UploadFile = File(...)):
        path = object_path(node, file.filename or "")
        content = file.file.read(MAX_BYTES + 1)
        if len(content) > MAX_BYTES:
            raise HTTPException(413, "File too large")
        with object_lock(path):
            if delete_marker(path).exists():
                raise HTTPException(410, "File was deleted")
            write_atomic(path, content)
        return {"node": label, "file_size": len(content), "sha256": hashlib.sha256(content).hexdigest()}

    @app.get("/download/{filename}", dependencies=[Depends(authorize)])
    def download(filename: str):
        path = object_path(node, filename)
        if not path.is_file():
            raise HTTPException(404, "Replica missing")
        return FileResponse(path, media_type="application/octet-stream")

    @app.get("/hash/{filename}", dependencies=[Depends(authorize)])
    def hash_replica(filename: str):
        try:
            digest = file_hash(object_path(node, filename))
        except FileNotFoundError:
            raise HTTPException(404, "Replica missing") from None
        return {"node": node, "sha256": digest}

    @app.delete("/objects/{filename}", dependencies=[Depends(authorize)])
    def delete(filename: str):
        path = object_path(node, filename)
        with object_lock(path):
            marker = delete_marker(path)
            if not marker.exists():
                write_atomic(marker, b"")
            path.unlink(missing_ok=True)
        return {"deleted": True}

    return app
