"""Review and delete explicitly selected Modum households without business history."""

from . import services as svc


PATH = "/modum/delete-households"
HISTORY_REASONS = {
    "registration": "취소를 포함한 행사 접수 이력이 있는 축원입니다.",
    "finance": "장부나 기부금영수증의 이전 연결 이력이 있는 축원입니다.",
    "memorial": "의식·위패 연결이나 신수 기록의 이력이 있는 축원입니다.",
    "source": "원본 자료 이관이나 새 축원으로의 연결 이력이 있는 축원입니다.",
    "sponsor": "다른 축원의 영가에 연결된 복위가 있는 축원입니다.",
}


def history_blocker(conn, household_id):
    # Cleared links can still have audit evidence. A later removal of a reused family or spirit ID
    # must not claim links from the ID's earlier record.
    row = conn.execute("""
        WITH audit AS (
            SELECT id, action, entity, entity_id,
                CASE WHEN json_valid(detail_json) THEN detail_json ELSE '{}' END AS detail
            FROM audit_log
            WHERE entity IN ('registration', 'ledger', 'receipt', 'living_rite', 'memorial_plan', 'sinsu_reading')
                OR action IN ('archive_household', 'household_new', 'member_action',
                              'remove_spirit', 'memorial_archive.link')
        ), family AS (
            SELECT id FROM member WHERE household_id = :household
        ), departed AS (
            SELECT id, public_code FROM spirit WHERE household_id = :household
        ), removed AS (
            SELECT id, action, entity_id FROM audit
            WHERE (action = 'remove_spirit' OR (action = 'member_action' AND entity = 'member'))
                AND json_extract(detail, '$.related.household') = :household
        ), retained_links AS (
            SELECT a.entity, a.action, a.entity_id FROM audit a
            WHERE :household IN (json_extract(a.detail, '$.related.household'),
                                 json_extract(a.detail, '$.before.household_id'),
                                 json_extract(a.detail, '$.after.household_id'))
        )
        SELECT CASE
            WHEN EXISTS (SELECT 1 FROM registration WHERE household_id = :household
                         OR member_id IN (SELECT id FROM family) OR spirit_id IN (SELECT id FROM departed))
              OR EXISTS (SELECT 1 FROM registration_participant
                         WHERE member_id IN (SELECT id FROM family) OR spirit_id IN (SELECT id FROM departed))
              OR EXISTS (SELECT 1 FROM retained_links WHERE entity = 'registration')
                THEN 'registration'
            WHEN EXISTS (SELECT 1 FROM retained_links WHERE entity IN ('ledger', 'receipt'))
                THEN 'finance'
            WHEN EXISTS (SELECT 1 FROM memorial_archive_link a JOIN departed s USING (public_code))
              OR EXISTS (
                  SELECT 1 FROM removed r JOIN audit link
                    ON link.action = 'memorial_archive.link'
                    AND json_extract(link.detail, '$.spirit_id') = r.entity_id AND link.id < r.id
                  WHERE r.action = 'remove_spirit' AND NOT EXISTS (
                      SELECT 1 FROM audit earlier WHERE earlier.action = r.action AND earlier.entity_id = r.entity_id
                        AND link.id < earlier.id AND earlier.id < r.id
                  )
              )
              OR EXISTS (SELECT 1 FROM sinsu_reading WHERE household_id = :household OR member_id IN (SELECT id FROM family))
              OR EXISTS (SELECT 1 FROM living_rite WHERE member_id IN (SELECT id FROM family))
              OR EXISTS (SELECT 1 FROM retained_links WHERE entity IN ('living_rite', 'memorial_plan', 'sinsu_reading'))
                THEN 'memorial'
            WHEN EXISTS (SELECT 1 FROM import_match WHERE household_id = :household)
              OR EXISTS (SELECT 1 FROM import_change WHERE entity = 'household' AND entity_id = :household)
              OR EXISTS (SELECT 1 FROM import_member_match WHERE member_id IN (SELECT id FROM family))
              OR EXISTS (
                  SELECT 1 FROM removed r JOIN import_change c
                    ON c.entity = 'member' AND c.entity_id = r.entity_id AND c.audit_id < r.id
                  WHERE r.action = 'member_action' AND NOT EXISTS (
                      SELECT 1 FROM audit earlier WHERE earlier.action = r.action AND earlier.entity = 'member'
                        AND earlier.entity_id = r.entity_id AND c.audit_id < earlier.id AND earlier.id < r.id
                  )
              )
              OR EXISTS (SELECT 1 FROM audit WHERE action = 'archive_household' AND entity_id = :household)
              OR EXISTS (SELECT 1 FROM audit WHERE action = 'household_new'
                         AND json_extract(detail, '$.related.source_household') = :household)
                THEN 'source'
            WHEN EXISTS (SELECT 1 FROM spirit WHERE household_id <> :household AND bokwi_member_id IN (SELECT id FROM family))
              OR EXISTS (SELECT 1 FROM household WHERE id <> :household AND head_member_id IN (SELECT id FROM family))
                THEN 'sponsor'
        END
    """, {"household": household_id}).fetchone()
    return HISTORY_REASONS.get(row[0])


def deletion_blocker(conn, household_id):
    return svc.household_delete_blocker(conn, household_id) or history_blocker(conn, household_id)


def review(conn, selected, criteria, source_group):
    source = dict(svc.get_modum(conn, source_group)) if source_group else None
    chosen = sorted(svc.selected_households(conn, selected), key=lambda row: row["id"])
    visible = {row["id"] for row in svc.modum_search(conn, criteria, source_group)}
    if any(row["id"] not in visible for row in chosen):
        raise svc.RuleError("현재 모듬 검색 결과에서 삭제할 축원을 다시 골라 주세요.")
    candidates = []
    for row in chosen:
        household_id = row["id"]
        memberships = conn.execute("""
            SELECT m.id, m.name FROM modum m JOIN household_modum h ON h.modum_id = m.id
            WHERE h.household_id = ? ORDER BY m.id
        """, (household_id,)).fetchall()
        candidates.append({
            "household": dict(row),
            "members": [dict(member) for member in svc.members(conn, household_id)],
            "spirits": [dict(spirit) for spirit in svc.spirits(conn, household_id)],
            "memberships": [dict(group) for group in memberships],
            "blocker": deletion_blocker(conn, household_id),
        })
    return {"source": source, "candidates": candidates}


@svc.writes
def apply(conn, selected):
    ids = [row["id"] for row in svc.selected_households(conn, selected)]
    for household_id in ids:
        blocker = deletion_blocker(conn, household_id)
        if blocker:
            raise svc.RuleError(blocker)
    for household_id in ids:
        svc.delete_household(conn, household_id)
    return ids
