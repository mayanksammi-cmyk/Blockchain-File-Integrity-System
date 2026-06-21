#!/usr/bin/env python3
from __future__ import annotations

import csv
import hashlib
import logging
import os
import sqlite3
from datetime import datetime
from functools import wraps
from pathlib import Path
from typing import Dict, List, Tuple

from flask import Flask, flash, jsonify, redirect, render_template, request, send_file, session, url_for

from blockchain import Blockchain

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DB_FILE = DATA_DIR / "integrity.db"
LOG_FILE = DATA_DIR / "app.log"
EXPORT_FILE = DATA_DIR / "exported_blockchain.csv"

APP_USER = os.environ.get("BIFIS_USER", "admin")
APP_PASSWORD = os.environ.get("BIFIS_PASS", "admin123")
SECRET_KEY = os.environ.get("BIFIS_SECRET", "change-me-in-production")

app = Flask(__name__)
app.secret_key = SECRET_KEY
blockchain = Blockchain()

DATA_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    filename=str(LOG_FILE),
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
logger = logging.getLogger("bifis")


def get_db():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tracked_files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                path TEXT UNIQUE NOT NULL,
                source_type TEXT NOT NULL,
                root_path TEXT NOT NULL,
                recursive INTEGER NOT NULL DEFAULT 0,
                added_at TEXT NOT NULL,
                baseline_hash TEXT NOT NULL,
                last_checked TEXT,
                status TEXT NOT NULL DEFAULT 'unknown',
                note TEXT DEFAULT ''
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS verification_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                path TEXT NOT NULL,
                event_type TEXT NOT NULL,
                status TEXT NOT NULL,
                message TEXT NOT NULL,
                event_time TEXT NOT NULL
            )
            """
        )
        conn.commit()


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def normalize_path(p: str) -> Path:
    return Path(p).expanduser().resolve()


def compute_sha256(file_path: Path) -> str:
    h = hashlib.sha256()
    with file_path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def gather_files(target: Path, recursive: bool) -> List[Path]:
    if target.is_file():
        return [target]
    if not target.is_dir():
        return []
    if recursive:
        return [p for p in target.rglob("*") if p.is_file()]
    return [p for p in target.iterdir() if p.is_file()]


def write_log(path: str, event_type: str, status: str, message: str) -> None:
    with get_db() as conn:
        conn.execute(
            "INSERT INTO verification_logs (path, event_type, status, message, event_time) VALUES (?, ?, ?, ?, ?)",
            (path, event_type, status, message, now_iso()),
        )
        conn.commit()
    logger.info("%s | %s | %s | %s", event_type, status, path, message)


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("logged_in"):
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


def upsert_tracked(path: str, source_type: str, root_path: str, recursive: int, file_hash: str) -> None:
    with get_db() as conn:
        existing = conn.execute("SELECT id FROM tracked_files WHERE path = ?", (path,)).fetchone()
        if existing:
            conn.execute(
                """
                UPDATE tracked_files
                SET source_type = ?, root_path = ?, recursive = ?, added_at = ?, baseline_hash = ?, last_checked = ?, status = ?, note = ?
                WHERE path = ?
                """,
                (source_type, root_path, recursive, now_iso(), file_hash, now_iso(), "intact", "Baseline refreshed", path),
            )
        else:
            conn.execute(
                """
                INSERT INTO tracked_files (path, source_type, root_path, recursive, added_at, baseline_hash, last_checked, status, note)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (path, source_type, root_path, recursive, now_iso(), file_hash, now_iso(), "intact", "Baseline created"),
            )
        conn.commit()


def track_target(user_input_path: str, recursive: bool = False) -> Tuple[int, int, List[str]]:
    target = normalize_path(user_input_path)
    if not target.exists():
        return 0, 0, [f"Path not found: {target}"]

    files = gather_files(target, recursive)
    if not files:
        return 0, 0, [f"No files found under: {target}"]

    added = 0
    errors: List[str] = []
    for file_path in files:
        try:
            file_hash = compute_sha256(file_path)
            upsert_tracked(
                path=str(file_path),
                source_type="directory" if target.is_dir() else "file",
                root_path=str(target),
                recursive=1 if recursive else 0,
                file_hash=file_hash,
            )
            blockchain.add_block(
                file_path=str(file_path),
                file_hash=file_hash,
                action="baseline",
                source_root=str(target),
            )
            write_log(str(file_path), "track", "intact", f"Tracked baseline for {file_path}")
            added += 1
        except Exception as e:
            errors.append(f"{file_path}: {e}")
    return added, len(errors), errors


def remove_tracked(user_input_path: str) -> int:
    target = str(normalize_path(user_input_path))
    with get_db() as conn:
        row = conn.execute("SELECT source_type FROM tracked_files WHERE path = ?", (target,)).fetchone()
        if row:
            deleted = conn.execute("DELETE FROM tracked_files WHERE path = ?", (target,)).rowcount
        else:
            deleted = conn.execute("DELETE FROM tracked_files WHERE root_path = ?", (target,)).rowcount
        conn.commit()
    write_log(target, "remove", "info", f"Removed {deleted} tracked entries for {target}")
    return deleted


def fetch_tracked() -> List[Dict]:
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM tracked_files ORDER BY added_at DESC, path ASC").fetchall()
    items = [dict(r) for r in rows]
    for item in items:
        item["block_count"] = len(blockchain.get_blocks_for_path(item["path"]))
    return items


def get_tracked_by_id(item_id: int):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM tracked_files WHERE id = ?", (item_id,)).fetchone()
    return dict(row) if row else None


def verify_path(path: str) -> Tuple[str, str, str]:
    item_path = Path(path)
    latest_block = blockchain.latest_block_for_path(path)
    if latest_block is None:
        return "unknown", "No blockchain baseline found", "unknown"
    if not item_path.exists():
        return "tampered", "File missing on disk", "missing"
    try:
        current_hash = compute_sha256(item_path)
    except Exception as e:
        return "tampered", f"Unable to hash file: {e}", "error"

    baseline_hash = latest_block["file_hash"]
    if current_hash == baseline_hash:
        return "intact", "Current hash matches blockchain baseline", "ok"
    return "tampered", "Hash mismatch detected", "mismatch"


def verify_item(item_id: int) -> Dict:
    item = get_tracked_by_id(item_id)
    if not item:
        return {"ok": False, "message": "Tracked item not found"}
    status, message, code = verify_path(item["path"])
    with get_db() as conn:
        conn.execute(
            "UPDATE tracked_files SET last_checked = ?, status = ?, note = ? WHERE id = ?",
            (now_iso(), status, message, item_id),
        )
        conn.commit()
    write_log(item["path"], "verify", status, message)
    return {"ok": True, "status": status, "message": message, "code": code, "path": item["path"], "id": item_id}


def verify_all_items() -> Dict:
    items = fetch_tracked()
    results = []
    for item in items:
        result = verify_item(item["id"])
        results.append(result)
    return {"results": results, "count": len(results)}


def dashboard_context():
    valid, blockchain_message = blockchain.is_valid()
    items = fetch_tracked()
    total = len(items)
    intact = sum(1 for i in items if i.get("status") == "intact")
    tampered = sum(1 for i in items if i.get("status") == "tampered")
    unknown = total - intact - tampered
    return {
        "items": items,
        "total": total,
        "intact": intact,
        "tampered": tampered,
        "unknown": unknown,
        "chain_valid": valid,
        "chain_message": blockchain_message,
    }


@app.route("/")
def index():
    return redirect(url_for("dashboard") if session.get("logged_in") else url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user = request.form.get("username", "")
        password = request.form.get("password", "")
        if user == APP_USER and password == APP_PASSWORD:
            session["logged_in"] = True
            session["username"] = user
            flash("Login successful.", "success")
            return redirect(url_for("dashboard"))
        flash("Invalid credentials.", "danger")
    return render_template("login.html", app_user=APP_USER)


@app.route("/logout")
@login_required
def logout():
    session.clear()
    flash("Logged out.", "info")
    return redirect(url_for("login"))


@app.route("/dashboard")
@login_required
def dashboard():
    return render_template("dashboard.html", **dashboard_context())


@app.route("/add", methods=["POST"])
@login_required
def add():
    path = request.form.get("path", "").strip()
    recursive = request.form.get("recursive") == "on"
    if not path:
        flash("Please provide a file or directory path.", "warning")
        return redirect(url_for("dashboard"))

    added, errors_count, errors = track_target(path, recursive=recursive)
    if added:
        flash(f"Tracked {added} file(s) successfully.", "success")
    if errors:
        for err in errors[:5]:
            flash(err, "danger")
    if added == 0 and not errors:
        flash("No files were tracked.", "warning")
    return redirect(url_for("dashboard"))


@app.route("/remove", methods=["POST"])
@login_required
def remove():
    path = request.form.get("path", "").strip()
    if not path:
        flash("Please provide a path to remove.", "warning")
        return redirect(url_for("dashboard"))
    removed = remove_tracked(path)
    flash(f"Removed {removed} tracked entry(s).", "info")
    return redirect(url_for("dashboard"))


@app.route("/verify/<int:item_id>", methods=["POST"])
@login_required
def verify_single(item_id: int):
    result = verify_item(item_id)
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return jsonify(result)
    flash(f'{result.get("path")} → {result.get("status").upper()}: {result.get("message")}', "info" if result.get("status") == "intact" else "warning")
    return redirect(url_for("dashboard"))


@app.route("/verify-all", methods=["POST"])
@login_required
def verify_all():
    result = verify_all_items()
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return jsonify(result)
    flash(f"Verified {result['count']} item(s).", "info")
    return redirect(url_for("dashboard"))


@app.route("/history/<int:item_id>")
@login_required
def history(item_id: int):
    item = get_tracked_by_id(item_id)
    if not item:
        flash("Tracked item not found.", "danger")
        return redirect(url_for("dashboard"))
    blocks = blockchain.get_blocks_for_path(item["path"])
    return render_template("history.html", item=item, blocks=blocks, chain_valid=blockchain.is_valid()[0])


@app.route("/ledger")
@login_required
def ledger():
    chain = blockchain.chain
    chain_valid, chain_message = blockchain.is_valid()
    return render_template("ledger.html", chain=chain, chain_valid=chain_valid, chain_message=chain_message)


@app.route("/export")
@login_required
def export():
    blockchain.export_csv(EXPORT_FILE)
    return send_file(EXPORT_FILE, as_attachment=True, download_name="blockchain_ledger.csv")


@app.route("/api/status")
@login_required
def api_status():
    data = dashboard_context()
    data["chain"] = {
        "valid": data.pop("chain_valid"),
        "message": data.pop("chain_message"),
    }
    return jsonify(data)


@app.template_filter("ts")
def format_ts(ts):
    try:
        return datetime.fromtimestamp(float(ts)).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return str(ts)


if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=5000, debug=True)
