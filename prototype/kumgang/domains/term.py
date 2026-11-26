"""동참금 기간 연장과 미수 정정."""

from calendar import monthrange
from datetime import date, timedelta
from hmac import compare_digest
from http import HTTPStatus

from .. import db, services as svc
from ..web import (badge, button, buttons, field, form, h, hidden, input_box, link, metrics, money,
                   panel, select_box, table, textarea)


ADJUST_KINDS = (("수정", "수정"), ("0원", "0원 처리"), ("취소", "취소"))
CANCEL_WITH_PAYMENTS = "입금 내역이 있는 접수는 취소할 수 없습니다. 0원 처리를 사용해 주세요."
CANCEL_WITH_DESCENDANTS = "진행 중인 후속 연장 접수가 있어 취소할 수 없습니다. 아래 접수를 확인해 주세요."
INVALID_RENEWAL_CHAIN = "연장 이력의 접수 연결을 확인할 수 없습니다. 관리자에게 확인해 주세요."
EXTENSION_CHANGED = "연장 정보가 바뀌었거나 확인이 만료되었습니다. 새 미리보기를 확인해 주세요."
ADJUSTMENT_CHANGED = "접수 정보가 바뀌었거나 확인이 만료되었습니다. 현재 금액과 정정 내용을 다시 확인해 주세요."


def term_dates(record):
    return record["term_start"] or record["start_on"], record["term_end"] or record["end_on"]


def next_term(start_on, end_on):
    start = date.fromisoformat(svc.date_value(start_on, "기존 시작일"))
    end = date.fromisoformat(svc.date_value(end_on, "기존 종료일"))
    if start > end:
        raise svc.RuleError("기존 종료일은 시작일과 같거나 이후여야 합니다.")
    try:
        new_start = end + timedelta(days=1)
        if start.day == 1 and end.day == monthrange(end.year, end.month)[1]:
            months_apart = (end.year - start.year) * 12 + end.month - start.month
            year_offset, month_index = divmod(new_start.month - 1 + months_apart, 12)
            year, month = new_start.year + year_offset, month_index + 1
            new_end = date(year, month, monthrange(year, month)[1])
        else:
            new_end = new_start + (end - start)
    except (ValueError, OverflowError) as exc:
        raise svc.RuleError("연장할 기간이 입력 가능한 날짜 범위를 벗어납니다.") from exc
    return new_start.isoformat(), new_end.isoformat()


def renewal_chain(conn, record):
    # Follow every edge, including canceled terms. UNION visits each ID once per
    # traversal, so a legacy cycle terminates and fails the root check below.
    rows = conn.execute("""
        WITH RECURSIVE
        ancestry(id, renewed_from_id) AS (
            SELECT id, renewed_from_id FROM registration WHERE id = :id
            UNION
            SELECT r.id, r.renewed_from_id FROM registration r JOIN ancestry a ON r.id = a.renewed_from_id
        ),
        chain(id) AS (
            SELECT id FROM ancestry
            UNION
            SELECT r.id FROM registration r JOIN chain c ON r.renewed_from_id = c.id
        ),
        descendants(id) AS (
            SELECT id FROM registration WHERE renewed_from_id = :id
            UNION
            SELECT r.id FROM registration r JOIN descendants d ON r.renewed_from_id = d.id
        )
        SELECT r.id, r.reg_no, r.status, r.event_id, r.household_id, r.renewed_from_id,
               r.term_start, r.term_end, e.start_on, e.end_on,
               a.id IS NOT NULL AS on_ancestry, d.id IS NOT NULL AS is_descendant
        FROM chain c JOIN registration r ON r.id = c.id
        LEFT JOIN event e ON e.id = r.event_id
        LEFT JOIN ancestry a ON a.id = r.id
        LEFT JOIN descendants d ON d.id = r.id
        ORDER BY r.id DESC
    """, {"id": record["id"]}).fetchall()
    same_scope = [row for row in rows if row["event_id"] == record["event_id"]
                  and row["household_id"] == record["household_id"] and row["status"] in ("접수", "취소")]
    malformed = len(same_scope) != len(rows) or not any(row["renewed_from_id"] is None for row in rows)
    return same_scope, malformed


def extend(page, registration_id):
    record = svc.get_registration(page.conn, registration_id)
    path = f"/intake/{registration_id}"
    values = page.fields or {}
    submitted = values.get("review", "")
    chosen_slot = values.get("slot_id", "")
    request_digest = None
    if values.get("confirm") == "1" and len(submitted) == 64 and submitted.isascii():
        request_digest = db.signed_review(page.conn, "term.extend.request", [
            page.user["id"], page.session_token, registration_id, submitted, chosen_slot,
        ])
        saved = page.conn.execute("""
            SELECT r.id, r.status FROM audit_log a JOIN registration r ON r.id = a.entity_id
            WHERE r.renewed_from_id = ? AND a.action = 'term.extend' AND a.entity = 'registration'
              AND a.actor_id = ? AND json_extract(a.detail_json, '$.related.request_digest') = ?
        """, (registration_id, page.user["id"], request_digest)).fetchone()
        if saved:
            notice = "term-extended" if saved["status"] == "접수" else None
            return page.replay_redirect(f'/intake/{saved["id"]}/adjust', notice)

    event = svc.get_event(page.conn, record["event_id"])
    chain, malformed = renewal_chain(page.conn, record)
    canceled = [row for row in chain if row["is_descendant"] and not row["on_ancestry"] and row["status"] == "취소"]
    history = canceled_extensions(canceled)
    # Earlier terms stay open for payment. A live descendant or diverging branch blocks another extension.
    active = [row for row in chain if not row["on_ancestry"] and row["status"] == "접수"]
    if malformed or active:
        page.error = (INVALID_RENEWAL_CHAIN if malformed else
                      "같은 연장 이력에 진행 중인 후속 접수가 있습니다. 아래 접수를 확인해 주세요.")
        return page.content("기간 연장", active_extensions(active) + history, back=path, status=HTTPStatus.CONFLICT)
    if event["fee_type"] != "동참금" or record["status"] != "접수":
        raise svc.RuleError("진행 중인 동참금 접수만 기간을 연장할 수 있습니다.")

    replacement = next((row["id"] for row in canceled if row["renewed_from_id"] == registration_id), None)
    old_start, old_end = term_dates(record)
    start, end = next_term(old_start, old_end)
    people = svc.participants(page.conn, registration_id)
    choose_slot = event["intake_type"] == "등접수" and record["slot_id"] is None
    lamp_slots = svc.lamp_slots(page.conn, event["id"]) if choose_slot else []
    available = {
        str(row["id"]): f'{row["slot_no"]}번 · {row["location_label"]}'
        for row in lamp_slots if row["registration_id"] is None
    }
    review = db.signed_review(page.conn, "term.extend", [
        page.user["id"], page.session_token, registration_id, record["household_id"], record["chukwon_no"],
        record["reg_no"], record["applicant"], event["id"], event["name"], event["intake_type"],
        old_start, old_end, start, end, record["pledged"], event["amount"],
        record["slot_id"], record["slot_no"], record["location_label"],
        [tuple(row) for row in people], [tuple(row) for row in chain], list(available.items()),
    ])
    status = HTTPStatus.OK
    if page.fields is not None:
        if values.get("confirm") != "1":
            page.error = "새 기간과 동참금을 확인해 주세요."
            status = HTTPStatus.UNPROCESSABLE_ENTITY
        elif not request_digest or not compare_digest(review, submitted):
            page.error = EXTENSION_CHANGED
            status = HTTPStatus.CONFLICT
        elif (choose_slot and chosen_slot not in available) or (not choose_slot and chosen_slot):
            page.error = "배정할 빈 등 위치를 확인해 주세요."
            status = HTTPStatus.UNPROCESSABLE_ENTITY
        else:
            slot = int(chosen_slot) if choose_slot else record["slot_id"]
            return save_extension(page, record, event, start, end, people, slot,
                                  replacement=replacement, request_digest=request_digest)

    target = "대체 접수" if replacement else "연장 접수"
    heading = "대체 접수 미리보기" if replacement else "연장 미리보기"
    action = "대체 접수 저장" if replacement else "기간 연장 저장"
    preview = (f'<p class="record-line"><strong>{h(event["name"])} · 접수 {h(record["reg_no"])}번</strong>'
               f'<span>축원 {h(record["chukwon_no"])} · {h(record["applicant"])}</span></p>'
               f'<p>동참자 · {h(", ".join(row["name"] for row in people))}</p>')
    preview += table(("항목", "기존 접수", target), [
        ("시작일", h(old_start), h(start)),
        ("종료일", h(old_end), h(end)),
        ("동참금", h(money(record["pledged"])), h(money(event["amount"]))),
    ])
    if record["slot_id"] is not None:
        preview += (f'<p class="hint">{h(record["slot_no"])}번 등 위치'
                    f'({h(record["location_label"])})를 {target}로 옮깁니다.</p>')
    if choose_slot and chosen_slot and chosen_slot not in available:
        previous = next((row for row in lamp_slots if str(row["id"]) == chosen_slot), None)
        label = f'{previous["slot_no"]}번 · {previous["location_label"]}' if previous else "이전에 선택한 위치"
        preview += f'<p class="hint">{h(label)}에 배정할 수 없습니다. 빈 위치를 선택해 주세요.</p>'
    if choose_slot and not available:
        preview += '<p class="hint">배정할 수 있는 빈 등 위치가 없습니다. 빈 위치가 생기면 다시 확인해 주세요.</p>'
        return page.content("기간 연장", history + panel(heading, preview), back=path, status=status)
    controls = (
        hidden("review", review)
        + (field("배정할 등 위치", select_box, "slot_id", [("", "빈 위치 선택"), *available.items()],
                 chosen_slot if chosen_slot in available else "", required=True, autofocus=True)
           if choose_slot else "")
        + field("대체 접수 내용을 확인했습니다" if replacement
                else "새 기간과 동참금을 확인했습니다", input_box, "confirm", "1",
                type="checkbox", required=True, autofocus=not choose_slot, wide=True)
        + buttons(button(action, class_="primary"))
    )
    body = panel(heading, preview + form(
        f"{path}/extend", controls, class_="form-grid",
        data_confirm="이 내용으로 대체 접수를 저장하시겠습니까?" if replacement
        else "이 기간으로 연장 접수를 저장하시겠습니까?"
    ))
    return page.content("기간 연장", history + body, back=path, status=status)


def canceled_extensions(canceled):
    if not canceled:
        return ""
    return panel("취소된 연장 접수", table(("접수", "시작일", "종료일", "상태"), [
        (link(f'취소 접수 {row["reg_no"]}번 보기', f'/intake/{row["id"]}/adjust'),
         *(h(value) for value in term_dates(row)), badge(row["status"]))
        for row in canceled
    ]))


def active_extensions(active):
    if not active:
        return ""
    return panel("진행 중인 연장 접수", table(("접수", "시작일", "종료일"), [
        (link(f'연장 접수 {row["reg_no"]}번 보기', f'/intake/{row["id"]}/adjust'),
         *(h(value) for value in term_dates(row)))
        for row in active
    ]))


def save_extension(page, record, event, start, end, people, slot, *, replacement, request_digest):
    # The route holds the write transaction from the review checks through the audit append.
    prior_id = record["id"]
    members = [row["member_id"] for row in people if row["member_id"] is not None]
    spirits = [row["spirit_id"] for row in people if row["spirit_id"] is not None]
    if record["slot_id"] is not None:
        page.conn.execute("UPDATE registration SET slot_id = NULL WHERE id = ?", (prior_id,))
    saved = svc.create_registration(
        page.conn, event["id"], record["household_id"], member_ids=members, spirit_ids=spirits,
        applicant=record["applicant"], slot_id=slot, pledged=event["amount"],
    )
    page.conn.execute("""
        UPDATE registration SET term_start = ?, term_end = ?, renewed_from_id = ? WHERE id = ?
    """, (start, end, prior_id, saved))
    current = svc.get_registration(page.conn, saved)
    related = {"registration": prior_id, "event": event["id"], "household": record["household_id"],
               "member": members, "spirit": spirits, "request_digest": request_digest}
    if replacement:
        related["canceled_registration"] = replacement
    page.record_write(
        "registration", saved, "reg_no", "household_id", "event_id", "applicant", "participants",
        "term_start", "term_end", "pledged", "renewed_from_id", "slot_id",
        before={}, after={key: current[key] for key in ("reg_no", "term_start", "term_end", "pledged", "slot_id")},
        related=related,
    )
    return page.redirect(f"/intake/{saved}/adjust", "term-extended")


def adjust(page, registration_id):
    # Read the revision before the summary so a concurrent write during GET cannot
    # pair an older amount with the latest correction ID. POST holds the write lock.
    history = page.conn.execute("""
        SELECT id, kind, before_pledged, after_pledged, reason, created_at
        FROM arrears_adjustment WHERE registration_id = ? ORDER BY id DESC
    """, (registration_id,)).fetchall()
    record = svc.get_registration(page.conn, registration_id)
    path = f"/intake/{registration_id}"
    values = page.fields or {}
    active = record["status"] == "접수"
    has_payments = bool(svc.payments(page.conn, registration_id))
    chain, malformed = renewal_chain(page.conn, record)
    prior = next((row for row in chain if row["id"] == record["renewed_from_id"] and row["id"] != registration_id), None)
    live = [row for row in chain if not row["on_ancestry"] and row["status"] == "접수"
            and (row["is_descendant"] or not active)]
    cancel_error = CANCEL_WITH_DESCENDANTS if live else ""
    if malformed:
        cancel_error = INVALID_RENEWAL_CHAIN
    review = db.signed_review(page.conn, "term.adjust", [
        page.user["id"], page.session_token, registration_id, history[0]["id"] if history else None,
        record["status"], record["pledged"], record["paid"], has_payments,
        record["slot_id"], record["slot_no"], record["location_label"],
        record["event_name"], record["applicant"], term_dates(record),
    ])
    conflict = False
    if page.fields is not None:
        submitted = values.get("review", "")
        digest = db.signed_review(page.conn, "term.adjust.request", [
            page.user["id"], page.session_token, registration_id, submitted,
            values.get("kind"), values.get("pledged"), values.get("reason"),
        ])
        if not submitted.isascii() or not compare_digest(review, submitted):
            # A committed correction advances the review, including on cancellation.
            saved = len(submitted) == len(review) and page.conn.execute("""
                SELECT 1 FROM audit_log a JOIN arrears_adjustment c ON c.id = a.entity_id
                WHERE c.registration_id = ? AND a.action = 'term.adjust' AND a.entity = 'arrears_adjustment'
                  AND a.actor_id = ? AND json_extract(a.detail_json, '$.related.request_digest') = ?
            """, (registration_id, page.user["id"], digest)).fetchone()
            if saved:
                page.query["notice"] = "arrears-adjusted"
                values = {}
            else:
                page.error = ADJUSTMENT_CHANGED
                conflict = True
        elif not active:
            raise svc.RuleError("진행 중인 접수만 미수를 정정할 수 있습니다.")
        elif values.get("kind") != "취소" or not cancel_error:
            correction = page.attempt(lambda: adjustment_values(record, values, has_payments))
            if correction is not None:
                save_adjustment(page, record, *correction, request_digest=digest)
                return page.redirect(f"{path}/adjust", "arrears-adjusted")
        if active and values.get("kind") == "취소" and cancel_error:
            page.error = cancel_error
            conflict = True

    body = adjustment_summary(record, prior, can_replace=not active and not cancel_error)
    if (active or malformed) and cancel_error and page.error != cancel_error:
        body += f'<p class="hint">{h(cancel_error)}</p>'
    body += active_extensions(live)
    kinds = dict(ADJUST_KINDS)
    body += panel("미수 정정 이력", table(("정정 시각", "처리", "이전 동참금", "정정 동참금", "사유"), [
        (h(row["created_at"][:16].replace("T", " ")), h(kinds[row["kind"]]),
         h(money(row["before_pledged"])), h(money(row["after_pledged"])), h(row["reason"]))
        for row in history
    ], "미수 정정 이력이 없습니다."))
    if active or values:
        controls = (
            field("처리 방법", select_box, "kind", ADJUST_KINDS, values.get("kind", "수정"),
                  autofocus=active, disabled=not active)
            + field("동참금 (원)", input_box, "pledged", values.get("pledged", record["pledged"]), type="number",
                    min=0, max=svc.MAX_MONEY, readonly=not active,
                    hint="수정할 때 입력합니다. 0원 처리는 미수만 없앱니다.")
            + field("정정 사유", textarea, "reason", values.get("reason"), maxlength=2000, required=True,
                    rows=2, wide=True, readonly=not active)
        )
        if active:
            controls += hidden("review", review) + buttons(button("미수 정정 저장", class_="primary"))
            body += panel("정정 입력", form(f"{path}/adjust", controls, class_="form-grid",
                                          data_confirm="이 내용으로 미수 정정을 저장하시겠습니까?"))
        else:
            body += panel("취소 전에 입력한 내용", f'<div class="form-grid">{controls}</div>')
    return page.content("미수 정정", body, back=path,
                        status=HTTPStatus.CONFLICT if conflict else page.error_status())


def adjustment_summary(record, prior, *, can_replace):
    start, end = term_dates(record)
    details = [(h("기간"), h(f"{start} ~ {end}")), (h("신청자"), h(record["applicant"]))]
    if record["slot_id"] is not None:
        details.append((h("등 위치"), h(f'{record["slot_no"]}번 · {record["location_label"]}')))
    if prior is not None:
        details.append((h("이전 접수"), link(f'이전 접수 {prior["reg_no"]}번 보기', f'/intake/{prior["id"]}')))
        if can_replace and prior["status"] == "접수":
            details.append((h("대체 접수"), link("대체 접수 확인", f'/intake/{prior["id"]}/extend')))
    amounts = metrics((("동참금", money(record["pledged"])), ("입금액", money(record["paid"])),
                       ("미수", money(record["outstanding"]))))
    subtitle = (f'<p class="record-line"><strong>{h(record["event_name"])} · 접수 {h(record["reg_no"])}번</strong>'
                f'{badge(record["payment_status"])}</p>')
    return panel("접수 정보", subtitle + amounts + table(("항목", "내용"), details))


def adjustment_values(record, fields, has_payments):
    kind = svc.choice(fields.get("kind"), "처리 방법", dict(ADJUST_KINDS))
    reason = svc.clean(fields.get("reason"), "정정 사유", required=True, limit=2000)
    paid = record["paid"]
    if kind == "수정":
        pledged = svc.number(fields.get("pledged"), "동참금", 0, svc.MAX_MONEY)
        if pledged < paid:
            raise svc.RuleError("동참금은 이미 입금한 금액보다 적을 수 없습니다.")
    elif kind == "0원":
        pledged = paid
    else:
        if has_payments:
            raise svc.RuleError(CANCEL_WITH_PAYMENTS)
        pledged = 0
    return kind, reason, pledged


def save_adjustment(page, record, kind, reason, pledged, *, request_digest):
    status, slot = ("취소", None) if kind == "취소" else (record["status"], record["slot_id"])
    registration_id = record["id"]
    page.conn.execute("UPDATE registration SET pledged = ?, status = ?, slot_id = ? WHERE id = ?",
                      (pledged, status, slot, registration_id))
    adjustment_id = page.conn.execute("""
        INSERT INTO arrears_adjustment (registration_id, kind, before_pledged, after_pledged, reason, actor_id, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (registration_id, kind, record["pledged"], pledged, reason, page.user["id"],
          db.now().isoformat(timespec="seconds"))).lastrowid
    page.record_write(
        "arrears_adjustment", adjustment_id, "kind", "before_pledged", "after_pledged", "reason",
        before={key: record[key] for key in ("pledged", "status", "slot_id")},
        after={"kind": kind, "pledged": pledged, "status": status, "slot_id": slot},
        related={"registration": registration_id, "request_digest": request_digest},
    )
