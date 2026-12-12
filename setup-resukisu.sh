#!/usr/bin/env bash
set -euo pipefail

# 1. Apply verified ReSukiSU manual hooks, SELinux static symbol exports, and defconfig flags
if ! grep -q -F "ksu_handle_execveat" fs/exec.c; then
    echo "[+] Applying resukisu-ngk-4.3.1.patch..."
    git apply resukisu-ngk-4.3.1.patch
    echo "[+] Patch applied cleanly."
else
    echo "[=] ReSukiSU manual hooks already applied, skipping patch."
fi

# 2. Clone user's ReSukiSU fork directly (avoid upstream redirect to BakaSU)
if [ ! -d "KernelSU" ]; then
    echo "[+] Cloning https://github.com/Shiki-ghub/ReSukiSU.git into KernelSU..."
    git clone https://github.com/Shiki-ghub/ReSukiSU.git KernelSU
fi

# 3. Create drivers/kernelsu symlink and wire Makefile & Kconfig
ln -sf "../KernelSU/kernel" "drivers/kernelsu"
grep -q "kernelsu" drivers/Makefile || printf "\nobj-\$(CONFIG_KSU) += kernelsu/\n" >> drivers/Makefile
grep -q 'source "drivers/kernelsu/Kconfig"' drivers/Kconfig || sed -i '/endmenu/i\source "drivers/kernelsu/Kconfig"' drivers/Kconfig

echo "[+] ReSukiSU (Shiki-ghub/ReSukiSU) integration complete!"
