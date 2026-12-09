"""Password hashing, JWT sessions and role-based access control."""
from datetime import datetime, timedelta, timezone
from functools import wraps

import jwt
from flask import current_app, g, request
from werkzeug.security import check_password_hash, generate_password_hash

from .db import audit, now, transaction
from .util import ApiError, client_ip, get_db

DUMMY_HASH = generate_password_hash("not-a-real-password")


def hash_password(password):
    return generate_password_hash(password)  # salted scrypt


def issue_token(user):
    cfg = current_app.config["TC"]
    expires = datetime.now(timezone.utc) + timedelta(hours=cfg.JWT_HOURS)
    return jwt.encode({"sub": str(user["id"]), "role": user["role"], "ver": user["token_version"], "exp": expires},
                      cfg.JWT_SECRET, algorithm="HS256")


def current_user(optional=False):
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        if optional:
            return None
        raise ApiError("Please log in.", 401)
    try:
        claims = jwt.decode(header[7:], current_app.config["TC"].JWT_SECRET, algorithms=["HS256"],
                            options={"require": ["exp", "sub"]})
        user = get_db().execute("SELECT * FROM users WHERE id=?", (int(claims["sub"]),)).fetchone()
    except (jwt.PyJWTError, ValueError):
        user, claims = None, {}
    if not user or not user["is_active"] or claims.get("ver") != user["token_version"]:
        if optional:
            return None
        raise ApiError("Session expired. Please log in again.", 401)
    return user


def require_role(*roles):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            user = current_user()
            # The role comes from the database, not from anything the client sends.
            if user["role"] not in roles:
                conn = get_db()
                with transaction(conn):
                    audit(conn, "ACCESS_DENIED", f"{request.method} {request.path}", user=user, ip=client_ip())
                raise ApiError("You do not have permission to do that.", 403)
            g.user = user
            if user["role"] == "manufacturer":
                m = get_db().execute("SELECT * FROM manufacturers WHERE user_id=?", (user["id"],)).fetchone()
                if not m or m["status"] != "approved":
                    raise ApiError("Your manufacturer account is not approved.", 403)
                g.manufacturer = m
            return view(*args, **kwargs)
        return wrapped
    return decorator


def login(email, password, portal):
    cfg = current_app.config["TC"]
    conn = get_db()
    ip = client_ip()
    error = None
    with transaction(conn):
        user = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if user and user["locked_until"] and user["locked_until"] > now():
            audit(conn, "LOGIN_FAILED", "account locked", actor=email, ip=ip)
            error = ApiError("Too many failed attempts. Try again in a few minutes.", 429)
        else:
            valid = check_password_hash(user["password_hash"] if user else DUMMY_HASH, password)
            if not (user and valid and user["role"] == portal):
                audit(conn, "LOGIN_FAILED", f"{portal} portal", actor=email, ip=ip)
                if user:
                    failures = user["failed_logins"] + 1
                    locked = None
                    if failures >= cfg.LOGIN_MAX_FAILURES:
                        locked = (datetime.now(timezone.utc) + timedelta(minutes=cfg.LOGIN_LOCK_MINUTES)
                                  ).strftime("%Y-%m-%dT%H:%M:%SZ")
                        failures = 0
                        conn.execute("INSERT INTO alerts (type,message,created_at,updated_at) VALUES ('LOGIN_LOCK',?,?,?)",
                                     (f"Account {email} locked after repeated failed logins", now(), now()))
                    conn.execute("UPDATE users SET failed_logins=?, locked_until=? WHERE id=?",
                                 (failures, locked, user["id"]))
                error = ApiError("Incorrect email or password.", 401)
            else:
                status = None
                if portal == "manufacturer":
                    status = conn.execute("SELECT status FROM manufacturers WHERE user_id=?",
                                          (user["id"],)).fetchone()["status"]
                if not user["is_active"]:
                    error = ApiError("This account has been disabled.", 403)
                elif status and status != "approved":
                    error = ApiError("Registration is awaiting admin approval." if status == "pending"
                                     else "Registration was rejected by the admin.", 403)
                else:
                    conn.execute("UPDATE users SET failed_logins=0, locked_until=NULL WHERE id=?", (user["id"],))
                    audit(conn, "LOGIN_SUCCESS", f"{portal} portal", user=user, ip=ip)
    if error:
        raise error
    return {"token": issue_token(user), "user": {"name": user["name"], "email": user["email"], "role": user["role"]}}
