"""SQLite 연결, 스키마 및 쓰기 트랜잭션."""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hmac
import json
import os
import re
import secrets
import sqlite3

KST = timezone(timedelta(hours=9), "KST")
SCHEMA_VERSION = 6
DB_SIDECARS = ("-wal", "-shm", "-journal")

RECEIPT_ITEM = """
    CREATE TABLE IF NOT EXISTS receipt_item (
        receipt_id INTEGER NOT NULL REFERENCES receipt(id) ON DELETE CASCADE,
        ledger_id INTEGER NOT NULL REFERENCES ledger(id),
        amount INTEGER NOT NULL CHECK (amount > 0),
        tx_date TEXT NOT NULL,
        account_name TEXT NOT NULL,
        PRIMARY KEY (receipt_id, ledger_id)
    )
"""
SMS_OUTBOX = """
    CREATE TABLE IF NOT EXISTS sms_outbox (
        id INTEGER PRIMARY KEY,
        created_at TEXT NOT NULL,
        recipients_json TEXT NOT NULL,
        body TEXT NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('SMS', 'MMS')),
        status TEXT NOT NULL DEFAULT '보관(미발송)' CHECK (status = '보관(미발송)')
    )
"""


def now():
    return datetime.now(KST)


def today():
    return now().date()


def connect(path, *, uri=False):
    conn = sqlite3.connect(path, isolation_level=None, uri=uri)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA recursive_triggers = ON")
    return conn


@contextmanager
def atomic(conn):
    nested = conn.in_transaction
    conn.execute("SAVEPOINT write_scope" if nested else "BEGIN IMMEDIATE")
    try:
        yield
        if nested:
            conn.execute("RELEASE write_scope")
        else:
            conn.commit()
    except BaseException:
        if nested:
            conn.execute("ROLLBACK TO write_scope")
            conn.execute("RELEASE write_scope")
        else:
            conn.rollback()
        raise


SCHEMA = f"""
    CREATE TABLE IF NOT EXISTS household (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        chukwon_no TEXT NOT NULL UNIQUE,
        kind TEXT NOT NULL CHECK (kind IN ('신도', '비신도')),
        head_member_id INTEGER REFERENCES member(id) ON DELETE SET NULL,
        phone TEXT NOT NULL DEFAULT '',
        mobile TEXT NOT NULL DEFAULT '',
        zipcode TEXT NOT NULL DEFAULT '',
        road_addr TEXT NOT NULL DEFAULT '',
        addr_detail TEXT NOT NULL DEFAULT '',
        addr_unknown INTEGER NOT NULL DEFAULT 0 CHECK (addr_unknown IN (0, 1)),
        sms_ok INTEGER NOT NULL DEFAULT 0 CHECK (sms_ok IN (0, 1)),
        memo TEXT NOT NULL DEFAULT '',
        created_on TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS member (
        id INTEGER PRIMARY KEY,
        household_id INTEGER NOT NULL REFERENCES household(id) ON DELETE CASCADE,
        name TEXT NOT NULL,
        relation TEXT NOT NULL,
        calendar TEXT NOT NULL CHECK (calendar IN ('양', '음')),
        birth_y INTEGER,
        birth_m INTEGER CHECK (birth_m BETWEEN 1 AND 12),
        birth_d INTEGER CHECK (birth_d BETWEEN 1 AND 31),
        birth_hour TEXT NOT NULL DEFAULT '',
        mobile TEXT NOT NULL DEFAULT '',
        ord INTEGER NOT NULL,
        deceased_flag INTEGER NOT NULL DEFAULT 0 CHECK (deceased_flag = 0)
    );
    CREATE TABLE IF NOT EXISTS spirit (
        id INTEGER PRIMARY KEY,
        household_id INTEGER NOT NULL REFERENCES household(id) ON DELETE CASCADE,
        name TEXT NOT NULL,
        bongwan TEXT NOT NULL DEFAULT '',
        gender TEXT NOT NULL DEFAULT '',
        relation_to_bokwi TEXT NOT NULL DEFAULT '',
        bokwi_member_id INTEGER REFERENCES member(id) ON DELETE SET NULL,
        death_date TEXT,
        jesa_month INTEGER CHECK (jesa_month BETWEEN 1 AND 12),
        jesa_day INTEGER CHECK (jesa_day BETWEEN 1 AND 31),
        ord INTEGER NOT NULL
    );
    CREATE TABLE IF NOT EXISTS event (
        id INTEGER PRIMARY KEY,
        year INTEGER NOT NULL,
        category TEXT NOT NULL CHECK (category IN (
            '일반행사', '인등행사', '연등행사', '영가행사', '불사행사'
        )),
        name TEXT NOT NULL,
        start_on TEXT NOT NULL,
        end_on TEXT NOT NULL CHECK (end_on >= start_on),
        intake_type TEXT NOT NULL CHECK (intake_type IN ('일반접수', '등접수')),
        fee_type TEXT NOT NULL CHECK (fee_type IN ('동참금', '월회비')),
        amount INTEGER NOT NULL CHECK (amount >= 0),
        lamp_count INTEGER NOT NULL CHECK (lamp_count >= 0),
        location_prefix TEXT NOT NULL DEFAULT '',
        memo TEXT NOT NULL DEFAULT '',
        UNIQUE (year, category, name)
    );
    CREATE TABLE IF NOT EXISTS lamp_slot (
        id INTEGER PRIMARY KEY,
        event_id INTEGER NOT NULL REFERENCES event(id) ON DELETE CASCADE,
        slot_no INTEGER NOT NULL CHECK (slot_no > 0),
        location_label TEXT NOT NULL,
        UNIQUE (event_id, slot_no)
    );
    CREATE TABLE IF NOT EXISTS registration (
        id INTEGER PRIMARY KEY,
        event_id INTEGER NOT NULL REFERENCES event(id),
        household_id INTEGER NOT NULL REFERENCES household(id) ON DELETE CASCADE,
        member_id INTEGER REFERENCES member(id) ON DELETE SET NULL,
        spirit_id INTEGER REFERENCES spirit(id) ON DELETE SET NULL,
        reg_no INTEGER NOT NULL CHECK (reg_no > 0),
        slot_id INTEGER UNIQUE REFERENCES lamp_slot(id),
        applicant TEXT NOT NULL,
        pledged INTEGER NOT NULL CHECK (pledged >= 0),
        created_on TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT '접수' CHECK (status IN ('접수', '취소')),
        CHECK (member_id IS NULL OR spirit_id IS NULL),
        UNIQUE (event_id, reg_no)
    );
    CREATE TABLE IF NOT EXISTS registration_participant (
        id INTEGER PRIMARY KEY,
        registration_id INTEGER NOT NULL REFERENCES registration(id) ON DELETE CASCADE,
        member_id INTEGER REFERENCES member(id) ON DELETE CASCADE,
        spirit_id INTEGER REFERENCES spirit(id) ON DELETE CASCADE,
        CHECK ((member_id IS NULL) <> (spirit_id IS NULL)),
        UNIQUE (registration_id, member_id),
        UNIQUE (registration_id, spirit_id)
    );
    CREATE TABLE IF NOT EXISTS account (
        id INTEGER PRIMARY KEY,
        parent_id INTEGER REFERENCES account(id),
        level TEXT NOT NULL CHECK (level IN ('관', '항', '목')),
        name TEXT NOT NULL,
        direction TEXT NOT NULL CHECK (direction IN ('수입', '지출')),
        receipt_eligible INTEGER NOT NULL DEFAULT 0 CHECK (receipt_eligible IN (0, 1)),
        UNIQUE (parent_id, level, name, direction)
    );
    CREATE TABLE IF NOT EXISTS ledger (
        id INTEGER PRIMARY KEY,
        tx_date TEXT NOT NULL,
        direction TEXT NOT NULL CHECK (direction IN ('수입', '지출')),
        account_id INTEGER NOT NULL REFERENCES account(id),
        amount INTEGER NOT NULL CHECK (amount > 0),
        memo TEXT NOT NULL DEFAULT '',
        payer_name TEXT NOT NULL DEFAULT '',
        household_id INTEGER REFERENCES household(id) ON DELETE SET NULL,
        worker TEXT NOT NULL,
        method TEXT NOT NULL CHECK (method IN ('구분없음', '현금', '카드', '통장1', '통장2', '기타')),
        status TEXT NOT NULL DEFAULT '미결산' CHECK (status IN ('미결산', '결산', '삭제')),
        closed_on TEXT,
        deleted_at TEXT
    );
    CREATE TABLE IF NOT EXISTS payment (
        id INTEGER PRIMARY KEY,
        registration_id INTEGER REFERENCES registration(id) ON DELETE CASCADE,
        household_id INTEGER REFERENCES household(id) ON DELETE SET NULL,
        paid_on TEXT NOT NULL,
        amount INTEGER NOT NULL CHECK (amount > 0),
        method TEXT NOT NULL CHECK (method IN ('구분없음', '현금', '카드', '통장1', '통장2', '기타')),
        memo TEXT NOT NULL DEFAULT '',
        ledger_id INTEGER NOT NULL UNIQUE REFERENCES ledger(id)
    );
    CREATE TABLE IF NOT EXISTS daily_close (
        id INTEGER PRIMARY KEY,
        close_date TEXT NOT NULL UNIQUE,
        income INTEGER NOT NULL,
        expense INTEGER NOT NULL,
        net INTEGER NOT NULL,
        count INTEGER NOT NULL,
        closed_at TEXT NOT NULL,
        worker TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS receipt (
        id INTEGER PRIMARY KEY,
        receipt_no TEXT NOT NULL UNIQUE,
        household_id INTEGER NOT NULL REFERENCES household(id),
        donor_name TEXT NOT NULL,
        donor_birth TEXT NOT NULL DEFAULT '',
        donor_addr TEXT NOT NULL DEFAULT '',
        issued_on TEXT NOT NULL,
        year INTEGER NOT NULL,
        total INTEGER NOT NULL CHECK (total > 0),
        voided_at TEXT,
        void_reason TEXT NOT NULL DEFAULT ''
    );
    {RECEIPT_ITEM};
    CREATE TABLE IF NOT EXISTS modum (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL UNIQUE
    );
    CREATE TABLE IF NOT EXISTS household_modum (
        household_id INTEGER NOT NULL REFERENCES household(id) ON DELETE CASCADE,
        modum_id INTEGER NOT NULL REFERENCES modum(id) ON DELETE CASCADE,
        PRIMARY KEY (household_id, modum_id)
    );
    CREATE TABLE IF NOT EXISTS schedule (
        id INTEGER PRIMARY KEY,
        date TEXT NOT NULL,
        title TEXT NOT NULL,
        content TEXT NOT NULL DEFAULT '',
        start_time TEXT NOT NULL DEFAULT '',
        category TEXT NOT NULL DEFAULT '기타'
    );
    {SMS_OUTBOX};
    CREATE TABLE IF NOT EXISTS app_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS setting (key TEXT PRIMARY KEY, value BLOB NOT NULL);
    CREATE TABLE IF NOT EXISTS app_user (
        id INTEGER PRIMARY KEY,
        username TEXT NOT NULL UNIQUE,
        display_name TEXT NOT NULL,
        role TEXT NOT NULL CHECK (role IN ('관리자', '종무원', '조회')),
        pw_hash TEXT NOT NULL,
        active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS session (
        token_hash TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL REFERENCES app_user(id),
        created_at TEXT NOT NULL,
        last_seen TEXT NOT NULL,
        expires_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS session_user ON session(user_id);
    CREATE TABLE IF NOT EXISTS login_attempt (
        username TEXT NOT NULL,
        at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS login_attempt_user ON login_attempt(username, at);
    CREATE TABLE IF NOT EXISTS audit_log (
        id INTEGER PRIMARY KEY,
        at TEXT NOT NULL,
        actor_id INTEGER REFERENCES app_user(id),
        actor_name TEXT NOT NULL,
        actor_role TEXT NOT NULL,
        action TEXT NOT NULL,
        entity TEXT NOT NULL,
        entity_id INTEGER,
        detail_json TEXT NOT NULL,
        prev_hash TEXT NOT NULL,
        hash TEXT NOT NULL
    );
    CREATE TRIGGER IF NOT EXISTS audit_log_no_update BEFORE UPDATE ON audit_log
    BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
    CREATE TRIGGER IF NOT EXISTS audit_log_no_delete BEFORE DELETE ON audit_log
    BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
    CREATE TRIGGER IF NOT EXISTS audit_log_no_replace BEFORE INSERT ON audit_log
    WHEN EXISTS(SELECT 1 FROM audit_log WHERE id = NEW.id)
    BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;

    CREATE TABLE IF NOT EXISTS import_match (
        file_sha256 TEXT NOT NULL,
        group_key TEXT NOT NULL,
        household_id INTEGER REFERENCES household(id) ON DELETE CASCADE,
        applied_hash TEXT,
        PRIMARY KEY (file_sha256, group_key)
    );
    CREATE INDEX IF NOT EXISTS import_match_household ON import_match(household_id);
    CREATE TABLE IF NOT EXISTS import_member_match (
        file_sha256 TEXT NOT NULL,
        row_number INTEGER NOT NULL,
        member_id INTEGER NOT NULL REFERENCES member(id) ON DELETE CASCADE,
        applied_hash TEXT,
        PRIMARY KEY (file_sha256, row_number)
    );
    CREATE INDEX IF NOT EXISTS import_match_member ON import_member_match(member_id);

    CREATE INDEX IF NOT EXISTS member_household ON member(household_id, ord);
    CREATE INDEX IF NOT EXISTS spirit_household ON spirit(household_id, ord);
    CREATE INDEX IF NOT EXISTS registration_household ON registration(household_id);
    CREATE INDEX IF NOT EXISTS payment_registration ON payment(registration_id);
    CREATE INDEX IF NOT EXISTS ledger_date ON ledger(tx_date, status);
    CREATE INDEX IF NOT EXISTS ledger_household ON ledger(household_id);
    """
REQUIRED_TABLES = frozenset(re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", SCHEMA))


def init(conn):
    version = check_schema_version(conn)
    conn.executescript(SCHEMA)
    with atomic(conn):
        if "flags_review" not in column_names(conn, "household"):
            conn.execute("""
                ALTER TABLE household ADD COLUMN flags_review INTEGER NOT NULL DEFAULT 0
                CHECK (flags_review IN (0, 1))
            """)
            conn.execute("UPDATE household SET flags_review = 1 WHERE sms_ok = 1 OR addr_unknown = 1")
        ledger_columns = column_names(conn, "ledger")
        if version < 5 or "payer_defaulted" not in ledger_columns:
            had_provenance = "payer_defaulted" in ledger_columns
            if had_provenance:
                conn.execute("ALTER TABLE ledger RENAME COLUMN payer_defaulted TO payer_defaulted_previous")
            conn.execute("""
                ALTER TABLE ledger ADD COLUMN payer_defaulted INTEGER NOT NULL DEFAULT 0
                CHECK (payer_defaulted IN (0, 1, 2))
            """)
            if had_provenance:
                conn.execute("UPDATE ledger SET payer_defaulted = payer_defaulted_previous")
                conn.execute("ALTER TABLE ledger DROP COLUMN payer_defaulted_previous")
            else:
                conn.execute("UPDATE ledger SET payer_defaulted = 2 WHERE household_id IS NOT NULL")
        for key in ("donor_review_secret", "login_attempt_secret"):
            if not conn.execute("SELECT 1 FROM setting WHERE key = ?", (key,)).fetchone():
                conn.execute("INSERT INTO setting VALUES (?, ?)", (key, secrets.token_bytes(32)))
        if version < 5:
            unknown = [row[0] for row in conn.execute("""
                SELECT DISTINCT a.username FROM login_attempt a
                WHERE NOT EXISTS (SELECT 1 FROM app_user u WHERE u.username = a.username)
            """)]
            conn.executemany("UPDATE login_attempt SET username = ? WHERE username = ?",
                             [(login_attempt_key(conn, value), value) for value in unknown])
        if "receipt_eligible" not in column_names(conn, "account"):
            conn.execute("""
                ALTER TABLE account ADD COLUMN receipt_eligible INTEGER NOT NULL DEFAULT 0
                CHECK (receipt_eligible IN (0, 1))
            """)
            set_default_receipt_accounts(conn)
        if "voided_at" not in column_names(conn, "receipt"):
            conn.execute("ALTER TABLE receipt ADD COLUMN voided_at TEXT")
            conn.execute("ALTER TABLE receipt ADD COLUMN void_reason TEXT NOT NULL DEFAULT ''")
        if "tx_date" not in column_names(conn, "receipt_item"):
            conn.execute("ALTER TABLE receipt_item RENAME TO receipt_item_previous")
            conn.execute(RECEIPT_ITEM)
            conn.execute("""
                INSERT INTO receipt_item (receipt_id, ledger_id, amount, tx_date, account_name)
                SELECT ri.receipt_id, ri.ledger_id, ri.amount, l.tx_date, a.name
                FROM receipt_item_previous ri
                JOIN ledger l ON l.id = ri.ledger_id JOIN account a ON a.id = l.account_id
            """)
            conn.execute("DROP TABLE receipt_item_previous")
        conn.execute("CREATE INDEX IF NOT EXISTS receipt_item_ledger ON receipt_item(ledger_id)")
        if "start_time" not in column_names(conn, "schedule"):
            conn.execute("ALTER TABLE schedule ADD COLUMN start_time TEXT NOT NULL DEFAULT ''")
            conn.execute("ALTER TABLE schedule ADD COLUMN category TEXT NOT NULL DEFAULT '기타'")
        outbox_schema = conn.execute("SELECT sql FROM sqlite_schema WHERE name = 'sms_outbox'").fetchone()[0]
        if "기록됨(미발송)" in outbox_schema:
            conn.execute("ALTER TABLE sms_outbox RENAME TO sms_outbox_previous")
            conn.execute(SMS_OUTBOX)
            conn.execute("""
                INSERT INTO sms_outbox (id, created_at, recipients_json, body, kind)
                SELECT id, created_at, recipients_json, body, kind FROM sms_outbox_previous
            """)
            conn.execute("DROP TABLE sms_outbox_previous")
        if version < 6:
            for table in ("import_match", "import_member_match"):
                if "applied_hash" not in column_names(conn, table):
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN applied_hash TEXT")
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def check_schema_version(conn):
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version > SCHEMA_VERSION:
        raise ValueError("이 자료 파일은 더 최신 버전에서 만들어졌습니다.")
    return version


def set_default_receipt_accounts(conn):
    # Inferred seed and upgrade defaults. Confirm legal donation categories with the temple.
    conn.execute("""
        UPDATE account SET receipt_eligible = 1 WHERE id IN (
            SELECT leaf.id FROM account leaf
            JOIN account parent ON parent.id = leaf.parent_id
            JOIN account root ON root.id = parent.parent_id
            WHERE leaf.level = '목' AND parent.level = '항' AND root.level = '관'
              AND leaf.direction = '수입' AND parent.direction = '수입' AND root.direction = '수입'
              AND ((root.name = '보시금' AND leaf.name IN ('시주금', '불전금'))
                OR (parent.name = '행사 동참금' AND leaf.name = '불사'))
        )
    """)


def column_names(conn, table):
    return {row["name"] for row in conn.execute("SELECT name FROM pragma_table_info(?)", (table,))}


def private_database_files(path):
    """Apply owner-only access before opening existing local SQLite files."""
    try:
        for name in (path, *(path.with_name(path.name + suffix) for suffix in DB_SIDECARS)):
            try:
                os.chmod(name, 0o600)
            except FileNotFoundError:
                if name == path:
                    raise
    except OSError as exc:
        raise ValueError("자료 파일의 접근 권한을 변경할 수 없습니다.") from exc


def signed_review(conn, purpose, values):
    secret = conn.execute("SELECT value FROM setting WHERE key = 'donor_review_secret'").fetchone()[0]
    payload = json.dumps([purpose, values], ensure_ascii=False, separators=(",", ":"))
    return hmac.new(secret, payload.encode(), "sha256").hexdigest()


def login_attempt_key(conn, identifier):
    secret = conn.execute("SELECT value FROM setting WHERE key = 'login_attempt_secret'").fetchone()[0]
    return ":" + hmac.new(secret, identifier.encode(), "sha256").hexdigest()
