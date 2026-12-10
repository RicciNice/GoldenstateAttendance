"""
Goldenstate College Football Club - Attendance System
Local web server + SQLite database (Python standard library only).

Run:   python server.py              -> http://localhost:8000
       python server.py 5500         -> use another port
       python server.py --lan        -> also reachable from other devices on the Wi-Fi

Database file:  data/attendance.db   (copy this one file to back up everything)
Daily backups:  data/backups/attendance-YYYYMMDD.db   (last 30 days kept)
"""
import csv
import datetime as dt
import http.server
import io
import json
import socketserver
import sqlite3
import sys
import threading
import webbrowser
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
LAN = "--lan" in sys.argv
PORT = int(ARGS[0]) if ARGS else 8000
ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
DB_PATH = DATA / "attendance.db"
BACKUPS = DATA / "backups"

# The app state keys that are saved in the database.
KEYS = {
    "gfc_accounts_v2", "gfc_athletes_v2", "gfc_feed_v2",
    "gfc_audit_v2", "gfc_loginlog_v1", "gfc_history_v1",
}
ALIASES = {"/": "/index.html", "/check1.html": "/index.html"}
BLOCKED_PREFIXES = ("/data", "/.vscode", "/.git")
BLOCKED_SUFFIXES = (".py", ".bat", ".db", ".md")
MAX_BODY = 100 * 1024 * 1024

db_lock = threading.Lock()
_last_backup_day = None


# ----------------------------------------------------------------- database
def connect():
    con = sqlite3.connect(DB_PATH, timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    return con


SCHEMA = """
CREATE TABLE IF NOT EXISTS kv (            -- exact copy of the app's saved state
    key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS accounts (
    id TEXT PRIMARY KEY, name TEXT, role TEXT, password TEXT);
CREATE TABLE IF NOT EXISTS athletes (
    id TEXT PRIMARY KEY, name TEXT, position TEXT, coach_id TEXT,
    registered_on TEXT, last_log_date TEXT, time_in TEXT, time_out TEXT,
    status TEXT, excuse TEXT, face_signature TEXT, rfid TEXT);
CREATE TABLE IF NOT EXISTS attendance (    -- one row per athlete per day
    athlete_id TEXT, date TEXT, status TEXT, time_in TEXT, time_out TEXT, excuse TEXT,
    PRIMARY KEY (athlete_id, date));
CREATE TABLE IF NOT EXISTS attendance_edits (  -- who edited a day's attendance
    athlete_id TEXT, date TEXT, at TEXT, by_id TEXT, by_name TEXT, by_role TEXT,
    action TEXT, changes TEXT);
CREATE TABLE IF NOT EXISTS audit_log (
    at TEXT, by_id TEXT, by_name TEXT, by_role TEXT, athlete_id TEXT,
    athlete_name TEXT, coach_id TEXT, action TEXT, changes TEXT);
CREATE TABLE IF NOT EXISTS login_log (     -- who logged in to the dashboard, and when
    session_id TEXT PRIMARY KEY, user_id TEXT, name TEXT, role TEXT,
    login_at TEXT, logout_at TEXT, last_seen TEXT, ended_by TEXT);
CREATE INDEX IF NOT EXISTS idx_att_date ON attendance(date);
"""


def init_db():
    DATA.mkdir(exist_ok=True)
    BACKUPS.mkdir(exist_ok=True)
    with db_lock, connect() as con:
        con.executescript(SCHEMA)
        # databases made before RFID support: add the new column
        cols = [r[1] for r in con.execute("PRAGMA table_info(athletes)")]
        if "rfid" not in cols:
            con.execute("ALTER TABLE athletes ADD COLUMN rfid TEXT")


def _s(v):
    return "" if v is None else str(v)


def rebuild(con, key, raw):
    """Refresh the readable tables (athletes, attendance ...) from the saved JSON."""
    try:
        data = json.loads(raw) if raw is not None else None
    except ValueError:
        return
    if key == "gfc_accounts_v2":
        con.execute("DELETE FROM accounts")
        for a in (data or {}).values():
            con.execute("INSERT OR REPLACE INTO accounts VALUES (?,?,?,?)",
                        (_s(a.get("id")), _s(a.get("name")), _s(a.get("role")), _s(a.get("password"))))
    elif key == "gfc_athletes_v2":
        con.execute("DELETE FROM athletes")
        for a in data or []:
            con.execute("INSERT OR REPLACE INTO athletes (id, name, position, coach_id, registered_on, "
                        "last_log_date, time_in, time_out, status, excuse, face_signature, rfid) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (
                _s(a.get("id")), _s(a.get("name")), _s(a.get("position")), _s(a.get("coachId")),
                _s(a.get("registeredOn")), _s(a.get("lastLogDate")), _s(a.get("timeIn")),
                _s(a.get("timeOut")), _s(a.get("status")), _s(a.get("excuse")),
                json.dumps(a.get("faceDescriptor")), _s(a.get("rfid"))))
    elif key == "gfc_history_v1":
        con.execute("DELETE FROM attendance")
        con.execute("DELETE FROM attendance_edits")
        for aid, days in (data or {}).items():
            for date, r in (days or {}).items():
                con.execute("INSERT OR REPLACE INTO attendance VALUES (?,?,?,?,?,?)", (
                    aid, date, _s(r.get("status")), _s(r.get("timeIn")),
                    _s(r.get("timeOut")), _s(r.get("excuse"))))
                for e in r.get("edits") or []:
                    con.execute("INSERT INTO attendance_edits VALUES (?,?,?,?,?,?,?,?)", (
                        aid, date, _s(e.get("at")), _s(e.get("byId")), _s(e.get("byName")),
                        _s(e.get("byRole")), _s(e.get("action")), " | ".join(e.get("changes") or [])))
    elif key == "gfc_loginlog_v1":
        con.execute("DELETE FROM login_log")

        def _t(ms):
            try:
                return dt.datetime.fromtimestamp(int(ms) / 1000).isoformat(sep=" ", timespec="seconds")
            except (TypeError, ValueError, OSError):
                return ""
        for r in data or []:
            con.execute("INSERT OR REPLACE INTO login_log VALUES (?,?,?,?,?,?,?,?)", (
                _s(r.get("id")), _s(r.get("userId")), _s(r.get("name")), _s(r.get("role")),
                _t(r.get("loginAt")), _t(r.get("logoutAt")), _t(r.get("lastSeen")), _s(r.get("endedBy"))))
    elif key == "gfc_audit_v2":
        con.execute("DELETE FROM audit_log")
        for e in data or []:
            changes = e.get("changes")
            if isinstance(changes, list):
                changes = " | ".join(c if isinstance(c, str) else json.dumps(c) for c in changes)
            con.execute("INSERT INTO audit_log VALUES (?,?,?,?,?,?,?,?,?)", (
                _s(e.get("at")), _s(e.get("byId")), _s(e.get("byName")), _s(e.get("byRole")),
                _s(e.get("athleteId")), _s(e.get("athleteName")), _s(e.get("coachId")),
                _s(e.get("action")), _s(changes)))


def get_state():
    with db_lock, connect() as con:
        rows = con.execute("SELECT key, value FROM kv").fetchall()
    return {"empty": not rows, "keys": {r["key"]: r["value"] for r in rows}}


def save_items(items):
    now = dt.datetime.now().isoformat(timespec="seconds")
    with db_lock, connect() as con:
        for key, value in items.items():
            if key not in KEYS:
                continue
            if value is None:
                con.execute("DELETE FROM kv WHERE key=?", (key,))
            else:
                con.execute("INSERT INTO kv VALUES (?,?,?) ON CONFLICT(key) DO UPDATE "
                            "SET value=excluded.value, updated_at=excluded.updated_at",
                            (key, value, now))
            if key != "gfc_feed_v2":
                rebuild(con, key, value)
    daily_backup()


def daily_backup():
    global _last_backup_day
    today = dt.date.today().isoformat()
    if _last_backup_day == today:
        return
    _last_backup_day = today
    target = BACKUPS / f"attendance-{today.replace('-', '')}.db"
    try:
        with db_lock:
            src = connect()
            dst = sqlite3.connect(target)
            src.backup(dst)
            dst.close()
            src.close()
        for old in sorted(BACKUPS.glob("attendance-*.db"))[:-30]:
            old.unlink()
    except Exception as e:  # never break saving because of a backup problem
        print("Backup warning:", e)


def backup_bytes():
    tmp = DATA / "_download.tmp"
    with db_lock:
        src = connect()
        dst = sqlite3.connect(tmp)
        src.backup(dst)
        dst.close()
        src.close()
    data = tmp.read_bytes()
    tmp.unlink(missing_ok=True)
    return data


def attendance_csv(month):
    sql = """
        SELECT t.date, a.id, a.name, COALESCE(c.name, a.coach_id), a.position,
               t.status, t.time_in, t.time_out, t.excuse,
               (SELECT COUNT(*) FROM attendance_edits e
                  WHERE e.athlete_id=t.athlete_id AND e.date=t.date)
        FROM attendance t
        LEFT JOIN athletes a ON a.id = t.athlete_id
        LEFT JOIN accounts c ON c.id = a.coach_id
        {where}
        ORDER BY t.date, a.name"""
    where, params = "", ()
    if month:
        where, params = "WHERE t.date LIKE ?", (month + "%",)
    with db_lock, connect() as con:
        rows = con.execute(sql.format(where=where), params).fetchall()
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Date", "Athlete ID", "Athlete", "Coach", "Position", "Status",
                "Time In", "Time Out", "Excuse", "Times Edited"])
    for r in rows:
        w.writerow(list(r))
    return ("\ufeff" + out.getvalue()).encode("utf-8")  # BOM so Excel opens it correctly


# ------------------------------------------------------------------- server
class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {
        **http.server.SimpleHTTPRequestHandler.extensions_map,
        ".js": "text/javascript", ".css": "text/css",
        ".woff2": "font/woff2", ".mjs": "text/javascript",
        ".wasm": "application/wasm", ".task": "application/octet-stream", ".svg": "image/svg+xml",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    # ---- helpers
    def send_bytes(self, code, body, ctype, extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, code, obj):
        self.send_bytes(code, json.dumps(obj).encode("utf-8"), "application/json")

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, fmt, *args):
        line = str(args[0]) if args else ""
        if "favicon" not in line and "/api/state" not in line:
            super().log_message(fmt, *args)

    # ---- routes
    def do_GET(self):
        url = urlparse(self.path)
        path = url.path
        if path.startswith("/api/"):
            return self.api_get(path, parse_qs(url.query))
        if path.startswith(BLOCKED_PREFIXES) or path.endswith(BLOCKED_SUFFIXES):
            return self.send_error(404)
        if path in ALIASES:
            self.path = ALIASES[path]
        super().do_GET()

    def do_HEAD(self):
        if self.path.startswith("/api/"):
            return self.send_bytes(200, b"", "application/json")
        super().do_HEAD()

    def do_POST(self):
        if urlparse(self.path).path != "/api/state":
            return self.send_error(404)
        try:
            length = int(self.headers.get("Content-Length", 0))
            if length > MAX_BODY:
                return self.send_json(413, {"ok": False, "error": "too large"})
            body = json.loads(self.rfile.read(length) or b"{}")
            items = body.get("items", {})
            if not isinstance(items, dict):
                raise ValueError("items must be an object")
            save_items(items)
            self.send_json(200, {"ok": True})
        except Exception as e:
            self.send_json(400, {"ok": False, "error": str(e)})

    def api_get(self, path, query):
        if path == "/api/state":
            return self.send_json(200, get_state())
        if path == "/api/health":
            return self.send_json(200, {"ok": True, "db": str(DB_PATH.relative_to(ROOT))})
        if path == "/api/export/attendance.csv":
            month = (query.get("month") or [""])[0]
            name = f"attendance-{month or 'all'}.csv"
            return self.send_bytes(200, attendance_csv(month), "text/csv; charset=utf-8",
                                   {"Content-Disposition": f'attachment; filename="{name}"'})
        if path == "/api/backup":
            name = f"attendance-backup-{dt.date.today().isoformat()}.db"
            return self.send_bytes(200, backup_bytes(), "application/octet-stream",
                                   {"Content-Disposition": f'attachment; filename="{name}"'})
        self.send_error(404)


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


if __name__ == "__main__":
    init_db()
    host = "" if LAN else "127.0.0.1"
    url = f"http://localhost:{PORT}/"
    try:
        httpd = Server((host, PORT), Handler)
    except OSError:
        print(f"Port {PORT} is already in use. Close the other server or run: python server.py 8001")
        sys.exit(1)
    print("=" * 60)
    print(" Goldenstate Attendance System is running")
    print(f" Open:      {url}")
    print(f" Database:  {DB_PATH}")
    if LAN:
        print(" LAN mode:  other devices on your Wi-Fi can open this server")
    print(" Stop:      press Ctrl + C")
    print("=" * 60)
    threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.")
