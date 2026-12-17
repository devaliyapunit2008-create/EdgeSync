from datetime import datetime, timedelta, timezone
from hashlib import sha256
from uuid import uuid4

import bcrypt
import jwt

from config import JWT_SECRET, require_secret


def hash_password(password: str) -> str:
    # bcrypt_sha256-style prehash permits Unicode and passwords over 72 bytes.
    return "sha256:" + bcrypt.hashpw(
        sha256(password.encode()).hexdigest().encode(), bcrypt.gensalt()
    ).decode()


def verify_password(password: str, hashed_password: str) -> bool:
    raw = password.encode()
    if hashed_password.startswith("sha256:"):
        raw = sha256(raw).hexdigest().encode()
        hashed_password = hashed_password.removeprefix("sha256:")
    try:
        return bcrypt.checkpw(raw[:72], hashed_password.encode())
    except ValueError:
        return False


def create_access_token(user_id: int):
    expires = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(hours=1)
    session_id = uuid4().hex
    token = jwt.encode(
        {"sub": str(user_id), "exp": expires, "jti": session_id, "iss": "EdgeSync"},
        require_secret(JWT_SECRET, "EDGESYNC_JWT_SECRET"), algorithm="HS256",
    )
    return token, session_id, expires


def decode_access_token(token: str):
    try:
        claims = jwt.decode(
            token, JWT_SECRET, algorithms=["HS256"], issuer="EdgeSync",
            options={"require": ["exp", "sub", "jti", "iss"]},
        )
        return int(claims["sub"]), claims["jti"]
    except (jwt.InvalidTokenError, ValueError, TypeError):
        return None
