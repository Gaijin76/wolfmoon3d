# Wolfmoon3D

A 2.5D multi-floor DOS (`DOS/4GW`) dungeon crawler built on **Wolf4GW**, featuring an Open Watcom V2 C++/x86 Assembly raycaster, procedural dungeon generator (`w3d_gen`), and browser-based map & asset editor.

## Highlights

- **Multi-Level 2.5D Engine (`src/`)**: Vertical elevation `-192 .. +256`, sloped ramps/ceilings, bridges, trapdoors, bevels, curved fillets, quarter-columns, cylindrical pillars, groin/barrel/toroidal vaults, 3D point lights, cast & contact shadows, 3rd-person camera (`V`), and 3-mode automap (`M`) with 8-color pins.
- **Optimized Renderer (`ray64-opt`)**: Adaptive sparse DDA with perspective wall merging, Pass 2 3D vault quads and object-space open specials, 64/16/8 plane mipmapping, **Column Doubling**, **Pano Reuse** (asymmetric tall buffer supporting vertical pitch + full per-column sprite occlusion for `col_socc`/`col_clip`/`col_topdoor`/`col_botdoor`), `T` 5-state debug overlay, and uncapped `rdtsc` FPS counter.
- **Procedural Generator (`tools/dungeon_gen/`)**: Deterministic C89 generator (`w3d_gen`) supporting non-rectangular `.w3p` v2 prefabs, compound rooms, MST+loop graphs, 1-tile A* corridors, door-jamb validation, and `WMTEX.WL6` export.
- **Web Editor (`editor/`)**: Map editor (`wolfmoon_editor.html`) and Asset Studio (`asset_studio.html`) served via `editor/start_editor.sh` with live generator integration and WSL folder browser.

## Quick Commands

```bash
# Build engine (C++ & Assembly -> game/WOLF3D.EXE, game/WOLF3DA.EXE)
./build.sh && ./build_asm.sh

# Run in DOSBox
./run.sh

# Launch Map & Asset Editor server (http://localhost:8765/wolfmoon_editor.html)
cd editor && ./start_editor.sh

# Build & test procedural dungeon generator
make -C tools/dungeon_gen test
```

## Documentation

- [`CONTESTO_WOLFMOON3D.md`](CONTESTO_WOLFMOON3D.md) — Architecture, repo layout, status & roadmap
- [`SPECIFICA_CELLE_E_MAPPE.md`](SPECIFICA_CELLE_E_MAPPE.md) — `.WL6` / `WMTEX.WL6` / `specialcell_t` technical specification
- [`generatore.md`](generatore.md) — Procedural generator rules & backlog

> **Note:** Copyrighted `.WL6`/`.SOD` game data and third-party extracted archives are excluded via `.gitignore`.
