from __future__ import annotations

import time
from collections import defaultdict, deque
from datetime import timedelta

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from nalpha.config import secret_key
from nalpha.db import User, session, utcnow

ALGORITHM = "HS256"
TOKEN_LIFETIME = timedelta(hours=12)
MAX_FAILURES, WINDOW_SECONDS = 5, 900
MAX_FAILURES_ANY_ADDRESS = 50  # the client address can be forged, so the username has its own limit
_DUMMY_HASH = bcrypt.hashpw(b"unused", bcrypt.gensalt()).decode()
_failures: dict[str, deque[float]] = defaultdict(deque)
_bearer = HTTPBearer(auto_error=False)


def get_db():
    with session() as db:
        yield db


def hash_password(password: str) -> str:
    if not 9 <= len(password.encode()) <= 72:
        raise ValueError("The password must be 9 to 72 bytes long")
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def login(db: Session, request: Request, username: str, password: str) -> str:
    client = request.client.host if request.client else "unknown"
    now = time.monotonic()
    recent, everywhere = _failures[f"{client}|{username.lower()}"], _failures[username.lower()]
    for failures in (recent, everywhere):
        while failures and now - failures[0] > WINDOW_SECONDS:
            failures.popleft()
    if len(recent) >= MAX_FAILURES or len(everywhere) >= MAX_FAILURES_ANY_ADDRESS:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts. Try again in 15 minutes.")
    user = db.scalar(select(User).where(User.username == username.lower()))
    # Always check a hash, so that timing does not reveal which usernames exist.
    valid = bcrypt.checkpw(password.encode()[:72], (user.password_hash if user else _DUMMY_HASH).encode())
    if not user or not valid:
        recent.append(now)
        everywhere.append(now)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong username or password")
    recent.clear()
    everywhere.clear()
    return jwt.encode({"sub": str(user.id), "exp": utcnow() + TOKEN_LIFETIME}, secret_key(), ALGORITHM)


def current_user(credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
                 db: Session = Depends(get_db)) -> User:
    denied = HTTPException(status.HTTP_401_UNAUTHORIZED, "Please log in")
    if credentials is None:
        raise denied
    try:
        claims = jwt.decode(credentials.credentials, secret_key(), [ALGORITHM])
        user = db.get(User, int(claims["sub"]))
    except (jwt.InvalidTokenError, KeyError, ValueError):
        raise denied from None
    if user is None:
        raise denied
    return user
