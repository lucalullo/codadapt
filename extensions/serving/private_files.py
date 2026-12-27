"""Exclusive creation and access checks for sensitive serving files."""

import os
from pathlib import Path


_PRIVATE = "sensitive serving files require a private file and directory"
_CREATE = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)


def _check_posix(info):
    if info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise PermissionError(_PRIVATE)


def _check_windows(path, *, fd=None):
    # Inspect the DACL of the actual open file when a handle is available.
    # Allow only the process user and local administrative principals.
    import ctypes as c
    from ctypes import wintypes as w
    import msvcrt

    advapi = c.WinDLL("advapi32", use_last_error=True)
    kernel = c.WinDLL("kernel32", use_last_error=True)
    ptr = c.POINTER
    void = c.c_void_p

    def api(library, name, result, *arguments):
        function = getattr(library, name)
        function.restype, function.argtypes = result, arguments
        return function

    def checked(value):
        if not value:
            raise c.WinError(c.get_last_error())

    local_free = api(kernel, "LocalFree", void, void)
    sid_string = api(advapi, "ConvertSidToStringSidW", w.BOOL, void, ptr(w.LPWSTR))

    def describe_sid(sid):
        value = w.LPWSTR()
        checked(sid_string(sid, c.byref(value)))
        try:
            return value.value
        finally:
            local_free(value)

    process = api(kernel, "GetCurrentProcess", w.HANDLE)
    close = api(kernel, "CloseHandle", w.BOOL, w.HANDLE)
    open_token = api(advapi, "OpenProcessToken", w.BOOL, w.HANDLE, w.DWORD, ptr(w.HANDLE))
    token_info = api(advapi, "GetTokenInformation", w.BOOL, w.HANDLE, c.c_int, void,
                     w.DWORD, ptr(w.DWORD))
    token = w.HANDLE()
    checked(open_token(process(), 0x0008, c.byref(token)))  # TOKEN_QUERY
    try:
        size = w.DWORD()
        token_info(token, 1, None, 0, c.byref(size))  # TokenUser
        if not size.value:
            raise c.WinError(c.get_last_error())
        data = c.create_string_buffer(size.value)
        checked(token_info(token, 1, data, size, c.byref(size)))
        user = describe_sid(c.cast(data, ptr(void))[0])
    finally:
        close(token)

    owners = {user, "S-1-5-18", "S-1-5-32-544"}  # SYSTEM and built-in Administrators
    # OWNER RIGHTS applies only to the actual owner, checked independently below.
    trusted = owners | {"S-1-3-4"}
    parameters = (c.c_int, w.DWORD, ptr(void), ptr(void), ptr(void), ptr(void), ptr(void))
    if fd is None:
        security = api(advapi, "GetNamedSecurityInfoW", w.DWORD, w.LPWSTR, *parameters)
        target = str(path)
    else:
        security = api(advapi, "GetSecurityInfo", w.DWORD, w.HANDLE, *parameters)
        target = msvcrt.get_osfhandle(fd)
    owner, dacl, descriptor = void(), void(), void()
    status = security(target, 1, 0x0005, c.byref(owner), None, c.byref(dacl),
                      None, c.byref(descriptor))  # file object, owner and DACL
    try:
        if status:
            raise c.WinError(status)
        if not owner or not dacl or describe_sid(owner) not in owners:
            raise PermissionError(_PRIVATE + " (Windows owner or DACL)")
        acl_info = api(advapi, "GetAclInformation", w.BOOL, void, void, w.DWORD, c.c_int)
        get_ace = api(advapi, "GetAce", w.BOOL, void, w.DWORD, ptr(void))
        sizes = (w.DWORD * 3)()  # ACL_SIZE_INFORMATION
        checked(acl_info(dacl, sizes, c.sizeof(sizes), 2))
        for index in range(sizes[0]):
            ace = void()
            checked(get_ace(dacl, index, c.byref(ace)))
            kind = c.c_ubyte.from_address(ace.value).value
            if kind == 1:  # ACCESS_DENIED_ACE_TYPE grants no access
                continue
            if kind != 0 or describe_sid(ace.value + 8) not in trusted:
                raise PermissionError(_PRIVATE + " (Windows DACL grants unqualified access)")
    finally:
        if descriptor:
            local_free(descriptor)


def check_private(path):
    """Verify an existing sensitive database and the directory for its journal."""
    path = Path(path).resolve()
    if os.name == "posix":
        _check_posix(path.parent.stat())
        _check_posix(path.stat())
    elif os.name == "nt":
        _check_windows(path.parent)
        _check_windows(path)
    else:
        raise PermissionError("private serving files are unsupported on this platform")


def open_private(path):
    """Create an empty, exclusive file and verify its protection before writing."""
    path = Path(path).absolute()
    if os.name == "posix":
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            _check_posix(os.fstat(directory))
            fd = os.open(path.name, _CREATE, 0o600, dir_fd=directory)
        finally:
            os.close(directory)
    elif os.name == "nt":
        _check_windows(path.parent.resolve())
        fd = os.open(path, _CREATE, 0o600)
    else:
        raise PermissionError("private serving files are unsupported on this platform")
    try:
        if os.name == "posix":
            os.fchmod(fd, 0o600)
            _check_posix(os.fstat(fd))
        else:
            _check_windows(path, fd=fd)
        return os.fdopen(fd, "wb")
    except BaseException:
        os.close(fd)
        raise
