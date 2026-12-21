"""Private demo decisions, scoped to a browser, scenario and order line."""
from contextlib import closing
import hashlib
import re
import secrets
import sqlite3
import time

from flask import abort, current_app, g, request

TTL = 7 * 24 * 3600
COOKIE = "pulsar_demo"


def visitor():
    token = request.cookies.get(COOKIE, "")
    if not re.fullmatch("[0-9a-f]{64}", token):
        if request.method not in ("GET", "HEAD"):
            abort(403)
        token = g.new_token = secrets.token_hex(32)
    return hashlib.sha256(token.encode()).hexdigest()


def private_response(response):
    response.cache_control.no_store = True
    if "new_token" in g:
        response.set_cookie(COOKIE, g.new_token, max_age=TTL, httponly=True,
                            secure=request.is_secure or request.headers.get("X-Forwarded-Proto") == "https",
                            samesite="Lax")
    return response


def connect():
    db = sqlite3.connect(current_app.config["DATABASE"], timeout=4)
    db.execute("""CREATE TABLE IF NOT EXISTS reviews (
        visitor TEXT, scenario TEXT, item INTEGER, decision TEXT, comment TEXT,
        updated INTEGER, PRIMARY KEY(visitor, scenario, item)
    )""")
    return db


def load_reviews(state):
    with closing(connect()) as db:
        rows = db.execute("""SELECT item, decision, comment FROM reviews
            WHERE visitor=? AND scenario=? AND updated>?""",
            (visitor(), state, int(time.time()) - TTL))
        return {item: dict(decision=choice, comment=note) for item, choice, note in rows}


def change_review(state, item):
    key = (visitor(), state, item)
    now = int(time.time())
    if request.method == "PUT":
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            abort(400)
        choice, note = body.get("decision"), body.get("comment", "")
        if choice not in ("approved", "replace") or not isinstance(note, str):
            abort(400)
        note = note.strip()
        if len(note) > 500 or (choice == "replace" and not note):
            abort(400)
        if choice == "approved":
            note = ""
    with closing(connect()) as db, db:
        db.execute("DELETE FROM reviews WHERE updated <= ?", (now - TTL,))
        if request.method == "DELETE":
            db.execute("DELETE FROM reviews WHERE visitor=? AND scenario=? AND item=?", key)
        else:
            db.execute("INSERT OR REPLACE INTO reviews VALUES (?, ?, ?, ?, ?, ?)",
                       (*key, choice, note, now))
