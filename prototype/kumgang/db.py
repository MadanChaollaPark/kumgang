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
SCHEMA_VERSION = 25
DB_SIDECARS = ("-wal", "-shm", "-journal")
RECURRING_EVENT = "정기행사"
RECURRING_PAYMENT_ACCOUNT = "정기행사 회비"
LEGACY_PAYMENT_ACCOUNT_NAMES = ("기도", "인등", "연등", "영가", "불사")
PAYMENT_ACCOUNT_NAMES = (*LEGACY_PAYMENT_ACCOUNT_NAMES, RECURRING_PAYMENT_ACCOUNT)
EVENT_CATEGORIES = ("일반행사", "인등행사", "연등행사", "영가행사", "불사행사", RECURRING_EVENT)
PROFILE_COLUMNS = {
    "household": ("area_code", "workplace", "workplace_address"),
    "member": ("dharma_name", "family_note"),
}
JESA_COLUMNS = {
    "jesa_calendar": "TEXT NOT NULL DEFAULT '' CHECK (jesa_calendar IN ('', '양', '음'))",
    "jesa_leap_month": "INTEGER NOT NULL DEFAULT 0 "
                       "CHECK (jesa_leap_month IN (0, 1) AND (jesa_leap_month = 0 OR jesa_calendar = '음'))",
}
MEMORIAL_PREPARATION_COLUMNS = {
    "memorial_plan": {"chief_mourner": "TEXT NOT NULL DEFAULT '' CHECK (length(chief_mourner) <= 60)"},
    "schedule": {"memorial_preparation": "TEXT NOT NULL DEFAULT '' CHECK (length(memorial_preparation) <= 1000)"},
}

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
SMS_ARCHIVE_CONTEXT = """
    CREATE TABLE IF NOT EXISTS sms_archive_context (
        outbox_id INTEGER PRIMARY KEY REFERENCES sms_outbox(id) ON DELETE CASCADE,
        scope_json TEXT NOT NULL CHECK (json_valid(scope_json)),
        image_name TEXT NOT NULL DEFAULT '',
        image_mime TEXT NOT NULL DEFAULT '',
        image_data BLOB,
        CHECK (
            (image_data IS NULL AND image_name = '' AND image_mime = '')
            OR (typeof(image_data) = 'blob' AND length(image_data) BETWEEN 1 AND 524288
                AND length(image_name) BETWEEN 1 AND 150 AND image_mime IN ('image/png', 'image/jpeg'))
        )
    )
"""
RECURRING_FEE_CHECK = "CHECK (category <> '정기행사' OR fee_type = '월회비')"
EVENT_COLUMNS = ("id", "year", "category", "name", "start_on", "end_on", "intake_type",
                 "fee_type", "amount", "lamp_count", "location_prefix", "memo")
EVENT_SCHEMA = f"""
    CREATE TABLE IF NOT EXISTS event (
        id INTEGER PRIMARY KEY,
        year INTEGER NOT NULL,
        category TEXT NOT NULL CHECK (category IN {EVENT_CATEGORIES!r}),
        name TEXT NOT NULL,
        start_on TEXT NOT NULL,
        end_on TEXT NOT NULL CHECK (end_on >= start_on),
        intake_type TEXT NOT NULL CHECK (intake_type IN ('일반접수', '등접수')),
        fee_type TEXT NOT NULL CHECK (fee_type IN ('동참금', '월회비')),
        amount INTEGER NOT NULL CHECK (amount >= 0),
        lamp_count INTEGER NOT NULL CHECK (lamp_count >= 0),
        location_prefix TEXT NOT NULL DEFAULT '',
        memo TEXT NOT NULL DEFAULT '',
        {RECURRING_FEE_CHECK},
        UNIQUE (year, category, name)
    );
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
    {EVENT_SCHEMA}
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

    -- Schema 7 shared contract (Round 8). Lane modules write these tables; only the planner changes them.
    CREATE TABLE IF NOT EXISTS import_row_outcome (
        file_sha256 TEXT NOT NULL,
        row_number INTEGER NOT NULL,
        outcome TEXT NOT NULL CHECK (outcome IN ('건너뛰기', '반영')),
        applied_hash TEXT,
        PRIMARY KEY (file_sha256, row_number)
    );
    CREATE TABLE IF NOT EXISTS import_change (
        audit_id INTEGER NOT NULL REFERENCES audit_log(id),
        entity TEXT NOT NULL,
        entity_id INTEGER NOT NULL,
        fields_json TEXT NOT NULL,
        PRIMARY KEY (audit_id, entity, entity_id)
    );
    CREATE TABLE IF NOT EXISTS arrears_adjustment (
        id INTEGER PRIMARY KEY,
        registration_id INTEGER NOT NULL REFERENCES registration(id) ON DELETE CASCADE,
        kind TEXT NOT NULL CHECK (kind IN ('수정', '0원', '취소')),
        before_pledged INTEGER NOT NULL CHECK (before_pledged >= 0),
        after_pledged INTEGER NOT NULL CHECK (after_pledged >= 0),
        reason TEXT NOT NULL CHECK (length(trim(reason)) > 0),
        actor_id INTEGER REFERENCES app_user(id),
        created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS memorial_plan (
        id INTEGER PRIMARY KEY,
        spirit_id INTEGER NOT NULL UNIQUE REFERENCES spirit(id) ON DELETE CASCADE,
        death_date TEXT NOT NULL,
        rule TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS sinsu_reading (
        id INTEGER PRIMARY KEY,
        household_id INTEGER REFERENCES household(id) ON DELETE SET NULL,
        member_id INTEGER REFERENCES member(id) ON DELETE SET NULL,
        name TEXT NOT NULL,
        gender TEXT NOT NULL DEFAULT '' CHECK (gender IN ('남', '여', '')),
        calendar TEXT NOT NULL CHECK (calendar IN ('양', '음')),
        leap_month INTEGER NOT NULL DEFAULT 0 CHECK (leap_month IN (0, 1)),
        birth_y INTEGER NOT NULL CHECK (birth_y BETWEEN 1900 AND 2100),
        birth_m INTEGER CHECK (birth_m BETWEEN 1 AND 12),
        birth_d INTEGER CHECK (birth_d BETWEEN 1 AND 31),
        birth_hour TEXT NOT NULL DEFAULT '',
        kind TEXT NOT NULL DEFAULT '년신수' CHECK (kind IN ('년신수', '평생신수')),
        reading_year INTEGER NOT NULL CHECK (reading_year BETWEEN 1900 AND 2100),
        result_json TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        CHECK (leap_month = 0 OR calendar = '음')
    );
    CREATE TABLE IF NOT EXISTS sinsu_submission (
        nonce TEXT PRIMARY KEY NOT NULL,
        request_digest TEXT NOT NULL,
        reading_id INTEGER NOT NULL
    );
    CREATE TABLE IF NOT EXISTS living_rite (
        id INTEGER PRIMARY KEY,
        household_id INTEGER NOT NULL REFERENCES household(id) ON DELETE CASCADE,
        member_id INTEGER REFERENCES member(id) ON DELETE SET NULL,
        registration_id INTEGER REFERENCES registration(id) ON DELETE SET NULL,
        kind TEXT NOT NULL CHECK (kind IN ('생전예수재', '생전위패')),
        patron_name TEXT NOT NULL,
        calendar TEXT NOT NULL CHECK (calendar IN ('양', '음')),
        leap_month INTEGER NOT NULL DEFAULT 0 CHECK (leap_month IN (0, 1)),
        rite_y INTEGER NOT NULL CHECK (rite_y BETWEEN 1900 AND 2100),
        rite_m INTEGER NOT NULL CHECK (rite_m BETWEEN 1 AND 12),
        rite_d INTEGER NOT NULL CHECK (rite_d BETWEEN 1 AND 31),
        tablet_text TEXT NOT NULL DEFAULT '',
        memo TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT '접수' CHECK (status IN ('접수', '취소')),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        CHECK (leap_month = 0 OR calendar = '음')
    );
    CREATE TABLE IF NOT EXISTS period_close (
        id INTEGER PRIMARY KEY,
        kind TEXT NOT NULL CHECK (kind IN ('월', '년')),
        period TEXT NOT NULL,
        income INTEGER NOT NULL,
        expense INTEGER NOT NULL,
        carry_in INTEGER NOT NULL,
        carry_out INTEGER NOT NULL,
        count INTEGER NOT NULL,
        closed_at TEXT NOT NULL,
        worker TEXT NOT NULL,
        reopened_at TEXT,
        reopen_reason TEXT NOT NULL DEFAULT '',
        UNIQUE (kind, period)
    );
    CREATE TABLE IF NOT EXISTS signer_preset (
        id INTEGER PRIMARY KEY,
        report TEXT NOT NULL CHECK (report IN ('계표', '결의서', '총계정원장')),
        role_label TEXT NOT NULL,
        name TEXT NOT NULL,
        ord INTEGER NOT NULL,
        UNIQUE (report, role_label)
    );
    CREATE TABLE IF NOT EXISTS annual_budget (
        id INTEGER PRIMARY KEY,
        year INTEGER NOT NULL CHECK (year BETWEEN 1 AND 9999),
        account_id INTEGER NOT NULL REFERENCES account(id) ON DELETE RESTRICT,
        amount INTEGER NOT NULL CHECK (amount BETWEEN 0 AND 999999999999),
        revision INTEGER NOT NULL DEFAULT 1 CHECK (revision > 0),
        updated_at TEXT NOT NULL,
        removed_at TEXT,
        UNIQUE (year, account_id)
    );
    CREATE TABLE IF NOT EXISTS sms_template (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL UNIQUE,
        body TEXT NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('SMS', 'MMS')),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );

    CREATE INDEX IF NOT EXISTS member_household ON member(household_id, ord);
    CREATE INDEX IF NOT EXISTS spirit_household ON spirit(household_id, ord);
    CREATE INDEX IF NOT EXISTS registration_household ON registration(household_id);
    CREATE INDEX IF NOT EXISTS payment_registration ON payment(registration_id);
    CREATE INDEX IF NOT EXISTS ledger_date ON ledger(tx_date, status);
    CREATE INDEX IF NOT EXISTS ledger_household ON ledger(household_id);
    """
SCHEMA10_TABLES = {"memorial_archive", "memorial_archive_row"}
SCHEMA += """
    CREATE TABLE IF NOT EXISTS bank_evidence (
        id INTEGER PRIMARY KEY,
        digest TEXT NOT NULL UNIQUE,
        source_name TEXT NOT NULL,
        tx_date TEXT NOT NULL,
        principal INTEGER NOT NULL CHECK (principal > 0),
        fee INTEGER NOT NULL CHECK (fee >= 0),
        withdrawn INTEGER NOT NULL CHECK (withdrawn > 0),
        created_at TEXT NOT NULL,
        ledger_id INTEGER UNIQUE REFERENCES ledger(id) ON DELETE RESTRICT
    );
    CREATE TABLE IF NOT EXISTS birthday_greeting_preset (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL COLLATE NOCASE UNIQUE,
        scope_json TEXT NOT NULL CHECK (json_valid(scope_json)),
        template_id INTEGER REFERENCES sms_template(id) ON DELETE SET NULL,
        callback TEXT NOT NULL DEFAULT '',
        updated_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS memorial_print_preset (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL COLLATE NOCASE UNIQUE,
        settings_json TEXT NOT NULL CHECK (json_valid(settings_json))
    );
    CREATE TABLE IF NOT EXISTS accounting_report_preset (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        owner_id INTEGER NOT NULL REFERENCES app_user(id) ON DELETE CASCADE,
        label TEXT NOT NULL COLLATE NOCASE,
        report TEXT NOT NULL CHECK (report IN ('계표', '결의서', '총계정원장')),
        kind TEXT NOT NULL CHECK (kind IN ('일', '월', '년')),
        period TEXT NOT NULL,
        direction TEXT NOT NULL CHECK (direction IN ('', '수입', '지출')),
        account_id INTEGER REFERENCES account(id) ON DELETE SET NULL,
        account_scoped INTEGER NOT NULL CHECK (account_scoped IN (0, 1)),
        options_json TEXT NOT NULL CHECK (json_valid(options_json) AND json_type(options_json) = 'object'),
        CHECK (account_id IS NULL OR account_scoped = 1),
        UNIQUE (owner_id, label)
    );
    CREATE TABLE IF NOT EXISTS memorial_archive (
        digest TEXT PRIMARY KEY,
        source_name TEXT NOT NULL,
        workbook_format TEXT NOT NULL,
        worksheet TEXT NOT NULL,
        saved_at TEXT NOT NULL,
        row_count INTEGER NOT NULL CHECK (row_count >= 0)
    );
    CREATE TABLE IF NOT EXISTS memorial_archive_row (
        digest TEXT NOT NULL REFERENCES memorial_archive(digest) ON DELETE RESTRICT,
        row_number INTEGER NOT NULL CHECK (row_number > 0),
        payload TEXT NOT NULL,
        PRIMARY KEY (digest, row_number)
    );
    CREATE TABLE IF NOT EXISTS memorial_archive_link (
        id INTEGER PRIMARY KEY,
        digest TEXT NOT NULL,
        row_number INTEGER NOT NULL,
        column_name TEXT NOT NULL,
        public_code TEXT NOT NULL,
        created_at TEXT NOT NULL,
        removed_at TEXT,
        FOREIGN KEY (digest, row_number) REFERENCES memorial_archive_row(digest, row_number)
            ON DELETE RESTRICT
    );
    CREATE UNIQUE INDEX IF NOT EXISTS memorial_archive_link_current
        ON memorial_archive_link(digest, row_number, column_name, public_code)
        WHERE removed_at IS NULL;
"""
REQUIRED_TABLES = frozenset(re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", SCHEMA + SMS_ARCHIVE_CONTEXT))


def init(conn):
    version = check_schema_version(conn)
    conn.executescript(SCHEMA)
    migrate_event_categories(conn)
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
        migrate_schema7(conn)
        migrate_schema8(conn)
        migrate_schema9(conn)
        migrate_schema11(conn)
        ensure_recurring_payment_account(conn)
        conn.execute(SMS_ARCHIVE_CONTEXT)
        migrate_spirit_codes(conn)
        if "filter_json" not in column_names(conn, "modum"):
            conn.execute("ALTER TABLE modum ADD COLUMN filter_json TEXT NOT NULL DEFAULT ''")
        for table, columns in PROFILE_COLUMNS.items():
            present = column_names(conn, table)
            for name in columns:
                if name not in present:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} TEXT NOT NULL DEFAULT ''")
        existing_spirit = column_names(conn, "spirit")
        for name, definition in JESA_COLUMNS.items():
            if name not in existing_spirit:
                conn.execute(f"ALTER TABLE spirit ADD COLUMN {name} {definition}")
        for table, columns in MEMORIAL_PREPARATION_COLUMNS.items():
            existing = column_names(conn, table)
            for name, definition in columns.items():
                if name not in existing:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


# Columns added by schema 7, by table. maintenance.snapshot_structure uses this to judge older files.
SCHEMA7_COLUMNS = {
    "registration": (
        ("term_start", "TEXT"),
        ("term_end", "TEXT"),
        ("renewed_from_id", "INTEGER REFERENCES registration(id) ON DELETE SET NULL"),
    ),
    "schedule": (
        ("memorial_plan_id", "INTEGER REFERENCES memorial_plan(id) ON DELETE CASCADE"),
        ("memorial_seq", "INTEGER CHECK (memorial_seq BETWEEN 1 AND 7)"),
    ),
    "receipt": (
        ("member_id", "INTEGER REFERENCES member(id) ON DELETE SET NULL"),
        ("donation_class", "TEXT NOT NULL DEFAULT ''"),
    ),
    "sms_outbox": (
        ("source", "TEXT NOT NULL DEFAULT ''"),
        ("callback", "TEXT NOT NULL DEFAULT ''"),
        ("template_id", "INTEGER REFERENCES sms_template(id) ON DELETE SET NULL"),
        ("byte_count", "INTEGER NOT NULL DEFAULT 0 CHECK (byte_count >= 0)"),
    ),
}
SCHEMA7_TABLES = frozenset((
    "import_row_outcome", "import_change", "arrears_adjustment", "memorial_plan", "sinsu_reading",
    "living_rite", "period_close", "signer_preset", "sms_template",
))


def migrate_schema7(conn):
    for table, columns in SCHEMA7_COLUMNS.items():
        present = column_names(conn, table)
        for name, definition in columns:
            if name not in present:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")
    # Round 9 contract: NULL term columns mean "follow the event's start_on/end_on", so an
    # upgraded registration and a new one for the same event show the same dates after the
    # event is edited. Round 8 upgrades copied the event dates into the columns; clear those
    # copies once per database. Round 10 contract: before this marker no workflow wrote explicit
    # terms except K17 renewals (renewed_from_id set), so every other non-NULL pair is a backfill,
    # even when the event was moved after the Round 8 upgrade. Later explicit terms are preserved.
    if not conn.execute("SELECT 1 FROM app_meta WHERE key = 'term_backfill_cleared'").fetchone():
        conn.execute("""
            UPDATE registration SET term_start = NULL, term_end = NULL
            WHERE renewed_from_id IS NULL AND (term_start IS NOT NULL OR term_end IS NOT NULL)
        """)
        conn.execute("INSERT INTO app_meta (key, value) VALUES ('term_backfill_cleared', '1')")
    conn.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS schedule_memorial ON schedule(memorial_plan_id, memorial_seq)
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS receipt_member ON receipt(member_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS arrears_registration ON arrears_adjustment(registration_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS living_rite_household ON living_rite(household_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS sinsu_member ON sinsu_reading(member_id)")


SCHEMA8_COLUMNS = {
    "sinsu_reading": (("revision", "INTEGER NOT NULL DEFAULT 1 CHECK (revision > 0)"),),
}
SCHEMA8_TABLES = frozenset(("sinsu_submission",))


def migrate_schema8(conn):
    for table, columns in SCHEMA8_COLUMNS.items():
        present = column_names(conn, table)
        for name, definition in columns:
            if name not in present:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")


def migrate_schema9(conn):
    if "reading_identity" not in column_names(conn, "member"):
        conn.execute("ALTER TABLE member ADD COLUMN reading_identity TEXT NOT NULL DEFAULT ''")
    conn.execute("UPDATE member SET reading_identity = lower(hex(randomblob(16))) WHERE reading_identity = ''")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS member_reading_identity ON member(reading_identity)")
    conn.execute("""
        CREATE TRIGGER IF NOT EXISTS member_reading_identity_insert
        AFTER INSERT ON member
        BEGIN
            UPDATE member SET reading_identity = lower(hex(randomblob(16))) WHERE id = NEW.id;
        END
    """)
    # Canceled renewals keep their predecessor link without blocking a reviewed replacement.
    conn.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS registration_active_successor ON registration(renewed_from_id)
        WHERE renewed_from_id IS NOT NULL AND status = '접수'
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS registration_renewal_history ON registration(renewed_from_id)
        WHERE renewed_from_id IS NOT NULL
    """)
    conn.execute("DROP INDEX IF EXISTS registration_renewed_from")


def migrate_schema11(conn):
    if "payment_code" not in column_names(conn, "account"):
        conn.execute("""
            ALTER TABLE account ADD COLUMN payment_code TEXT
                CHECK (payment_code IS NULL OR (level = '목' AND direction = '수입'))
        """)
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS account_payment_code ON account(payment_code)")
    set_default_payment_accounts(conn)


def set_default_payment_accounts(conn):
    for code in LEGACY_PAYMENT_ACCOUNT_NAMES:
        conn.execute("""
            UPDATE account SET payment_code = ? WHERE id = (
                SELECT leaf.id FROM account leaf JOIN account parent ON parent.id = leaf.parent_id
                JOIN account root ON root.id = parent.parent_id
                WHERE leaf.level = '목' AND leaf.direction = '수입' AND root.name = '행사수입'
                  AND leaf.name = ? AND leaf.payment_code IS NULL
                ORDER BY leaf.id LIMIT 1
            ) AND NOT EXISTS (SELECT 1 FROM account WHERE payment_code = ?)
        """, (code, code, code))


def ensure_recurring_payment_account(conn):
    code = RECURRING_PAYMENT_ACCOUNT
    account = conn.execute("SELECT id FROM account WHERE payment_code = ?", (code,)).fetchone()
    if account is not None:
        return account["id"]
    placeholders = ", ".join("?" for _ in LEGACY_PAYMENT_ACCOUNT_NAMES)
    parent = conn.execute(f"""
        SELECT middle.id FROM account leaf
        JOIN account middle ON middle.id = leaf.parent_id
        JOIN account root ON root.id = middle.parent_id
        WHERE leaf.payment_code IN ({placeholders})
          AND middle.level = '항' AND middle.direction = '수입'
          AND root.level = '관' AND root.direction = '수입'
        ORDER BY CASE WHEN leaf.payment_code = '기도' THEN 0 ELSE 1 END, leaf.id
        LIMIT 1
    """, LEGACY_PAYMENT_ACCOUNT_NAMES).fetchone()
    if parent is None:
        return None
    saved = conn.execute("""
        INSERT INTO account (parent_id, level, name, direction, payment_code)
        VALUES (?, '목', ?, '수입', ?)
        ON CONFLICT (parent_id, level, name, direction) DO UPDATE SET payment_code = excluded.payment_code
        WHERE account.payment_code IS NULL
        RETURNING id
    """, (parent["id"], code, code)).fetchone()
    return saved["id"] if saved else None


def migrate_event_categories(conn):
    schema = conn.execute("SELECT sql FROM sqlite_schema WHERE type = 'table' AND name = 'event'").fetchone()["sql"]
    if RECURRING_FEE_CHECK in schema:
        return
    if column_names(conn, "event") != set(EVENT_COLUMNS):
        raise ValueError("행사 자료의 열을 확인한 뒤 스키마를 변경해 주세요.")

    foreign_keys = conn.execute("PRAGMA foreign_keys").fetchone()[0]
    legacy_alter = conn.execute("PRAGMA legacy_alter_table").fetchone()[0]
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute("PRAGMA legacy_alter_table = ON")
    try:
        with atomic(conn):
            existing = conn.execute("""
                SELECT sql FROM sqlite_schema WHERE tbl_name = 'event' AND sql IS NOT NULL
                  AND type IN ('index', 'trigger') ORDER BY type, name
            """).fetchall()
            conn.execute(EVENT_SCHEMA.replace("IF NOT EXISTS event", "event_recurring_new", 1))
            columns = ", ".join(EVENT_COLUMNS)
            conn.execute(f"INSERT INTO event_recurring_new ({columns}) SELECT {columns} FROM event")
            conn.execute("DROP TABLE event")
            conn.execute("ALTER TABLE event_recurring_new RENAME TO event")
            for row in existing:
                conn.execute(row["sql"])
            if conn.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise ValueError("행사 스키마 변경 중 자료 연결을 확인하지 못했습니다.")
    finally:
        conn.execute(f"PRAGMA legacy_alter_table = {legacy_alter}")
        conn.execute(f"PRAGMA foreign_keys = {foreign_keys}")


def migrate_spirit_codes(conn):
    if "public_code" not in column_names(conn, "spirit"):
        conn.execute("ALTER TABLE spirit ADD COLUMN public_code TEXT")
    conn.execute("UPDATE spirit SET public_code = 'YG' || HEX(RANDOMBLOB(8)) WHERE public_code IS NULL")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS spirit_public_code ON spirit(public_code)")
    conn.execute("""
        CREATE TRIGGER IF NOT EXISTS spirit_assign_public_code AFTER INSERT ON spirit
        WHEN NEW.public_code IS NULL
        BEGIN
            UPDATE spirit SET public_code = 'YG' || HEX(RANDOMBLOB(8)) WHERE id = NEW.id;
        END
    """)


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
