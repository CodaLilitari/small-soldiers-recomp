# SPDX-License-Identifier: MIT
"""Compare 48 local PE function calls with the same probes in the native host."""

import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys

import pefile
from unicorn import (
    UC_ARCH_X86, UC_MODE_32, UC_PROT_EXEC, UC_PROT_READ, UC_PROT_WRITE,
    Uc, UcError,
)
from unicorn.x86_const import (
    UC_X86_REG_EAX, UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_ECX,
    UC_X86_REG_EDI, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)


PAGE = 4096
OBJECT = 0x10000000
TABLE = OBJECT + 0x100
CELLS = OBJECT + 0x200
STACK = 0x20000000
ENTRY_SP = STACK + 0x800
RETURN = 0x30000000
UINT32_MAX = 0xFFFFFFFF


def load_inputs(exe, profile_path):
    profile = json.loads(profile_path.read_text(encoding="utf-8-sig"))
    image = exe.read_bytes()
    if not isinstance(profile, dict) or profile.get("sha256") != hashlib.sha256(image).hexdigest():
        raise ValueError("EXE SHA-256 does not match PROFILE")
    probes = profile.get("probes")
    if (not isinstance(probes, list) or len(probes) != 3 or
            any(type(va) is not int or not 0 < va <= UINT32_MAX for va in probes)):
        raise ValueError("Expected three x86 virtual addresses in probes")
    for field, limit in (("dirty", 252), ("rows", 252), ("flag", 11)):
        value = profile.get(field)
        if type(value) is not int or not 0 <= value <= limit:
            raise ValueError(f"Invalid {field} offset")

    with pefile.PE(data=image, fast_load=True) as pe:
        if pe.FILE_HEADER.Machine != 0x14C or pe.OPTIONAL_HEADER.Magic != 0x10B:
            raise ValueError("Expected an x86 PE32 executable")
        sections = []
        for section in pe.sections:
            if section.Characteristics & 0x20000000:  # IMAGE_SCN_MEM_EXECUTE
                start = pe.OPTIONAL_HEADER.ImageBase + section.VirtualAddress
                sections.append((start, section.get_data()))
        for va in probes:
            if not any(start <= va < start + len(code) for start, code in sections):
                raise ValueError(f"Probe {va:#x} is outside executable file data")
    return profile, sections


def reference(profile, sections, probe, case):
    # Each case has a private CPU and fresh scratch memory.
    cpu = Uc(UC_ARCH_X86, UC_MODE_32)
    for start, code in sections:
        if not code:
            continue
        page = start & -PAGE
        size = (start - page + len(code) + PAGE - 1) & -PAGE
        cpu.mem_map(page, size, UC_PROT_READ | UC_PROT_EXEC)
        cpu.mem_write(start, code)
    cpu.mem_map(OBJECT, PAGE, UC_PROT_READ | UC_PROT_WRITE)
    cpu.mem_map(STACK, PAGE, UC_PROT_READ | UC_PROT_WRITE)
    cpu.mem_map(RETURN, PAGE, UC_PROT_READ | UC_PROT_EXEC)

    def write32(address, value):
        cpu.mem_write(address, struct.pack("<I", value))

    def read32(offset):
        return struct.unpack("<I", cpu.mem_read(OBJECT + offset, 4))[0]

    write32(OBJECT + 8, 0xA5A55A5A ^ (case >> 1))
    write32(OBJECT + 72, 0x5A5AA5A5 ^ case)
    write32(OBJECT + profile["dirty"], 0)
    write32(ENTRY_SP, RETURN)
    if probe == 2:
        write32(OBJECT + profile["rows"], TABLE)
        for row in range(4):
            base = CELLS + row * 4 * 12
            write32(TABLE + row * 4, base)
            for col in range(4):
                flag = (row * 7 + col * 3 + 1) & 255
                cpu.mem_write(base + col * 12 + profile["flag"], bytes([flag]))
        write32(ENTRY_SP + 4, case // 4)
        write32(ENTRY_SP + 8, case % 4)
    else:
        write32(ENTRY_SP + 4, case)
    for reg in (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EDX,
                UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_EBP):
        cpu.reg_write(reg, 0)
    cpu.reg_write(UC_X86_REG_ECX, OBJECT)
    cpu.reg_write(UC_X86_REG_ESP, ENTRY_SP)
    cpu.emu_start(profile["probes"][probe], RETURN, count=100)
    if cpu.reg_read(UC_X86_REG_EIP) != RETURN:
        raise ValueError("Probe did not return within 100 instructions")
    return [
        probe, case, cpu.reg_read(UC_X86_REG_EAX), read32(8), read32(72),
        read32(profile["dirty"]), cpu.reg_read(UC_X86_REG_ESP) - ENTRY_SP,
    ]


def compare(args):
    profile, sections = load_inputs(args.exe, args.profile)
    command = [str(args.host.resolve(strict=True)), "--probe"]
    if args.trace is not None:
        command.extend(["--trace", args.trace])
    expected = []
    for probe in range(3):
        for case in range(16):
            try:
                expected.append(reference(profile, sections, probe, case))
            except (UcError, ValueError) as error:
                raise ValueError(f"Reference probe {probe} case {case}: {error}") from error

    result = subprocess.run(command, check=True, stdout=subprocess.PIPE,
                            text=True, encoding="utf-8", timeout=15)
    actual = json.loads(result.stdout)
    if not isinstance(actual, list) or len(actual) != len(expected):
        raise ValueError(f"Expected exactly {len(expected)} probe records")
    for index, (want, got) in enumerate(zip(expected, actual)):
        if (not isinstance(got, list) or len(got) != 7 or
                any(type(n) is not int or not 0 <= n <= UINT32_MAX for n in got)):
            raise ValueError(f"Record {index} must contain seven uint32 values")
        if got != want:
            raise ValueError(f"Record {index}: expected {want}, got {got}")
    print(json.dumps({"ok": True, "tests": len(expected)}, separators=(",", ":")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", type=Path, metavar="EXE")
    parser.add_argument("profile", type=Path, metavar="PROFILE")
    parser.add_argument("host", type=Path, metavar="HOST")
    parser.add_argument("--trace", metavar="FILE")
    args = parser.parse_args()
    try:
        compare(args)
    except (OSError, ValueError, pefile.PEFormatError, subprocess.SubprocessError) as error:
        print(f"Comparison failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
