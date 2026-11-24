-- Round 4 schema from ebbcaa8:prototype/kumgang/db.py (DDL only).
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
    
    CREATE TABLE IF NOT EXISTS receipt_item (
        receipt_id INTEGER NOT NULL REFERENCES receipt(id) ON DELETE CASCADE,
        ledger_id INTEGER NOT NULL REFERENCES ledger(id),
        amount INTEGER NOT NULL CHECK (amount > 0),
        tx_date TEXT NOT NULL,
        account_name TEXT NOT NULL,
        PRIMARY KEY (receipt_id, ledger_id)
    )
;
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
    
    CREATE TABLE IF NOT EXISTS sms_outbox (
        id INTEGER PRIMARY KEY,
        created_at TEXT NOT NULL,
        recipients_json TEXT NOT NULL,
        body TEXT NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('SMS', 'MMS')),
        status TEXT NOT NULL DEFAULT '보관(미발송)' CHECK (status = '보관(미발송)')
    )
;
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

    CREATE INDEX IF NOT EXISTS member_household ON member(household_id, ord);
    CREATE INDEX IF NOT EXISTS spirit_household ON spirit(household_id, ord);
    CREATE INDEX IF NOT EXISTS registration_household ON registration(household_id);
    CREATE INDEX IF NOT EXISTS payment_registration ON payment(registration_id);
    CREATE INDEX IF NOT EXISTS ledger_date ON ledger(tx_date, status);
    CREATE INDEX IF NOT EXISTS ledger_household ON ledger(household_id);
PRAGMA user_version = 4;
