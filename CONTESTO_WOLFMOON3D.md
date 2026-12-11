# Contesto Progetto: Wolfmoon3D (Dungeon Crawler 2.5D)

**Wolfmoon3D** è il fork dungeon crawler di **Wolf4GW** (`DOS/4GW`, Open Watcom C++98 + Assembly x86 32-bit `WL_DRAW_A.ASM`), sviluppato lasciando intatta la release base `Wolf4GW 0.9 beta` in `/home/gaijin/wolf4gw/src` e `/home/gaijin/wolf4gw/wolfdc`.

---

## 1. Stato Attuale e Architettura (`/home/gaijin/wolf4gw/wolfmoon3d`)

- `src/` — Codice sorgente del motore (repository Git locale su branch `wolfmoon3d`):
  - `wl_def.h`, `WL_GAME.CPP` — Sistema completo di celle speciali `specialcell_t` (`oid 260..511`), decodifica tag 16-bit su `Plane 1` (`0x8000` + `floor_code`/`ceil_code`/`oid`), codifica opzionale su `Plane 2` (texture pavimento/soffitto + `sp_hcode`), byte alto su `Plane 0` (`bridge_posts` / maschere angoli `260`/`261` / destinazione teleport / sprite su pannelli e floor-sprite), caricamento sidecar **`WMTEX.WL6`** (`WMTX` per riser/wall texture per cella + **`WMX2 v2`** per luci puntiformi e sprite statici sub-griglia anche su bordi e incroci).
  - `WL_AGENT.CPP`, `WL_PLAY.CPP` — Fisica verticale multi-livello (`player->z`, `player->vz`, salto `J`/`E` con gravità), `CalcGroundZ()` e `ClipMove()` con sub-stepping (`<= 12u` per step) + gestione headroom `TH_SLOPE_CEIL` (salita/discesa fluida su rampe e scale a qualunque framerate/tic), collisioni dedicate per `CELL_BEVEL_CURVE`, `CELL_CONCAVE32`, `CELL_DIAG45`, `CELL_BEVEL50`, ponti/passerelle attraversabili sopra e sotto con piloni `bridge_posts`, botole, teletrasporti (`CheckPlayerTeleport`), porte girevoli/a perno, look verticale (`PgUp`/`PgDn`/`Home`, `M`) e telecamera 3ª persona dinamica (`V`).
  - `WL_DRAW.CPP`, `WL_DRAW_A.ASM` — Raycaster e renderer 2.5D completo per piani a quote multiple (`-192..+256`), volte a botte e slate, archi e nicchie murarie (`CELL_WALL_NICHE`), raccordi concavi/convessi (`CELL_FILL90`, `CELL_FULL90`, `CELL_FILL180`, `CELL_QUARTERCOL`, `CELL_CONCAVE32`), tagli/smussi muro (`CELL_DIAG45`, `CELL_BEVEL90`, `CELL_BEVEL50`, `CELL_BEVEL_CURVE`), blocchi/pilastri (`CELL_OPEN_PILLAR`, `CELL_QUARTERBOX`, `CELL_SMALLBOX`, `CELL_PANEL`), ponti (`CELL_BRIDGE`), botole (`CELL_TRAPDOOR`), floor-sprite (`CELL_FLOOR_SPRITE`), cielo parallattico notturno (`TH_SKY`), luci puntiformi sferiche 3D con LOS su tutte le geometrie, ombre 3D proiettate + ombre di contatto, debug mode `T` (`opt_notex`).
  - `WL_ACT1.CPP`, `WL_STATE.CPP` — Porte `CELL_DOOR_TOP`, `CELL_DOOR_SPLIT`, `CELL_DOOR_SWING`, `CELL_DOOR_REVOLVE`, `CELL_DOOR_PIVOT`, botole animate, sprite custom sub-griglia (`SpawnStaticAt`, `SpawnExtSprites`) con rotazione fissa opzionale e supporto verticale (`z_mode`).
  - `WL_MENU.CPP` — Menu *Graphics* aggiornato con toggle indipendenti: `Edge Control`, `Fog`, `Room Light`, `Floors`, `Multifloors`, `Volta`, `Slate`, `3rd Person`, **`Shadows`**, **`Lights`**.
  - `Makefile`, `Makefile.asm` — Build C++ pura (`WOLF3D.EXE`) e ibrida Assembly (`WOLF3DA.EXE` -> `game/WOLF3DA.EXE`).
- `editor/` — **Editor Grafico Web 2D/Isometrico**:
  - [wolfmoon_editor.html](file:///home/gaijin/wolf4gw/wolfmoon3d/editor/wolfmoon_editor.html), [editor_server.py](file:///home/gaijin/wolf4gw/wolfmoon3d/editor/editor_server.py), [start_editor.sh](file:///home/gaijin/wolf4gw/wolfmoon3d/editor/start_editor.sh).
  - Griglia `64×64`, anteprima cella isometrica Top/Front/Side, palette entità & preset geometria (`260..511`), selezione multi-angolo (`NW/NE/SW/SE`) per smussi e raccordi, posizionamento sub-griglia su bordi/incroci per luci e sprite `WMX2`, import/export diretto di `MAPHEAD.WL6`, `GAMEMAPS.WL6` e `WMTEX.WL6`.
- `tools/` — [gen_wolfmoon_map.py](file:///home/gaijin/wolf4gw/wolfmoon3d/tools/gen_wolfmoon_map.py) (generatore procedurale mappa base).
- `game/` — Runtime montato in DOSBox come `W:\` (`WOLF3D.EXE`, `WOLF3DA.EXE`, `DOS4GW.EXE`, `.WL6`, `GAMEMAPS.WL6`, `MAPHEAD.WL6`, `WMTEX.WL6`).
- `SPECIFICA_CELLE_E_MAPPE.md` — Specifica tecnica completa aggiornata di tutti i piani (`.WL6` + `WMTEX.WL6` + `WMX2`), tag `0x8000`, `oid 260..511`, luci, ombre e geometrie speciali.

---

## 2. Comandi Principali (da `/home/gaijin/wolf4gw/wolfmoon3d`)

- **Compilazione doppia (C++ + Assembly):**
  ```bash
  ./build.sh && ./build_asm.sh
  ```
- **Avvio gioco in DOSBox:**
  ```bash
  ./run.sh
  ```
- **Avvio Editor Web (porta locale):**
  ```bash
  ./editor/start_editor.sh
  ```

---

## 3. Prossime Fasi del Progetto

1. **Test completo in DOSBox** della mappa attuale (luci, ombre, rampa NE verso passerella e nuovi raccordi `260`/`261`) prima dei nuovi livelli/stanze.
2. **Generatore Dungeon & Moduli Stanza / Boss** — Assemblaggio procedurale tipo dungeon crawler con chiavi/interruttori, porte boss e teletrasporti verso il villaggio hub.
3. **Sistema Party & Classi** — 2 personaggi switchabili con AI del compagno, abilità attive e progressione RPG.
