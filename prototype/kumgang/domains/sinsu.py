"""K11 신수보기. Owned by lane k11-sinsu; routes and roles are fixed in domains/__init__.py."""

from . import not_ready


def index(page):
    return not_ready(page, "신수보기")


def editor(page, reading_id=None):
    return not_ready(page, "신수 입력")


def remove(page, reading_id):
    return not_ready(page, "신수 삭제")


def print_reading(page, reading_id):
    return not_ready(page, "신수 인쇄")
