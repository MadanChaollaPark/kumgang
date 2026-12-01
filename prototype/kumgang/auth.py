"""로컬 계정, 세션, 권한 및 감사 기록."""

from base64 import b64decode, b64encode
from datetime import datetime, timedelta
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
from urllib.parse import quote, urlsplit

from . import db, domains
from .services import NotFound, RuleError, choice, clean


ADMIN = "관리자"
CLERK = "종무원"
VIEWER = "조회"
ROLES = (ADMIN, CLERK, VIEWER)
IDLE_LIMIT = timedelta(minutes=30)
SESSION_LIMIT = timedelta(hours=12)
LOGIN_WINDOW = timedelta(minutes=10)
COOKIE_NAME = "kg_session"
LOGIN_ERROR = "아이디 또는 비밀번호가 맞지 않습니다."
DENIED_ERROR = "이 작업을 할 권한이 없습니다."
SCRYPT = {"n": 2**14, "r": 8, "p": 1, "dklen": 32}
HASH_PREFIX = "scrypt$16384$8$1"
USERNAME = re.compile(r"[\w.-]{1,60}")
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")

BUSINESS_GET = (
    "home", "chukwon", "household_new", "household", "household_history",
    "member_editor", "spirit_editor", "events", "event_editor", "intake", "registration",
    "ledger", "ledger_editor", "ledger_close", "ledger_report", "receipts", "receipt_new",
    "receipt_preview", "print_hub", "print_preview", "birthdays", "birthday_letters",
    "modum", "sms", "schedule", "schedule_editor", "schedule_print",
)
CLERK_POST = (
    "household_new", "household", "confirm_household_flags", "member_editor", "spirit_editor",
    "intake", "registration", "ledger_editor", "receipt_new", "modum", "sms",
    "schedule_editor", "schedule_delete",
)
ADMIN_POST = ("remove_household", "member_action", "remove_spirit", "ledger_action",
              "ledger_close", "receipt_void", "event_editor", "modum_settings", "modum_delete_households", "admin_office",
              "archive_household")
ROLE_POLICY = {
    **{(name, "GET"): ROLES for name in BUSINESS_GET},
    **{(name, "POST"): (ADMIN, CLERK) for name in CLERK_POST},
    **{(name, "POST"): (ADMIN,) for name in ADMIN_POST},
    ("admin_users", "GET"): (ADMIN,), ("admin_users", "POST"): (ADMIN,),
    ("admin_user", "GET"): (ADMIN,), ("admin_user", "POST"): (ADMIN,),
    ("admin_audit", "GET"): (ADMIN,),
    ("admin_office", "GET"): (ADMIN,),
    ("admin_import", "GET"): (ADMIN,), ("admin_import", "POST"): (ADMIN,),
    ("memorial_archives", "GET"): (ADMIN,), ("memorial_archive_detail", "GET"): (ADMIN,),
    ("memorial_archive_import", "GET"): (ADMIN,), ("memorial_archive_import", "POST"): (ADMIN,),
    ("memorial_archive_row", "GET"): (ADMIN,), ("memorial_archive_row", "POST"): (ADMIN,),
    ("archive_household", "GET"): (ADMIN,),
    ("member_export", "GET"): (ADMIN, CLERK), ("ledger_export", "GET"): (ADMIN, CLERK),
    ("modum_settings", "GET"): (ADMIN,), ("modum_export", "GET"): (ADMIN, CLERK),
    ("saved_road_address_lookup", "GET"): (ADMIN, CLERK),
    ("receipt_statement", "GET"): (ADMIN, CLERK),
    ("birthday_letters", "POST"): (ADMIN, CLERK),
    ("memorial_mail", "POST"): ROLES,
    ("account_password", "GET"): ROLES, ("account_password", "POST"): ROLES,
    ("logout", "POST"): ROLES,
    # Lane routes: roles are frozen in kumgang/domains/__init__.py.
    **domains.role_policy(),
}
DOMAIN_POST = domains.audited_names()


def validate_password(password):
    if len(password) < 10:
        raise RuleError("비밀번호는 10자 이상이어야 합니다.")
    if len(password) > 1024:
        raise RuleError("비밀번호는 1,024자 이하이어야 합니다.")


def password_hash(password):
    validate_password(password)
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, **SCRYPT)
    return f"{HASH_PREFIX}${b64encode(salt).decode()}${b64encode(digest).decode()}"


def verify_password(password, stored):
    if len(password) > 1024:
        return False
    try:
        prefix, salt, digest = stored.rsplit("$", 2)
        salt, digest = b64decode(salt, validate=True), b64decode(digest, validate=True)
    except ValueError:
        return False
    if prefix != HASH_PREFIX or len(salt) != 16 or len(digest) != 32:
        return False
    candidate = hashlib.scrypt(password.encode(), salt=salt, **SCRYPT)
    return hmac.compare_digest(candidate, digest)


def get_user(conn, user_id):
    user = conn.execute("SELECT * FROM app_user WHERE id = ?", (user_id,)).fetchone()
    if user is None:
        raise NotFound("계정을 찾을 수 없습니다.")
    return user


def create_user(conn, username, display_name, role, password, *, actor=None):
    username = username.strip()
    if not USERNAME.fullmatch(username):
        raise RuleError("아이디는 60자 이하의 문자, 숫자, 마침표, 밑줄 또는 하이픈을 사용해 주세요.")
    display_name = clean(display_name, "이름", required=True, limit=60)
    role = choice(role, "역할", ROLES)
    hashed = password_hash(password)
    stamp = db.now().isoformat()
    with db.atomic(conn):
        try:
            user_id = conn.execute("""
                INSERT INTO app_user (username, display_name, role, pw_hash, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (username, display_name, role, hashed, stamp, stamp)).lastrowid
        except sqlite3.IntegrityError as exc:
            if exc.sqlite_errorcode != sqlite3.SQLITE_CONSTRAINT_UNIQUE:
                raise
            raise RuleError("이미 사용 중인 아이디입니다.") from exc
        who = {"actor_username": actor["username"]} if actor else {"actor": "bootstrap"}
        audit(conn, actor, "user.create", "app_user", user_id, {
            "fields": ["username", "display_name", "role", "active", "pw_hash"],
            "username": username, "role": role, **who,
        })
        return user_id


def update_user(conn, actor, user_id, role, active, password):
    role = choice(role, "역할", ROLES)
    active = int(choice(active, "사용 여부", ("0", "1")))
    with db.atomic(conn):
        user = get_user(conn, user_id)
        if user["active"] and user["role"] == ADMIN and (role != ADMIN or not active):
            other = conn.execute("""
                SELECT 1 FROM app_user WHERE role = ? AND active = 1 AND id <> ? LIMIT 1
            """, (ADMIN, user_id)).fetchone()
            if not other:
                raise RuleError("마지막으로 사용 중인 관리자 계정의 역할 또는 사용 여부는 변경할 수 없습니다.")
        if (role, active) != (user["role"], user["active"]) or password:
            conn.execute("""
                UPDATE app_user SET role = ?, active = ?, pw_hash = ?, updated_at = ? WHERE id = ?
            """, (role, active, password_hash(password) if password else user["pw_hash"],
                  db.now().isoformat(), user_id))
            conn.execute("DELETE FROM session WHERE user_id = ?", (user_id,))
        if role != user["role"]:
            audit(conn, actor, "user.role_change", "app_user", user_id,
                  {"fields": ["role"], "before": {"role": user["role"]}, "after": {"role": role}})
        if active != user["active"]:
            audit(conn, actor, "user.activate" if active else "user.deactivate", "app_user", user_id,
                  {"fields": ["active"], "before": {"active": user["active"]}, "after": {"active": active}})
        if password:
            audit(conn, actor, "user.password_reset", "app_user", user_id, {"fields": ["pw_hash"]})


def change_password(conn, actor, current, password):
    with db.atomic(conn):
        user = get_user(conn, actor["id"])
        if not verify_password(current, user["pw_hash"]):
            raise RuleError("현재 비밀번호가 맞지 않습니다.")
        conn.execute("UPDATE app_user SET pw_hash = ?, updated_at = ? WHERE id = ?",
                     (password_hash(password), db.now().isoformat(), user["id"]))
        conn.execute("DELETE FROM session WHERE user_id = ?", (user["id"],))
        audit(conn, actor, "user.password_change", "app_user", user["id"], {"fields": ["pw_hash"]})


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest() if TOKEN.fullmatch(token) else ""


def session_user(conn, token, *, refresh=True):
    hashed = token_hash(token)
    if not hashed:
        return None
    now = db.now()
    row = conn.execute("""
        SELECT u.*, s.last_seen FROM session s JOIN app_user u ON u.id = s.user_id
        WHERE s.token_hash = ? AND s.last_seen > ? AND s.expires_at > ? AND u.active = 1
    """, (hashed, (now - IDLE_LIMIT).isoformat(), now.isoformat())).fetchone()
    cutoff = (now - timedelta(seconds=60)).isoformat()
    if refresh and row and row["last_seen"] < cutoff:
        previous_timeout = conn.execute("PRAGMA busy_timeout").fetchone()[0]
        conn.execute("PRAGMA busy_timeout = 25")
        try:
            conn.execute("UPDATE session SET last_seen = ? WHERE token_hash = ? AND last_seen < ?",
                         (now.isoformat(), hashed, cutoff))
        except sqlite3.OperationalError as exc:
            if (exc.sqlite_errorcode & 0xff) not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                raise
        finally:
            conn.execute(f"PRAGMA busy_timeout = {previous_timeout}")
    return row


def sign_in(conn, username, password, prior_token=""):
    username = username.strip()
    with db.atomic(conn):
        now = db.now()
        stamp = now.isoformat()
        user = (conn.execute("SELECT * FROM app_user WHERE username = ?", (username,)).fetchone()
                if USERNAME.fullmatch(username) else None)
        attempt_key = user["username"] if user else db.login_attempt_key(conn, username)
        attempts = [datetime.fromisoformat(row["at"]) for row in conn.execute("""
            SELECT at FROM login_attempt WHERE username = ? ORDER BY at DESC LIMIT 5
        """, (attempt_key,))]
        blocked = (len(attempts) == 5 and attempts[0] - attempts[-1] < LOGIN_WINDOW
                   and now - attempts[0] < LOGIN_WINDOW)
        stored = user["pw_hash"] if user else f"{HASH_PREFIX}$AAAAAAAAAAAAAAAAAAAAAA==$AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="
        valid = verify_password(password, stored)
        if blocked or user is None or not user["active"] or not valid:
            if not blocked:
                conn.execute("DELETE FROM login_attempt WHERE at <= ?", ((now - 2 * LOGIN_WINDOW).isoformat(),))
                conn.execute("INSERT INTO login_attempt VALUES (?, ?)", (attempt_key, stamp))
            audit(conn, None, "login.failure", "app_user", None, {"username": user["username"] if user else "(미등록 아이디)"})
            return ""
        conn.execute("DELETE FROM login_attempt WHERE username = ?", (attempt_key,))
        conn.execute("DELETE FROM session WHERE token_hash = ? OR last_seen <= ? OR expires_at <= ?",
                     (token_hash(prior_token), (now - IDLE_LIMIT).isoformat(), stamp))
        token = secrets.token_urlsafe(32)
        conn.execute("INSERT INTO session VALUES (?, ?, ?, ?, ?)",
                     (token_hash(token), user["id"], stamp, stamp, (now + SESSION_LIMIT).isoformat()))
        audit(conn, user, "login.success", "app_user", user["id"], {})
        return token


def sign_out(conn, user, token):
    conn.execute("DELETE FROM session WHERE token_hash = ?", (token_hash(token),))
    audit(conn, user, "logout", "app_user", user["id"], {})


def session_cookie(token):
    expiry = "" if token else "; Max-Age=0"
    return f"{COOKIE_NAME}={token}; HttpOnly; SameSite=Strict; Path=/{expiry}"


def local_next(value):
    if not value.startswith("/") or value.startswith("//") or "\\" in value or re.search(r"[\s\x00-\x1f\x7f]", value):
        return "/"
    try:
        parsed = urlsplit(value)
    except ValueError:
        return "/"
    if not parsed.path.startswith("/") or parsed.netloc or parsed.scheme:
        return "/"
    return quote(value, safe="/%?&=:+;,@!$'()*#[]")


def canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def audit_digest(previous, row):
    return hashlib.sha256((previous + canonical_json(row)).encode()).hexdigest()


def audit(conn, actor, action, entity, entity_id, detail):
    row = {
        "at": db.now().isoformat(),
        "actor_id": actor["id"] if actor else None,
        "actor_name": actor["display_name"] if actor else "",
        "actor_role": actor["role"] if actor else "",
        "action": action,
        "entity": entity,
        "entity_id": entity_id,
        "detail_json": canonical_json(detail),
    }
    # SQLite serializes the append and tail lookup in a single write statement.
    conn.create_function("kg_audit_digest", 2, lambda previous, number: audit_digest(previous, {**row, "id": number}))
    try:
        conn.execute("""
            INSERT INTO audit_log (id, at, actor_id, actor_name, actor_role, action, entity, entity_id,
                detail_json, prev_hash, hash)
            SELECT next_id, :at, :actor_id, :actor_name, :actor_role, :action, :entity, :entity_id,
                   :detail_json, previous, kg_audit_digest(previous, next_id)
            FROM (
                SELECT COALESCE(tail.id + 1, 1) AS next_id, COALESCE(tail.hash, '') AS previous
                FROM (SELECT 1) LEFT JOIN (SELECT id, hash FROM audit_log ORDER BY id DESC LIMIT 1) tail ON 1
            )
        """, row)
    finally:
        conn.create_function("kg_audit_digest", 2, None)


def import_change_digest(rows):
    """Round 10 contract: bind the full import detail set to its protected audit entry.
    rows are (entity, entity_id, fields_json) tuples; order does not matter."""
    rows = list(rows)
    # Round 11: exact values only. A stored ID changed to 1.5 or "x" must not normalize to a valid digest.
    if any(type(entity_id) is not int or type(entity) is not str or type(fields) is not str
           for entity, entity_id, fields in rows):
        raise ValueError("import detail row has a malformed value")
    ordered = sorted((entity, entity_id, fields) for entity, entity_id, fields in rows)
    return hashlib.sha256(canonical_json(ordered).encode()).hexdigest()


def verify_import_details(conn, audit_id, detail_json):
    try:
        detail = json.loads(detail_json)
    except (TypeError, ValueError):
        return False
    expected = detail.get("changes_sha256") if isinstance(detail, dict) else None
    rows = conn.execute("SELECT entity, entity_id, fields_json FROM import_change WHERE audit_id = ?",
                        (audit_id,)).fetchall()
    if expected is None:
        # Entries written before Round 10 carry no digest; they keep the hash-chain check only.
        return True
    try:
        return len(rows) == detail.get("change_count") and import_change_digest(rows) == expected
    except ValueError:
        return False


def verify_audit_chain(conn):
    previous = ""
    expected_id = 1
    for record in conn.execute("SELECT * FROM audit_log ORDER BY id"):
        row = dict(record)
        digest = row.pop("hash")
        if row.pop("prev_hash") != previous or row["id"] != expected_id:
            return row["id"]
        try:
            if audit_digest(previous, row) != digest:
                return row["id"]
        except TypeError:
            return row["id"]
        if row["action"] == "import.commit" and not verify_import_details(conn, row["id"], row["detail_json"]):
            return row["id"]
        previous = digest
        expected_id += 1
    return None
