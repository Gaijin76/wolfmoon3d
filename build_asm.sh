#!/usr/bin/env bash
set -e

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC_DIR="$PROJECT_DIR/src"
OUT_DIR="$PROJECT_DIR/game"

export WATCOM="/opt/watcom"
export PATH="$WATCOM/binl64:$WATCOM/binl:$PATH"
export INCLUDE="$WATCOM/h"
export EDPATH="$WATCOM/eddat"
export WIPFC="$WATCOM/wipfc"

echo "=== Compilazione Wolfmoon3D ASM (WOLF3DA.EXE -> game/WOLF3DA.EXE) ==="
cd "$SRC_DIR"
wmake -h -f Makefile.asm

cp -v "$SRC_DIR/WOLF3DA.EXE" "$OUT_DIR/WOLF3DA.EXE"

if [ ! -f "$OUT_DIR/WOLF3D.EXE" ]; then
    cp -v "$SRC_DIR/WOLF3DA.EXE" "$OUT_DIR/WOLF3D.EXE"
fi

if [ ! -f "$OUT_DIR/DOS4GW.EXE" ]; then
    cp -v "$SRC_DIR/DOS4GW.EXE" "$OUT_DIR/DOS4GW.EXE"
fi

echo "=== Build ASM completata: $OUT_DIR/WOLF3DA.EXE ==="
