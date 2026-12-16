# Contesto Progetto: Wolfmoon3D (Dungeon Crawler 2.5D)

**Wolfmoon3D** è il fork dungeon crawler di **Wolf4GW** (`DOS/4GW`, Open Watcom C++98 + Assembly x86 32-bit `WL_DRAW_A.ASM`), sviluppato lasciando intatta la release base `Wolf4GW 0.9 beta` in `/home/gaijin/wolf4gw/src` e `/home/gaijin/wolf4gw/wolfdc`.

> **Ripresa dopo `/clear` — Leggere subito questi file:**
> 1. `CONTESTO_WOLFMOON3D.md` (questo file: stato generale, repo, comandi, dove siamo).
> 2. `generatore.md` (regole già implementate del generatore procedurale + backlog attivo).
> 3. `SPECIFICA_CELLE_E_MAPPE.md` (specifica tecnica `.WL6` / `WMTEX.WL6` / `Plane 0..2` / `oid 260..511`).

---

## 1. Stato Attuale dei Repository Git

Il progetto usa **due repository Git locali separati**:
1. **`/home/gaijin/wolf4gw/wolfmoon3d/src`** (branch **`wolfmoon3d`**, ultimo commit `d367a9b`):
   - Contiene i sorgenti C++/ASM del motore 2.5D e i `Makefile` / `Makefile.asm`.
   - Gli header lowercase/symlink `H/` e i `.OBJ`/`.EXE`/`.map` non vanno committati (si aggiungono esplicitamente i file modificati come nei commit `6dded58` e `d367a9b`).
2. **`/home/gaijin/wolf4gw/wolfmoon3d`** (branch **`main`**, ultimo commit `d5def4e`):
   - Versiona generatore procedurale (`tools/dungeon_gen/`), editor (`editor/`), tool Python, `tools/prefabs/`, `tools/packs/`, script (`build.sh`, `build_asm.sh`, `run.sh`, `dosbox.conf`) e documentazione `.md`.
   - Il file `.gitignore` esclude `/src/` (gestito dal proprio repo), `game/`, `game_gen_test/`, `*.WL6`, `*.EXE`, `*.OBJ`, `*.o`, archivi/dump `Ambermoon.net-*` / `ambermoon_assets/`, `tools/dungeon_gen/w3d_gen` e `tools/dungeon_gen/out_test/`.

---

## 2. Architettura e Stato dei Componenti (`/home/gaijin/wolf4gw/wolfmoon3d`)

### 2.1 Motore (`src/` -> `game/WOLF3D.EXE` & `game/WOLF3DA.EXE`)
- `wl_def.h`, `WL_GAME.CPP` — Geometrie `specialcell_t` (`oid 260..511`), tag 16-bit su `Plane 1` (`0x8000` + `floor_code`/`ceil_code`/`oid`), `Plane 2` (`floor_tex`, `ceil_tex`, `sp_hcode`), sidecar **`WMTEX.WL6`** (`WMTX` + `WMX2`).
  - **Volte a crociera (`CELL_GROIN_VAULT`, `oid 262`)**: rilevate anche automaticamente agli incroci a `+` e `T` dei corridoi da 1 tile (con chiusura corretta del lato murato sui raccordi a `T`).
  - **Colonne cilindriche (`CELL_PILLAR`, `oid 373` o auto)**: rilevamento automatico solo quando **tutte e 8 le celle del contorno `3x3`** sono aperte e complanari; solleva a `128` (`CELL_NORMAL`) i quadranti aperti intorno alla colonna e ripulisce eventuali raccordi bassi isolati (`CELL_FULL90` / `TH_ARCH_CUTOUT`).
  - **Coerenza muri corridoi (`corr_side_tex`)**: calcola on-the-fly una texture uniforme solo per le tratte di corridoio generate tra porte (`IsAutoCorridorCellForTex` + `IsInOpen2x2Quad`), includendo slarghi/curve 1-tile e preservando i muri delle stanze `>= 2x2` e le mappe custom da editor.
- `WL_DRAW.CPP`, `WL_DRAW_A.ASM` — Raycaster e renderer 2.5D completo (quote `-192..+256`, volte/slate, archi, nicchie, raccordi concavi/convessi, smussi `CELL_DIAG45` / `CELL_BEVEL90` / `CELL_BEVEL50` / `CELL_BEVEL_CURVE`, ponti, botole, floor-sprite, luci puntiformi 3D con LOS, ombre 3D + ombre di contatto, mode `T` debug).
  - Fix/ottimizzazioni recenti: `DrawArchVault` usa `corr_side_tex`; `HitVertWall`/`HitHorizWall` applicano `ResolveSideWallTex` sui muri ai lati delle porte (`!is_door_jamb`); precalcolate LUT trigonometriche per colonna (`BuildRayAngleLUTs`) al posto di `sin/cos` per-frame; sostituiti i `floor()` x87 con `FastRoundDouble`/`FastFloorDouble`; caching per-livello di `DrawTexturedFloor()` (`Draw_InvalidateLevelCache` evita scansioni `64x64` multiple a ogni frame); salto di `VGAClearScreen()` in 3D quando `opt_floors` è attivo; step adattivi `DrawRoomVault` alleggeriti tra 1 e 4 tile; registrazione automatica di **luci puntiformi (`RegisterCompiledPointLight`)** su lampadari/lampade in `WL_GAME.CPP` + export `ExtLightRec` da `generator.c`.
- `WL_ACT1.CPP`, `WL_ACT2.CPP`, `WL_STATE.CPP`, `WL_AGENT.CPP`, `WL_PLAY.CPP`, `WL_MAP.CPP` — Porte (`CELL_DOOR_TOP`, `CELL_DOOR_SPLIT`, `CELL_DOOR_SWING`, `CELL_DOOR_REVOLVE`, `CELL_DOOR_PIVOT`), fisica rampe (`CalcGroundZ`, `ClipMove`, `TH_SLOPE_CEIL`), teletrasporti, 3ª persona (`V`), e **Automappa a 3 modalità (`M`)**:
  - `1`: Mini-mappa HUD Blake Stone nello slot arma (`61x30`) con porte gialle (senza chiave) / viola in toni distinti (con chiave) e segreti scoperti in nero.
  - `2`: Sovraimpressione rossa Duke Nukem centrata sul giocatore (solo zoom).
  - `3`: Full-View stile Doom su sfondo neutro, zoom centrato sul giocatore (`+`/`-`), pan/rotazione/fit, rendering 3D saltato per FPS massimi, forme 2D semplificate (`DIAG45`, colonne, scale, botole, smussi), porte gialle/viola, passaggi segreti neri dopo scoperta, e **Pin stile Google Maps a 8 colori** con editor note in-game (`NOTA PIN`) salvati nei file sidecar esterni **`SAVEPIN<N>.TXT`** + **`SAVEEXP<N>.BIN`** (bitmask PackBits RLE multi-livello esplorate + segreti).
  - Fix recenti: aggiunto `case en_dog:` in `SpawnStand`; corretto `IsSwingOpenSideSafe` in `WL_GAME.CPP` + `generator.c` e segni `open_x`/`open_y` affinché le porte a cardine (`CELL_DOOR_SWING`) aprano solo dentro stanze con clearance `2x2` e mai verso corridoi `1`-tile.
- `Makefile`, `Makefile.asm` — Build C++ pura (`WOLF3D.EXE`) e ibrida ASM (`WOLF3DA.EXE`), con dipendenza `$(OBJS): wl_def.h`.

### 2.2 Generatore Procedurale (`tools/dungeon_gen/`)
- Compilabile con `make -C tools/dungeon_gen` -> binario **`w3d_gen`** (`gcc -std=c89 -O2 -Wall -Wextra`).
- Sorgenti: `main.c`, `generator.c`, `pathfinder.c`, `prefab.c`, `wolf_export.c`, `include/map_ir.h`, config `data/dungeon_block.cfg`.
- Funzionalità correnti:
  - Posizionamento prefab `.w3p` v2 non rettangolari (`start`, `mid`, `exit`, `boss`, `prefab_extra`), stanze rettangolari + composte sovrapposte (L/T/croce) con separazione >= 2 muri, grafo MST+loop, corridoi A* 1-tile (`>= 25%`, zero `2x2`), fusione aree `<= 37` e porte `<= 64` con archi/portici, regole swing/legno, stendardi, lampadari `3x3`, stanze `2x2` single-source.
  - Multi-socket prefab con priorità `required`, chiusura automatica porte opzionali non collegate, fallback chiave per `ROLE KEY` e protezione bordi `DIAG45`/prefab in `pathfinder.c`.
  - Protezione stipiti porte (`breaks_existing_door_jamb`, `door_jambs_intact`, check bloccante `bad_door_jambs` in `wolf_validate_level`): zero "porte nel vuoto".
  - Seed 100% deterministico: `w3d_gen` supporta `--random`, `--seed N`, stampa `seed=0x...` per ogni livello e rispetta eventuali `seed = ...` fissati per singolo `[LEVEL_XX]` (`[pinned]`).

### 2.3 Editor Web & Runtime (`editor/`, `game/`, `game_gen_test/`)
- `editor/` — [wolfmoon_editor.html](file:///home/gaijin/wolf4gw/wolfmoon3d/editor/wolfmoon_editor.html), [asset_studio.html](file:///home/gaijin/wolf4gw/wolfmoon3d/editor/asset_studio.html), [editor_server.py](file:///home/gaijin/wolf4gw/wolfmoon3d/editor/editor_server.py), [start_editor.sh](file:///home/gaijin/wolf4gw/wolfmoon3d/editor/start_editor.sh), cartella asset `custom_assets/`, raccolta mappe salvate a parte `tools/saved_maps/*.json`.
  - Aggiunto menu **`Genera Mappe`** (rigenerazione procedurale con `w3d_gen` casuale o da seed, anteprima 2D dei livelli, applicazione al singolo slot o a tutto il set, salvataggio/caricamento mappe preferite in `tools/saved_maps/*.json`) e pulsante **`Cartella WSL...`** per sfogliare e aprire qualsiasi cartella dati su WSL senza passare dal file picker Windows di Chrome.
- `dosbox.conf` / `run.sh` — Ottimizzati per WSLg (`output=openglnb`, `windowresolution=960x600`, `scaler=none`, `cycles=max 95%`, `vblank_mode=0`) per mantenere il clock emulato sincronizzato 1:1 col tempo reale.
- `game/` & `game_gen_test/` — Runtime DOSBox (`W:\`): eseguibili `WOLF3D.EXE` e `WOLF3DA.EXE` aggiornati e allineati.

---

## 3. Comandi Principali (da `/home/gaijin/wolf4gw/wolfmoon3d`)

- **Compilazione motore (C++ + Assembly -> aggiorna `game/`):**
  ```bash
  ./build.sh && ./build_asm.sh
  ```
- **Avvio gioco in DOSBox:**
  ```bash
  ./run.sh
  ```
- **Avvio Editor Web:**
  ```bash
  ./editor/start_editor.sh
  ```
- **Compilare e rigenerare mappe (`out_test/`):**
  ```bash
  make -C tools/dungeon_gen test
  # oppure con seed casuale (mantenendo i [pinned] in dungeon_block.cfg):
  cd tools/dungeon_gen && ./w3d_gen --cfg data/dungeon_block.cfg --prefab-dir .. --out out_test --random
  ```
- **Applicare le mappe rigenerate a `game/` (poi avviare `New Game`):**
  ```bash
  cp tools/dungeon_gen/out_test/{MAPHEAD,GAMEMAPS,WMTEX}.WL6 game/
  ```

---

## 4. Dove Siamo e Prossime Fasi

**Appena completato:**
- **Automappa a 3 modalità (`M`), Pin Google Maps & Sidecar esterni (`SAVEPIN<N>.TXT`, `SAVEEXP<N>.BIN`):** HUD Blake Stone (`1`), Overlay rosso Duke Nukem (`2`), Full-View Doom (`3`) con zoom centrato sul giocatore, colori porte gialle/viola (2 toni chiave) e passaggi segreti neri a scoperta avvenuta.
- **Editor `Genera Mappe` + `Cartella WSL...` + Fix DOSBox / Porte a battente:** menu in-editor per generare batch con `w3d_gen`, salvare/comporre singole mappe preferite (`tools/saved_maps/*.json`), navigare direttamente cartelle WSL (`/api/wsl_browse`, `/api/wsl_select`), fix porte a cardine sui corridoi (`WL_GAME.CPP` / `generator.c`) e tuning `dosbox.conf` (`openglnb`, `cycles=max 95%`).
- **Stanze Composte & Prefab Non Rettangolari:** in `generator.c` e `wolfmoon_editor.html`.

**Prossimo blocco di lavoro (dettagli in [`generatore.md`](file:///home/gaijin/wolf4gw/wolfmoon3d/generatore.md)):**
1. **Regole Vicoli Ciechi** in `generator.c` + supporto motore: 15% passaggio segreto verso stanza adiacente, 15% cadavere/scheletro che si rialza a `<= 2` celle, 15% bauli/librerie con loot ricercabile, 15% Mimic, ~40% decorazioni/debris.
2. **Gameplay Dungeon Crawler (Party, Classi, Trappole & Sbarre):** porte a sbarre trasparenti / non apribili, trappole a lance su celle pavimento adiacenti e meccaniche di individuazione/disarmo per classe (in attesa dell'`.md` delle classi dall'utente).
