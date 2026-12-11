# Specifica Celle, Tag Plane 0/1/2 ed Estensioni Mappa — Wolfmoon3D

Questo documento è il riferimento completo delle estensioni di formato mappa, geometrie 2.5D, luci, ombre e fisica implementate in **Wolfmoon3D** (`src/` + `editor/`).

---

## 1. Formato File Mappa (`.WL6` + Sidecar `WMTEX.WL6`)

- **`game/MAPHEAD.WL6`**: magic/RLEW tag `0xABCD` (`uint16`) + 100 offset `int32` alle testate mappa.
- **`game/GAMEMAPS.WL6`**: formato `TED5v1.0` con 3 piani `64 × 64` (`MAPPLANES = 3`, `TILEGLOBAL = 65536`, `TILE_UNIT_HEIGHT = 64`, `TILE_UNIT_HEIGHT` scala `1:1` con unità X/Y).
- **`game/WMTEX.WL6`** *(opzionale, caricato da `SetupGameLevel()`)*:
  1. Header `WMTX` (`4` byte) + `num_maps` (`uint16`), seguito da `num_maps × 4096` byte di wall/riser texture override per cella (`& 63`, applicato a `tileheight[x][y].archtex`).
  2. Blocco esteso `WMX2` (`ver = 1 o 2`, `mcnt`): per ogni mappa salvata contiene:
     - **Luci custom sub-griglia** (`ext_lights`, `MAX_POINT_LIGHTS = 128`): `(tx, ty, subx, suby, anchor, hcode)`, con `subx/suby` in `0..64` (permette luci ai bordi o sugli incroci griglia tra celle).
     - **Sprite statici custom sub-griglia** (`ext_sprites`, `MAX_EXT_SPRITES = 256`): `(tx, ty, subx, suby, oid, z_mode, rot_lock)`.

---

## 2. Plane 0 (`MAPSPOT(x, y, 0)`): Base + Byte Alto Ausiliario

- **Byte basso (`p0 & 0xFF`)**:
  - `1 .. 63`: muri solidi (`1 = WALL_GREY_BRICK`, ecc.).
  - `64`: pushwall.
  - `90 .. 101`: porte (`DOOR_VERT` / `DOOR_HORIZ`).
  - `107 .. 143`: `AREATILE .. AREATILE + NUMAREAS - 1` (celle aperte calpestabili).
- **Byte alto (`p0 >> 8`)**: estratto in `SetupGameLevel()` / `InitTileHeights()` in `bridge_posts[x][y]` quando `p0 > 255` (valido sia per aree open `>= AREATILE` sia per muri `1..64`):
  - Su **`CELL_BRIDGE` (`504..506`, `280..283`, `509..511`)**: maschera dei piloni sotto la passerella (`NW, N, NE, W, E, SW, S, SE, C`).
  - Su **`CELL_CONCAVE32` (`260`)** e **`CELL_BEVEL_CURVE` (`261`)**: bitmask 4 angoli `1..15` (`NW=1, NE=2, SW=4, SE=8`, default `1` se `0`).
  - Su **`CELL_PANEL` (`451..456`)** e **`CELL_FLOOR_SPRITE` (`274..277`)**: bit 0 = flag (`TH2_PANEL_PASS` / `TH2_FSPR_THICK`), bit `1..7` = indice sprite decorativo.
  - Su **`CELL_TELEPORT` (`268..273`)**: `dest_x` (`6` bit) + 2 bit bassi di `dest_y` (altri bit di `dest_y` su `Plane 2`).
  - Su **`CELL_LIGHT` (`278`)**: anchor (`0..7`).

---

## 3. Plane 1 (`0x8000` Tag Verticale & `oid`)

Quando bit 15 (`0x8000`) è attivo su `MAPSPOT(x, y, 1)`:
```
Bit:   15   | 14..12 (3 bit) | 11..9 (3 bit) | 8..0 (9 bit)
       1    |   ceil_code    |  floor_code   |  oid (0..511)
```
Valori `1..259` e `279` (senza conflitto con geometrie `260..267` e `268..278`, `280..511`) restano entità Wolf3D (`ScanInfoPlane` maschera con `& 0x01FF`).

### 3.1 `floor_code` (`(tag >> 9) & 7`, attivo con `opt_subfloors = true`)
| Codice | `floorz` | Note |
| :---: | :---: | :--- |
| `0` | `0` | Pavimento base |
| `1` | `-64` | Fossa `-1` livello |
| `2` | `-128` | Fossa `-2` livelli |
| `3` | `-192` | Fossa `-3` livelli |
| `4` | `+64` | Piattaforma `+1` livello |
| `5` | `+128` | Piattaforma `+2` livelli |
| `6` | `+32` | Pianerottolo `+1/2` livello |
| `7` | `-32` | Depressione `-1/2` livello |

### 3.2 `ceil_code` (`(tag >> 12) & 7`)
| Codice | `ceilz` | Note |
| :---: | :---: | :--- |
| `0` | *auto* | `64` in corridoio stretto 1 tile, `128` in stanze/incroci (`+64` o `+96` su scale/rampe/piattaforme) |
| `1..4` | `64..256` | Soffitto piano a `1..4` livelli (`~TH_ARCH_CUTOUT`) |
| `5` | `160` | `2.5` livelli (volta `128..160`, ideale sopra archi alti) |
| `6` | `192` (`TH_SKY`) | **Cielo aperto notturno parallattico** (`SKY_PLANE_Z`) |
| `7` | `floorz + 96` | Finestra / varco ad arco rialzato (`TH_ARCH_CUTOUT`) |

---

## 4. Indice Completo `oid` Celle Speciali (`260 .. 511`)

### 4.1 Scale e Rampe (`tilemap == 0`)
- **`300 .. 303`**: `CELL_STAIR1_4` — 4 gradini `+8` (`+8..+32`), `dir = oid - 300` (`0=N, 1=E, 2=S, 3=W`).
- **`304 .. 307`**: `CELL_STAIR_STEEP32` — base `32×64` (`u=32..64`), 4 gradini `+16` (`0..+64`), `dir = oid - 304`.
- **`308 .. 311`**: `CELL_SLOPE` bassa — rampa continua `0 -> +32`, `dir = oid - 308`.
- **`312 .. 315`**: `CELL_SLOPE | TH_SLOPE_UPPER` — rampa continua `+32 -> +64`, `dir = oid - 312`.
- **`316 .. 319`**: `CELL_SLOPE | TH_SLOPE_FULL` — rampa continua intera `0 -> +64`, `dir = oid - 316`.
- **`484 .. 487`**: `CELL_STAIR_8` — 8 gradini `+8` su `64×64` (`+8..+64`), `dir = oid - 484`.
- **`488 .. 495`**: `CELL_STAIR_CURVE` — scala a chiocciola tonda `R=64`, 4 gradini `+8` (`+32`): `488..491` oraria, `492..495` antioraria (auto-raccordo esterno su pareti o fosso).
- **`496 .. 503`**: `CELL_STAIR_SQ_CURVE` — scala a chiocciola base quadrata `64×64`, 4 gradini `+8` (`+32`): `496..499` oraria, `500..503` antioraria.

### 4.2 Raccordi, Colonne, Blocchi, Pannelli e Nuovi Raccordi `R=32` (`tilemap == 0`)
- **`260`**: **`CELL_CONCAVE32`** — Raccordo/incavo **concavo `R=32`** centrato sul vertice d'angolo della cella aperta (complemento esatto di `CELL_QUARTERCOL` nel quadrante `[0..32]×[0..32]` di ogni angolo attivo); supporta qualsiasi combinazione dei 4 angoli `1..15` (`NW=1, NE=2, SW=4, SE=8`) dal byte alto di `Plane 0`.
- **`262`**: **`CELL_GROIN_VAULT`** — Volta a crociera esplicita (rilevata anche automaticamente agli incroci `+` e `T` dei corridoi da 1 tile non adiacenti a colonne).
- **`320`**: `CELL_NORMAL` — Forza cella piana senza raccordi né archetti automatici.
- **`321 .. 335`**: `CELL_FILL90` — Raccordo concavo basso (`mask = oid - 320`, `1..15`).
- **`336 .. 350`**: `CELL_FULL90` — Raccordo toroidale completo fino al soffitto (`mask = oid - 335`, `1..15`).
- **`351 .. 365`**: `CELL_QUARTERCOL` — Quarti di colonna convessi `R=32` (`mask = oid - 350`, `1..15`).
- **`366 .. 369`**: `CELL_FILL180` — Fondo curvo / abside 180° (`N/E/S/W`) + arco.
- **`370`**: `CELL_NICCHIA` — Nicchia ad arco in cella aperta (`TH_ARCH_CUTOUT`).
- **`371`**: `CELL_ARCHWAY` — Forza varco / corridoio ad arco (`TH_ARCH_CUTOUT`).
- **`374 .. 388`**: `plat_bevel` — Smusso 45° su piattaforma (`mask = oid - 373`).
- **`411 .. 425`**: `CELL_QUARTERBOX` — Blocchi quadrati `32×32` agli angoli (`mask = oid - 410`).
- **`426 .. 429`**: `CELL_QUARTERBOX` — Blocco `32×32` a croce sul lato (`N/E/S/W`).
- **`430`**: `TH_NO_VAULT` — Disattiva esplicitamente volta/slate sulla cella.
- **`431`**: `CELL_OPEN_PILLAR` (`64×64`) su cella aperta/piattaforma.
- **`432 / 433 / 434`**: `CELL_QUARTERBOX` — Blocco `32×32` centro / `32×64` N-S / `64×32` W-E.
- **`435 .. 449 / 450`**: `CELL_SMALLBOX` — Blocchi `16×16` (`mask = 1..15` o `0x10` centrato).
- **`451 .. 454 / 455 / 456`**: `CELL_PANEL` — Pannello sottile fisso su bordo `N/E/S/W` o centrale `W-E`/`N-S` (supporta passabilità e sprite su `P0 >> 8`).
- **`507 / 508`**: `CELL_OPEN_PILLAR` diametro **`32×32`** (`507`) o **`16×16`** (`508`).

### 4.3 Ponti / Passerelle, Botole, Teletrasporti, Floor-Sprite, Luci (`tilemap == 0`)
- **`504 / 505 / 506`**: `CELL_BRIDGE` — Soletta calpestabile e sottopassabile spessa `8` unità (`64×64`, passerella `32×64` N-S, passerella `64×32` W-E).
- **`280 .. 283`**: `CELL_BRIDGE` con **palo quadrato** centrale (`280..282` = `16×16`, `283` = `32×32`).
- **`509 .. 511`**: `CELL_BRIDGE` con **colonna cilindrica** centrale (`509` = `32×32`, `510/511` = `16×16`).
- **`295 .. 298 / 299`**: `CELL_TRAPDOOR` — Botola scorrevole (`N/E/S/W`) o `split` `64×64` (`299`).
- **`268 .. 273`**: `CELL_TELEPORT` — Teletrasporto monodirezionale/bidirezionale (`268/269` istantaneo, `270/271` fizzle viola, `272/273` buffer diretto).
- **`274 .. 277`**: `CELL_FLOOR_SPRITE` — Sprite steso sul pavimento (`dir = oid - 274`).
- **`278`**: `CELL_LIGHT` — Luce puntiforme sferica 3D (con supporto luci `WMX2` sub-griglia e bordi/incroci).

### 4.4 Muri Pieni (`tilemap != 0`, non porte)
- **`261`**: **`CELL_BEVEL_CURVE`** — Smusso **curvo convesso `R=32`** sul muro pieno centrato in `(32,32)`: la sagoma solida è il disco centrale `R=32` unito ai quadranti *non* smussati; permette qualunque combinazione `1..15` degli angoli `NW/NE/SW/SE` via byte alto di `Plane 0` (sopprimendo eventuali raccordi curvi auto conflittuali adiacenti).
- **`372`**: `CELL_NORMAL` — Forza muro squadrato (no smussi/colonne auto).
- **`373`**: `CELL_PILLAR` — Forza colonna cilindrica `1×1` (il rilevamento automatico avviene invece solo quando tutte e 8 le celle attorno `3×3` sono aperte e complanari).
- **`374 .. 388`**: `CELL_BEVEL90` — Smusso muro `0.25` tile (`mask = 1..15`).
- **`389 .. 392`**: `CELL_DIAG45` — Taglio netto diagonale a 45° a tutta altezza (`NW/NE/SW/SE`).
- **`393 .. 400 / 407 .. 410 / 457 .. 468`**: `CELL_WALL_NICHE` — Nicchia cieca metà spessore (`auto`, arco alto, arco H1 `407..410`, piatta `457..460`, mezzo arco sx/dx `461..468`).
- **`430`**: `TH_NO_VAULT` — Sopprime volta sul muro/bordo.
- **`469 .. 483`**: `CELL_BEVEL50` — Taglio a 45° da metà lato (`0.5` tile, `mask = 1..15`).

### 4.5 Porte (`tilemap & 0x80`)
- **`401` (`289/290` filo muro)**: `CELL_ARCHWAY` (scorrevole classica).
- **`402` (`291/292` filo muro)**: `CELL_DOOR_TOP` (verticale verso l'alto).
- **`403` (`293/294` filo muro)**: `CELL_DOOR_SPLIT` (doppia centrale).
- **`404 .. 406`**: `CELL_DOOR_SWING` (`auto` / lato `0` / lato `1`).
- **`284`**: `CELL_DOOR_REVOLVE` (porta girevole hotel a 4 ante).
- **`285 .. 288`**: `CELL_DOOR_PIVOT` (anta segreta rotante su perno centrale / filo muro).

---

## 5. Codifica di `Plane 2` (`MAPSPOT(x, y, 2)`)

```
Bit:   15..14 | 13..8 (6 bit) | 7..6   | 5..0 (6 bit)
       hcode_hi |  ceil_tex   | hcode_lo | floor_tex
```
- **Texture Pavimento (`bits 0..5`)** & **Soffitto (`bits 8..13`)**: `0` = auto, `1..63` = pic/riser texture per cella (su geometrie `260`, `280..283`, `295..299`, `351..365`, `411..450`, `504..511` definisce `archtex` e soffitto se sospesa).
- **`sp_hcode = ((p2 >> 6) & 3) | (((p2 >> 14) & 3) << 2)`** (`0..15`):
  - `0`: auto (`adj_upper_fz` su ponti/botole oppure `floorz + 64` / `ceilz`).
  - `1`: ferma in alto alla quota del vicino rialzato (`adj_upper_fz` o `ceilz`).
  - `2 .. 10`: quota esplicita assoluta `-128, -64, 0, +32, +64, +96, +128, +160, +192`.
  - `11`: rialzo `+32` (`TH2_OFFSET32`, `sp_topz = floorz + 64`; sui pannelli `floorz + 96`; aggiunge `+32` base anche su rampe/scale).
  - `12`: metà inferiore/mezza altezza `floorz + 32` (`+32` base su rampe/scale).
  - `13`: livello `+64` (`floorz + 64`; `+64` base su rampe/scale).
  - `14`: `TH_NO_VAULT` (nessuna volta sulla cella).
  - `15`: `TH2_HANGING` (blocco/pannello/sprite/luce ancorato al soffitto, scendendo fino a `ceilz - 32` o a filo soffitto).

---

## 6. Illuminazione, Ombre, Fisica Rampe e Menu Graphics

- **Luci & Ombre (`opt_lights`, `opt_shadows` nel menu Graphics)**:
  - `opt_lights` attiva fino a 128 luci sferiche 3D (con reach `5×5` tile e `IsPointLightVisible2D` + `LightHasLOS3D` verso pavimenti, soffitti, volte/slate, piloni, passerelle, blocchi e sprite).
  - `opt_shadows` attiva le ombre 3D proiettate verso pareti, soffitti e geometrie (`AddCasterShadows`); con `Shadows = OFF` restano solo le ombre generiche di contatto a terra sotto gli sprite.
- **Fisica Rampe & Movimenti (`WL_AGENT.CPP`)**:
  - `ClipMove()` suddivide gli spostamenti grandi (`> 12` unità, frequenti a `tics` elevati con luci/ombre attive) tramite `ClipStep()` aggiornando continuamente `ob->z` con `CalcGroundZ()` lungo le rampe `CELL_SLOPE`.
  - `TryMove()` gestisce la discesa su `TH_SLOPE_CEIL` tramite `chk_z`, evitando incastri contro lo spigolo del soffitto inclinato.
