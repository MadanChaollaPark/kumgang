"""Keep the authenticated destination locked through an NTFS file replacement."""

from ctypes import (POINTER, Structure, WinDLL, WinError, addressof, byref, create_string_buffer,
                    get_last_error, memmove, sizeof)
from ctypes.wintypes import BOOL, DWORD, HANDLE, LPCWSTR, LPVOID, WCHAR, WORD
import hashlib
import msvcrt
import os

from .db import DB_SIDECARS


GENERIC_READ = 0x80000000
DELETE = 0x00010000
FILE_SHARE_DELETE = 4
OPEN_EXISTING = 3
FILE_RENAME_INFO_EX = 22
FILE_RENAME_REPLACE_IF_EXISTS = 1
FILE_RENAME_POSIX_SEMANTICS = 2
SE_FILE_OBJECT = 1
DACL_SECURITY_INFORMATION = 4
SE_DACL_PROTECTED = 0x1000
PROTECTED_DACL_SECURITY_INFORMATION = 0x80000000
UNPROTECTED_DACL_SECURITY_INFORMATION = 0x20000000


class FileRenameInfo(Structure):
    _fields_ = [
        ("flags", DWORD), ("directory", HANDLE), ("name_bytes", DWORD), ("name", WCHAR * 1),
    ]


def function(library, name, result, *arguments):
    api = getattr(library, name)
    api.restype = result
    api.argtypes = arguments
    return api


kernel = WinDLL("Kernel32", use_last_error=True)
security = WinDLL("Advapi32", use_last_error=True)
create_file = function(kernel, "CreateFileW", HANDLE, LPCWSTR, DWORD, DWORD, LPVOID, DWORD, DWORD, HANDLE)
close_handle = function(kernel, "CloseHandle", BOOL, HANDLE)
set_file_information = function(kernel, "SetFileInformationByHandle", BOOL, HANDLE, DWORD, LPVOID, DWORD)
local_free = function(kernel, "LocalFree", LPVOID, LPVOID)
get_security = function(security, "GetSecurityInfo", DWORD, HANDLE, DWORD, DWORD,
                        LPVOID, LPVOID, POINTER(LPVOID), LPVOID, POINTER(LPVOID))
get_descriptor_control = function(security, "GetSecurityDescriptorControl", BOOL,
                                  LPVOID, POINTER(WORD), POINTER(DWORD))
set_security = function(security, "SetNamedSecurityInfoW", DWORD, LPCWSTR, DWORD, DWORD,
                        LPVOID, LPVOID, LPVOID, LPVOID)


def open_handle(path, access):
    handle = create_file(str(path), access, FILE_SHARE_DELETE, None, OPEN_EXISTING, 0, None)
    if handle == HANDLE(-1).value:
        raise WinError(get_last_error())
    return handle


def copy_dacl(source_handle, destinations):
    dacl, descriptor = LPVOID(), LPVOID()
    result = get_security(source_handle, SE_FILE_OBJECT, DACL_SECURITY_INFORMATION,
                          None, None, byref(dacl), None, byref(descriptor))
    if result:
        raise WinError(result)
    try:
        control, revision = WORD(), DWORD()
        if not get_descriptor_control(descriptor, byref(control), byref(revision)):
            raise WinError(get_last_error())
        inheritance = (PROTECTED_DACL_SECURITY_INFORMATION if control.value & SE_DACL_PROTECTED
                       else UNPROTECTED_DACL_SECURITY_INFORMATION)
        for destination in destinations:
            result = set_security(str(destination), SE_FILE_OBJECT, DACL_SECURITY_INFORMATION | inheritance,
                                  None, None, dacl, None)
            if result:
                raise WinError(result)
    finally:
        local_free(descriptor)


def rename_over_open_target(snapshot, database):
    handle = open_handle(snapshot, DELETE)
    try:
        name = str(database).encode("utf-16-le")
        buffer = create_string_buffer(sizeof(FileRenameInfo) + len(name))
        operation = FileRenameInfo.from_buffer(buffer)
        operation.flags = FILE_RENAME_REPLACE_IF_EXISTS | FILE_RENAME_POSIX_SEMANTICS
        operation.name_bytes = len(name)
        memmove(addressof(buffer) + FileRenameInfo.name.offset, name, len(name))
        if not set_file_information(handle, FILE_RENAME_INFO_EX, buffer, sizeof(buffer)):
            raise WinError(get_last_error())
    finally:
        close_handle(handle)


def install_snapshot(database, snapshot, previous, target):
    # A DELETE-share handle allows the atomic replacement but excludes concurrent SQLite opens.
    handle = open_handle(database, GENERIC_READ)
    try:
        descriptor = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except OSError:
        close_handle(handle)
        raise
    with os.fdopen(descriptor, "rb") as current:
        if any(database.with_name(database.name + suffix).exists() for suffix in DB_SIDECARS):
            raise ValueError("서버를 종료하고 자료 파일의 쓰기 작업이 끝난 뒤 복원해 주세요.")
        # Recheck the authorized file after closing SQLite and acquiring the exclusive file guard.
        with previous.open("rb") as retained:
            unchanged = hashlib.file_digest(current, "sha256").digest() == hashlib.file_digest(retained, "sha256").digest()
        if not unchanged:
            raise ValueError("확인 중 자료가 변경되었습니다. 서버를 종료하고 복원을 다시 시작해 주세요.")
        copy_dacl(handle, (snapshot, previous))
        os.link(previous, target)
        rename_over_open_target(snapshot, database)
