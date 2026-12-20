#!/usr/bin/env python3
"""Patch selinux_hide in BakaSU or RexxSU to mask HyperOS 3 port's built-in
`allow zygote adb_data_file:dir search` rule from app-UID /sys/fs/selinux/access
queries (DirtySepolicy `found ZygiskNext` false positive on ROM ports).
"""

import os
import re

MARKER = "u:object_r:adb_data_file:s0"

BAKASU_CANDIDATES = [
    "drivers/kernelsu/feature/selinux_hide/selinux_hide_auto.c",
    "KernelSU/kernel/feature/selinux_hide/selinux_hide_auto.c",
]

REXXSU_CANDIDATES = [
    "drivers/kernelsu/feature/selinux_hide.c",
    "KernelSU/kernel/feature/selinux_hide.c",
]


def patch_bakasu(path: str) -> bool:
    with open(path, "r", encoding="utf-8") as f:
        src = f.read()

    if MARKER in src:
        print(f"[OK] Patch zygote->adb_data_file sudah ada di {path}")
        return True

    fn_match = re.search(
        r"(static\s+ssize_t\s+my_write_access\s*\([\s\S]*?\n\})",
        src,
    )
    if not fn_match:
        raise SystemExit(f"[ERROR] Fungsi my_write_access tidak ditemukan di {path}")

    fn_body = fn_match.group(1)
    anchor = re.search(r"([ \t]*)(avd\.seqno\s*=\s*1;)", fn_body)
    if not anchor:
        anchor = re.search(
            r"([ \t]*)(length\s*=\s*scnprintf\s*\(\s*buf\s*,)",
            fn_body,
        )
    if not anchor:
        raise SystemExit(
            f"[ERROR] Anchor avd.seqno / scnprintf tidak ditemukan di my_write_access ({path})"
        )

    indent = anchor.group(1)
    snippet = (
        f"{indent}/* Mask built-in ROM port rule (zygote -> adb_data_file) for app UID queries */\n"
        f"{indent}if (scon && tcon &&\n"
        f'{indent}    strcmp(scon, "u:r:zygote:s0") == 0 &&\n'
        f'{indent}    strcmp(tcon, "u:object_r:adb_data_file:s0") == 0) {{\n'
        f"{indent}    avd.allowed = 0;\n"
        f"{indent}}}\n"
    )

    patched_fn = fn_body[: anchor.start()] + snippet + fn_body[anchor.start() :]
    new_src = src[: fn_match.start()] + patched_fn + src[fn_match.end() :]
    with open(path, "w", encoding="utf-8") as f:
        f.write(new_src)

    print(f"[PATCHED] Masked zygote->adb_data_file in BakaSU {path}")
    return True


def patch_rexxsu(path: str) -> bool:
    with open(path, "r", encoding="utf-8") as f:
        src = f.read()

    if MARKER in src:
        print(f"[OK] Patch zygote->adb_data_file sudah ada di {path}")
        return True

    fn_match = re.search(
        r"(static\s+(?:__nocfi\s+)?ssize_t\s+ksu_selinux_transaction_write\s*\([\s\S]*?\n\})",
        src,
    )
    if not fn_match:
        raise SystemExit(
            f"[ERROR] Fungsi ksu_selinux_transaction_write tidak ditemukan di {path}"
        )

    fn_body = fn_match.group(1)
    anchor = re.search(r"([ \t]*)(avd_seqno\s*=\s*1;)", fn_body)
    if not anchor:
        raise SystemExit(
            f"[ERROR] Anchor avd_seqno = 1; tidak ditemukan di ksu_selinux_transaction_write ({path})"
        )

    indent = anchor.group(1)
    snippet = (
        f"{indent}/* Mask built-in ROM port rule (zygote -> adb_data_file) for app UID queries */\n"
        f'{indent}if (strncmp(kbuf, "u:r:zygote:s0 u:object_r:adb_data_file:s0 ",\n'
        f'{indent}            sizeof("u:r:zygote:s0 u:object_r:adb_data_file:s0 ") - 1) == 0)\n'
        f"{indent}\tavd_allowed = 0;\n"
    )

    patched_fn = fn_body[: anchor.start()] + snippet + fn_body[anchor.start() :]
    new_src = src[: fn_match.start()] + patched_fn + src[fn_match.end() :]
    with open(path, "w", encoding="utf-8") as f:
        f.write(new_src)

    print(f"[PATCHED] Masked zygote->adb_data_file in RexxSU {path}")
    return True


def main() -> None:
    patched = False
    for path in BAKASU_CANDIDATES:
        if os.path.isfile(path):
            patched = patch_bakasu(path)
            break

    if not patched:
        for path in REXXSU_CANDIDATES:
            if os.path.isfile(path):
                patched = patch_rexxsu(path)
                break

    if not patched:
        raise SystemExit(
            "[ERROR] Tidak menemukan selinux_hide_auto.c (BakaSU) maupun selinux_hide.c (RexxSU)."
        )


if __name__ == "__main__":
    main()
