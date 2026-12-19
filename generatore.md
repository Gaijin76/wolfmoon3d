# Wolfmoon3D - Specifiche e Regole del Generatore Procedurale

Questo documento raccoglie:
1. **Guida pratica** per rigenerare le mappe e gestire i **seed per singolo livello** (riproducibilità e preferiti).
2. **Regole già implementate** nel generatore (`tools/dungeon_gen/`) e nel renderer (`WL_GAME.CPP` / `WL_DRAW.CPP`).
3. **Regole da implementare** (backlog vivo da espandere man mano con nuove regole di generazione e gameplay).

---

## 1. Come Rigenerare le Mappe e Gestire i Seed

### Riproducibilità (Seed Deterministico)
* Il generatore (`w3d_gen`) è **100% deterministico**: usando lo stesso `seed` (e la stessa configurazione/prefab), il livello generato è **identico cella per cella** (stanze, corridoi, porte, texture, nemici, oggetti).
* Ogni `[LEVEL_XX]` in [`tools/dungeon_gen/data/dungeon_block.cfg`](tools/dungeon_gen/data/dungeon_block.cfg) può avere un proprio campo `seed = ...` indipendente.
* Se un livello ti piace e vuoi salvarlo tra i preferiti o rifinirlo nell'editor:
  1. Annota il valore `seed=0x...` stampato da `w3d_gen` per quel livello (es. `seed=0x01352961`).
  2. Incollalo nella sezione del livello dentro `dungeon_block.cfg` (o in un tuo file `preferiti.cfg`):
     ```ini
     [LEVEL_01]
     name = KEEP GATE
     seed = 0x01352961
     ```
  3. Quando un livello ha un `seed = ...` esplicito nel `.cfg`, viene considerato **[pinned]**: anche rigenerando gli altri livelli con `--random` o `--seed`, quel livello resterà uguale finché non cambi o commenti la sua riga `seed`.

### Comandi Principali (da `/home/gaijin/wolf4gw/wolfmoon3d`)
*(In alternativa ai comandi da terminale, nell'editor web su `http://localhost:8765/wolfmoon_editor.html` è presente il menu **`Genera Mappe`** per rigenerare con `w3d_gen`, vedere l'anteprima 2D dei livelli, salvare singole mappe preferite in `tools/saved_maps/*.json` e comporre gli slot dell'editor prima di salvare.)*
1. **Compilare e rigenerare con i seed fissati in `dungeon_block.cfg` (output in `tools/dungeon_gen/out_test/`):**
   ```bash
   make -C tools/dungeon_gen test
   ```
2. **Rigenerare con seed casuale ogni volta (mantenendo fissi gli eventuali `[LEVEL_XX]` con `seed = ...`):**
   ```bash
   cd tools/dungeon_gen && ./w3d_gen --cfg data/dungeon_block.cfg --prefab-dir .. --out out_test --random
   ```
3. **Rigenerare partendo da un `global_seed` scelto a mano (es. `123456` o `0xDEADBEEF`):**
   ```bash
   cd tools/dungeon_gen && ./w3d_gen --cfg data/dungeon_block.cfg --prefab-dir .. --out out_test --seed 123456
   ```
4. **Copiare le mappe generate dentro `game/` per testarle con `./run.sh` (o dentro `game_gen_test/`):**
   ```bash
   cp tools/dungeon_gen/out_test/{MAPHEAD,GAMEMAPS,WMTEX}.WL6 game/
   ```
   *(Nota: se hai ricopiato mappe nuove in `game/`, avvia una **New Game**, non caricare vecchi salvataggi `SAVEGAM*.WL6` riferiti alla mappa precedente.)*

---

## 2. Regole Già Implementate

### 2.1 Struttura, Stanze e Corridoi (`generator.c`, `pathfinder.c`)
* **Griglia e Prefab Non Rettangolari (`.w3p` v2):** mappe `64x64`; ancoraggio di prefab con `MASK` non rettangolare (`prefab_start`, `prefab_mid`, `prefab_exit`, `prefab_boss` e lista/chiavi `prefab_extra` in `dungeon_block.cfg`), lasciando libere le celle `MASK == 0` esterne a pareti oblique/diag45 per stanze e corridoi esterni. Supporto multi-socket con priorità `required`, chiusura automatica di eventuali porte opzionali non collegate, fallback chiave per `ROLE KEY` e aggiornamento separato in editor (`Carica @Cursore`, `Pulisci Mostri & Loot in Mask`, `Salva / Aggiorna Prefab (.w3p v2)`).
* **Stanze Procedurali e Composte (L / T / Croce):** riempimento con 17 formati rettangolari (incluse stanze `2x2`, `4x4`, medie e grandi, max 2 enormi per piano) più fusione controllata per sovrapposizione di ali `4x4..10x6` (`can_merge_rect_into_room`, max 3 parti per stanza, giunzioni `>= 2x2` senza spigoli/fessure da 1 tile), distanziate da almeno **2 celle di muro** da tutte le altre stanze/prefab. Portali, centroidi, porte a battente, pilastri, lampadari, nemici e loot rispettano i confini reali (`room_id`) delle stanze composte.
* **Grafo Connesso:** albero ricoprente minimo (MST) tra tutte le stanze + fino a 3 loop extra (grado massimo per stanza `<= 3`).
* **Corridoi `1`-tile con A*:** tutti i corridoi sono larghi 1 cella con **divieto assoluto di blocchi `2x2` di corridoio** e rapporto corridoi >= **25%** rispetto alle celle calpestabili (`expand_corridors_for_ratio`).

### 2.2 Limite Aree, Porte e Stipiti (`generator.c`, `wolf_export.c`)
* **Limiti Wolf3D:** massimo **36/37 aree audio** (`NUMAREAS = 37`) e massimo **64 porte** (`MAXDOORS = 64`).
* **Fusione Aree:** quando aree o porte superano i limiti, il generatore trasforma porte selezionate (preferendo foglie di grado 1) in archi aperti (`OID_ARCHWAY = 371`), tentando anche l'espansione in portici colonnati a doppio arco.
* **Niente varchi incoerenti / porte affiancate:**
  * Vietato avere una porta affiancata a `<= 3` celle da un'altra porta lungo la stessa parete.
  * Vietato avere sulla stessa coppia di aree sia una soglia con porta sia un varco aperto di bypass diretto (`a1 == a2`), mentre restano consentiti due o più varchi tutti aperti o due o più porte su rami/loop separati.
* **Integrità degli Stipiti (niente "porte nel vuoto"):**
  * Ogni porta verticale deve avere muri solidi (`CELL_WALL`) a Nord e Sud e spazio aperto a Est e Ovest (e viceversa per le orizzontali).
  * Sia A* (`breaks_existing_door_jamb`) sia il piazzamento portali/dead-end/portici proteggono sempre gli stipiti; `wolf_validate_level` blocca qualsiasi mappa con stipiti mancanti (`bad_door_jambs > 0`).
* **Porte a Battente (`swing`):**
  * Ammesse **solo** aprendosi verso l'interno di una stanza con clearance libera almeno `2x2` (cardine non bloccato da porte o imbocchi corridoio; mai aprendosi in corridoi larghi `1`-tile o verso `CELL_CORRIDOR`/`CELL_ARCHWAY`, sia in `generator.c` sia in `IsSwingOpenSideSafe` di `WL_GAME.CPP`).
  * Le stanze servite da almeno una porta a battente in legno ricevono automaticamente muri interni in legno (`WALL_WOOD = 12`).

### 2.3 Geometria 2.5D, Volte e Colonne (`WL_GAME.CPP`, `WL_DRAW.CPP`)
* **Altezze:** corridoi ad arco alti `64` (+ curvatura arco fino a `96`), stanze `>= 2x2` alte `128`.
* **Raccordi Toroidali (`CELL_FULL90`):** applicati automaticamente agli angoli a 90° dei corridoi (inclusi i raccordi con porta sull'ultima cella laterale).
* **Volte a Crociera (`CELL_GROIN_VAULT`):** applicate automaticamente agli incroci a `+` e a `T` tra corridoi larghi `1` tile (mai adiacenti a colonne o dentro stanze alte `128`). Negli incroci a `T` chiude correttamente la volta dal lato murato.
* **Colonne Cilindriche (`CELL_PILLAR`):** una cella di muro isolata diventa colonna cilindrica **solo se tutte e 8 le celle attorno (`3x3`, incluse le 4 diagonali)** sono libere e alla stessa quota di pavimento; i quadranti aperti attorno alla colonna vengono alzati a `128` con soffitto piano (senza raccordi bassi che la tagliano).

### 2.4 Texture, Decorazioni, Luci ed Entità
* **Coerenza Muri Stanze e Corridoi:**
  * Le stanze mantengono in modo fisso un'unica famiglia di texture su tutto il perimetro.
  * La compensazione "on the fly" tramite `corr_side_tex` avviene **solo** nei corridoi generati tra porte (incluse curve/slarghi a 1 tile e i muri ai lati delle porte marcati `0x40`) scegliendo la texture prevalente del corridoio senza alterare le celle dentro le stanze né eventuali mappe custom da editor.
* **Stendardi / Emblemi (`get_banner_variant`):** applicati solo su pareti piane di stanze `>= 4x4` (o fondo di nicchie in stanza), mai negli angoli a 90°, mai sopra le porte e mai sui corridoi; la fascia superiore sopra gli stendardi utilizza la texture liscia dello stesso gruppo.
* **Luci e Pilastri in Stanza:**
  * Stanze `>= 10x10`: 4 pilastri simmetrici.
  * Stanze `4x4..5x5`: 1 lampadario centrato (`OID_CHANDELIER`); stanze `>= 6x6`: 1 lampadario centrato per ogni blocco `3x3`. I lampadari con sprite luce a terra vengono divisi verticalmente (parte alta appesa al soffitto, parte bassa sul pavimento) ed esportano anche `ExtLightRec` (`hcode = 8`, `wz = 96`) in `WMTEX.WL6` + auto-registrazione in `WL_GAME.CPP` (`RegisterCompiledPointLight`) per generare cerchi di luce su pavimenti/volte/muri e ombre direzionali 3D.
* **Stanze Piccole (`<= 4x4`) a Sorgente Unica & Popolamento:**
  * Stanze `2x2` o piccoli recessi serviti da una sola area ricevono automaticamente loot + scheletro/debris.
  * Nemici e loot nelle altre stanze scalano con `enemy_density` e `loot_density`, mantenendo calma la stanza di spawn iniziale.

---

## 3. Nuove Regole da Implementare (Backlog)

### 3.1 Vicoli Ciechi (Fine Corridoi Chiusi)
Al fondo di ogni corridoio chiuso / vicolo cieco (celle di corridoio circondate da 3 muri + 1 accesso), invece di lasciarlo vuoto o eliminarlo sempre, applicare la seguente distribuzione probabilistica:
1. **15% — Passaggio Segreto (Pushwall / Porta Segreta):**
   * Solo **se** oltre la parete di fondo è presente una stanza (o un'area valida) raggiungibile spingendo/aprendo la cella di fondo senza rompere muri perimetrali esterni o creare `2x2` di corridoio indesiderati.
2. **15% — Cadavere / Scheletro Aggressivo di Prossimità:**
   * Cadavere a terra o scheletro appeso apparentemente innocuo; quando il giocatore si avvicina a **2 celle di distanza** (linea di vista o raggio `<= 2` tile), si rialza/anima e attacca come mostro ostile.
   * *(Richiede lato motore `WL_ACT*`/`WL_STATE`: stato dormiente su trigger di distanza `<= 2` celle, transizione da sprite statico/appeso a nemico attivo).*
3. **15% — Tesoro / Loot Interattivo:**
   * Bauli, librerie o armadi ricercabili (interazione con `Use`/tasto azione per aprire e ottenere oggetti, oro, consumabili o chiavi/indizi).
4. **15% — Mimic:**
   * Baule, libreria, armatura, focolare o altra decorazione scelta casualmente che, all'avvicinamento o all'interazione (`Use`), si rivela ed entra in combattimento come mostro Mimic.
5. **Restanti ~40% — Decorazioni Innocue o Debris:**
   * Vasi, macerie, barili, scheletri inerti, mobili o decorazioni ambientali coerenti col tema del livello.

### 3.2 Altre Idee / Regole in Coda (da discutere e dettagliare)
* **Soglie Speciali (Sbarre, Porte Non Apribili e Trappole):**
  * Switch/flag per porte **mai apribili** e porte con **texture trasparenti a sbarre** (anche con cardine/scorrimento/split).
  * Porte/trappole a lance (es. da *Rise of the Triad* / *Blake Stone*) abbinate a trigger sulle celle pavimento vicine, con individuazione e disarmo variabile per classe (es. Ladro vs occhio fino).
* **Gruppi di Texture Pseudo-Random per Corridoi (Livelli Generati):**
  * Preparare gruppi di varianti per ogni famiglia di muro da corridoio (es. muro base + varianti con quadri, stendardi, muschio, feritoie a grata per l'acqua in basso).
  * Delegare al motore/renderer (hash deterministico su `(mappa, tx, ty, lato)` al caricamento livello in `InitTileHeights` o in `ResolveSideWallTex`, senza costi random per-frame) la scelta pseudo-casuale della variante sulle pareti dei corridoi generati.
  * Mantenere invariato il materiale superiore (`ResolveUpperWallIdx` / `vault_wpic_cache`) su tutte le varianti del gruppo in modo che le volte dei corridoi restino continue e compatibili col *corridor vault batching*.

---

### 3.3 Spazio Libero per Nuove Regole
*(Aggiungi qui sotto le prossime regole man mano che le definiamo insieme)*
- [ ] ...
