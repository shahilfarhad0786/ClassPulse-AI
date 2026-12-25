"""Local pilot accounts and room-scoped saved reports."""
import argparse
from contextlib import closing
import getpass
import hashlib
import hmac
import json
import secrets
import sqlite3
import time
from threading import Lock
from fastapi.responses import JSONResponse
from pydantic import BaseModel, SecretStr, Field

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from .database import DB_PATH

basic = HTTPBasic(auto_error=False)


def setup():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DB_PATH)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS accounts (name TEXT PRIMARY KEY, salt BLOB, digest BLOB, role TEXT, room TEXT)")
        db.execute("""CREATE TABLE IF NOT EXISTS temporary_accounts (
            name TEXT PRIMARY KEY, salt BLOB NOT NULL, digest BLOB NOT NULL,
            role TEXT NOT NULL, room TEXT NOT NULL, expires_at INTEGER NOT NULL
        )""")
        db.execute("CREATE TABLE IF NOT EXISTS history (video TEXT PRIMARY KEY, room TEXT, result TEXT, saved TEXT)")


def digest(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1)


COOKIE = "cp_staff_v3"
sessions = {}
session_lock = Lock()

class Login(BaseModel):
    name: str = Field(min_length=1,max_length=100)
    password: SecretStr

def lookup(name):
    with closing(sqlite3.connect(DB_PATH)) as db:
        return db.execute("""
            SELECT salt, digest, role, room FROM accounts WHERE name=:name
            UNION ALL
            SELECT salt, digest, role, room FROM temporary_accounts
            WHERE name=:name AND expires_at > CAST(strftime('%s', 'now') AS INTEGER)
        """, {"name": name}).fetchone()

def sign_in(request: Request, body: Login):
    account=lookup(body.name)
    password=body.password.get_secret_value()
    if not account or not hmac.compare_digest(digest(password,account[0]),account[1]):
        raise HTTPException(401,"Invalid username or password.")
    token=secrets.token_urlsafe(32)
    with session_lock:
        now=time.monotonic()
        for key in list(sessions):
            if sessions[key][2]<=now: sessions.pop(key)
        sessions.pop(request.cookies.get(COOKIE),None)
        sessions[token]=(body.name,account[0],now+28800)
    response=JSONResponse(dict(role=account[2],room=account[3]),headers={"Cache-Control":"no-store"})
    response.set_cookie(COOKIE,token,httponly=True,samesite="strict",max_age=28800)
    return response

def sign_out(request: Request):
    with session_lock:
        sessions.pop(request.cookies.get(COOKIE),None)
    response=JSONResponse({"ok": True})
    response.delete_cookie(COOKIE)
    return response

def authorize(request: Request, credentials: HTTPBasicCredentials = Depends(basic)):
    if request.method not in ("GET","HEAD") and request.headers.get("origin") not in (None,str(request.base_url).rstrip("/")):
        raise HTTPException(403,"Use the local dashboard.")
    if request.method=="POST" and request.url.path in ("/session/login","/session/logout"):
        if request.headers.get("x-classpulse")!="session": raise HTTPException(403,"Use the sign-in form.")
        return
    if credentials:
        account=lookup(credentials.username)
        if not account or not hmac.compare_digest(digest(credentials.password,account[0]),account[1]):
            raise HTTPException(401,"Staff login required")
    else:
        with session_lock:
            session=sessions.get(request.cookies.get(COOKIE))
        account=lookup(session[0]) if session and session[2]>time.monotonic() else None
        if not account or not hmac.compare_digest(session[1],account[0]):
            raise HTTPException(401,"Staff login required")
    request.state.role, request.state.room = account[2:]
    if account[2] != "admin" and request.url.path.rstrip("/") not in ("/history", "/health", "/account"):
        raise HTTPException(403, "Reviewer access is limited to assigned-room reports.")


def save_history(video, room, result):
    with closing(sqlite3.connect(DB_PATH)) as db, db:
        db.execute("INSERT OR REPLACE INTO history VALUES (?,?,?,CURRENT_TIMESTAMP)", (video,room,json.dumps(result)))


def history(role, room):
    with closing(sqlite3.connect(DB_PATH)) as db:
        rows = db.execute("SELECT video,room,result,saved FROM history WHERE ?='admin' OR room=? COLLATE NOCASE ORDER BY saved DESC", (role,room))
        return [dict(video_id=v,room=r,assessment=json.loads(a),saved_at=t) for v,r,a,t in rows]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("name")
    parser.add_argument("--role", choices=["admin","reviewer"], required=True)
    parser.add_argument("--room", default="")
    args = parser.parse_args()
    if args.role == "reviewer" and not args.room.strip():
        parser.error("Reviewer needs --room")
    password = getpass.getpass("Choose a password (12+ characters): ")
    if len(password)<12 or password != getpass.getpass("Confirm password: "):
        parser.error("Password too short or confirmation differs")
    setup()
    salt=secrets.token_bytes(16)
    with closing(sqlite3.connect(DB_PATH)) as db, db:
        db.execute("INSERT INTO accounts VALUES (?,?,?,?,?)", (args.name,salt,digest(password,salt),args.role,args.room.strip()))
    print("Account created.")
