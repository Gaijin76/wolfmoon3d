# Contesto Progetto: Wolfmoon3D (Dungeon Crawler 2.5D)

**Wolfmoon3D** è il fork dungeon crawler di **Wolf4GW** (`DOS/4GW`, Open Watcom C++98 + Assembly x86 32-bit `WL_DRAW_A.ASM`), sviluppato lasciando intatta la release base `Wolf4GW 0.9 beta` in `/home/gaijin/wolf4gw/src` e `/home/gaijin/wolf4gw/wolfdc`.

> **Ripresa dopo `/clear` — Leggere subito questi file:**
> 1. `CONTESTO_WOLFMOON3D.md` (questo file: stato generale, repo, comandi, dove siamo).
> 2. `generatore.md` (regole già implementate del generatore procedurale + backlog attivo).
> 3. `SPECIFICA_CELLE_E_MAPPE.md` (specifica tecnica `.WL6` / `WMTEX.WL6` / `Plane 0..2` / `oid 260..511`).

---

## 1. Stato Attuale dei Repository Git

Il progetto usa **due repository Git locali separati**:
1. **`/home/gaijin/wolf4gw/wolfmoon3d/src`** (branch **`wolfmoon3d`** e **`fx-exp`** allineati, remote **`gaijin`** -> `Gaijin76/wolfmoon3d-src`):
   - Contiene i sorgenti C++/ASM del motore 2.5D e i `Makefile` / `Makefile.asm`.
   - Gli header lowercase/symlink `H/` e i `.OBJ`/`.EXE`/`.map` non vanno committati (si aggiungono esplicitamente i file modificati; **non pushare mai su `origin`** `Zombieskittles/Wolf4GW.git`).
2. **`/home/gaijin/wolf4gw/wolfmoon3d`** (branch **`main`** e **`fx-exp`** allineati, remote **`origin`** -> `Gaijin76/wolfmoon3d`):
   - Versiona generatore procedurale (`tools/dungeon_gen/`), editor (`editor/`), tool Python, `tools/prefabs/`, `tools/packs/`, script (`build.sh`, `build_asm.sh`, `run.sh`, `dosbox.conf`), `README.md` e documentazione `.md`.
   - Il file `.gitignore` esclude `/src/` (gestito dal proprio repo), `game/`, `game_gen_test/`, `*.WL6`, `*.EXE`, `*.OBJ`, `*.o`, archivi/dump `Ambermoon.net-*` / `ambermoon_assets/`, `tools/dungeon_gen/w3d_gen` e `tools/dungeon_gen/out_test/`.

---

## 2. Architettura e Stato dei Componenti (`/home/gaijin/wolf4gw/wolfmoon3d`)

### 2.1 Motore (`src/` -> `game/WOLF3D.EXE` & `game/WOLF3DA.EXE`)
- `wl_def.h`, `WL_GAME.CPP` — Geometrie `specialcell_t` (`oid 260..511`), tag 16-bit su `Plane 1` (`0x8000` + `floor_code`/`ceil_code`/`oid`), `Plane 2` (`floor_tex`, `ceil_tex`, `sp_hcode`), sidecar **`WMTEX.WL6`** (`WMTX` + `WMX2`).
  - **Volte a crociera (`CELL_GROIN_VAULT`, `oid 262`)**: rilevate anche automaticamente agli incroci a `+` e `T` dei corridoi da 1 tile (con chiusura corretta del lato murato sui raccordi a `T`).
  - **Colonne cilindriche (`CELL_PILLAR`, `oid 373` o auto)**: rilevamento automatico solo quando **tutte e 8 le celle del contorno `3x3`** sono aperte e complanari; solleva a `128` (`CELL_NORMAL`) i quadranti aperti intorno alla colonna e ripulisce eventuali raccordi bassi isolati (`CELL_FULL90` / `TH_ARCH_CUTOUT`).
  - **Coerenza muri corridoi (`corr_side_tex`)**: calcola on-the-fly una texture uniforme solo per le tratte di corridoio generate tra porte (`IsAutoCorridorCellForTex` + `IsInOpen2x2Quad`), includendo slarghi/curve 1-tile e preservando i muri delle stanze `>= 2x2` e le mappe custom da editor.
- `WL_DRAW.CPP`, `WL_DRAW_A.ASM` — Raycaster e renderer 2.5D completo (quote `-192..+256`, volte/slate, archi, nicchie, raccordi concavi/convessi, smussi `CELL_DIAG45` / `CELL_BEVEL90` / `CELL_BEVEL50` / `CELL_BEVEL_CURVE`, ponti, botole, floor-sprite, luci puntiformi 3D con LOS, ombre 3D + ombre di contatto, mode `T` debug).
  - Fix/ottimizzazioni recenti: `DrawArchVault` usa `corr_side_tex`; `HitVertWall`/`HitHorizWall` applicano `ResolveSideWallTex` sui muri ai lati delle porte (`!is_door_jamb`); precalcolate LUT trigonometriche per colonna (`BuildRayAngleLUTs`) al posto di `sin/cos` per-frame; sostituiti i `floor()` x87 con `FastRoundDouble`/`FastFloorDouble`; caching per-livello di `DrawTexturedFloor()` (`Draw_InvalidateLevelCache`); salto di `VGAClearScreen()` in 3D quando `opt_floors` è attivo; menu `Volta/Slate` a 3 stati (`WL_MENU.CPP`); fix raccordo Volta/Slate al soffitto in `DrawRoomVault`/`DrawVaultSpanEx` (`d_ceil = 26` per Volta / `32` per Slate, `z_fp` centrato, `mode = 1`, `z_tex` lineare fino a `cur_ceilz - 3` per evitare fasce scure su bordi `0-1`); **culling per-frame di luci/ombre** (`BuildFrameShadows`, `UpdateFrameVisEffects`, AABB pre-check su span e `DrawWallSliceRaw` su `spotvis`/`areabyplayer`/raggio locale).

### 2.1.1 Regola Architetturale Critica per Prestazioni (DOS / 200k cicli)
> **MAI eseguire calcoli per-frame su tutto il livello a prescindere**, né su tutti gli attori/oggetti/luci/ombre dell'intera mappa, a meno che non servano per precalcolare tabelle statiche al caricamento del livello o casi ottimali/necessari:
> - Valutare **sempre volta per volta** cosa vale la pena includere nel path caldo in base a visibilità effettiva (`spotvis`, `areabyplayer`), raggio locale della camera, bounding box dello span e presenza reale nella vista corrente.
> - Se un effetto (es. `opt_lights` o `opt_shadows`) non ha sorgenti/ombre nel frustum/area attiva corrente, il costo per corridoi e stanze vuote deve tendere a zero (come ad opzione disattivata).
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
- `dosbox.conf` / `run.sh` — Ottimizzati per WSLg (`output=openglnb`, `windowresolution=640x400` 2x nearest-neighbor hardware, `cputype=pentium_slow`, `cycles=fixed 300000`, `priority=highest,normal`, `scaler=none`, `vblank_mode=0`). `editor_server.py` dà precedenza a `wolf3da.exe`.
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

**Appena completato (branch `fx-exp`):**
- **Risoluzioni Alte Native & Colonne Raddoppiate (`id_vl.h`, `ID_VL.CPP`, `wl_def.h`, `WL_DRAW.CPP`, `WL_DRAW_A.ASM`, `ID_US_1.CPP`, `WL_MENU.CPP`):**
  - **Stride dinamico `extern "C" unsigned draw_stride`:** `MAXVIEWWIDTH = 640`, `MAXSCANLINES = 480`; sostituiti tutti i 79 stride `320` in `WL_DRAW.CPP` e i 10 in `WL_DRAW_A.ASM` (preservando `ZF` in `@@dw_norm`).
  - **Buffer 3D dedicato `hres_buf[640 * 480]` (300 KB BSS):** UI, menu, intermission, automap HUD e status bar restano invariati sul `vram_backbuf` `320×200` (zero modifiche ai restanti 25 file). Status bar inferiore scalata a 80 righe (`1×2` Mode X, `2×2` VESA).
  - **Modalità video (`opt_vid_mode`, `opt_vid_dbl`, cambio live da menu):**
    - `Mode 13h 320×200` (default): `320×160` lineare su `0xA0000`.
    - `MODEX400` (**Mode X `320×400`** planare 4 piani, CRTC `MaxScanLine = 0`, double-buffer con page-flip `0x0000`/`0x8000`): `320×320` nativo (`hr_par = 2`) oppure **`160×320` (`VIDDBL`)** con `SC_MAPMASK = 0x03`/`0x0C` (2 pixel per scrittura bus, `hr_par = 4`).
    - `VESA400` (**VBE `0x100` `640×400`** LFB via DPMI `INT 31h AX=0800h` + fallback banked `AX=4F05h`, info mode via buffer real-mode `AX=0100h`/`0300h`): `640×320` nativo (`hr_par = 1`) oppure **`320×320` (`VIDDBL`)** a colonne raddoppiate `2×1` word write (`hr_par = 2`).
    - `VESA480` (**VBE `0x101` `640×480`** LFB + fallback banked): `640×400` nativo (`hr_par = 1`) oppure **`320×400` (`VIDDBL`)** `2×1` (`hr_par = 2`).
  - **Proporzioni esatte sprite/arma/eroe (`cur_hr_par`):** `ScaleShape()` e `SimpleScaleShape()` calcolano `pixwidth = (pixheight + (cur_hr_par >> 1)) / cur_hr_par` (min `1`) e `actx = xcenter - (pixwidth >> 1)` mantenendo proporzioni 1:1 in tutte le modalità (anche `MODEX400` e `VIDDBL`).
  - `opt_pano` e `automap_mode == 2` vengono bypassati automaticamente quando `hr_active` è attivo.
- **Cave Voxel Space ad Alta Qualità (`fx-exp`, `WL_DRAW.CPP`, `ID_US_1.CPP`, `WL_MENU.CPP`):**
  - **Pipeline altezze da FastDoom (`r_pdisp.c`/`r_disp.c`):** `lum2reach` (`DISP_LUM_CLAMP = 65%`, `0..15`), `Disp_TexBase` (scarta 5% scuri/chiari), curva a ginocchio (`4*k` fino a `8`, poi `32 + 2*(k-8)` su `0..46`), scala naturale `0..46 → 0..255` senza re-stretch, ampiezza `amp_lo = 5` (`Cave:Low`), `amp_hi = 10` (`Cave:High`, cap pavimento `<= 28`, soffitto `<= cz - fz - 16`).
  - **Despeckle 4-vicini + clamp creste chiare da 1 texel (attivo anche con `CaveSm:Off` e sia su `Low` sia su `High`):** `cur > n0 && cur > n1 → max(n0, n1)` su U e V (abbatte spike isolati e bordi illuminati accanto alle fughe scure riportandoli al corpo della piastrella, senza blur né gamma) + riempimento micro-buchi (`cur < n_min`).
  - **Cache texture 4× (`256×256`, `CAVE_TEX_SLOTS = 12` ≈ 1.5 MB BSS):** `cave_tex_col` (RGB bilineare centrato sul texel `(u << 8) - 384L` + passata `[1,2,1] >> 2` su `High`, nearest su `Off`) rimappata via `cave_rgb555_lut[32768]`; `cave_tex_sh` (AO simmetrica + top-light zenitale calcolati in **8.8 fixed-point `sh64_fp`**, upsamplati bilineari a `256×256` e arrotondati solo alla fine); `CaveSampleTexHBi()` centrato `-512L` (`-0.5` texel).
  - **Smoothing (`opt_cave_smooth`, `CAVESM0`/`1`/`2`):** blur separabile `[1,2,1] >> 2` con wrap (`Off = 0`, `Soft = 3`, `High = 6` passate).
  - **Precisione sub-unità 24.8 (`hf_fp8`/`hc_fp8`)** e bilineare esteso fino a `CAVE_FADE_D9` (`640`, 5 tile) per `viewwidth >= 400 || opt_cave_depth >= 1`.
  - **LOD adattivo in spazio schermo (`opt_cave_depth`, `CAVED0..3`):** `dy_vis * dd9 <= target_px * d9` (soli shift e confronti interi, sensibile a distanza e angolo `horiz_y`), con target `Norm = 4px`, `Good = 3px`, `Fine = 2px`, `Ultra = 1px` (`dd9` in `1..16`, `1..8` su `Ultra`), più **off-screen guard** che salta tutte le fette sotto `y_floor_lim` / sopra `y_ceil_lim` avanzando di `max(4, dd9)`.
    - Fette medie per colonna (0.12–7.0 tile vs `440` native `64/tile`): `320×200` `103/121/171/277`, `320×400` e `640×400` `140/186/252/358`, `640×480` `142/199/256/358`.
  - **Risoluzione orizzontale voxel regolabile (`opt_cave_hres`, `CAVEHA`/`CAVEH1`/`CAVEH2`/`CAVEH4`):** `Auto` (`2×` a `>= 480w`, `1×` sotto), `1×`, `2×`, `4×` con controlli su occlusori/clip/porte/`wallheight` e sottrazione span da `DrawTexturedFloor()`.
  - **Ottimizzazioni hot-loop `RenderCaveVoxelPass()`:** calcolo lazy di `yc_lo/yc_hi` e `CalcFogShadeLevel(wh)`, fast-skip `has_any_clip`, guardia completa su `x+1` in `do_pair`, fast path `span == 1` in `CaveWriteColSpan()`.
- **Dissolvenza Pano, Contatore FPS Reale & Menu Riorganizzato (`WL_DRAW.CPP`, `WL_MENU.CPP`):**
  - **Dissolvenza Bayer 4×4 su 8 frame allo stop rotazione con Pano:** dopo `10` tic di attesa riusa `pano_tall_buf` (`old_buf` + `new_buf`, 0 RAM extra) per sfumare il cambio di luce tra pano e frame pieno, chiamando `PanoRestoreOccRange()` per preservare l'occlusione sprite.
  - **Contatore FPS/ms reale end-to-end:** misurato su finestra `TimeCount` (PIT 70 Hz, ogni `35` tic = `0.5s`), include `VL_Present*`, `PlayLoop`, AI, input e jitter DOSBox (rimossi `rdtsc` e calcoli FPU).
  - **Menu Grafica pulito (`step = 13` ovunque):** `Change View`, `Vid`, `VidDbl`, `3rd Person`, `Column Doubling`, `Pano Reuse` + 3 sottomenu dedicati: **`World`** (`Edge Control`, `Arc`, `Floors`, `Multifloors`, `FloorHigh`, `Volta/Slate`), **`Lights`** (`Fog`, `Room Light`, `Lights`, `Shadows`, `SoftShd`), **`Cave Settings`** (`Cave`, `CaveSm`, `CaveD`, `CaveH`).
- **Ottimizzazioni `ray64-opt` (`WL_DRAW.CPP`, `WL_MENU.CPP`, `WL_PLAY.CPP`, `ID_US_1.CPP`, `id_vl.h`, `wl_def.h`):**
  - **Column Doubling (`opt_half_cols`, `HALF`/`NOHALF`, menu `Graphics`)**: raddoppio colonne esteso a pareti piane, corridoi, bevel/fillet/quarter-col e zone illuminate, con `ProcessSparseInterval` misto (mergeable/non-mergeable).
  - **Pano Reuse (`opt_pano`, `PANO`/`NOPANO`, menu `Graphics`)**: buffer lineare alto `PANO_H = 248` (`MAXSCANLINES = 248`) con **layout asimmetrico** (`PanoCalcTallLayout`, `pano_horiz_override`) che segue `horiz_y` anche guardando in su/giù, centratura simmetrica mezzo pixel (`src_fp0 = src_half_h ± (step_fp >> 1)`), camera nodale quando `cam_blend == 0`, e **salvataggio/scaling/ripristino completo delle occlusioni per colonna** (`col_socc`, `col_clip`, `col_topdoor_*`, `col_botdoor_*`) + aggiornamento basis camera nel ramo idle affinché sprite delle colonne in cortile e lampadari restino sempre correttamente nascosti da muri, colonne, archi e porte.
  - **Debug `T` a 5 stati & Timer `rdtsc`**: ciclo `NoTex face` -> `NoTex avg` -> `HALF` (`0x2C`) -> `PANO` (`0x6C`) -> `Normal`; contatore FPS/ms `rdtsc` non cappato (calibrato su `TimeCount`, fallback `TimeCount` con `NOFPU`).
  - **Volte originali preservate**: `ElbowRadialTex`/`DrawElbowVault` ripristinati all'orientamento texture originale con `ComputeRadialFilletAt` analitico, e rimossa la LUT `vault_lut_u` a 32 segmenti in `DrawArchVault`.
- **Rifinitura Sparse Raycaster Pass 1/Pass 2, Occlusione Capitelli, Volte & Tappi Pass 2 (`fx-exp`, `WL_DRAW.CPP`):**
  - **Transizioni `TH_SKY` & step history:** aggiunto `next_sky` in `sr_step_t` e `start_ceil_sky` in `sr_probe_t`; supporto `kind == 6` (`TH_SKY -> TH_SKY` con cambio `ceilz`), `MAX_SR_STEPS` portato a `8`, esclusione `TH_SKY` pulita in `DrawArchVault()`, replay di `CELL_SLOPE`/`CELL_STAIR*` sotto `TH_SKY` (senza `TH_SLOPE_CEIL`), e supporto `plat_bevel` (`drop_fc = 0x100 | corner` + `Bevel90ExitTest()` in `ApplyFloorTransition()` e `RasterizeMergedWallSpan()`).
  - **Celle aperte in Pass 2 & tappi superiori (`P2_DrawTopCapCol`):** aggiunta `P2_DrawTopCapCol()` (speculare a `P2_DrawBridgeUndersideCol()`, LUT `eq_floor_lit`/`eq_floor_dark`, check completo `col_topdoor`/`col_botdoor`/`col_clip`/`col_socc` e tag `SR_PX_P2_FULL`) con supporto multi-sottoforma (fino a 4 hit) e `inside == true` per forme basse `CELL_QUARTERCOL`/`CELL_OPEN_PILLAR`/`CELL_QUARTERBOX`/`CELL_SMALLBOX`/`CELL_CONCAVE32` appoggiate a terra (`eb <= fz && !TH2_HANGING`). `P2_ShouldSkipInPass1()` salta ora sempre in Pass 1 quelle 5 forme (anche saltando o dalla torre con `cur_viewz > eff_top`) e gestisce `is_vq` per i `CELL_QUARTERCOL` voltati. `DrawArchVault()` esce pulito su qualunque `IsOpenSpecialCell(sp)` priva di `TH_ARCH_CUTOUT | TH_SLOPE_CEIL`.
  - **Occlusione capitelli & `VR:HLF`:** sostituito `col_ceil_enter_wh` (rimossa variabile inutilizzata) con la profondità di uscita `wallh`/`wh_s` in `PushColSolidOcc()` su `CheckHeightTransitionVert`/`Horiz` e `SR_ReplayStep` (`kind == 2`), eliminando il taglio piatto del fondo capitello davanti ai cilindri `CELL_OPEN_PILLAR`. Aggiunto epsilon `+ 2` in `P2_CalcVisSegs()`, `PushColSolidOcc()` in `ProjectAndDrawVaultQuad()`/`DrawGroinVault()`/`DrawArchVault()`, copia di `col_clip`/`col_socc` su `CopyHalfColFromPrev()` e `do_pair`.
  - **Pass 2 pilastri piatti, archi finestra & raccordo volte:** interpolazione per-colonna `step_try = 4 -> 2` su facce piatte/oblique in `RenderPass2OpenSpecials()`; scansione all'indietro di `step_did_ceil` su stesso bordo in `SR_ReplayVaultGroup()`; ripristinato `<=` in `IsTallArchNeighborFrom()`; abilitati gli angoli convessi `nw_sol`/`ne_sol`/`sw_sol`/`se_sol` in `BuildVaultTileCache()` verso archi flush (`ceilz == ref_cz - 32`, non `CELL_WALL_NICHE`); escluso `vault_arch_cache[tx][ty] != 0` da `EnsurePass2VaultCatalog()`.
  - **Pulizia:** rimossa la diagnostica temporanea `D:`/`A` (`SR_MarkDirty`, `sr_dirty_*`, `sr_mid_*`) dalla barra alta di `MAPPA PIXEL (ESATTI)`.
  - **Ottimizzazioni applicate (`fx-exp`, testato >= 20–25 FPS nelle aree più complesse):**
    - `P2_DrawBridgeUndersideCol()` / `P2_DrawTopCapCol()`: **0 divisioni per pixel** tramite LUT `inv_dy_lut[MAXSCANLINES]` (`t = c0 + c1 * inv_dy_lut[dy]`), accumulatore fisso `dy_eq_fp` (`step_eq = (32L << 16) / dz`), pre-filtro fuori ciclo di `col_clip`/`col_socc` (con `wh` in `double` precalcolato e skip di `wh_y` se assenti) e guardia `dy >= MAXSCANLINES`.
    - `EnsurePass2SpecCatalog()`: imposta direttamente `p2_skip_cell[tx][ty] = 1` per le 5 forme a terra (`CELL_QUARTERCOL`, `CELL_OPEN_PILLAR`, `CELL_QUARTERBOX`, `CELL_SMALLBOX`, `CELL_CONCAVE32` con `eb <= fz && !TH2_HANGING`) e per i `CELL_QUARTERCOL` voltati (`is_vq`), riducendo `P2_ShouldSkipInPass1()` a un singolo load di byte.
    - `RenderPass2OpenSpecials()`: `max_iter = 1` quando `CELL_OPEN_PILLAR` o `qmask` a singolo bit (evita fino a 3 `QuarterShapeRayTest()` extra) + skip di `wh_exit`/`P2_DrawTopCapCol()` quando `y_cap_f < horiz_y` o `y_cap_b >= viewheight`.
    - `RasterizeMergedWallSpan()`: hoist di `k_yx = rdy_r / rdx_r` e `k_xy = rdx_r / rdy_r` fuori dal ciclo `for (si = ...)`.
  - **Consolidamento Pass 2 (`CalcHeightFast`, parità `T` volte, *sopra* passerelle `CELL_BRIDGE`):**
    - `CalcHeightFast(ox, oy)` via `wh_lut` (sostituisce il secondo `CalcHeight()` per `wh_exit` in `RenderPass2OpenSpecials()` e `P2_RenderBridgeCell()`).
    - `ProjectAndDrawVaultQuad()`: tag `SR_PX_P2_SPAN` (blu) sotto `sr_slow_capturing` sia su `opt_notex` sia sul path texturizzato, per parità pixel-esatta in `MAPPA PIXEL (ESATTI)`.
    - `CELL_BRIDGE` in Pass 2 anche sopra (`cur_viewz > eff_top`): `P2_ShouldSkipInPass1()` restituisce `opt_high_ceil` per `v == 2`; `P2_RenderBridgeCell()` salva `p2_br_socc[x]` prima di pali/colonna, disegna il piano superiore con `P2_DrawTopCapCol(..., max_socc)` (preservando il bordo anteriore `y_top_f - 1` e gli sprite sopra la passerella tramite `PushColSolidOcc(x, wh_exit, ...)`) e gestisce anche `inside == true`.
    - Merge fast-forward di `fx-exp` su `wolfmoon3d` (`src/`) e `main` (repo principale), pushati su `Gaijin76`.
- **Pipeline 2.5D Ottimizzata (5 Step da `Dungeon` + Tuning DOS/Pentium in `WL_DRAW.CPP`, `WL_DRAW_A.ASM`, `ID_VL.CPP`, `Makefile*`):**
  1. **Reverse Projection per sprite e nemici (`DrawScaleds`):** visibilità basata su `vis_area` (espansione BFS di `areabyplayer` su passaggi aperti/finestre `vis_area_adj` senza toccare l'IA) + frustum + occlusione `wallheight[x0..x1]` (zero popping anche con raycasting sparso, fissati anche `visptr->wx`/`wy` per le luci su nemici ed eroe).
  2. **Pass 2 Object-Space per celle speciali aperte full-height (`EnsurePass2SpecCatalog` / `RenderPass2OpenSpecials`):** sposta `CELL_OPEN_PILLAR`, `CELL_QUARTERBOX`, `CELL_SMALLBOX`, `CELL_QUARTERCOL`, `CELL_CONCAVE32` fuori dal loop DDA in Pass 2 front-to-back clippata su `wallheight`/`col_clip`/`col_socc` con controllo `vis_area` e invalidazione `p2_spec_cache_map`.
  3. **Volte 3D Archetipiche in Pass 2 (`EnsurePass2VaultCatalog` / `RenderPass2VaultQuads`):** accorpa pareti contigue (fino a 8 celle) in quad 3D proiettati (`2` strip per `Slate`, `4` strisce trapezie con miter a 45° e mappatura uniforme a passo d'arco `{ 0, 9, 16, 24, 31 }` per `Volta`) con proiezione calibrata su `pixelangle[]` (`d_cx = viewwidth/2`, `d_scale` da `focallength + MINDIST`), sub-texel `63.998 - coord`, back-face/frustum culling, raccordo `col_prev_p2_vault` + `col_socc` su `CELL_QUARTERCOL`/bevel e rasterizzazione diretta tramite `_AsmDrawVaultSpan`.
  4. **Adaptive 3-Ray Wall Merging (`AsmRefresh` / `TraceAndRenderColumn` / `RasterizeMergedWallSpan`):** passata grossolana `SR_COARSE_DIVS=24` con merge a zero raggi extra su triple piane contigue, verifica esatta delle celle muro intermedie, guardia `sr_ray_dirty`/`col_br_cnt` su passerelle/celle speciali/scale e sub-span prospettici a 8 colonne.
  5. **Mipmapping `64/16/8` per pavimenti e soffitti lontani (`_AsmDrawPlaneRowMip16`, `_AsmDrawPlaneRowMip8`, `GetOrBuildPlaneMip`):** mipmap box-filtrate RGB444 (`256 B` e `64 B`) cache-friendly per L1 486/Pentium.
  - **Fix stabilità & cuciture 2.5D:** `EmitDeferredBridgeCeil` + `RenderFloatBoxOccluderEx` (`ceil_occ_wh`, `MAX_COL_SOCC=16`, arrotondamento `+128L` su `y_bot_f`/`y_bot_b`, estensione 1 px sommità pali sotto passerella); `BoxCoversUpwindSeam` + `BoxRayTestWH` + sovrapposizione assiale `16` unità su `CELL_PANEL` e collisione camera 3a persona `WallRefresh` in marcia avanti; occlusione faccia inferiore soffitti ribassati con profondità di uscita `wallh`/`wh_s` (rimossa la vecchia `col_ceil_enter_wh`); `pad_lo/pad_hi` (`384L`/`128L`) contro fessure tra volte Pass 2; reset `col_br_cnt` a fine `AsmRefresh` e avvio `RenderPass2OpenSpecials` contro bande orizzontali residue sulle colonne; `DrawArchVault` su `CELL_QUARTERCOL` con clamp `y_ceil_q`.
  - Flag release `-ot -oi -ol -or -s -5r` (`-oe -fp5` su `WL_DRAW`, `-od` su `ID_IN`/`ID_SD`), present VGA solo-viewport (`VL_PresentView`/`VL_PresentRect`), pre-clipping `col_socc` e pairing Pentium in `_AsmDrawWallFast`.
- **Colonne Sprite a 3 Parti, Z-Buffer & Mirroring Luce Fissa (`WL_DRAW.CPP`):** rimosso il vecchio mirroring verticale `double_tall`/`sprite_flip_v`; le colonne sprite usano ora 3 fasce pulite (capitello top `0..11` al soffitto, fusto centrale `20..32` ripetuto senza cuciture, base `52..63` al pavimento) tramite `DecodeSpriteColumn64`/`EmitTallColumnSlice`/`ScaleTallColumnShape`. Risolti i glitch di Z-buffer (`wallheight[pixx]=0` a inizio colonna, `wallheight` nei break sull'orizzonte e split front/back di `RenderShortWallSliceWithTopCap`). Mirroring orizzontale `sprite_flip_x` guidato da vettori luce mondo precalcolati (`EnsureStatLightVecs`/`ShouldFlipStaticObj`) con direzione fissa (luna nei cortili `TH_SKY` e luce di riferimento in interno) senza flip durante la rotazione della camera.
- **Batching Volte Corridoi 1-Tile & Fix Prestazioni (`WL_DRAW.CPP`):** aggiunta cache per-livello `EnsureVaultTileCache` e accorpamento `FlushCorrVaultRun` (fino a 4 celle corridoio omogenee `0x03`/`0x0C` in un'unica `DrawRoomVault` con flat-middle skip e texel-cap shift); ombre multi-luce accorpate al baricentro; esclusione dell'illuminazione sotto passerella e fix rendering discese/porticati.
- **Automappa a 3 modalità (`M`), Geometria Unificata, Bollini & Pin (`WL_MAP.CPP`, `WL_DRAW.CPP`):** unificata la geometria 2D completa tra Mode 2 (sovraimpressione rossa) e Mode 3 (Full-View Doom), aggiunti colori scuri per davanzali/elementi sotto-sopra livello, bollini in Mode 3 per sprite bloccanti (`custom_pos & 4`), e fix dell'esplorazione muovendosi direttamente in Mode 3; Pin a 8 colori + sidecar `SAVEPIN<N>.TXT`/`SAVEEXP<N>.BIN`.
- **Editor `Genera Mappe` + `Cartella WSL...` + Fix DOSBox / Porte a battente:** menu in-editor per generare batch con `w3d_gen`, salvare/comporre singole mappe preferite (`tools/saved_maps/*.json`), navigare direttamente cartelle WSL (`/api/wsl_browse`, `/api/wsl_select`), fix porte a cardine sui corridoi (`WL_GAME.CPP` / `generator.c`) e tuning `dosbox.conf` (`openglnb`, `windowresolution=640x400`, `cycles=fixed 100000`).
- **Stanze Composte & Prefab Non Rettangolari:** in `generator.c` e `wolfmoon_editor.html`.

**Prossimo blocco di lavoro (dettagli in [`generatore.md`](file:///home/gaijin/wolf4gw/wolfmoon3d/generatore.md)):**
1. **Regole Vicoli Ciechi** in `generator.c` + supporto motore: 15% passaggio segreto verso stanza adiacente, 15% cadavere/scheletro che si rialza a `<= 2` celle, 15% bauli/librerie con loot ricercabile, 15% Mimic, ~40% decorazioni/debris.
2. **Gruppi di Texture Pseudo-Random per Corridoi/Livelli Generati:** associare a ogni texture parete base un gruppo di varianti compatibili (quadri, stendardi, muschio, feritoie/grate per l'acqua in basso) scelte in modo pseudo-casuale deterministico al caricamento livello/rendering (`InitTileHeights` / `ResolveSideWallTex`), mantenendo uniforme il materiale superiore della volta così da preservare il corridor vault batching.
3. **Gameplay Dungeon Crawler (Party, Classi, Trappole & Sbarre):** porte a sbarre trasparenti / non apribili, trappole a lance su celle pavimento adiacenti e meccaniche di individuazione/disarmo per classe (in attesa dell'`.md` delle classi dall'utente).
4. **Nota ottimizzazione lasciata invariata:** `(z_diff * wh) / 256L` → `>> 8` ha rischio medio-piccolo di off-by-1 sui negativi e beneficio minimo (Watcom `-ot -5r` genera già shift + correzione segno); rivalutare solo se emerge in profiling.
