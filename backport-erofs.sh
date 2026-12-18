#!/usr/bin/env bash
set -euo pipefail

MIRU_OWNER="${MIRU_OWNER:-meuira}"
MIRU_NAME="${MIRU_NAME:-xiaomi_sdm845_miru_kernel}"
MIRU_REPO="https://github.com/${MIRU_OWNER}/${MIRU_NAME}.git"
MIRU_COMMIT="82b01dd814cbd05518d67d58a25580cece39f655"
TMP_DIR="$(mktemp -d)"

cleanup() {
  rm -rf "$TMP_DIR"
}
trap cleanup EXIT

echo "=== [1/4] Fetching EROFS + LZ4 4.9 backport (${MIRU_COMMIT}) ==="
git -C "$TMP_DIR" init -q
git -C "$TMP_DIR" remote add miru "$MIRU_REPO"
git -C "$TMP_DIR" fetch --depth=1 miru "$MIRU_COMMIT"
git -C "$TMP_DIR" checkout -q FETCH_HEAD

echo "=== [2/4] Copying fs/erofs, trace header, and modern lib/lz4 ==="
rm -rf fs/erofs
cp -a "$TMP_DIR/fs/erofs" fs/erofs
cp -f "$TMP_DIR/include/trace/events/erofs.h" include/trace/events/erofs.h

# Update LZ4 ke API baru (wajib untuk CONFIG_EROFS_FS_ZIP) + caller terkait
cp -f "$TMP_DIR/include/linux/lz4.h" include/linux/lz4.h
cp -f "$TMP_DIR/lib/lz4/Makefile" lib/lz4/Makefile
cp -f "$TMP_DIR/lib/lz4/lz4_compress.c" lib/lz4/lz4_compress.c
cp -f "$TMP_DIR/lib/lz4/lz4_decompress.c" lib/lz4/lz4_decompress.c
cp -f "$TMP_DIR/lib/lz4/lz4defs.h" lib/lz4/lz4defs.h
cp -f "$TMP_DIR/lib/lz4/lz4hc_compress.c" lib/lz4/lz4hc_compress.c
cp -f "$TMP_DIR/lib/decompress_unlz4.c" lib/decompress_unlz4.c
cp -f "$TMP_DIR/crypto/lz4.c" crypto/lz4.c
cp -f "$TMP_DIR/crypto/lz4hc.c" crypto/lz4hc.c

echo "=== [3/4] Wiring fs/Kconfig and fs/Makefile ==="
python3 - <<'EOF'
# 1. Daftarkan source "fs/erofs/Kconfig" di fs/Kconfig
with open("fs/Kconfig", "r", encoding="utf-8") as f:
    kconfig = f.read()

if 'fs/erofs/Kconfig' not in kconfig:
    anchor = 'source "fs/squashfs/Kconfig"'
    if anchor in kconfig:
        kconfig = kconfig.replace(anchor, anchor + '\nsource "fs/erofs/Kconfig"', 1)
    else:
        kconfig = kconfig.rstrip() + '\nsource "fs/erofs/Kconfig"\n'
    with open("fs/Kconfig", "w", encoding="utf-8") as f:
        f.write(kconfig)
    print("[PATCHED] Added fs/erofs/Kconfig to fs/Kconfig")
else:
    print("[OK] fs/Kconfig already references fs/erofs/Kconfig")

# 2. Daftarkan obj-$(CONFIG_EROFS_FS) += erofs/ di fs/Makefile
with open("fs/Makefile", "r", encoding="utf-8") as f:
    makefile = f.read()

if 'CONFIG_EROFS_FS' not in makefile:
    makefile = makefile.rstrip() + '\nobj-$(CONFIG_EROFS_FS)\t\t+= erofs/\n'
    with open("fs/Makefile", "w", encoding="utf-8") as f:
        f.write(makefile)
    print("[PATCHED] Added CONFIG_EROFS_FS to fs/Makefile")
else:
    print("[OK] fs/Makefile already references CONFIG_EROFS_FS")
EOF

echo "=== [4/4] Verifying EROFS + readaround + LZ4 symbols ==="
grep -rn "readaround" fs/erofs/
grep -n "LZ4_decompress_safe_partial" include/linux/lz4.h lib/lz4/lz4_decompress.c
