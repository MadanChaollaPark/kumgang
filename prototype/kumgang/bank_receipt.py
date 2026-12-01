"""Read the verified one-page NH immediate-transfer proof layout."""

from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
import re

from . import db
from . import services as svc


MAX_FILE = 2 * 1024 * 1024
DATE = re.compile(r"(?<![0-9])(20[0-9]{2})[.\-/년]([0-9]{1,2})[.\-/월]([0-9]{1,2})(?![0-9])")
WON = r"([0-9]{1,3}(?:,[0-9]{3})+|[0-9]{1,12})원"
REQUIRED_LABELS = ("즉시이체", "농협인터넷뱅킹", "출금계좌번호", "입금계좌번호")


@dataclass(frozen=True)
class TransferProof:
    date: str
    principal: int
    fee: int
    withdrawn: int

    @property
    def reconciles(self):
        return self.withdrawn == self.principal + self.fee


def won_value(text, label):
    matches = re.findall(re.escape(label) + r"(?:\(수수료포함\))?[:：]?" + WON, text)
    if len(matches) != 1:
        raise svc.RuleError(f"증빙에서 {label}을 하나로 확인할 수 없습니다.")
    return svc.number(matches[0].replace(",", ""), label, 0, svc.MAX_MONEY)


def parse_text(text):
    compact = re.sub(r"\s+", "", text)
    if len(compact) > 12_000 or not all(label in compact for label in REQUIRED_LABELS):
        raise svc.RuleError("지원하는 농협 즉시이체 증빙 양식을 확인해 주세요.")
    preamble = compact.split("출금계좌번호", 1)[0]
    dates = set(DATE.findall(preamble))
    if len(dates) != 1:
        raise svc.RuleError("증빙에서 거래 날짜를 하나로 확인할 수 없습니다.")
    year, month, day = map(int, dates.pop())
    issued_on = svc.date_value(f"{year:04d}-{month:02d}-{day:02d}", "거래")
    principal = won_value(compact, "이체금액")
    fee = won_value(compact, "수수료")
    withdrawn = won_value(compact, "출금금액")
    if not principal or not withdrawn:
        raise svc.RuleError("증빙에 표시된 이체금액과 출금금액을 확인해 주세요.")
    return TransferProof(issued_on, principal, fee, withdrawn)


def parse_pdf(raw):
    if not raw.startswith(b"%PDF-") or len(raw) > MAX_FILE:
        raise svc.RuleError("2MB 이하의 PDF 증빙 사본을 선택해 주세요.")
    try:
        from pypdf import PdfReader
        from pypdf.errors import PyPdfError
    except ImportError as exc:
        raise svc.RuleError("PDF 증빙을 읽으려면 pypdf가 필요합니다.") from exc
    try:
        document = PdfReader(BytesIO(raw), strict=True)
        if len(document.pages) != 1:
            raise svc.RuleError("한 페이지로 된 PDF 증빙을 선택해 주세요.")
        text = document.pages[0].extract_text(extraction_mode="layout")
    except (PyPdfError, OSError, TypeError) as exc:
        raise svc.RuleError("이체 증빙 PDF의 원본 내용을 확인해 주세요.") from exc
    return sha256(raw).hexdigest(), parse_text(text or "")


def store_draft(conn, digest, source_name, proof):
    inserted = conn.execute("""
        INSERT INTO bank_evidence (digest, source_name, tx_date, principal, fee, withdrawn, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (digest) DO NOTHING RETURNING id
    """, (digest, source_name, proof.date, proof.principal, proof.fee,
          proof.withdrawn, db.now().isoformat())).fetchone()
    if inserted is not None:
        return inserted["id"], True
    existing = conn.execute("SELECT id FROM bank_evidence WHERE digest = ?", (digest,)).fetchone()
    return existing["id"], False


PROOF_WITH_LEDGER = """
    SELECT b.*, l.tx_date AS ledger_tx_date, l.status AS ledger_status
    FROM bank_evidence b LEFT JOIN ledger l ON l.id = b.ledger_id
"""


def drafts(conn):
    return conn.execute(PROOF_WITH_LEDGER + "ORDER BY b.tx_date DESC, b.id DESC").fetchall()


def draft(conn, draft_id):
    row = conn.execute(PROOF_WITH_LEDGER + "WHERE b.id = ?", (draft_id,)).fetchone()
    if row is None:
        raise svc.NotFound("이체 증빙 초안을 찾을 수 없습니다.")
    return row


def linked_drafts(conn, ledger_ids):
    rows = conn.execute("""
        SELECT id, ledger_id, tx_date, digest FROM bank_evidence
        WHERE ledger_id IN (SELECT value FROM json_each(?))
        ORDER BY ledger_id
    """, (json.dumps(ledger_ids),)).fetchall()
    return {row["ledger_id"]: dict(row) for row in rows}


def record_expense(conn, draft_id, *, account_id, method, memo, worker):
    with db.atomic(conn):
        source = draft(conn, draft_id)
        if source["ledger_id"] is not None:
            raise svc.RuleError("이 증빙은 연결된 장부 내역에서 정정할 수 있습니다.")
        method = svc.choice(method, "지급 통장", ("통장1", "통장2", "기타"))
        ledger_id = svc.add_ledger(
            conn, tx_date=source["tx_date"], direction="지출", amount=source["withdrawn"],
            account_id=account_id, memo=memo, method=method, worker=worker,
        )
        conn.execute("UPDATE bank_evidence SET ledger_id = ? WHERE id = ?", (ledger_id, draft_id))
        return ledger_id
