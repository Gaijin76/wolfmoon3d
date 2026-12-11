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
  - Fix recenti: `DrawArchVault` ora usa `corr_side_tex`; `HitVertWall` / `HitHorizWall` applicano `ResolveSideWallTex` anche sui muri laterali alle porte marcati con bit `0x40` quando guardati dall'esterno della porta (`!is_door_jamb`).
- `WL_ACT1.CPP`, `WL_ACT2.CPP`, `WL_STATE.CPP`, `WL_AGENT.CPP`, `WL_PLAY.CPP` — Porte (`CELL_DOOR_TOP`, `CELL_DOOR_SPLIT`, `CELL_DOOR_SWING`, `CELL_DOOR_REVOLVE`, `CELL_DOOR_PIVOT`, anche non apribili/trappole), fisica rampe (`CalcGroundZ`, `ClipMove`, `TH_SLOPE_CEIL`), teletrasporti, 3ª persona (`V`).
  - Fix recente: aggiunto `case en_dog:` in `SpawnStand` (`WL_ACT2.CPP`) per evitare che i cani in attesa sovrascrivano `newobj` della guardia precedente.
- `Makefile`, `Makefile.asm` — Build C++ pura (`WOLF3D.EXE`) e ibrida ASM (`WOLF3DA.EXE`), con dipendenza `$(OBJS): wl_def.h`.

### 2.2 Generatore Procedurale (`tools/dungeon_gen/`)
- Compilabile con `make -C tools/dungeon_gen` -> binario **`w3d_gen`** (`gcc -std=c89 -O2 -Wall -Wextra`).
- Sorgenti: `main.c`, `generator.c`, `pathfinder.c`, `prefab.c`, `wolf_export.c`, `include/map_ir.h`, config `data/dungeon_block.cfg`.
- Funzionalità correnti:
  - Posizionamento prefab `.w3p` (`start`, `mid`, `exit`), stanze rettangolari con separazione >= 2 muri, grafo MST+loop, corridoi A* 1-tile (`>= 25%`, zero `2x2`), fusione aree `<= 37` e porte `<= 64` con archi/portici, regole swing/legno, stendardi, lampadari `3x3`, stanze `2x2` single-source.
  - Protezione stipiti porte (`breaks_existing_door_jamb`, `door_jambs_intact`, check bloccante `bad_door_jambs` in `wolf_validate_level`): zero "porte nel vuoto".
  - Seed 100% deterministico: `w3d_gen` supporta `--random`, `--seed N`, stampa `seed=0x...` per ogni livello e rispetta eventuali `seed = ...` fissati per singolo `[LEVEL_XX]` (`[pinned]`).

### 2.3 Editor Web & Runtime (`editor/`, `game/`, `game_gen_test/`)
- `editor/` — [wolfmoon_editor.html](file:///home/gaijin/wolf4gw/wolfmoon3d/editor/wolfmoon_editor.html), [asset_studio.html](file:///home/gaijin/wolf4gw/wolfmoon3d/editor/asset_studio.html), [editor_server.py](file:///home/gaijin/wolf4gw/wolfmoon3d/editor/editor_server.py), [start_editor.sh](file:///home/gaijin/wolf4gw/wolfmoon3d/editor/start_editor.sh), cartella asset `custom_assets/`.
- `game/` — Runtime DOSBox (`W:\`): eseguibili `WOLF3D.EXE` e `WOLF3DA.EXE` aggiornati; **nota**: conserva ancora la mappa precedente delle 01:35 insieme ai save `SAVEGAM0..2.WL6`.
- `game_gen_test/` — Contiene gli eseguibili aggiornati + i 5 livelli appena rigenerati con `w3d_gen` (pronti da copiare in `game/`).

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
- Fix runtime `en_dog`, `corr_side_tex` (volte + slarghi + lati porte `0x40`), `CELL_PILLAR` a 8 vicini e rimozione "porte nel vuoto" nel generatore.
- Aggiunto supporto `--random` / `--seed` / seed per livello `[pinned]` in `w3d_gen`.
- Creato [`generatore.md`](file:///home/gaijin/wolf4gw/wolfmoon3d/generatore.md) e inizializzato il repo Git `wolfmoon3d/` (`d5def4e`) + commit `src/` (`d367a9b`).

**Prossimo blocco di lavoro (dettagli in [`generatore.md`](file:///home/gaijin/wolf4gw/wolfmoon3d/generatore.md)):**
1. **Regole Vicoli Ciechi** in `generator.c` + supporto motore: 15% passaggio segreto verso stanza adiacente, 15% cadavere/scheletro che si rialza a `<= 2` celle, 15% bauli/librerie con loot ricercabile, 15% Mimic, ~40% decorazioni/debris.
2. **Stanze composte e Prefab non rettangolari:** stanze sovrapposte (a L / croce) e prefab con maschera non rettangolare aggiornabili per ruolo/loot/mostri.
3. **Gameplay Dungeon Crawler (Party, Classi, Trappole & Sbarre):** porte a sbarre trasparenti / non apribili, trappole a lance su celle pavimento adiacenti e meccaniche di individuazione/disarmo per classe (in attesa dell'`.md` delle classi dall'utente).
