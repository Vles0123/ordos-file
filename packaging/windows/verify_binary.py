"""Check machine architecture and ordinary import dependencies without executing any target binary."""

from __future__ import annotations

import struct
from pathlib import Path


def pe_imports(path: Path) -> set[str]:
    data = path.read_bytes()
    if data[:2] != b"MZ":
        raise ValueError(f"Not a PE binary: {path.name}")
    offset = struct.unpack_from("<I", data, 60)[0]
    magic, machine, count = struct.unpack_from("<4sHH", data, offset)
    opt = offset + 24
    if (
        magic != b"PE\0\0"
        or machine != 0x8664
        or struct.unpack_from("<H", data, opt)[0] != 0x20B
    ):
        raise ValueError(f"Expected 64-bit AMD64 PE: {path.name}")
    section = opt + struct.unpack_from("<H", data, offset + 20)[0]
    entries = [
        struct.unpack_from("<4I", data, section + i * 40 + 8) for i in range(count)
    ]

    def locate(rva: int) -> int:
        for virtual_size, address, raw_size, start in entries:
            if address <= rva < address + min(virtual_size, raw_size):
                return start + rva - address
        raise ValueError(f"Invalid binary metadata: {path.name}")

    rva, length = struct.unpack_from("<II", data, opt + 120)
    found = set()
    if rva:
        start = locate(rva)
        for pos in range(start, start + length, 20):
            name_rva = struct.unpack_from("<I", data, pos + 12)[0]
            if not name_rva:
                break
            idx = locate(name_rva)
            found.add(
                data[idx : data.index(b"\0", idx, idx + 256)].decode("ascii").lower()
            )
    return found


def check_runtime(folder: Path) -> tuple[int, list[str]]:
    targets = [
        p for p in folder.rglob("*") if p.suffix.lower() in (".exe", ".dll", ".pyd")
    ]
    provided = {p.name.lower() for p in targets}
    needed: set[str] = set()
    for p in targets:
        needed.update(pe_imports(p))
    system = sorted(
        lib
        for lib in needed - provided
        if not lib.startswith(("api-ms-win-", "ext-ms-win-"))
    )
    accepted = {
        name + ".dll"
        for name in (
            "advapi32",
            "bcrypt",
            "bcryptprimitives",
            "cabinet",
            "cfgmgr32",
            "comctl32",
            "comdlg32",
            "crypt32",
            "cryptbase",
            "cryptsp",
            "dbghelp",
            "dnsapi",
            "gdi32",
            "imm32",
            "iphlpapi",
            "kernel32",
            "kernelbase",
            "mpr",
            "msvcrt",
            "ncrypt",
            "netapi32",
            "normaliz",
            "ntdll",
            "propsys",
            "ole32",
            "oleaut32",
            "powrprof",
            "psapi",
            "rpcrt4",
            "secur32",
            "setupapi",
            "shell32",
            "shlwapi",
            "ucrtbase",
            "user32",
            "userenv",
            "version",
            "winhttp",
            "winmm",
            "wintrust",
            "ws2_32",
            "wtsapi32",
            "wsock32",
        )
    }
    if set(system) - accepted:
        raise ValueError(f"Unaccounted runtime libraries: {set(system) - accepted}")
    return len(targets), system
