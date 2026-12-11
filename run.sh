#!/usr/bin/env bash
set -e

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [[ "$1" == "--build" || "$1" == "-b" ]]; then
    "$PROJECT_DIR/build_asm.sh"
fi

if [ ! -f "$PROJECT_DIR/game/WOLF3DA.EXE" ]; then
    "$PROJECT_DIR/build_asm.sh"
fi

cd "$PROJECT_DIR"
dosbox -conf "$PROJECT_DIR/dosbox.conf"
