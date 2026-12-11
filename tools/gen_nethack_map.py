#!/usr/bin/env python3
"""Generate a random NetHack-style 64x64 dungeon for Wolfmoon3D mixing Wolf3D and Ambermoon textures.

Usage:
  python3 tools/gen_nethack_map.py [--seed N]

Outputs:
  - game/MAPHEAD.WL6
  - game/GAMEMAPS.WL6  (Map 0: NetHack random dungeon; Map 1+: preserved backup Wolfmoon3D Lv1 if present)
  - game/WMTEX.WL6     (WMTX + WMX2 v5 with full 16-bit Wolf/Ambermoon wall, floor, ceil & slate metadata)

Strictly architectural: NO decoration objects, lamps, items, or enemy entities.
"""

import argparse
import os
import random
import struct
import time
from collections import deque

W = 64
H = 64
MAP_CELLS = W * H
RLEW_TAG = 0xABCD
NEARTAG = 0xA7
FARTAG = 0xA8

DOOR_VERT = 90    # N-S door leaf, flanked by solid walls N & S
DOOR_HORIZ = 91   # W-E door leaf, flanked by solid walls W & E
AREA_BASE = 107   # AREATILE..AREATILE+36 (max 37 distinct areas)
MAX_AREAS = 37

PLAYER_NORTH = 19
PLAYER_EAST = 20
PLAYER_SOUTH = 21
PLAYER_WEST = 22

TAG_HEIGHT_BIT = 0x8000

# Geometry OIDs (from SPECIFICA_CELLE_E_MAPPE.md)
OID_CONCAVE32 = 260
OID_GROIN_VAULT = 262
OID_STAIR1_4_BASE = 300   # + dir (0=N, 1=E, 2=S, 3=W)
OID_CELL_NORMAL = 320
OID_QUARTERCOL_BASE = 350  # + mask (1..15)
OID_FILL180_BASE = 366     # + dir (0=N, 1=E, 2=S, 3=W)
OID_NICCHIA = 370
OID_ARCHWAY = 371
OID_DOOR_CLASSIC = 401
OID_DOOR_TOP = 402
OID_DOOR_SPLIT = 403
OID_DOOR_SWING = 404
OID_BRIDGE_FULL = 504
OID_BRIDGE_NS = 505
OID_BRIDGE_WE = 506
OID_PILLAR_32 = 507
OID_PILLAR_16 = 508

# Curated, visually verified Wolf3D (1..49) and Ambermoon (50..449) architectural textures
# Zero swastika/portrait/empty/broken slots.
THEMES = [
    {
        "name": "Ambermoon Keep & Wolf Grey Stone",
        "walls": [94, 140, 430, 390, 1, 2, 27],
        "corridor_walls": [1, 2, 390, 430],
        "floors": [56, 57, 63, 46],
        "ceils": [57, 63, 35, 39],
        "corr_floor": 56,
        "corr_ceil": 63,
        "slate": False,
    },
    {
        "name": "Mossy Cistern & Wolf Blue Stone",
        "walls": [332, 390, 8, 9, 24, 26],
        "corridor_walls": [24, 26, 390, 8],
        "floors": [60, 64, 59, 50],
        "ceils": [57, 37, 27, 64],
        "corr_floor": 60,
        "corr_ceil": 57,
        "slate": False,
    },
    {
        "name": "Timber Hall & Wolf Red Brick",
        "walls": [71, 82, 84, 85, 17, 12, 38],
        "corridor_walls": [17, 38, 71, 44],
        "floors": [51, 65, 66, 42],
        "ceils": [12, 51, 46, 54],
        "corr_floor": 65,
        "corr_ceil": 12,
        "slate": True,
    },
    {
        "name": "Ambermoon Temple & Wolf Sandstone",
        "walls": [108, 255, 384, 29, 44, 45],
        "corridor_walls": [44, 45, 374, 29],
        "floors": [53, 52, 55, 58],
        "ceils": [55, 53, 29, 32],
        "corr_floor": 55,
        "corr_ceil": 57,
        "slate": True,
    },
    {
        "name": "Cavern Vault & Wolf Steel",
        "walls": [345, 442, 350, 19, 13, 21],
        "corridor_walls": [19, 345, 21, 442],
        "floors": [54, 61, 62, 50],
        "ceils": [62, 21, 54, 19],
        "corr_floor": 62,
        "corr_ceil": 21,
        "slate": False,
    },
]


def make_height_tag(fcode=0, ccode=0, oid=0):
    return TAG_HEIGHT_BIT | ((ccode & 7) << 12) | ((fcode & 7) << 9) | (oid & 0x01FF)


def make_p2(fl=0, cl=0, hcode=0):
    fl_s = fl if fl <= 63 else 0
    cl_s = cl if cl <= 63 else 0
    return (fl_s & 63) | ((cl_s & 63) << 8) | ((hcode & 3) << 6) | (((hcode >> 2) & 3) << 14)


def rlew_compress(words, rlew_tag=RLEW_TAG):
    out = [len(words) * 2]
    i = 0
    n = len(words)
    while i < n:
        val = words[i]
        cnt = 1
        while i + cnt < n and words[i + cnt] == val and cnt < 0xFFFF:
            cnt += 1
        if cnt > 3 or val == rlew_tag:
            out.extend((rlew_tag, cnt, val))
        else:
            out.extend([val] * cnt)
        i += cnt
    return out


def carmack_compress_chunk(rlew_words):
    expanded_bytes = len(rlew_words) * 2
    payload = bytearray()
    for w in rlew_words:
        hi = (w >> 8) & 0xFF
        lo = w & 0xFF
        if hi == NEARTAG or hi == FARTAG:
            payload.extend(struct.pack("<HB", hi << 8, lo))
        else:
            payload.extend(struct.pack("<H", w))
    return struct.pack("<H", expanded_bytes) + bytes(payload)


def carmack_expand(src, expanded_len):
    out = []
    i = 0
    while len(out) * 2 < expanded_len:
        ch = struct.unpack_from("<H", src, i)[0]
        i += 2
        chhigh = ch >> 8
        if chhigh == NEARTAG:
            count = ch & 0xFF
            if count == 0:
                b = src[i]
                i += 1
                out.append((ch & 0xFF00) | b)
            else:
                offset = src[i]
                i += 1
                idx = len(out) - offset
                for _ in range(count):
                    out.append(out[idx])
                    idx += 1
        elif chhigh == FARTAG:
            count = ch & 0xFF
            if count == 0:
                b = src[i]
                i += 1
                out.append((ch & 0xFF00) | b)
            else:
                offset = struct.unpack_from("<H", src, i)[0]
                i += 2
                idx = offset
                for _ in range(count):
                    out.append(out[idx])
                    idx += 1
        else:
            out.append(ch)
    return out


def rlew_expand(words, rlew_tag, out_words):
    out = []
    i = 0
    while len(out) < out_words and i < len(words):
        w = words[i]
        i += 1
        if w == rlew_tag:
            cnt = words[i]
            val = words[i + 1]
            i += 2
            out.extend([val] * cnt)
        else:
            out.append(w)
    return out


def generate_nethack_dungeon(rng):
    # Classic NetHack 3x3 sector grid over (x=3..60, y=3..60)
    # Sector x bounds: [3..19], [22..41], [44..60]
    # Sector y bounds: [3..19], [22..41], [44..60]
    sx_ranges = [(3, 19), (22, 41), (44, 60)]
    sy_ranges = [(3, 19), (22, 41), (44, 60)]

    # Pick 7..9 active sectors (always keep center + >=7 total so it feels like a full NetHack floor)
    sectors = [(gx, gy) for gy in range(3) for gx in range(3)]
    skip_count = rng.choice([0, 0, 1, 2])
    candidates = [s for s in sectors if s != (1, 1)]
    rng.shuffle(candidates)
    skipped = set(candidates[:skip_count])

    rooms = []  # dicts with gx, gy, x0, y0, x1, y1, theme, role
    sector_room = {}

    for gx, gy in sectors:
        if (gx, gy) in skipped:
            continue
        bx0, bx1 = sx_ranges[gx]
        by0, by1 = sy_ranges[gy]
        bw = bx1 - bx0 + 1
        bh = by1 - by0 + 1
        rw = rng.randint(5, min(11, bw - 2))
        rh = rng.randint(5, min(11, bh - 2))
        x0 = rng.randint(bx0 + 1, bx1 - rw)
        y0 = rng.randint(by0 + 1, by1 - rh)
        x1 = x0 + rw - 1
        y1 = y0 + rh - 1
        theme = rng.choice(THEMES)
        r = {
            "id": len(rooms),
            "gx": gx,
            "gy": gy,
            "x0": x0,
            "y0": y0,
            "x1": x1,
            "y1": y1,
            "w": rw,
            "h": rh,
            "theme": theme,
            "role": "normal",
        }
        rooms.append(r)
        sector_room[(gx, gy)] = r

    # Assign classic NetHack room roles cleanly
    rng.shuffle(rooms)
    rooms[0]["role"] = "start"
    rooms[-1]["role"] = "downstairs"
    big_rooms = [r for r in rooms[1:-1] if r["w"] >= 7 and r["h"] >= 7]
    if big_rooms:
        big_rooms[0]["role"] = "moat_bridge"
        if len(big_rooms) > 1:
            big_rooms[1]["role"] = "pillared_hall"
    elif len(rooms) >= 4:
        rooms[1]["role"] = "pillared_hall"

    # Build grid occupancy: 'W' = solid wall, 'R' = room open, 'C' = corridor open, 'D' = door
    grid = [["W"] * W for _ in range(H)]
    room_id_grid = [[-1] * W for _ in range(H)]

    for r in rooms:
        for y in range(r["y0"], r["y1"] + 1):
            for x in range(r["x0"], r["x1"] + 1):
                grid[y][x] = "R"
                room_id_grid[y][x] = r["id"]

    # Build spanning tree + 1..2 loops on existing room sectors using orthogonal neighbors (including across skipped)
    adj_pairs = []
    for i, a in enumerate(rooms):
        for j, b in enumerate(rooms):
            if i >= j:
                continue
            dist_g = abs(a["gx"] - b["gx"]) + abs(a["gy"] - b["gy"])
            if dist_g == 1 or (dist_g == 2 and (a["gx"] == b["gx"] or a["gy"] == b["gy"])):
                adj_pairs.append((dist_g, i, j))
    rng.shuffle(adj_pairs)
    adj_pairs.sort(key=lambda t: t[0])

    parent = list(range(len(rooms)))

    def find(u):
        while parent[u] != u:
            parent[u] = parent[parent[u]]
            u = parent[u]
        return u

    edges = []
    extra = []
    for _, i, j in adj_pairs:
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[ri] = rj
            edges.append((i, j))
        else:
            extra.append((i, j))

    # Add 2..3 loops for authentic NetHack branching
    rng.shuffle(extra)
    edges.extend(extra[:rng.randint(2, min(3, len(extra)))])

    def has_room_neighbor(x, y):
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if 0 <= nx < W and 0 <= ny < H and grid[ny][nx] == "R":
                return True
        return False

    def carve_corridor_point(x, y):
        if grid[y][x] == "W":
            grid[y][x] = "C"

    def pick_exit_points(ra, rb):
        # Determine primary axis between centers
        acx = (ra["x0"] + ra["x1"]) // 2
        acy = (ra["y0"] + ra["y1"]) // 2
        bcx = (rb["x0"] + rb["x1"]) // 2
        bcy = (rb["y0"] + rb["y1"]) // 2
        dx = bcx - acx
        dy = bcy - acy
        if abs(dx) >= abs(dy):
            if dx > 0:
                ax, ay = ra["x1"] + 1, rng.randint(ra["y0"] + 1, ra["y1"] - 1)
                bx, by = rb["x0"] - 1, rng.randint(rb["y0"] + 1, rb["y1"] - 1)
                return (ax, ay, 1, 0), (bx, by, -1, 0)
            else:
                ax, ay = ra["x0"] - 1, rng.randint(ra["y0"] + 1, ra["y1"] - 1)
                bx, by = rb["x1"] + 1, rng.randint(rb["y0"] + 1, rb["y1"] - 1)
                return (ax, ay, -1, 0), (bx, by, 1, 0)
        else:
            if dy > 0:
                ax, ay = rng.randint(ra["x0"] + 1, ra["x1"] - 1), ra["y1"] + 1
                bx, by = rng.randint(rb["x0"] + 1, rb["x1"] - 1), rb["y0"] - 1
                return (ax, ay, 0, 1), (bx, by, 0, -1)
            else:
                ax, ay = rng.randint(ra["x0"] + 1, ra["x1"] - 1), ra["y0"] - 1
                bx, by = rng.randint(rb["x0"] + 1, rb["x1"] - 1), rb["y1"] + 1
                return (ax, ay, 0, -1), (bx, by, 0, 1)

    def is_near_room_or_door(x, y):
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                nx, ny = x + dx, y + dy
                if 0 <= nx < W and 0 <= ny < H and grid[ny][nx] in ("R", "D"):
                    return True
        return False

    def carve_dijkstra_corridor(sx, sy, ex, ey):
        import heapq
        carve_corridor_point(sx, sy)
        carve_corridor_point(ex, ey)
        dist = {(sx, sy): 0}
        prev = {}
        pq = [(0, sx, sy)]
        while pq:
            d, x, y = heapq.heappop(pq)
            if (x, y) == (ex, ey):
                break
            if d > dist.get((x, y), 1e9):
                continue
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                if not (2 <= nx < W - 2 and 2 <= ny < H - 2):
                    continue
                if grid[ny][nx] in ("R", "D"):
                    continue
                if (nx, ny) != (ex, ey) and is_near_room_or_door(nx, ny):
                    step_cost = 200
                elif grid[ny][nx] == "C":
                    step_cost = 1  # reuse corridors to form NetHack junctions
                else:
                    # Slight noise so corridors bend naturally like NetHack
                    step_cost = 4 + rng.randint(0, 2)
                nd = d + step_cost
                if nd < dist.get((nx, ny), 1e9):
                    dist[(nx, ny)] = nd
                    prev[(nx, ny)] = (x, y)
                    heapq.heappush(pq, (nd, nx, ny))
        cur = (ex, ey)
        while cur in prev:
            carve_corridor_point(cur[0], cur[1])
            cur = prev[cur]

    # Track doors: (x, y, is_vert)
    candidate_doors = []

    for i, j in edges:
        ra, rb = rooms[i], rooms[j]
        (ax, ay, adx, ady), (bx, by, bdx, bdy) = pick_exit_points(ra, rb)
        # Ensure doorway tiles are flanked on perpendicular axis by solid walls and don't touch another door
        def can_place_door(px, py, is_v):
            if grid[py][px] != "W":
                return False
            if is_v:
                return grid[py - 1][px] == "W" and grid[py + 1][px] == "W"
            return grid[py][px - 1] == "W" and grid[py][px + 1] == "W"

        sx, sy = ax + adx, ay + ady
        ex, ey = bx + bdx, by + bdy
        if not can_place_door(ax, ay, adx != 0) or not can_place_door(bx, by, bdx != 0):
            continue
        grid[ay][ax] = "D"
        grid[by][bx] = "D"
        candidate_doors.append((ax, ay, adx != 0))
        candidate_doors.append((bx, by, bdx != 0))
        carve_dijkstra_corridor(sx, sy, ex, ey)

    # Validate doorways: a door MUST have solid walls on perpendicular axis and open cells on parallel axis
    valid_doors = {}
    for x, y, is_v in candidate_doors:
        if grid[y][x] != "D":
            continue
        if is_v:
            ok_flank = (grid[y - 1][x] == "W" and grid[y + 1][x] == "W")
            ok_pass = (grid[y][x - 1] in ("R", "C") and grid[y][x + 1] in ("R", "C"))
        else:
            ok_flank = (grid[y][x - 1] == "W" and grid[y][x + 1] == "W")
            ok_pass = (grid[y - 1][x] in ("R", "C") and grid[y + 1][x] in ("R", "C"))
        if ok_flank and ok_pass:
            valid_doors[(x, y)] = is_v
        else:
            grid[y][x] = "C"  # degrade invalid corner doorway to open corridor passage

    # Flood fill areas for clean Wolf3D area isolation across closed doors (AREA_BASE .. AREA_BASE + MAX_AREAS - 1)
    area_grid = [[0] * W for _ in range(H)]
    cur_area = 0
    for y in range(1, H - 1):
        for x in range(1, W - 1):
            if grid[y][x] in ("R", "C") and area_grid[y][x] == 0:
                aid = AREA_BASE + (cur_area % MAX_AREAS)
                cur_area += 1
                q = deque([(x, y)])
                area_grid[y][x] = aid
                while q:
                    qx, qy = q.popleft()
                    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        nx, ny = qx + dx, qy + dy
                        if 0 <= nx < W and 0 <= ny < H and grid[ny][nx] in ("R", "C") and area_grid[ny][nx] == 0:
                            area_grid[ny][nx] = aid
                            q.append((nx, ny))

    # Guarantee total reachability from start room across open cells + valid doors
    start_room = next(r for r in rooms if r["role"] == "start")
    start_x = (start_room["x0"] + start_room["x1"]) // 2
    start_y = (start_room["y0"] + start_room["y1"]) // 2
    visited = set([(start_x, start_y)])
    q = deque([(start_x, start_y)])
    while q:
        qx, qy = q.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = qx + dx, qy + dy
            if 0 <= nx < W and 0 <= ny < H and grid[ny][nx] != "W" and (nx, ny) not in visited:
                visited.add((nx, ny))
                q.append((nx, ny))

    # If any room was disconnected due to doorway guard, carve direct 1-tile link
    for r in rooms:
        rx, ry = (r["x0"] + r["x1"]) // 2, (r["y0"] + r["y1"]) // 2
        if (rx, ry) not in visited:
            cx, cy = rx, ry
            while cx != start_x:
                cx += 1 if start_x > cx else -1
                if grid[cy][cx] == "W":
                    grid[cy][cx] = "C"
                    if area_grid[cy][cx] == 0:
                        area_grid[cy][cx] = AREA_BASE
            while cy != start_y:
                cy += 1 if start_y > cy else -1
                if grid[cy][cx] == "W":
                    grid[cy][cx] = "C"
                    if area_grid[cy][cx] == 0:
                        area_grid[cy][cx] = AREA_BASE

    # Assemble Wolfmoon3D planes + WMX2 texture sidecar arrays
    plane0 = [1] * MAP_CELLS
    plane1 = [0] * MAP_CELLS
    plane2 = [0] * MAP_CELLS
    wall_tex = [0] * MAP_CELLS
    floor_tex = [0] * MAP_CELLS
    ceil_tex = [0] * MAP_CELLS
    vault_slate = [0] * MAP_CELLS

    # Per-room texture picks: assign distinct themes & alternate Wolf3D / Ambermoon walls
    shuffled_themes = list(THEMES)
    rng.shuffle(shuffled_themes)
    room_cfg = {}
    for idx_r, r in enumerate(rooms):
        r["theme"] = shuffled_themes[idx_r % len(shuffled_themes)]
        th = r["theme"]
        wolf_w = [s for s in th["walls"] if s <= 49]
        amb_w = [s for s in th["walls"] if s >= 69]
        if idx_r % 2 == 0 and wolf_w:
            w_slot = rng.choice(wolf_w)
        elif amb_w:
            w_slot = rng.choice(amb_w)
        else:
            w_slot = rng.choice(th["walls"])
        f_slot = rng.choice(th["floors"])
        c_slot = rng.choice(th["ceils"])
        room_cfg[r["id"]] = {
            "wall": w_slot,
            "floor": f_slot,
            "ceil": c_slot,
            "slate": th["slate"] or (rng.random() < 0.35),
        }

    # Global corridor textures blend Wolf + Ambermoon cleanly
    corr_themes = [THEMES[0], THEMES[1], THEMES[2]]
    def nearest_theme_for_wall(x, y):
        best = corr_themes[0]
        best_d = 1e9
        for r in rooms:
            rcx = (r["x0"] + r["x1"]) * 0.5
            rcy = (r["y0"] + r["y1"]) * 0.5
            d = abs(x - rcx) + abs(y - rcy)
            if d < best_d:
                best_d = d
                best = r["theme"]
        return best

    # 1. Fill walls, floors, ceilings
    for y in range(H):
        for x in range(W):
            idx = y * W + x
            cell = grid[y][x]
            if cell == "W":
                # Check adjacent room first so room interior walls have that room's wall texture
                adj_rid = -1
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, 1), (1, -1), (-1, -1)):
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < W and 0 <= ny < H and room_id_grid[ny][nx] >= 0:
                        adj_rid = room_id_grid[ny][nx]
                        break
                if adj_rid >= 0:
                    w_id = room_cfg[adj_rid]["wall"]
                else:
                    th = nearest_theme_for_wall(x, y)
                    w_id = rng.choice(th["corridor_walls"])
                plane0[idx] = w_id if w_id <= 63 else 1
                wall_tex[idx] = w_id
            elif cell == "D":
                is_v = valid_doors[(x, y)]
                plane0[idx] = DOOR_VERT if is_v else DOOR_HORIZ
                # Mix classic, split, top, and swing doors
                d_oid = rng.choice([OID_DOOR_CLASSIC, OID_DOOR_CLASSIC, OID_DOOR_SPLIT, OID_DOOR_SWING, OID_DOOR_TOP])
                plane1[idx] = make_height_tag(0, 0, d_oid)
                # Pick jamb/arch texture from nearest room or corridor
                th = nearest_theme_for_wall(x, y)
                w_id = rng.choice(th["corridor_walls"])
                wall_tex[idx] = w_id
                floor_tex[idx] = th["corr_floor"]
                ceil_tex[idx] = th["corr_ceil"]
                plane2[idx] = make_p2(th["corr_floor"], th["corr_ceil"], 0)
            elif cell == "R":
                rid = room_id_grid[y][x]
                cfg = room_cfg[rid]
                plane0[idx] = area_grid[y][x] or AREA_BASE
                # Rooms are 2 levels tall (ceil_code = 2 -> z=128) to showcase Ambermoon base+upper pairs & vaults
                plane1[idx] = make_height_tag(0, 2, 0)
                floor_tex[idx] = cfg["floor"]
                ceil_tex[idx] = cfg["ceil"]
                plane2[idx] = make_p2(cfg["floor"], cfg["ceil"], 0)
                if cfg["slate"]:
                    vault_slate[idx] = 1
            elif cell == "C":
                plane0[idx] = area_grid[y][x] or AREA_BASE
                th = nearest_theme_for_wall(x, y)
                # Detect 4-way corridor intersection for Groin Vault
                n_open = sum(1 for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)) if grid[y + dy][x + dx] != "W")
                if n_open == 4:
                    plane1[idx] = make_height_tag(0, 7, OID_GROIN_VAULT)
                elif ((x + y) % 5 == 0) and n_open == 2:
                    # Occasional arched vault sections along NetHack stone corridors
                    plane1[idx] = make_height_tag(0, 7, OID_ARCHWAY)
                else:
                    plane1[idx] = make_height_tag(0, 0, 0)
                floor_tex[idx] = th["corr_floor"]
                ceil_tex[idx] = th["corr_ceil"]
                plane2[idx] = make_p2(th["corr_floor"], th["corr_ceil"], 0)

    # 2. Apply pure architectural NetHack features inside special rooms (ZERO sprites/objects!)
    for r in rooms:
        x0, y0, x1, y1 = r["x0"], r["y0"], r["x1"], r["y1"]
        cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
        cfg = room_cfg[r["id"]]

        # Round inner corners slightly on larger rooms with quarter columns / concave curves if clear of doors
        def door_near(tx, ty):
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    if grid[ty + dy][tx + dx] == "D":
                        return True
            return False

        if r["role"] == "start":
            # Raised starting threshold / dais around center if room >= 5x5
            if not door_near(cx, cy):
                plane1[cy * W + cx] = make_height_tag(6, 2, 0)  # +32 platform
                # Put a gentle stair on one cardinal side if open inside room
                for d_idx, (dx, dy) in enumerate(((0, 1), (-1, 0), (0, -1), (1, 0))):
                    sx, sy = cx + dx, cy + dy
                    if x0 <= sx <= x1 and y0 <= sy <= y1 and not door_near(sx, sy):
                        # Stair ascending toward (cx, cy): dir=0(N) means rising North (-Y) -> placed South (0,+1)
                        plane1[sy * W + sx] = make_height_tag(0, 2, OID_STAIR1_4_BASE + d_idx)
                        break

        elif r["role"] == "downstairs":
            # Sunken stepped stairwell pit (downward NetHack staircase architecture, zero objects!)
            if not door_near(cx, cy):
                plane1[cy * W + cx] = make_height_tag(1, 2, 0)  # -64 pit
                # Step down from West -> center if room space permits
                if cx - 1 >= x0 + 1 and not door_near(cx - 1, cy):
                    plane1[cy * W + (cx - 1)] = make_height_tag(7, 2, 0)  # -32 intermediate step
                if cx + 1 <= x1 - 1 and not door_near(cx + 1, cy):
                    plane1[cy * W + (cx + 1)] = make_height_tag(7, 2, 0)

        elif r["role"] == "moat_bridge":
            # Sunken moat trench spanning middle column/row with a central CELL_BRIDGE crossing
            if r["w"] >= 7:
                for yy in range(y0 + 1, y1):
                    if not door_near(cx, yy):
                        if yy == cy:
                            # Bridge W-E across sunken chasm!
                            plane1[yy * W + cx] = make_height_tag(1, 2, OID_BRIDGE_WE)
                            plane2[yy * W + cx] = make_p2(cfg["floor"], cfg["ceil"], 4)  # hcode 4 -> sp_topz=0
                        else:
                            plane1[yy * W + cx] = make_height_tag(1, 2, 0)  # -64 sunken chasm
                            floor_tex[yy * W + cx] = 52  # dark obsidian floor at bottom
            elif r["h"] >= 7:
                for xx in range(x0 + 1, x1):
                    if not door_near(xx, cy):
                        if xx == cx:
                            plane1[cy * W + xx] = make_height_tag(1, 2, OID_BRIDGE_NS)
                            plane2[cy * W + xx] = make_p2(cfg["floor"], cfg["ceil"], 4)
                        else:
                            plane1[cy * W + xx] = make_height_tag(1, 2, 0)
                            floor_tex[cy * W + xx] = 52

        elif r["role"] == "pillared_hall":
            # Corner pillars (16x16 open pillars) symmetrically placed inside room
            px0, px1 = x0 + 1, x1 - 1
            py0, py1 = y0 + 1, y1 - 1
            if px1 - px0 >= 2 and py1 - py0 >= 2:
                for px, py in ((px0, py0), (px1, py0), (px0, py1), (px1, py1)):
                    if not door_near(px, py):
                        plane1[py * W + px] = make_height_tag(0, 2, OID_PILLAR_16)
                        wall_tex[py * W + px] = cfg["wall"]

        else:
            # Normal NetHack rooms: occasionally add subtle corner columns or wall niches (no objects)
            if r["w"] >= 7 and r["h"] >= 7 and rng.random() < 0.65:
                if not door_near(x0, y0):
                    plane1[y0 * W + x0] = make_height_tag(0, 2, OID_QUARTERCOL_BASE + 1)  # NW
                if not door_near(x1, y0):
                    plane1[y0 * W + x1] = make_height_tag(0, 2, OID_QUARTERCOL_BASE + 2)  # NE
                if not door_near(x0, y1):
                    plane1[y1 * W + x0] = make_height_tag(0, 2, OID_QUARTERCOL_BASE + 4)  # SW
                if not door_near(x1, y1):
                    plane1[y1 * W + x1] = make_height_tag(0, 2, OID_QUARTERCOL_BASE + 8)  # SE

    # 3. Place Player spawn cleanly in Start Room (ONLY entity on Plane 1 — zero decorations!)
    # Note: keep height tag floor/ceil bits of spawn tile cleanly in Plane 1 if elevated, or place player on flat adjacent tile!
    # Placing player on flat floor adjacent to dais (or clear center tile) ensures SpawnPlayer (non-0x8000 oid) works natively!
    spawn_x, spawn_y = start_x, start_y
    if (plane1[spawn_y * W + spawn_x] & 0x01FF) != 0 or ((plane1[spawn_y * W + spawn_x] >> 9) & 7) != 0:
        # Pick clear flat tile in start room near center
        placed = False
        for dy in range(-2, 3):
            for dx in range(-2, 3):
                tx, ty = start_x + dx, start_y + dy
                if start_room["x0"] <= tx <= start_room["x1"] and start_room["y0"] <= ty <= start_room["y1"]:
                    if (plane1[ty * W + tx] & 0x01FF) == 0 and ((plane1[ty * W + tx] >> 9) & 7) == 0:
                        spawn_x, spawn_y = tx, ty
                        placed = True
                        break
            if placed:
                break

    # Encode spawn entity cleanly (Wait: ScanInfoPlane reads tile & 0x01FF if 0x8000, OR plain 19..22! Use plain 19 so WL_GAME spawns reliably!)
    # Wait: let's keep ceil_code=2 even on spawn tile using make_height_tag(0, 2, PLAYER_NORTH) (42..specifics say 1..259 are entities)!
    # Pick facing direction with longest unobstructed open sightline in Start Room
    best_dir = PLAYER_NORTH
    best_dist = -1
    for p_dir, (dx, dy) in ((PLAYER_NORTH, (0, -1)), (PLAYER_EAST, (1, 0)), (PLAYER_SOUTH, (0, 1)), (PLAYER_WEST, (-1, 0))):
        d_len = 0
        tx, ty = spawn_x + dx, spawn_y + dy
        while 0 <= tx < W and 0 <= ty < H and grid[ty][tx] == "R":
            d_len += 1
            tx += dx
            ty += dy
        if d_len > best_dist:
            best_dist = d_len
            best_dir = p_dir

    plane1[spawn_y * W + spawn_x] = make_height_tag(0, 2, best_dir)

    return {
        "name": "NetHack Dungeon",
        "plane0": plane0,
        "plane1": plane1,
        "plane2": plane2,
        "wall_tex": wall_tex,
        "floor_tex": floor_tex,
        "ceil_tex": ceil_tex,
        "vault_slate": vault_slate,
        "rooms": rooms,
        "grid": grid,
        "spawn": (spawn_x, spawn_y),
    }


def write_outputs(out_game_dir, map_data, backup_dir=None):
    p0 = map_data["plane0"]
    p1 = map_data["plane1"]
    p2 = map_data["plane2"]

    c0 = carmack_compress_chunk(rlew_compress(p0))
    c1 = carmack_compress_chunk(rlew_compress(p1))
    c2 = carmack_compress_chunk(rlew_compress(p2))

    # Build Map 0 header + optionally preserve old Map 0 as Map 1 from backup
    gm = bytearray(b"TED5v1.0")
    hdr_off0 = len(gm)
    name0 = map_data["name"].encode("ascii", "replace")[:15].ljust(16, b"\x00")
    off0_p0 = hdr_off0 + 38
    off0_p1 = off0_p0 + len(c0)
    off0_p2 = off0_p1 + len(c1)
    gm.extend(struct.pack("<3i3H2H16s", off0_p0, off0_p1, off0_p2, len(c0), len(c1), len(c2), W, H, name0))
    gm.extend(c0)
    gm.extend(c1)
    gm.extend(c2)

    # Preserve previous Wolfmoon3D Lv1 into Map 1 if backup exists
    hdr_off1 = hdr_off0
    old_wtx0 = None
    if backup_dir and os.path.isfile(os.path.join(backup_dir, "MAPHEAD.WL6")) and os.path.isfile(os.path.join(backup_dir, "GAMEMAPS.WL6")):
        bmh = open(os.path.join(backup_dir, "MAPHEAD.WL6"), "rb").read()
        bgm = open(os.path.join(backup_dir, "GAMEMAPS.WL6"), "rb").read()
        boff = struct.unpack_from("<i", bmh, 2)[0]
        if boff >= 0:
            bp0, bp1, bp2, bl0, bl1, bl2, bw, bh, bname = struct.unpack_from("<3i3H2H16s", bgm, boff)
            bc0 = bgm[bp0:bp0 + bl0]
            bc1 = bgm[bp1:bp1 + bl1]
            bc2 = bgm[bp2:bp2 + bl2] if bl2 > 0 and bp2 > 0 else carmack_compress_chunk(rlew_compress([0] * MAP_CELLS))
            hdr_off1 = len(gm)
            np0 = hdr_off1 + 38
            np1 = np0 + len(bc0)
            np2 = np1 + len(bc1)
            gm.extend(struct.pack("<3i3H2H16s", np0, np1, np2, len(bc0), len(bc1), len(bc2), bw, bh, bname))
            gm.extend(bc0)
            gm.extend(bc1)
            gm.extend(bc2)
        bwt_path = os.path.join(backup_dir, "WMTEX.WL6")
        if os.path.isfile(bwt_path):
            bwt = open(bwt_path, "rb").read()
            if len(bwt) >= 6 + MAP_CELLS and bwt[:4] == b"WMTX":
                old_wtx0 = bwt[6:6 + MAP_CELLS]

    offsets = [hdr_off0] + ([hdr_off1] * 59) + ([-1] * 40)
    mh = struct.pack("<H100i", RLEW_TAG, *offsets)

    open(os.path.join(out_game_dir, "MAPHEAD.WL6"), "wb").write(mh)
    open(os.path.join(out_game_dir, "GAMEMAPS.WL6"), "wb").write(gm)

    # Write WMTEX.WL6 (100 maps base byte array + WMX2 v5 with full uint16 wall/floor/ceil + slate)
    wt = bytearray(6 + 100 * MAP_CELLS)
    wt[0:4] = b"WMTX"
    struct.pack_into("<H", wt, 4, 100)
    wtex = map_data["wall_tex"]
    ftex = map_data["floor_tex"]
    ctex = map_data["ceil_tex"]
    vslate = map_data["vault_slate"]

    for y in range(H):
        for x in range(W):
            i = y * W + x
            wt[6 + i] = wtex[i] if wtex[i] <= 255 else 0
    if old_wtx0 is not None:
        wt[6 + MAP_CELLS:6 + 2 * MAP_CELLS] = old_wtx0

    # WMX2 v5 extended section for Map 0
    tex_recs = []
    vs_recs = []
    for y in range(H):
        for x in range(W):
            i = y * W + x
            if wtex[i] > 0 or ftex[i] > 0 or ctex[i] > 0:
                tex_recs.append((x, y, wtex[i], ftex[i], ctex[i]))
            if vslate[i]:
                vs_recs.append((x, y, 1))

    wmx2 = bytearray()
    wmx2.extend(struct.pack("<4sHHH", b"WMX2", 5, 1, 0))  # ver=5, mcnt=1, mapIdx=0
    wmx2.extend(struct.pack("<H", 0))  # nLt = 0
    wmx2.extend(struct.pack("<H", 0))  # nSp = 0
    wmx2.extend(struct.pack("<H", len(tex_recs)))
    for tx, ty, w_id, f_id, c_id in tex_recs:
        wmx2.extend(struct.pack("<BBHHH", tx, ty, w_id, f_id, c_id))
    wmx2.extend(struct.pack("<H", len(vs_recs)))
    for tx, ty, st in vs_recs:
        wmx2.extend(struct.pack("<BBB", tx, ty, st))
    wmx2.extend(struct.pack("<H", 0))  # nDt = 0

    wt.extend(wmx2)
    open(os.path.join(out_game_dir, "WMTEX.WL6"), "wb").write(wt)

    # Round-trip check Plane 0 & Plane 1
    chunk = gm[off0_p0:off0_p0 + len(c0)]
    exp_len = struct.unpack_from("<H", chunk, 0)[0]
    dec0 = rlew_expand(carmack_expand(chunk[2:], exp_len)[1:], RLEW_TAG, MAP_CELLS)
    assert dec0 == p0, "Plane 0 round-trip mismatch!"
    return len(gm), len(wt), len(tex_recs), len(vs_recs)


def print_ascii(map_data):
    grid = map_data["grid"]
    sx, sy = map_data["spawn"]
    p1 = map_data["plane1"]
    for y in range(H):
        row = []
        for x in range(W):
            c = grid[y][x]
            if (x, y) == (sx, sy):
                row.append("@")
            elif c == "D":
                row.append("+")
            elif c == "W":
                row.append("#")
            elif c == "C":
                oid = p1[y * W + x] & 0x01FF
                if oid == OID_GROIN_VAULT:
                    row.append("*")
                elif oid == OID_ARCHWAY:
                    row.append("^")
                else:
                    row.append(".")
            else:
                tag = p1[y * W + x]
                oid = tag & 0x01FF
                fc = (tag >> 9) & 7
                if oid in (OID_BRIDGE_WE, OID_BRIDGE_NS, OID_BRIDGE_FULL):
                    row.append("=")
                elif oid == OID_PILLAR_16:
                    row.append("O")
                elif OID_STAIR1_4_BASE <= oid <= OID_STAIR1_4_BASE + 3:
                    row.append("<")
                elif fc == 1 or fc == 7:
                    row.append("~")
                elif fc == 6:
                    row.append("_")
                else:
                    row.append(" ")
        line = "".join(row)
        if any(ch != "#" for ch in line):
            print(f"{y:2d} {line}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=int(time.time()) & 0xFFFFFFFF)
    args = ap.parse_args()

    rng = random.Random(args.seed)
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    game_dir = os.path.join(base_dir, "game")
    backup_dir = os.path.join(base_dir, "tools", "backup_maps")

    mdata = generate_nethack_dungeon(rng)
    gm_sz, wt_sz, n_tx, n_vs = write_outputs(game_dir, mdata, backup_dir=backup_dir)
    print(f"Seed: {args.seed} | Rooms: {len(mdata['rooms'])} | Spawn: {mdata['spawn']}")
    for r in mdata["rooms"]:
        print(f"  Room {r['id']} ({r['role']:13s}) [{r['x0']}..{r['x1']}, {r['y0']}..{r['y1']}] {r['w']}x{r['h']} - {r['theme']['name']}")
    print(f"Written GAMEMAPS.WL6 ({gm_sz} B), WMTEX.WL6 ({wt_sz} B, texRecs={n_tx}, slateRecs={n_vs})")
    print_ascii(mdata)
