# Wolfmoon3D

A 2.5D multi-floor DOS (`DOS/4GW`) dungeon crawler built on **Wolf4GW**, featuring an Open Watcom V2 C++/x86 Assembly raycaster, procedural dungeon generator (`w3d_gen`), and browser-based map & asset editor.

## Highlights

- **Multi-Level 2.5D Engine (`src/`)**: Vertical elevation `-192 .. +256`, sloped ramps/ceilings, bridges, trapdoors, bevels, curved fillets, quarter-columns, cylindrical pillars, groin/barrel/toroidal vaults, 3D point lights, cast & contact shadows, 3rd-person camera (`V`), and 3-mode automap (`M`) with 8-color pins.
- **High-Res Video Modes (`fx-exp`)**: Native 3D rendering in **Mode X `320×400`** (planar 4-plane page-flipped, optional `SC_MAPMASK` `2×1` doubled columns), **VESA `640×400` (`0x100`)**, and **VESA `640×480` (`0x101`)** (VBE 2.0 LFB via DPMI with automatic banked fallback) with `hres_buf[640×480]`, dynamic `draw_stride`, `cur_hr_par` aspect-corrected sprites/weapon/hero, and `2×2`/`1×2` scaled classic `320×200` HUD/status bar.
- **Cave Voxel Space (`fx-exp`)**: FastDoom `r_pdisp.c`-derived heightmap pipeline (`65%` clamp, `5%` trim, knee curve), 4-neighbor despeckle + 1-texel bevel-ridge clamp, `4×` upsampled `256×256` bilinear RGB color & 8.8 AO/top-light caches (`cave_rgb555_lut`), 24.8 sub-unit projection, screen-space adaptive depth LOD (`Norm`/`Good`/`Fine`/`Ultra`), off-screen slice skip, adjustable horizontal step (`CaveH:Auto/1x/2x/4x`), 8-frame Bayer pano stop dissolve, real 70 Hz end-to-end FPS counter, and reorganized `World` / `Lights` / `Cave Settings` submenus.
- **Optimized Renderer (`ray64-opt`)**: Adaptive sparse DDA with perspective wall merging, Pass 2 3D vault quads and object-space open specials, 64/16/8 plane mipmapping, **Column Doubling**, **Pano Reuse** (asymmetric tall buffer supporting vertical pitch + full per-column sprite occlusion for `col_socc`/`col_clip`/`col_topdoor`/`col_botdoor`), and `T` 5-state debug overlay.
- **Procedural Generator (`tools/dungeon_gen/`)**: Deterministic C89 generator (`w3d_gen`) supporting non-rectangular `.w3p` v2 prefabs, compound rooms, MST+loop graphs, 1-tile A* corridors, door-jamb validation, and `WMTEX.WL6` export.
- **Web Editor (`editor/`)**: Map editor (`wolfmoon_editor.html`) and Asset Studio (`asset_studio.html`) served via `editor/start_editor.sh` with live generator integration and WSL folder browser.

## Quick Commands

```bash
# Build engine (C++ & Assembly -> game/WOLF3D.EXE, game/WOLF3DA.EXE)
./build.sh && ./build_asm.sh

# Run in DOSBox (optional CLI flags: MODEX400, VESA400, VESA480, VIDDBL, CAVE/CAVEHI, CAVESM0..2, CAVED0..3, CAVEHA/CAVEH1/2/4)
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
