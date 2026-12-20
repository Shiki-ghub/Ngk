#!/usr/bin/env python3
"""Patch selinux_hide in BakaSU or RexxSU to:
1. Mask built-in/injected `zygote -> adb_data_file` and `system_server -> system_server`
   (execmem) rules from app-UID /sys/fs/selinux/access queries.
2. Ensure BakaSU's `initialize_fake_status()` always initializes a clean Linux < 6.10
   status page (`version=1, enforcing=1, deny_unknown=1, sequence=0, policyload=0`) even when
   `selinux_status_page` is not yet allocated or SELinux is still permissive at second stage.
"""

import os
import re

ACCESS_MARKER = "u:r:system_server:s0"
STATUS_MARKER = "/* NGK: always serve clean fake_status on 4.9 */"

BAKASU_AUTO_CANDIDATES = [
    "drivers/kernelsu/feature/selinux_hide/selinux_hide_auto.c",
    "KernelSU/kernel/feature/selinux_hide/selinux_hide_auto.c",
]

BAKASU_COMMON_CANDIDATES = [
    "drivers/kernelsu/feature/selinux_hide/selinux_hide.c",
    "KernelSU/kernel/feature/selinux_hide/selinux_hide.c",
]

REXXSU_CANDIDATES = [
    "drivers/kernelsu/feature/selinux_hide.c",
    "KernelSU/kernel/feature/selinux_hide.c",
]


def patch_bakasu_auto(path: str) -> bool:
    with open(path, "r", encoding="utf-8") as f:
        src = f.read()

    if ACCESS_MARKER in src:
        print(f"[OK] Patch access filter sudah ada di {path}")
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
        f"{indent}/* Mask zygote->adb_data_file & system_server->system_server (execmem) for app UIDs */\n"
        f"{indent}if (scon && tcon &&\n"
        f'{indent}    ((strcmp(scon, "u:r:zygote:s0") == 0 &&\n'
        f'{indent}      strcmp(tcon, "u:object_r:adb_data_file:s0") == 0) ||\n'
        f'{indent}     (strcmp(scon, "u:r:system_server:s0") == 0 &&\n'
        f'{indent}      strcmp(tcon, "u:r:system_server:s0") == 0))) {{\n'
        f"{indent}    avd.allowed = 0;\n"
        f"{indent}}}\n"
    )

    patched_fn = fn_body[: anchor.start()] + snippet + fn_body[anchor.start() :]
    new_src = src[: fn_match.start()] + patched_fn + src[fn_match.end() :]
    with open(path, "w", encoding="utf-8") as f:
        f.write(new_src)

    print(f"[PATCHED] Masked zygote->adb_data_file & system_server->system_server in BakaSU {path}")
    return True


def patch_bakasu_fake_status(path: str) -> None:
    with open(path, "r", encoding="utf-8") as f:
        src = f.read()

    if STATUS_MARKER in src:
        print(f"[OK] Patch fake_status sudah ada di {path}")
        return

    fn_match = re.search(
        r"(__maybe_static\s+void\s+initialize_fake_status\s*\(\s*(?:void)?\s*\)\s*\{[\s\S]*?\n\})",
        src,
    )
    if not fn_match:
        raise SystemExit(f"[ERROR] Fungsi initialize_fake_status tidak ditemukan di {path}")

    fn_body = fn_match.group(1)

    old_block = re.search(
        r"if\s*\(\s*!selinux_status_page\s*\)\s*\{[\s\S]*?fake_status\s*=\s*new_page;",
        fn_body,
    )
    if not old_block:
        raise SystemExit(
            f"[ERROR] Blok selinux_status_page..fake_status tidak ditemukan di initialize_fake_status ({path})"
        )

    replacement = (
        f"{STATUS_MARKER}\n"
        "    struct page *new_page = alloc_page(GFP_KERNEL | __GFP_ZERO);\n"
        "    if (!new_page) {\n"
        '        pr_err("initialize_fake_status: failed to allocate page\\n");\n'
        "        goto out;\n"
        "    }\n"
        "\n"
        "    struct selinux_kernel_status *new_status = page_address(new_page);\n"
        "    if (selinux_status_page) {\n"
        "        struct selinux_kernel_status *status = page_address(selinux_status_page);\n"
        "        memcpy(new_status, status, sizeof(*status));\n"
        "    }\n"
        "    new_status->version = 1;\n"
        "    new_status->enforcing = 1;\n"
        "    new_status->deny_unknown = 1;\n"
        "#if LINUX_VERSION_CODE >= KERNEL_VERSION(6, 10, 0)\n"
        "    new_status->sequence = 4;\n"
        "    new_status->policyload = 1;\n"
        "#else\n"
        "    new_status->sequence = 0;\n"
        "    new_status->policyload = 0;\n"
        "#endif\n"
        "\n"
        "    fake_status = new_page;"
    )

    patched_fn = fn_body[: old_block.start()] + replacement + fn_body[old_block.end() :]
    new_src = src[: fn_match.start()] + patched_fn + src[fn_match.end() :]
    with open(path, "w", encoding="utf-8") as f:
        f.write(new_src)

    print(f"[PATCHED] Fixed initialize_fake_status() for Linux 4.9 in BakaSU {path}")


def patch_rexxsu(path: str) -> bool:
    with open(path, "r", encoding="utf-8") as f:
        src = f.read()

    if ACCESS_MARKER in src:
        print(f"[OK] Patch access filter sudah ada di {path}")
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
        f"{indent}/* Mask zygote->adb_data_file & system_server->system_server (execmem) for app UIDs */\n"
        f'{indent}if (strncmp(kbuf, "u:r:zygote:s0 u:object_r:adb_data_file:s0 ",\n'
        f'{indent}            sizeof("u:r:zygote:s0 u:object_r:adb_data_file:s0 ") - 1) == 0 ||\n'
        f'{indent}    strncmp(kbuf, "u:r:system_server:s0 u:r:system_server:s0 ",\n'
        f'{indent}            sizeof("u:r:system_server:s0 u:r:system_server:s0 ") - 1) == 0)\n'
        f"{indent}\tavd_allowed = 0;\n"
    )

    patched_fn = fn_body[: anchor.start()] + snippet + fn_body[anchor.start() :]
    new_src = src[: fn_match.start()] + patched_fn + src[fn_match.end() :]
    with open(path, "w", encoding="utf-8") as f:
        f.write(new_src)

    print(f"[PATCHED] Masked zygote->adb_data_file & system_server->system_server in RexxSU {path}")
    return True


def main() -> None:
    patched = False
    for path in BAKASU_AUTO_CANDIDATES:
        if os.path.isfile(path):
            patched = patch_bakasu_auto(path)
            break

    if patched:
        for path in BAKASU_COMMON_CANDIDATES:
            if os.path.isfile(path):
                patch_bakasu_fake_status(path)
                break
    else:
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
