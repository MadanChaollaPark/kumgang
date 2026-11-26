"""K17 동참금 기간 연장 / 미수 정정. Owned by lane k17-term; routes and roles are fixed in domains/__init__.py."""

from . import not_ready


def extend(page, registration_id):
    return not_ready(page, "기간 연장")


def adjust(page, registration_id):
    return not_ready(page, "미수 정정")
