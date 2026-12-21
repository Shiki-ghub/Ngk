#!/usr/bin/env python3
"""
Apply RexxSU/KernelSU Full Manual Hooks (Issue #1 v2.3 + Issue #2 v2.1),
expose policy_rwlock for Linux 4.9, and apply Linux 4.9 stability fixes:
- Move ksu_add_shit_to_list() out of pause_machine() in rules.c to prevent
  IPI + hazard-pointer / mutex deadlock when Zygisk injects sepolicy rules.
- Force selinuxfs f_op hijack path instead of live ARM64 branch patching in
  selinux_hide_arm64.c for ThinLTO 4.9 stability.
- Set fake_status->version = 1 and fake_status->deny_unknown = 1 in
  selinux_hide.c so DirtySepolicy reports clean on Linux 4.9.

Designed to run inside build-ngk-rexxsu-dynamic.yml without modifying the
permanent kernel source tree shared with BakaSU.
"""

from pathlib import Path
import re


def patch_file(rel_path: str, marker: str, pattern: str, replacement: str, label: str) -> None:
    p = Path(rel_path)
    if not p.is_file():
        raise SystemExit(f"[ERROR] File tidak ditemukan: {rel_path}")
    text = p.read_text(encoding="utf-8", errors="ignore")
    if marker in text:
        print(f"[OK] {label} sudah ada di {rel_path}")
        return
    new_text, count = re.subn(pattern, replacement, text, count=1, flags=re.MULTILINE)
    if count != 1:
        raise SystemExit(f"[ERROR] Gagal menemukan anchor untuk {label} di {rel_path}")
    p.write_text(new_text, encoding="utf-8")
    print(f"[PATCHED] {label} -> {rel_path}")


def find_ksu_file(subpath: str) -> str:
    for base in ("drivers/kernelsu", "KernelSU/kernel"):
        cand = Path(base) / subpath
        if cand.is_file():
            return str(cand)
    raise SystemExit(f"[ERROR] File driver RexxSU tidak ditemukan: {subpath}")


def main() -> None:
    # =========================================================================
    # 1. Issue #1: scope-minimized manual hooks v2.3
    # =========================================================================

    # 1a. fs/exec.c: do_execveat_common -> ksu_handle_execveat
    patch_file(
        "fs/exec.c",
        "ksu_handle_execveat(",
        r"(static int do_execveat_common\([^\)]*\)\s*\{[\s\S]*?\n)(\t+if \(IS_ERR\(filename\)\))",
        (
            r"\1"
            "#ifdef CONFIG_KSU\n"
            "\textern int ksu_handle_execveat(int *, struct filename **, void *, void *, int *);\n"
            "\tksu_handle_execveat(&fd, &filename, &argv, &envp, &flags);\n"
            "#endif\n\n"
            r"\2"
        ),
        "execve hook (do_execveat_common)",
    )

    # 1b. fs/open.c: SYSCALL_DEFINE3(faccessat, ...) -> ksu_handle_faccessat (4.14 and older)
    patch_file(
        "fs/open.c",
        "ksu_handle_faccessat(",
        r"(SYSCALL_DEFINE3\(faccessat,[^\)]*\)\s*\{[\s\S]*?\n)(\t+if \(mode & ~S_IRWXO\))",
        (
            r"\1"
            "#ifdef CONFIG_KSU\n"
            "\textern int ksu_handle_faccessat(int *, const char __user **, int *, int *);\n"
            "\tksu_handle_faccessat(&dfd, &filename, &mode, NULL);\n"
            "#endif\n\n"
            r"\2"
        ),
        "faccessat hook (SYSCALL_DEFINE3 faccessat)",
    )

    # 1c. fs/stat.c: SYSCALL_DEFINE4(newfstatat, ...) -> ksu_handle_stat
    patch_file(
        "fs/stat.c",
        "/* ksu_newfstatat_hook */",
        r"(SYSCALL_DEFINE4\(newfstatat,[\s\S]*?int error;\n)(\s*error = vfs_fstatat\(dfd, filename, &stat, flag\);)",
        (
            r"\1\n"
            "#ifdef CONFIG_KSU /* ksu_newfstatat_hook */\n"
            "\textern int ksu_handle_stat(int *, const char __user **, int *);\n"
            "\tksu_handle_stat(&dfd, &filename, &flag);\n"
            "#endif\n"
            r"\2"
        ),
        "newfstatat hook (SYSCALL_DEFINE4 newfstatat)",
    )

    # 1d. fs/stat.c: SYSCALL_DEFINE4(fstatat64, ...) -> ksu_handle_stat (32-bit compat)
    patch_file(
        "fs/stat.c",
        "/* ksu_fstatat64_hook */",
        r"(SYSCALL_DEFINE4\(fstatat64,[\s\S]*?int error;\n)(\s*error = vfs_fstatat\(dfd, filename, &stat, flag\);)",
        (
            r"\1\n"
            "#ifdef CONFIG_KSU /* ksu_fstatat64_hook */\n"
            "\textern int ksu_handle_stat(int *, const char __user **, int *);\n"
            "\tksu_handle_stat(&dfd, &filename, &flag);\n"
            "#endif\n"
            r"\2"
        ),
        "fstatat64 hook (SYSCALL_DEFINE4 fstatat64)",
    )

    # 1e. fs/stat.c: SYSCALL_DEFINE2(newfstat, ...) -> ksu_handle_newfstat_ret
    patch_file(
        "fs/stat.c",
        "ksu_handle_newfstat_ret(",
        r"(SYSCALL_DEFINE2\(newfstat,[^\)]*\)\s*\{[\s\S]*?error = cp_new_stat\(&stat, statbuf\);\n)(\s*return error;)",
        (
            r"\1\n"
            "#if defined(CONFIG_KSU) && !defined(CONFIG_KSU_KPROBES_KSUD)\n"
            "#pragma GCC diagnostic push\n"
            '#pragma GCC diagnostic ignored "-Wdeclaration-after-statement"\n'
            "\textern void ksu_handle_newfstat_ret(unsigned int *, struct stat __user **);\n"
            "\tksu_handle_newfstat_ret(&fd, &statbuf);\n"
            "#pragma GCC diagnostic pop\n"
            "#endif\n"
            r"\2"
        ),
        "newfstat ret hook (SYSCALL_DEFINE2 newfstat)",
    )

    # 1f. fs/stat.c: SYSCALL_DEFINE2(fstat64, ...) -> ksu_handle_fstat64_ret (32-bit compat)
    patch_file(
        "fs/stat.c",
        "ksu_handle_fstat64_ret(",
        r"(SYSCALL_DEFINE2\(fstat64,[^\)]*\)\s*\{[\s\S]*?error = cp_new_stat64\(&stat, statbuf\);\n)(\s*return error;)",
        (
            r"\1\n"
            "#if defined(CONFIG_KSU) && !defined(CONFIG_KSU_KPROBES_KSUD)\n"
            "#pragma GCC diagnostic push\n"
            '#pragma GCC diagnostic ignored "-Wdeclaration-after-statement"\n'
            "\textern void ksu_handle_fstat64_ret(unsigned long *, struct stat64 __user **);\n"
            "\tksu_handle_fstat64_ret(&fd, &statbuf);\n"
            "#pragma GCC diagnostic pop\n"
            "#endif\n"
            r"\2"
        ),
        "fstat64 ret hook (SYSCALL_DEFINE2 fstat64)",
    )

    # 1g. kernel/reboot.c: SYSCALL_DEFINE4(reboot, ...) -> ksu_handle_sys_reboot
    patch_file(
        "kernel/reboot.c",
        "ksu_handle_sys_reboot(",
        r"(SYSCALL_DEFINE4\(reboot,[\s\S]*?int ret = 0;\n)(\s*/\* We only trust the superuser)",
        (
            r"\1\n"
            "#if defined(CONFIG_KSU) && !defined(CONFIG_KSU_KPROBES_KSUD)\n"
            "\textern int ksu_handle_sys_reboot(int, int, unsigned int, void __user **);\n"
            "\tksu_handle_sys_reboot(magic1, magic2, cmd, &arg);\n"
            "#endif\n"
            r"\2"
        ),
        "sys_reboot hook (SYSCALL_DEFINE4 reboot)",
    )

    # 1h. security/selinux/ss/services.c: expose policy_rwlock for Linux 4.9
    patch_file(
        "security/selinux/ss/services.c",
        "\nDEFINE_RWLOCK(policy_rwlock);",
        r"^static DEFINE_RWLOCK\(policy_rwlock\);",
        "DEFINE_RWLOCK(policy_rwlock);",
        "expose policy_rwlock (remove static)",
    )

    # =========================================================================
    # 2. Issue #2: manual security hooks v2.1 (security/security.c)
    # =========================================================================

    # 2a. security_inode_rename
    patch_file(
        "security/security.c",
        "ksu_inode_rename(",
        r"(int security_inode_rename\([^\)]*\)\s*\{\n)",
        (
            r"\1"
            "#ifdef CONFIG_KSU\n"
            "\textern int ksu_inode_rename(struct inode *, struct dentry *, struct inode *, struct dentry *);\n"
            "\tksu_inode_rename(old_dir, old_dentry, new_dir, new_dentry);\n"
            "#endif\n"
        ),
        "security_inode_rename hook",
    )

    # 2b. security_inode_setxattr
    patch_file(
        "security/security.c",
        "ksu_hide_inode_setxattr(",
        r"(int security_inode_setxattr\([^\)]*\)\s*\{\n\s*int ret;\n)",
        (
            r"\1"
            "#ifdef CONFIG_KSU\n"
            "\textern int ksu_hide_inode_setxattr(struct dentry *, const char *, void *, size_t *, int *);\n"
            "\tint krc = ksu_hide_inode_setxattr(dentry, name, (void *)value, &size, &flags);\n"
            "\tif (!!krc)\n"
            "\t\treturn krc;\n"
            "#endif\n"
        ),
        "security_inode_setxattr hook",
    )

    # 2c. security_file_permission
    patch_file(
        "security/security.c",
        "ksu_file_permission(",
        r"(int security_file_permission\([^\)]*\)\s*\{\n\s*int ret;\n)",
        (
            r"\1"
            "#ifdef CONFIG_KSU\n"
            "\textern int ksu_file_permission(struct file *, int);\n"
            "\tksu_file_permission(file, mask);\n"
            "#endif\n"
        ),
        "security_file_permission hook",
    )

    # 2d. security_task_fix_setuid
    patch_file(
        "security/security.c",
        "ksu_task_fix_setuid(",
        r"(int security_task_fix_setuid\([^\)]*\)\s*\{\n)",
        (
            r"\1"
            "#ifdef CONFIG_KSU\n"
            "\textern int ksu_task_fix_setuid(struct cred *, const struct cred *, int);\n"
            "\tksu_task_fix_setuid(new, old, flags);\n"
            "#endif\n"
        ),
        "security_task_fix_setuid hook",
    )

    # 2e. security_setprocattr
    patch_file(
        "security/security.c",
        "ksu_hide_setprocattr(",
        r"(int security_setprocattr\([^\)]*\)\s*\{\n)",
        (
            r"\1"
            "#ifdef CONFIG_KSU\n"
            "\textern int ksu_hide_setprocattr(const char *, void *, size_t);\n"
            "\tksu_hide_setprocattr(name, value, size);\n"
            "#endif\n"
        ),
        "security_setprocattr hook",
    )

    # =========================================================================
    # 3. RexxSU Linux 4.9 Stability Fixes (Zygisk sepolicy deadlock + f_op)
    # =========================================================================

    # 3a. rules.c: move ksu_add_shit_to_list() out of pause_machine()
    rules_path = find_ksu_file("selinux/rules.c")
    patch_file(
        rules_path,
        "/* NGK: defer ksu_add_shit_to_list outside pause_machine */",
        (
            r"(static int handle_sepolicy_fn\(void \*data\)[\s\S]*?else \{\n\s*success_cmd_count\+\+;\n)"
            r"\s*ksu_add_shit_to_list\(header\.cmd, args\);\n"
            r"([\s\S]*?reset_avc_cache\(get_latest_granting_inc\(\)\);\n)(\s*return success_cmd_count;)"
        ),
        (
            r"\1"
            "\t\t\t/* NGK: defer ksu_add_shit_to_list outside pause_machine */\n"
            r"\2"
            "\t{\n"
            "\t\tstruct sepol_batch_cursor h_cursor = {\n"
            "\t\t\t.cur = payload,\n"
            "\t\t\t.end = payload + (size_t)data_len,\n"
            "\t\t};\n"
            "\t\twhile (h_cursor.cur < h_cursor.end) {\n"
            "\t\t\tstruct sepol_data h_hdr;\n"
            "\t\t\tconst char *h_args[KSU_SEPOLICY_MAX_ARGS] = { 0 };\n"
            "\t\t\tint h_argc;\n"
            "\t\t\tu32 h_idx;\n"
            "\n"
            "\t\t\tif (sepol_read_cmd_header(&h_cursor, &h_hdr) < 0)\n"
            "\t\t\t\tbreak;\n"
            "\t\t\th_argc = sepol_expected_argc(h_hdr.cmd);\n"
            "\t\t\tif (h_argc < 0 || h_argc > KSU_SEPOLICY_MAX_ARGS)\n"
            "\t\t\t\tbreak;\n"
            "\t\t\tfor (h_idx = 0; h_idx < (u32)h_argc; h_idx++) {\n"
            "\t\t\t\tif (sepol_read_string(&h_cursor, &h_args[h_idx]) < 0)\n"
            "\t\t\t\t\tbreak;\n"
            "\t\t\t}\n"
            "\t\t\tif (h_idx == (u32)h_argc)\n"
            "\t\t\t\tksu_add_shit_to_list(h_hdr.cmd, h_args);\n"
            "\t\t}\n"
            "\t}\n"
            r"\3"
        ),
        "defer ksu_add_shit_to_list outside pause_machine (fix 4.9 deadlock)",
    )

    # 3b. selinux_hide_arm64.c: disable live ARM64 branch patching on 4.9 ThinLTO -> use f_op hijack
    sh_arm64_path = find_ksu_file("feature/selinux_hide_arm64.c")
    patch_file(
        sh_arm64_path,
        "NGK: force f_op selinux_hide on 4.9",
        r"^#if defined\(CONFIG_ARM64\) && defined\(CONFIG_KALLSYMS\)",
        "#if 0 && defined(CONFIG_ARM64) && defined(CONFIG_KALLSYMS) /* NGK: force f_op selinux_hide on 4.9 */",
        "force selinuxfs f_op hijack in selinux_hide_arm64.c",
    )

    # 3c. selinux_hide.c: ensure fake_status sets version=1 and deny_unknown=1 on Linux 4.9
    sh_c_path = find_ksu_file("feature/selinux_hide.c")
    patch_file(
        sh_c_path,
        "fake_status->deny_unknown = 1;",
        r"(\tfake_status->enforcing = 1;\n)",
        "\tfake_status->version = 1;\n\tfake_status->enforcing = 1;\n\tfake_status->deny_unknown = 1;\n",
        "set fake_status version=1 & deny_unknown=1 in selinux_hide.c",
    )

    print("[DONE] Semua manual hooks & perbaikan Linux 4.9 RexxSU berhasil diterapkan.")


if __name__ == "__main__":
    main()
