#!/usr/bin/env bash
set -euo pipefail

BAKASU_REF="${1:-main}"

# 1. Apply verified BakaSU manual hooks, SELinux static symbol exports, and defconfig flags
if ! grep -q -F "ksu_handle_execveat" fs/exec.c; then
    echo "[+] Applying bakasu-ngk-4.3.1.patch..."
    git apply bakasu-ngk-4.3.1.patch
    echo "[+] Patch applied cleanly."
else
    echo "[=] BakaSU manual hooks already applied, skipping patch."
fi

# 2. Clone BakaSU (Baka-SU/BakaSU), create drivers/kernelsu symlink, and wire Kconfig/Makefile
echo "[+] Running official BakaSU setup.sh (ref: ${BAKASU_REF})..."
curl -LSs "https://raw.githubusercontent.com/Baka-SU/BakaSU/main/kernel/setup.sh" | bash -s "${BAKASU_REF}"

echo "[+] BakaSU integration complete! Ready to build with nogravity_defconfig or nogravity-dipper_defconfig."
