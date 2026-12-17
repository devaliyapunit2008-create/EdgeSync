"""Recover one reviewed legacy file with explicitly assigned access."""
import argparse
import hashlib
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select

from config import MAX_BYTES
from database import FileMetadata, GroupMember, SessionLocal, User
from storage import object_path, write_atomic


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="A trusted copy of the original bytes")
    parser.add_argument("--owner-email", required=True)
    parser.add_argument("--group-id", type=int, help="Omit for personal access")
    parser.add_argument("--legacy-id", type=int, help="Recover an existing metadata record")
    args = parser.parse_args()
    with SessionLocal() as db:
        owner = db.scalar(select(User).where(User.email == args.owner_email.strip().lower()))
        if owner is None:
            parser.error("Create the owner account first")
        if args.group_id is not None and db.scalar(select(GroupMember.id).where(
            GroupMember.group_id == args.group_id, GroupMember.user_id == owner.id
        )) is None:
            parser.error("The owner must belong to the target group")
        with args.source.open("rb") as stream:
            content = stream.read(MAX_BYTES + 1)
        if len(content) > MAX_BYTES:
            parser.error("File exceeds MAX_UPLOAD_MB")
        if args.legacy_id is not None:
            item = db.get(FileMetadata, args.legacy_id, with_for_update=True)
            if item is None or item.storage_key is not None:
                parser.error("Legacy record is missing or already recovered")
            if item.file_size != len(content):
                parser.error("Source size differs from the original metadata")
            if ((item.uploaded_by is not None and item.uploaded_by != owner.id)
                    or (item.group_id is not None and item.group_id != args.group_id)):
                parser.error("The supplied owner or group differs from the original metadata")
        else:
            filename = args.source.name
            if len(filename) > 255 or any(ord(char) < 32 for char in filename):
                parser.error("Invalid source filename")
            item = FileMetadata(filename=filename, file_size=len(content))
            db.add(item)
        if len(item.filename) > 255 or any(ord(char) < 32 for char in item.filename):
            parser.error("The legacy display name is invalid")
        key = uuid4().hex
        write_atomic(object_path("node1", key), content)
        item.storage_key = key
        item.sha256 = hashlib.sha256(content).hexdigest()
        item.node_name = "node1"
        item.file_path = f"node1/storage/objects/{key}"
        item.uploaded_by = owner.id
        item.group_id = args.group_id
        db.commit()
        print(f"Recovered file ID {item.id}. Node 1 will replicate it during maintenance.")


if __name__ == "__main__":
    main()
