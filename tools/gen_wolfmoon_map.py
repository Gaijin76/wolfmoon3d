#!/usr/bin/env python3
"""Generate Wolfmoon3D Map 0 (MAPHEAD.WL6 + GAMEMAPS.WL6) compatible with Wolf4GW."""

import math
import os
import struct
from collections import deque

W = 64
H = 64
RLEW_TAG = 0xABCD
NEARTAG = 0xA7
FARTAG = 0xA8

WALL_GREY_BRICK = 1
DOOR_VERT = 90   # N-S wall, separates W and E (flanked N & S by solid walls)
DOOR_HORIZ = 91  # W-E wall, separates N and S (flanked W & E by solid walls)
AREA_CENTER = 107
AREA_OUTER = 108

PLAYER_NORTH = 19
PLAYER_SOUTH = 21
STAT_CHANDELIER = 27  # SPR_STAT_4 (non-blocking, lights up area)
TAG_HEIGHT_BIT = 0x8000
STAIR1_4_BASE = 300   # + sdir (0=N, 1=E, 2=S, 3=W)
STAIR5_8_BASE = 304   # + sdir (0=N, 1=E, 2=S, 3=W)
SLOPE1_4_BASE = 308   # + sdir (0=N, 1=E, 2=S, 3=W) inclined plane +0..+32
SLOPE5_8_BASE = 312   # + sdir (0=N, 1=E, 2=S, 3=W) inclined plane +32..+64
SLOPE_FULL_BASE = 316 # + sdir (0=N, 1=E, 2=S, 3=W) steep inclined plane +0..+64


def make_height_tag(floor_code=0, ceil_code=0, obj=0):
    return TAG_HEIGHT_BIT | ((ceil_code & 7) << 12) | ((floor_code & 7) << 9) | (obj & 0x01FF)


def rlew_compress(words, rlew_tag=RLEW_TAG):
    out = [len(words) * 2]  # 2-byte expanded length word expected by CA_RLEWexpand(+1)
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
    """Produce a valid Carmackized plane chunk: uint16 expanded_bytes + payload."""
    expanded_bytes = len(rlew_words) * 2
    payload = bytearray()
    for w in rlew_words:
        hi = (w >> 8) & 0xFF
        lo = w & 0xFF
        if hi == NEARTAG or hi == FARTAG:
            # Escape word whose high byte matches a Carmack tag (count == 0)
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


def build_wolfmoon_map():
    plane0 = [WALL_GREY_BRICK] * (W * H)
    plane1 = [0] * (W * H)

    def set0(x, y, val):
        plane0[y * W + x] = val

    def get0(x, y):
        return plane0[y * W + x]

    def set1(x, y, val):
        plane1[y * W + x] = val

    def carve_rect(x0, y0, x1, y1, val):
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                set0(x, y, val)

    # 1. Central room: 16x16 open cells (x=24..39, y=24..39)
    carve_rect(24, 24, 39, 39, AREA_CENTER)

    # 2. Eight outer 5x5 rooms (2 on each side of the central 16x16 room)
    carve_rect(24, 18, 28, 22, AREA_OUTER)  # N1
    carve_rect(35, 18, 39, 22, AREA_OUTER)  # N2
    carve_rect(24, 41, 28, 45, AREA_OUTER)  # S1
    carve_rect(35, 41, 39, 45, AREA_OUTER)  # S2
    carve_rect(18, 24, 22, 28, AREA_OUTER)  # W1
    carve_rect(18, 35, 22, 39, AREA_OUTER)  # W2
    carve_rect(41, 24, 45, 28, AREA_OUTER)  # E1
    carve_rect(41, 35, 45, 39, AREA_OUTER)  # E2

    # 3. Corridors uniting each side's pair of 5x5 rooms
    carve_rect(29, 20, 34, 20, AREA_OUTER)  # North pair (N1 <-> N2)
    carve_rect(29, 43, 34, 43, AREA_OUTER)  # South pair (S1 <-> S2)
    carve_rect(20, 29, 20, 34, AREA_OUTER)  # West pair  (W1 <-> W2)
    carve_rect(43, 29, 43, 34, AREA_OUTER)  # East pair  (E1 <-> E2)

    # 4. Corner 90-degree corridors uniting adjacent side rooms
    # NW corner (N1 <-> W1) via turn at (20, 20)
    carve_rect(20, 20, 23, 20, AREA_OUTER)
    carve_rect(20, 20, 20, 23, AREA_OUTER)
    # NE corner (N2 <-> E1) via turn at (43, 20)
    carve_rect(40, 20, 43, 20, AREA_OUTER)
    carve_rect(43, 20, 43, 23, AREA_OUTER)
    # SW corner (S1 <-> W2) via turn at (20, 43)
    carve_rect(20, 43, 23, 43, AREA_OUTER)
    carve_rect(20, 40, 20, 43, AREA_OUTER)
    # SE corner (S2 <-> E2) via turn at (43, 43)
    carve_rect(40, 43, 43, 43, AREA_OUTER)
    carve_rect(43, 40, 43, 43, AREA_OUTER)

    # 5. Roughly circular 2-tile-wide outer corridor surrounding everything
    cx, cy = 31.5, 31.5
    ring_cells = set()
    for y in range(2, H - 2):
        for x in range(2, W - 2):
            r = math.hypot(x - cx, y - cy)
            if 19.0 <= r <= 21.3:
                set0(x, y, AREA_OUTER)
                ring_cells.add((x, y))

    # 6. Connect each of the 8 outer 5x5 rooms to the circular ring corridor
    for x in (26, 37):
        y = 17
        while y > 2 and (x, y) not in ring_cells:
            set0(x, y, AREA_OUTER)
            y -= 1
        y = 46
        while y < H - 2 and (x, y) not in ring_cells:
            set0(x, y, AREA_OUTER)
            y += 1

    for y in (26, 37):
        x = 17
        while x > 2 and (x, y) not in ring_cells:
            set0(x, y, AREA_OUTER)
            x -= 1
        x = 46
        while x < W - 2 and (x, y) not in ring_cells:
            set0(x, y, AREA_OUTER)
            x += 1

    # 7. Place 2 doors on each side of the central 16x16 room (moved 1 cell away from each corner staircase)
    doors = []

    # 8. Info Plane: player start on central room walkway overlooking 10x10 basin + chandeliers
    set1(31, 25, PLAYER_SOUTH)

    lamps = []
    for lx, ly in lamps:
        assert get0(lx, ly) >= AREA_CENTER, f"Lamp ({lx},{ly}) not on open floor"
        assert (lx, ly) != (31, 25), "Lamp overlaps player start"
        set1(lx, ly, STAT_CHANDELIER)

    # 9. Central 16x16 outer belt (x=24..39, y=24..39): raise ceiling by +0.5 level (ceilz=160, ccode=5)
    # so the 128..160 vault band stays cleanly above the 96..128 wall arches.
    for y in range(24, 40):
        for x in range(24, 40):
            existing = plane1[y * W + x]
            set1(x, y, make_height_tag(floor_code=0, ceil_code=5, obj=existing))

    # Central 10x10 (x=27..36, y=27..36): floor -1 level (-64), open night sky (ceil_code=6 -> TH_SKY, ceilz=192)
    for y in range(27, 37):
        for x in range(27, 37):
            raw = plane1[y * W + x]
            existing = raw & 0x01FF if (raw & TAG_HEIGHT_BIT) else raw
            set1(x, y, make_height_tag(floor_code=1, ceil_code=6, obj=existing))

    # 9b. Four 3x2 climbs along each side of the 10x10 sunken pit:
    #     N & S remain 4-step stone stairs; W & E are converted into smooth inclined ramps (CELL_SLOPE)
    for x in range(30, 33):
        set1(x, 28, make_height_tag(floor_code=1, ceil_code=6, obj=STAIR1_4_BASE + 0))  # North lower
        set1(x, 27, make_height_tag(floor_code=1, ceil_code=6, obj=STAIR5_8_BASE + 0))  # North upper
        set1(x, 35, make_height_tag(floor_code=1, ceil_code=6, obj=STAIR1_4_BASE + 2))  # South lower
        set1(x, 36, make_height_tag(floor_code=1, ceil_code=6, obj=STAIR5_8_BASE + 2))  # South upper
    for y in range(30, 33):
        set1(28, y, make_height_tag(floor_code=1, ceil_code=6, obj=SLOPE1_4_BASE + 3))  # West ramp lower
        set1(27, y, make_height_tag(floor_code=1, ceil_code=6, obj=SLOPE5_8_BASE + 3))  # West ramp upper
        set1(35, y, make_height_tag(floor_code=1, ceil_code=6, obj=SLOPE1_4_BASE + 1))  # East ramp lower
        set1(36, y, make_height_tag(floor_code=1, ceil_code=6, obj=SLOPE5_8_BASE + 1))  # East ramp upper

    # 9c. Central spiral staircase ("scala a chiocciola") in the middle of the 10x10 courtyard (x=30..33, y=30..33)
    # wrapping clockwise around a 2x2 central stone core (31..32, 31..32):
    #   SW (30,33) pit entry (-64) -> W flight (30,32)->(30,31) (-64 -> 0) -> NW landing (30,30) (0)
    #   -> N flight (31,30)->(32,30) (0 -> +64) -> NE landing (33,30) (+64)
    #   -> E flight (33,31)->(33,32) (+64 -> +128) -> SE/S top landing (33,33) & (32,33) (+128)
    for cy in (31, 32):
        for cx in (31, 32):
            set0(cx, cy, WALL_GREY_BRICK)
            set1(cx, cy, 0)

    # West flight (climbing North, sdir=0): -64 -> 0
    set1(30, 32, make_height_tag(floor_code=1, ceil_code=6, obj=STAIR1_4_BASE + 0))
    set1(30, 31, make_height_tag(floor_code=1, ceil_code=6, obj=STAIR5_8_BASE + 0))
    set1(30, 30, make_height_tag(floor_code=0, ceil_code=6))  # NW landing (0)

    # North flight (climbing East, sdir=1): 0 -> +64
    set1(31, 30, make_height_tag(floor_code=0, ceil_code=6, obj=STAIR1_4_BASE + 1))
    set1(32, 30, make_height_tag(floor_code=0, ceil_code=6, obj=STAIR5_8_BASE + 1))
    set1(33, 30, make_height_tag(floor_code=4, ceil_code=6))  # NE landing (+64)

    # East flight (climbing South, sdir=2): +64 -> +128
    set1(33, 31, make_height_tag(floor_code=4, ceil_code=6, obj=STAIR1_4_BASE + 2))
    set1(33, 32, make_height_tag(floor_code=4, ceil_code=6, obj=STAIR5_8_BASE + 2))
    set1(33, 33, make_height_tag(floor_code=5, ceil_code=6))  # SE top landing (+128)
    set1(32, 33, make_height_tag(floor_code=5, ceil_code=6))  # S top overlook (+128)

    # 9d. Inclined corner L-corridors (all 4 elbows):
    #     NW (N1 <-> W1 via (20,20)): descends 0 -> -64 -> 0
    set1(22, 20, make_height_tag(floor_code=1, ceil_code=0, obj=SLOPE5_8_BASE + 1))  # ascends East: -32 -> 0
    set1(21, 20, make_height_tag(floor_code=1, ceil_code=0, obj=SLOPE1_4_BASE + 1))  # ascends East: -64 -> -32
    set1(20, 20, make_height_tag(floor_code=1, ceil_code=0))                         # sunken curved corner (-64)
    set1(20, 21, make_height_tag(floor_code=1, ceil_code=0, obj=SLOPE1_4_BASE + 2))  # ascends South: -64 -> -32
    set1(20, 22, make_height_tag(floor_code=1, ceil_code=0, obj=SLOPE5_8_BASE + 2))  # ascends South: -32 -> 0

    #     NE (N2 <-> E1 via (43,20)): ascends 0 -> +64 -> 0
    set1(41, 20, make_height_tag(floor_code=0, ceil_code=0, obj=SLOPE1_4_BASE + 1))  # ascends East: 0 -> +32
    set1(42, 20, make_height_tag(floor_code=0, ceil_code=0, obj=SLOPE5_8_BASE + 1))  # ascends East: +32 -> +64
    set1(43, 20, make_height_tag(floor_code=4, ceil_code=0))                         # raised curved corner (+64)
    set1(43, 21, make_height_tag(floor_code=0, ceil_code=0, obj=SLOPE5_8_BASE + 0))  # ascends North: +32 -> +64
    set1(43, 22, make_height_tag(floor_code=0, ceil_code=0, obj=SLOPE1_4_BASE + 0))  # ascends North: 0 -> +32

    #     SW (S1 <-> W2 via (20,43)): climbs steep 0 -> +128 to elbow, then holds +128 into W2
    set1(22, 43, make_height_tag(floor_code=0, ceil_code=0, obj=SLOPE_FULL_BASE + 3))  # ascends West: 0 -> +64
    set1(21, 43, make_height_tag(floor_code=4, ceil_code=0, obj=SLOPE_FULL_BASE + 3))  # ascends West: +64 -> +128
    set1(20, 43, make_height_tag(floor_code=5, ceil_code=0))                           # curved corner at quota 2 (+128)
    set1(20, 42, make_height_tag(floor_code=5, ceil_code=0))                           # holds +128
    set1(20, 41, make_height_tag(floor_code=5, ceil_code=0))                           # holds +128
    set1(20, 40, make_height_tag(floor_code=5, ceil_code=7))                           # exits into W2 at quota 2 (+128) with lower arch (160..192)

    #     SE (S2 <-> E2 via (43,43)): climbs 0 -> +64 to elbow, then half-slope +64 -> +128 into E2
    set1(42, 43, make_height_tag(floor_code=0, ceil_code=0, obj=SLOPE_FULL_BASE + 1))  # ascends East: 0 -> +64
    set1(43, 43, make_height_tag(floor_code=4, ceil_code=0))                           # curved corner at quota 1 (+64)
    set1(43, 42, make_height_tag(floor_code=4, ceil_code=0, obj=SLOPE1_4_BASE + 0))    # ascends North: +64 -> +96
    set1(43, 41, make_height_tag(floor_code=4, ceil_code=0, obj=SLOPE5_8_BASE + 0))    # ascends North: +96 -> +128
    set1(43, 40, make_height_tag(floor_code=5, ceil_code=7))                           # exits into E2 at quota 2 (+128) with lower arch (160..192)

    # 10. All eight outer 5x5 rooms: raise entire ceiling to level 3 (ceilz=192)
    outer_rooms = [
        (24, 18, 28, 22),  # N1
        (35, 18, 39, 22),  # N2
        (24, 41, 28, 45),  # S1
        (35, 41, 39, 45),  # S2
        (18, 24, 22, 28),  # W1
        (18, 35, 22, 39),  # W2
        (41, 24, 45, 28),  # E1
        (41, 35, 45, 39),  # E2
    ]
    for rx0, ry0, rx1, ry1 in outer_rooms:
        for ry in range(ry0, ry1 + 1):
            for rx in range(rx0, rx1 + 1):
                existing = plane1[ry * W + rx]
                set1(rx, ry, make_height_tag(floor_code=0, ceil_code=3, obj=existing))

    # 11. On each side of the central 16x16 room:
    #   - One 5x5 room has ONLY the ground-level connecting door at the center of its wall (no stairs/arch hole).
    #   - The other 5x5 room has ONLY the corner staircase + 1x1x1 landing (+64) + level-2 arched tunnel (+64, arch 96..128) (no door).
    def add_room_connection(door_side, x0, y0, has_stair):
        specs = {
            "S": ((0, 1), 2, (1, 0), 1, DOOR_HORIZ, (0, 4)),
            "N": ((0, -1), 0, (-1, 0), 3, DOOR_HORIZ, (4, 0)),
            "E": ((1, 0), 1, (0, -1), 0, DOOR_VERT, (4, 4)),
            "W": ((-1, 0), 3, (0, 1), 2, DOOR_VERT, (0, 0)),
        }
        (fx, fy), fdir, (lx, ly), ldir, dtile, (rx, ry) = specs[door_side]
        cx, cy = x0 + rx, y0 + ry
        p2x, p2y = cx + 2 * lx, cy + 2 * ly
        wx, wy = p2x + fx, p2y + fy
        if has_stair:
            # Right perpendicular wall stair1_4 -> right corner (+32) -> stair5_8 left -> 1x1x1 (+64)
            # and three level-2 arched windows (+64, arch 96..128) spaced by 1 solid cell along the wall.
            set1(cx - fx, cy - fy, make_height_tag(floor_code=0, ceil_code=3, obj=STAIR1_4_BASE + fdir))
            set1(cx, cy, make_height_tag(floor_code=6, ceil_code=3))
            set1(cx + lx, cy + ly, make_height_tag(floor_code=0, ceil_code=3, obj=STAIR5_8_BASE + ldir))
            set1(p2x, p2y, make_height_tag(floor_code=4, ceil_code=3))
            for k in (-2, 0, 2):
                ax, ay = wx + k * lx, wy + k * ly
                set0(ax, ay, AREA_OUTER)
                set1(ax, ay, make_height_tag(floor_code=4, ceil_code=7))
        else:
            # Ground-level connecting door at the center, plus two side arched windows (+64, arch 96..128)
            set0(wx, wy, dtile)
            doors.append((wx, wy, dtile))
            for k in (-2, 2):
                ax, ay = wx + k * lx, wy + k * ly
                set0(ax, ay, AREA_OUTER)
                set1(ax, ay, make_height_tag(floor_code=4, ceil_code=7))

    add_room_connection("S", 24, 18, has_stair=False)  # N1: door
    add_room_connection("S", 35, 18, has_stair=True)   # N2: stair + upper arch
    add_room_connection("N", 24, 41, has_stair=True)   # S1: stair + upper arch
    add_room_connection("N", 35, 41, has_stair=False)  # S2: door
    add_room_connection("E", 18, 24, has_stair=True)   # W1: stair + upper arch
    add_room_connection("E", 18, 35, has_stair=False)  # W2: door
    add_room_connection("W", 41, 24, has_stair=False)  # E1: door
    add_room_connection("W", 41, 35, has_stair=True)   # E2: stair + upper arch

    # Sanity checks on geometry & connectivity
    def is_door_jamb(jx, jy):
        if get0(jx, jy) == WALL_GREY_BRICK:
            return True
        t1 = plane1[jy * W + jx]
        return bool((t1 & TAG_HEIGHT_BIT) and ((t1 >> 9) & 7) == 4)

    for dx, dy, dtile in doors:
        if dtile == DOOR_HORIZ:
            assert is_door_jamb(dx - 1, dy) and is_door_jamb(dx + 1, dy)
            assert {get0(dx, dy - 1), get0(dx, dy + 1)} == {AREA_CENTER, AREA_OUTER}
        else:
            assert is_door_jamb(dx, dy - 1) and is_door_jamb(dx, dy + 1)
            assert {get0(dx - 1, dy), get0(dx + 1, dy)} == {AREA_CENTER, AREA_OUTER}

    def bfs(area_val):
        pts = [(x, y) for y in range(H) for x in range(W) if get0(x, y) == area_val]
        seen = {pts[0]}
        q = deque([pts[0]])
        while q:
            cx0, cy0 = q.popleft()
            for nx, ny in ((cx0 - 1, cy0), (cx0 + 1, cy0), (cx0, cy0 - 1), (cx0, cy0 + 1)):
                if 0 <= nx < W and 0 <= ny < H and get0(nx, ny) == area_val and (nx, ny) not in seen:
                    seen.add((nx, ny))
                    q.append((nx, ny))
        assert len(seen) == len(pts), f"Area {area_val} disconnected: {len(seen)} != {len(pts)}"
        return len(pts)

    n_center = bfs(AREA_CENTER)
    n_outer = bfs(AREA_OUTER)
    assert n_center == 16 * 16 - 4

    return plane0, plane1, n_center, n_outer


def write_map_files(out_dir, plane0, plane1):
    r0 = rlew_compress(plane0)
    r1 = rlew_compress(plane1)
    r2 = rlew_compress([0] * (W * H))

    c0 = carmack_compress_chunk(r0)
    c1 = carmack_compress_chunk(r1)
    c2 = carmack_compress_chunk(r2)

    header_magic = b"TED5v1.0"
    p0_off = len(header_magic)
    p1_off = p0_off + len(c0)
    p2_off = p1_off + len(c1)
    map_hdr_off = p2_off + len(c2)

    map_name = b"Wolfmoon3D Lv1\x00\x00"
    assert len(map_name) == 16
    map_hdr = struct.pack(
        "<3i3H2H16s",
        p0_off, p1_off, p2_off,
        len(c0), len(c1), len(c2),
        W, H,
        map_name,
    )

    gamemaps_bytes = header_magic + c0 + c1 + c2 + map_hdr
    offsets = [map_hdr_off] * 60 + [-1] * 40
    maphead_bytes = struct.pack("<H100i", RLEW_TAG, *offsets)

    mh_path = os.path.join(out_dir, "MAPHEAD.WL6")
    gm_path = os.path.join(out_dir, "GAMEMAPS.WL6")
    with open(mh_path, "wb") as f:
        f.write(maphead_bytes)
    with open(gm_path, "wb") as f:
        f.write(gamemaps_bytes)

    # Verify round-trip read using exact ID_CA.CPP decompression logic
    with open(mh_path, "rb") as f:
        mh_read = f.read()
    with open(gm_path, "rb") as f:
        gm_read = f.read()

    assert len(mh_read) == 402
    rtag = struct.unpack_from("<H", mh_read, 0)[0]
    off0 = struct.unpack_from("<i", mh_read, 2)[0]
    rp0, rp1, rp2, rl0, rl1, rl2, rw, rh, rname = struct.unpack_from("<3i3H2H16s", gm_read, off0)
    assert rw == 64 and rh == 64

    for idx, (pos, clen, orig) in enumerate([(rp0, rl0, plane0), (rp1, rl1, plane1)]):
        chunk = gm_read[pos:pos + clen]
        exp_len = struct.unpack_from("<H", chunk, 0)[0]
        c_words = carmack_expand(chunk[2:], exp_len)
        dec = rlew_expand(c_words[1:], rtag, W * H)
        assert dec == orig, f"Plane {idx} round-trip mismatch!"

    return mh_path, gm_path, len(gamemaps_bytes)


def print_ascii(plane0, plane1):
    for y in range(8, 56):
        row = []
        for x in range(8, 56):
            t = plane0[y * W + x]
            raw_o = plane1[y * W + x]
            o = raw_o & 0x01FF if (raw_o & TAG_HEIGHT_BIT) else raw_o
            if o in (PLAYER_NORTH, PLAYER_SOUTH):
                row.append("P")
            elif o == STAT_CHANDELIER:
                row.append("*")
            elif t == WALL_GREY_BRICK:
                row.append("#")
            elif t == DOOR_HORIZ:
                row.append("-")
            elif t == DOOR_VERT:
                row.append("|")
            elif t == AREA_CENTER:
                fcode = (raw_o >> 9) & 7 if (raw_o & TAG_HEIGHT_BIT) else 0
                if STAIR1_4_BASE <= o <= STAIR1_4_BASE + 3:
                    row.append("1")
                elif STAIR5_8_BASE <= o <= STAIR5_8_BASE + 3:
                    row.append("5")
                elif fcode == 5:
                    row.append("T")
                elif fcode == 4:
                    row.append("H")
                elif fcode == 1:
                    row.append("_")
                elif (raw_o & TAG_HEIGHT_BIT) and ((raw_o >> 12) & 7) == 3 and fcode == 0:
                    row.append("0")
                else:
                    row.append(".")
            else:
                oid = raw_o & 0x01FF if (raw_o & TAG_HEIGHT_BIT) else raw_o
                fcode = (raw_o >> 9) & 7 if (raw_o & TAG_HEIGHT_BIT) else 0
                if STAIR1_4_BASE <= oid <= STAIR1_4_BASE + 3:
                    row.append("1")
                elif STAIR5_8_BASE <= oid <= STAIR5_8_BASE + 3:
                    row.append("5")
                elif fcode == 6:
                    row.append("h")
                elif fcode == 4:
                    row.append("H")
                elif raw_o & TAG_HEIGHT_BIT:
                    row.append("^")
                else:
                    row.append("o")
        print(f"{y:2d} " + "".join(row))


if __name__ == "__main__":
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out_dir = os.path.join(base_dir, "game")
    p0, p1, nc, no = build_wolfmoon_map()
    mh, gm, gm_size = write_map_files(out_dir, p0, p1)
    print(f"Generated {mh} (402 bytes) and {gm} ({gm_size} bytes)")
    print(f"Central area tiles: {nc} (16x16), Outer connected area tiles: {no}")
    print_ascii(p0, p1)
