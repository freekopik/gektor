"""Private demo decisions, scoped to a browser and order line."""
from contextlib import closing, contextmanager
import hashlib
import re
import secrets
import sqlite3
import time

from flask import abort, current_app, g, request

TTL = 7 * 24 * 3600
COOKIE = "pulsar_demo"


def visitor():
    if "new_token" in g:
        return hashlib.sha256(g.new_token.encode()).hexdigest()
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


@contextmanager
def database(write=False):
    with closing(sqlite3.connect(current_app.config["DATABASE"], timeout=4)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS reviews (
            visitor TEXT, scenario TEXT, item INTEGER, decision TEXT, comment TEXT,
            updated INTEGER, sku TEXT, PRIMARY KEY(visitor, scenario, item)
        )""")
        if write or not has_sku(db):
            db.execute("BEGIN IMMEDIATE")
            if not has_sku(db):
                db.execute("ALTER TABLE reviews ADD COLUMN sku TEXT")
        db.execute("""CREATE TABLE IF NOT EXISTS approvals (
            visitor TEXT PRIMARY KEY, version TEXT NOT NULL, updated INTEGER NOT NULL
        )""")
        if not db.in_transaction:
            db.execute("BEGIN")
        yield db


def has_sku(db):
    return any(row[1] == "sku" for row in db.execute("PRAGMA table_info(reviews)"))


def load_reviews(db):
    # Earlier versions saved separate decisions per scenario. Last edit wins.
    rows = db.execute("""SELECT item, decision, comment, sku FROM reviews
        WHERE visitor=? AND updated>? ORDER BY updated, rowid""",
        (visitor(), int(time.time()) - TTL))
    return {item: {"decision": choice, "comment": note, **({"sku": sku} if sku else {})}
            for item, choice, note, sku in rows}


def change_review(db, order, item):
    owner = visitor()
    now = int(time.time())
    item_id = item["id"]
    sku = item["supplierSku"] if item.get("substituted") else None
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
        if "sku" in body:
            if choice != "approved" or body.get("sku") not in [v["sku"] for v in item.get("options", [])]:
                abort(409)
            sku = body["sku"]
        elif choice == "approved":
            note = ""

    db.execute("DELETE FROM reviews WHERE updated <= ?", (now - TTL,))
    db.execute("DELETE FROM reviews WHERE visitor=? AND item=?", (owner, item_id))
    if request.method == "PUT":
        db.execute("INSERT INTO reviews (visitor, scenario, item, decision, comment, updated, sku) "
                   "VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (owner, order["state"], item_id, choice, note, now, sku))


def approved_version(db):
    row = db.execute("SELECT version FROM approvals WHERE visitor=? AND updated>?",
                     (visitor(), int(time.time()) - TTL)).fetchone()
    return row[0] if row else None


def approve_offer(db, order):
    owner, now = visitor(), int(time.time())
    db.execute("DELETE FROM approvals WHERE updated<=?", (now - TTL,))
    db.execute("INSERT OR REPLACE INTO approvals VALUES (?, ?, ?)",
               (owner, order["offerVersion"], now))
    # Approval applies to every priced line, including those not reviewed individually.
    for item in order["items"]:
        if item["status"] == "matched" and item["id"] not in order["reviews"]:
            db.execute("INSERT OR REPLACE INTO reviews VALUES (?, 'offer', ?, 'approved', '', ?, NULL)",
                       (owner, item["id"], now))


def revoke_approval(db):
    db.execute("DELETE FROM approvals WHERE visitor=?", (visitor(),))
