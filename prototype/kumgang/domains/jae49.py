"""K26 49재 일정. Owned by lane k26-49jae; routes and roles are fixed in domains/__init__.py."""

from . import not_ready


def plan(page, household_id, spirit_id):
    return not_ready(page, "49재 일정")


def remove(page, household_id, spirit_id):
    return not_ready(page, "49재 일정 삭제")


def print_plan(page, household_id, spirit_id):
    return not_ready(page, "49재 일정표")
