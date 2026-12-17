import hashlib
import logging

import httpx
from sqlalchemy import select

from config import MAX_BYTES, NODE_SECRET, NODE_URLS
from database import FileMetadata, SessionLocal
from storage import object_path, write_atomic

log = logging.getLogger("edgesync.cluster")
HEADERS = {"X-Node-Secret": NODE_SECRET}


def client(timeout=8):
    return httpx.Client(timeout=timeout, headers=HEADERS, trust_env=False)


def request(connection, node, method, route, **kwargs):
    try:
        return connection.request(method, NODE_URLS[node] + route, **kwargs)
    except httpx.RequestError:
        return None


def place(connection, node, key, content, digest):
    result = request(connection, node, "POST", "/upload", files={"file": (key, content)})
    return response_hash(result) == digest


def response_hash(response):
    if response is None or not response.is_success:
        return None
    try:
        return response.json().get("sha256")
    except (ValueError, AttributeError):
        return None


def fetch(connection, node, key, digest):
    try:
        with connection.stream("GET", NODE_URLS[node] + "/download/" + key) as response:
            if response.status_code != 200:
                return None
            content = bytearray()
            for chunk in response.iter_bytes():
                content.extend(chunk)
                if len(content) > MAX_BYTES:
                    return None
            return bytes(content) if hashlib.sha256(content).hexdigest() == digest else None
    except httpx.RequestError:
        return None


def local_bytes(key, digest):
    try:
        with object_path("node1", key).open("rb") as stream:
            content = stream.read(MAX_BYTES + 1)
    except OSError:
        return None
    if len(content) <= MAX_BYTES and hashlib.sha256(content).hexdigest() == digest:
        return content
    return None


def remove_copies(connection, key):
    try:
        object_path("node1", key).unlink(missing_ok=True)
        complete = True
    except OSError:
        complete = False
    for node in NODE_URLS:
        result = request(connection, node, "DELETE", "/objects/" + key)
        if result is None or not result.is_success:
            complete = False
    return complete


def repair_pass(cursor):
    # Lock each file while writing its replicas to serialize repair and deletion.
    with SessionLocal() as db, client(timeout=2) as connection:
        ids = db.scalars(select(FileMetadata.id).where(
            FileMetadata.storage_key.is_not(None), FileMetadata.id > cursor
        ).order_by(FileMetadata.id).limit(20)).all()
        db.rollback()
        for file_id in ids:
            try:
                item = db.get(FileMetadata, file_id, with_for_update=True)
                if item is None:
                    db.rollback()
                    continue
                key, digest = item.storage_key, item.sha256
                if item.deleted_at:
                    if remove_copies(connection, key):
                        db.delete(item)
                else:
                    repair_file(connection, key, digest)
                db.commit()
            except Exception:
                db.rollback()
                log.warning("Replica maintenance failed for file ID %s", file_id)
        return ids[-1] if len(ids) == 20 else 0


def repair_file(connection, key, digest):
    content = local_bytes(key, digest)
    targets = []
    for node in NODE_URLS:
        result = request(connection, node, "GET", "/hash/" + key)
        if result is None:
            continue
        if response_hash(result) == digest:
            if content is None:
                content = fetch(connection, node, key, digest)
        else:
            targets.append(node)
    if content is not None:
        if local_bytes(key, digest) is None:
            write_atomic(object_path("node1", key), content)
        for node in targets:
            place(connection, node, key, content, digest)
