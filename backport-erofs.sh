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

echo "=== [1/5] Fetching EROFS + LZ4 4.9 backport (${MIRU_COMMIT}) ==="
git -C "$TMP_DIR" init -q
git -C "$TMP_DIR" remote add miru "$MIRU_REPO"
git -C "$TMP_DIR" fetch --depth=1 miru "$MIRU_COMMIT"
git -C "$TMP_DIR" checkout -q FETCH_HEAD

echo "=== [2/5] Copying fs/erofs, trace header, and modern lib/lz4 ==="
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

echo "=== [3/5] Backporting smp_cond_load_relaxed & atomic_cond_read_relaxed ==="
python3 - <<'EOF'
# 1. include/asm-generic/barrier.h: tambah smp_cond_load_relaxed()
barrier_path = "include/asm-generic/barrier.h"
with open(barrier_path, "r", encoding="utf-8") as f:
    barrier_h = f.read()

if "smp_cond_load_relaxed" not in barrier_h:
    anchor = "#ifndef smp_cond_load_acquire"
    if anchor not in barrier_h:
        raise SystemExit(f"[ERROR] Anchor '{anchor}' tidak ditemukan di {barrier_path}")

    relaxed_macro = (
        "#ifndef smp_cond_load_relaxed\n"
        "#define smp_cond_load_relaxed(ptr, cond_expr) ({\t\t\\\n"
        "\ttypeof(ptr) __PTR = (ptr);\t\t\t\t\\\n"
        "\ttypeof(*ptr) VAL;\t\t\t\t\t\\\n"
        "\tfor (;;) {\t\t\t\t\t\t\\\n"
        "\t\tVAL = READ_ONCE(*__PTR);\t\t\t\\\n"
        "\t\tif (cond_expr)\t\t\t\t\t\\\n"
        "\t\t\tbreak;\t\t\t\t\t\\\n"
        "\t\tcpu_relax();\t\t\t\t\t\\\n"
        "\t}\t\t\t\t\t\t\t\\\n"
        "\tVAL;\t\t\t\t\t\t\t\\\n"
        "})\n"
        "#endif\n\n"
    )
    barrier_h = barrier_h.replace(anchor, relaxed_macro + anchor, 1)
    with open(barrier_path, "w", encoding="utf-8") as f:
        f.write(barrier_h)
    print(f"[PATCHED] Added smp_cond_load_relaxed to {barrier_path}")
else:
    print(f"[OK] smp_cond_load_relaxed already exists in {barrier_path}")

# 2. include/linux/atomic.h: tambah atomic_cond_read_relaxed() & atomic64_cond_read_relaxed()
atomic_path = "include/linux/atomic.h"
with open(atomic_path, "r", encoding="utf-8") as f:
    atomic_h = f.read()

changed_atomic = False
if "atomic_cond_read_relaxed" not in atomic_h:
    anchor32 = "#define atomic_cond_read_acquire(v, c)"
    if anchor32 not in atomic_h:
        raise SystemExit(f"[ERROR] Anchor '{anchor32}' tidak ditemukan di {atomic_path}")
    atomic_h = atomic_h.replace(
        anchor32,
        "#define atomic_cond_read_relaxed(v, c)\tsmp_cond_load_relaxed(&(v)->counter, (c))\n" + anchor32,
        1,
    )
    changed_atomic = True

if "atomic64_cond_read_relaxed" not in atomic_h:
    anchor64 = "#define atomic64_cond_read_acquire(v, c)"
    if anchor64 not in atomic_h:
        raise SystemExit(f"[ERROR] Anchor '{anchor64}' tidak ditemukan di {atomic_path}")
    atomic_h = atomic_h.replace(
        anchor64,
        "#define atomic64_cond_read_relaxed(v, c)\tsmp_cond_load_relaxed(&(v)->counter, (c))\n" + anchor64,
        1,
    )
    changed_atomic = True

if changed_atomic:
    with open(atomic_path, "w", encoding="utf-8") as f:
        f.write(atomic_h)
    print(f"[PATCHED] Added atomic_cond_read_relaxed and atomic64_cond_read_relaxed to {atomic_path}")
else:
    print(f"[OK] atomic_cond_read_relaxed and atomic64_cond_read_relaxed already exist in {atomic_path}")

# 3. include/asm-generic/atomic-long.h: tambah atomic_long_cond_read_relaxed()
atomic_long_path = "include/asm-generic/atomic-long.h"
with open(atomic_long_path, "r", encoding="utf-8") as f:
    atomic_long_h = f.read()

if "atomic_long_cond_read_relaxed" not in atomic_long_h:
    anchor_long = "#define atomic_long_cond_read_acquire(v, c)"
    if anchor_long not in atomic_long_h:
        raise SystemExit(f"[ERROR] Anchor '{anchor_long}' tidak ditemukan di {atomic_long_path}")
    atomic_long_h = atomic_long_h.replace(
        anchor_long,
        "#define atomic_long_cond_read_relaxed(v, c) \\\n"
        "\tATOMIC_LONG_PFX(_cond_read_relaxed)((ATOMIC_LONG_PFX(_t) *)(v), (c))\n" + anchor_long,
        1,
    )
    with open(atomic_long_path, "w", encoding="utf-8") as f:
        f.write(atomic_long_h)
    print(f"[PATCHED] Added atomic_long_cond_read_relaxed to {atomic_long_path}")
else:
    print(f"[OK] atomic_long_cond_read_relaxed already exists in {atomic_long_path}")
EOF

echo "=== [4/5] Wiring fs/Kconfig and fs/Makefile ==="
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

echo "=== [5/5] Verifying EROFS + readaround + LZ4 + atomic_cond_read_relaxed ==="
grep -rn "readaround" fs/erofs/
grep -n "LZ4_decompress_safe_partial" include/linux/lz4.h lib/lz4/lz4_decompress.c
grep -n "cond_read_relaxed\|smp_cond_load_relaxed" \
  include/asm-generic/barrier.h \
  include/linux/atomic.h \
  include/asm-generic/atomic-long.h
