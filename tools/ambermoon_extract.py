#!/usr/bin/env python3
"""
Ambermoon Advanced + Wolf3D VSWAP Extractor, Quantizer & Pack Builder for Wolfmoon3D.

Extracts Ambermoon 3D assets (2Wall3D, 3Wall3D, 2Overlay3D, 3Overlay3D, Floors,
2Object3D, 3Object3D, Palettes, Lab_data) from Ambermoon.net-Linux.tar.gz,
decodes original Wolf3D VSWAP_WOLF3D_ORIG.WL6 walls/sprites/sounds, and builds:
  - game/VSWAP.WL6  (up to 511 wall/floor/door tiles + compiled sprites + sounds)
  - game/WMPAL.WL6  (768-byte VGA 0..63 palette)
  - game/WMUPTEX.WL6 (upper-wall texture mapping & category metadata)
  - src/GAMEPAL.CPP (C++ default palette matching WMPAL.WL6)
  - tools/wolfmoon_pal.json & tools/wolfmoon_assets_meta.json (for the web editor)
"""

import io
import json
import os
import struct
import tarfile
import zipfile
import zlib

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(TOOLS_DIR)
TAR_PATH = os.path.join(PROJECT_DIR, "Ambermoon.net-Linux.tar.gz")
CACHE_DIR = os.path.join(TOOLS_DIR, "ambermoon_cache")
ADV_ZIP_PATH = os.path.join(CACHE_DIR, "adv_data.zip")
ORIG_VSWAP_PATH = os.path.join(TOOLS_DIR, "VSWAP_WOLF3D_ORIG.WL6")
DEFAULT_PROJECT_PATH = os.path.join(TOOLS_DIR, "asset_project.json")
PACKS_DIR = os.path.join(TOOLS_DIR, "packs")
CUSTOM_ASSETS_DIR = os.path.join(PROJECT_DIR, "editor", "custom_assets")

CUSTOM_CATEGORY_DIRS = {
    "walls": "walls",
    "muri": "walls",
    "doors": "doors",
    "porte": "doors",
    "floors": "floors",
    "pavimenti": "floors",
    "entities": "entities",
    "entita": "entities",
    "sprites": "entities",
    "mostri": "entities",
    "monsters": "entities",
}

# Original Wolfenstein 3D VGA 6-bit palette (from GAMEPAL.CPP)
GAMEPAL_ORIG_VGA63 = [
  0,0,0, 0,0,42, 0,42,0, 0,42,42, 42,0,0, 42,0,42, 42,21,0, 42,42,42,
  21,21,21, 21,21,63, 21,63,21, 21,63,63, 63,21,21, 63,21,63, 63,63,21, 63,63,63,
  59,59,59, 55,55,55, 52,52,52, 48,48,48, 45,45,45, 42,42,42, 38,38,38, 35,35,35,
  31,31,31, 28,28,28, 25,25,25, 21,21,21, 18,18,18, 14,14,14, 11,11,11, 8,8,8,
  63,0,0, 59,0,0, 56,0,0, 53,0,0, 50,0,0, 47,0,0, 44,0,0, 41,0,0,
  38,0,0, 34,0,0, 31,0,0, 28,0,0, 25,0,0, 22,0,0, 19,0,0, 16,0,0,
  63,54,54, 63,46,46, 63,39,39, 63,31,31, 63,23,23, 63,16,16, 63,8,8, 63,0,0,
  63,42,23, 63,38,16, 63,34,8, 63,30,0, 57,27,0, 51,24,0, 45,21,0, 39,19,0,
  63,63,54, 63,63,46, 63,63,39, 63,63,31, 63,62,23, 63,61,16, 63,61,8, 63,61,0,
  57,54,0, 51,49,0, 45,43,0, 39,39,0, 33,33,0, 28,27,0, 22,21,0, 16,16,0,
  52,63,23, 49,63,16, 45,63,8, 40,63,0, 36,57,0, 32,51,0, 29,45,0, 24,39,0,
  54,63,54, 47,63,46, 39,63,39, 32,63,31, 24,63,23, 16,63,16, 8,63,8, 0,63,0,
  0,63,0, 0,59,0, 0,56,0, 0,53,0, 1,50,0, 1,47,0, 1,44,0, 1,41,0,
  1,38,0, 1,34,0, 1,31,0, 1,28,0, 1,25,0, 1,22,0, 1,19,0, 1,16,0,
  54,63,63, 46,63,63, 39,63,63, 31,63,62, 23,63,63, 16,63,63, 8,63,63, 0,63,63,
  0,57,57, 0,51,51, 0,45,45, 0,39,39, 0,33,33, 0,28,28, 0,22,22, 0,16,16,
  23,47,63, 16,44,63, 8,42,63, 0,39,63, 0,35,57, 0,31,51, 0,27,45, 0,23,39,
  54,54,63, 46,47,63, 39,39,63, 31,32,63, 23,24,63, 16,16,63, 8,9,63, 0,1,63,
  0,0,63, 0,0,59, 0,0,56, 0,0,53, 0,0,50, 0,0,47, 0,0,44, 0,0,41,
  0,0,38, 0,0,34, 0,0,31, 0,0,28, 0,0,25, 0,0,22, 0,0,19, 0,0,16,
  10,10,10, 63,56,13, 63,53,9, 63,51,6, 63,48,2, 63,45,0, 45,8,63, 42,0,63,
  38,0,57, 32,0,51, 29,0,45, 24,0,39, 20,0,33, 17,0,28, 13,0,22, 10,0,16,
  63,54,63, 63,46,63, 63,39,63, 63,31,63, 63,23,63, 63,16,63, 63,8,63, 63,0,63,
  56,0,57, 50,0,51, 45,0,45, 39,0,39, 33,0,33, 27,0,28, 22,0,22, 16,0,16,
  63,58,55, 63,56,52, 63,54,49, 63,53,47, 63,51,44, 63,49,41, 63,47,39, 63,46,36,
  63,44,32, 63,41,28, 63,39,24, 60,37,23, 58,35,22, 55,34,21, 52,32,20, 50,31,19,
  47,30,18, 45,28,17, 42,26,16, 40,25,15, 39,24,14, 36,23,13, 34,22,12, 32,20,11,
  29,19,10, 27,18,9, 23,16,8, 21,15,7, 18,14,6, 16,12,6, 14,11,5, 10,8,3,
  24,0,25, 0,25,25, 0,24,24, 0,0,7, 0,0,11, 12,9,4, 18,0,18, 20,0,20,
  0,0,13, 7,7,7, 19,19,19, 23,23,23, 16,16,16, 12,12,12, 13,13,13, 54,61,61,
  46,58,58, 39,55,55, 29,50,50, 18,48,48, 8,45,45, 8,44,44, 0,41,41, 0,38,38,
  0,35,35, 0,33,33, 0,31,31, 0,30,30, 0,29,29, 0,28,28, 0,27,27, 38,0,34,
]

# Menu / UI indices used by WL_MENU.CPP / wl_menu.h (optional legacy mode)
MENU_RESERVED_INDICES = [0, 15, 0x13, 0x17, 0x23, 0x29, 0x2B, 0x2C, 0x2D, 0x47, 0x4A, 0x7F]

# Symbolic sprite shadow key (#00FF80, RGB 0,255,128): collision-free in Ambermoon & Wolf3D assets
# and visually distinct from magenta (#FF00FF / #980088) sprite transparency.
# Mapped to reserved palette slot 254 (WMPAL gives it a dark shadow tone when opt_shadows==false;
# WL_DRAW.CPP skips index 254 on sprites when opt_shadows==true).
SHADOW_KEY_RGB = (0, 255, 128)
SHADOW_PAL_INDEX = 254
SHADOW_FALLBACK_RGB = (34, 17, 0)


def is_shadow_key_rgb(r, g, b):
    return abs(r - SHADOW_KEY_RGB[0]) <= 4 and abs(g - SHADOW_KEY_RGB[1]) <= 4 and abs(b - SHADOW_KEY_RGB[2]) <= 4


def vga63_to_rgb255(pal63):
    return [
        (
            round(pal63[i * 3] * 255 / 63),
            round(pal63[i * 3 + 1] * 255 / 63),
            round(pal63[i * 3 + 2] * 255 / 63),
        )
        for i in range(256)
    ]


GAMEPAL_ORIG_RGB255 = vga63_to_rgb255(GAMEPAL_ORIG_VGA63)


def ensure_adv_zip():
    """Extract Ambermoon Advanced data ZIP from Ambermoon.net-Linux.tar.gz once into cache."""
    if os.path.isfile(ADV_ZIP_PATH):
        return ADV_ZIP_PATH
    if not os.path.isfile(TAR_PATH):
        raise FileNotFoundError(f"Ambermoon archive not found: {TAR_PATH}")
    os.makedirs(CACHE_DIR, exist_ok=True)
    with tarfile.open(TAR_PATH, "r:gz") as tf:
        f = tf.extractfile("Ambermoon.net")
        if f is None:
            raise RuntimeError("Ambermoon.net binary not found inside tar.gz")
        bin_data = f.read()

    # Locate the Ambermoon Advanced ZIP (contains 67 files including 2Wall3D.amb & >6MB)
    start = 0
    best_zip = None
    while True:
        i = bin_data.find(b"PK\x05\x06", start)
        if i == -1:
            break
        if i + 22 <= len(bin_data):
            clen = struct.unpack_from("<H", bin_data, i + 20)[0]
            if i + 22 + clen <= len(bin_data):
                cd_size, cd_off = struct.unpack_from("<II", bin_data, i + 12)
                zs = i - cd_size - cd_off
                ze = i + 22 + clen
                if 0 <= zs < i and bin_data[zs:zs + 2] == b"PK":
                    try:
                        zf = zipfile.ZipFile(io.BytesIO(bin_data[zs:ze]))
                        names = zf.namelist()
                        if "2Wall3D.amb" in names and "Palettes.amb" in names:
                            if best_zip is None or (ze - zs) > len(best_zip):
                                best_zip = bin_data[zs:ze]
                    except zipfile.BadZipFile:
                        pass
        start = i + 4
    if best_zip is None:
        raise RuntimeError("Could not locate Ambermoon Advanced data ZIP inside Ambermoon.net")
    tmp = ADV_ZIP_PATH + ".tmp"
    with open(tmp, "wb") as out:
        out.write(best_zip)
    os.replace(tmp, ADV_ZIP_PATH)
    return ADV_ZIP_PATH


def _jh_crypt(buf, key):
    out = bytearray(buf)
    k = key & 0xFFFF
    for i in range(0, len(out), 2):
        if i + 1 < len(out):
            w = ((out[i] << 8) | out[i + 1]) ^ k
            out[i] = (w >> 8) & 0xFF
            out[i + 1] = w & 0xFF
        else:
            out[i] ^= (k >> 8) & 0xFF
        k = ((k << 4) + k + 87) & 0xFFFF
    return bytes(out)


def _lob_decomp(buf, uncomp_sz):
    out = bytearray()
    pos = 0
    n = len(buf)
    while len(out) < uncomp_sz and pos < n:
        flags = buf[pos]
        pos += 1
        for _ in range(8):
            if len(out) >= uncomp_sz:
                break
            if flags & 0x80:
                if pos >= n:
                    break
                out.append(buf[pos])
                pos += 1
            else:
                if pos + 1 >= n:
                    break
                b1 = buf[pos]
                b2 = buf[pos + 1]
                pos += 2
                length = (b1 & 0x0F) + 3
                offset = ((b1 << 4) & 0xFF00) | b2
                cpos = len(out) - offset
                for _ in range(length):
                    out.append(out[cpos])
                    cpos += 1
            flags = (flags << 1) & 0xFF
    return bytes(out)


def _decode_amb(raw_amb):
    magic = raw_amb[:4]
    count = struct.unpack_from(">H", raw_amb, 4)[0]
    sizes = struct.unpack_from(f">{count}I", raw_amb, 6)
    off = 6 + 4 * count
    res = []
    for idx, sz in enumerate(sizes):
        sub = raw_amb[off:off + sz]
        off += sz
        if sz == 0:
            res.append(b"")
            continue
        key = idx + 1
        if magic == b"AMNC":
            sub = _jh_crypt(sub, key)
        if len(sub) >= 4 and sub[:4] in (b"\x01LOB", b"VOL1"):
            hdr = struct.unpack_from(">I", sub, 4)[0]
            ltype, usz = hdr >> 24, hdr & 0xFFFFFF
            if magic == b"AMNP":
                sub = _jh_crypt(sub[8:], key)[4:]
            else:
                sub = sub[12:]
            if ltype == 6:
                res.append(_lob_decomp(sub, usz))
            else:
                res.append(sub[:usz])
        elif magic == b"AMNP":
            res.append(_jh_crypt(sub[4:], key))
        else:
            res.append(sub)
    return res


def _decode_palette32(pal_bytes):
    cols = []
    for i in range(32):
        w = struct.unpack_from(">H", pal_bytes, i * 2)[0]
        cols.append((((w >> 8) & 0xF) * 17, ((w >> 4) & 0xF) * 17, (w & 0xF) * 17))
    return cols


def _read_planar(buf, width, height, bpp=4, block_w=None):
    if block_w is None:
        block_w = width
    bytes_per_plane_row = (block_w + 7) // 8
    num_blocks = 1 if block_w == width else (width + block_w - 1) // block_w
    pixels = [0] * (width * height)
    base_off = 0
    for y in range(height):
        for bx in range(num_blocks):
            bit_idx = 0
            byte_in_blk = 0
            for px in range(block_w):
                x = bx * block_w + px
                if x < width:
                    c = 0
                    for pl in range(bpp):
                        b = buf[base_off + pl * bytes_per_plane_row + byte_in_blk]
                        if b & (1 << (7 - bit_idx)):
                            c |= (1 << pl)
                    pixels[y * width + x] = c
                bit_idx += 1
                if bit_idx == 8:
                    bit_idx = 0
                    byte_in_blk += 1
            base_off += bpp * bytes_per_plane_row
    return pixels


def _parse_lab(b):
    p = 0
    wall_h, flags = struct.unpack_from(">HH", b, p); p += 4
    c_col, f_col, c_tex, f_tex = struct.unpack_from("BBBB", b, p); p += 4
    n_obj = struct.unpack_from(">H", b, p)[0]; p += 2
    p += n_obj * (2 + 8 * 8)
    n_oinfo = struct.unpack_from(">H", b, p)[0]; p += 2
    oinfos = []
    for _ in range(n_oinfo):
        oflags, otex, nframes, ocol, ow, oh, mw, mh = struct.unpack_from(">IHBBBBHH", b, p); p += 14
        oinfos.append((oflags, otex, nframes, ocol, ow, oh, mw, mh))
    n_walls = struct.unpack_from(">H", b, p)[0]; p += 2
    winfos = []
    for _ in range(n_walls):
        wflags, wtex, wauto, wcol, novl = struct.unpack_from(">IBBBB", b, p); p += 8
        ovl_list = []
        for _ in range(novl):
            blend, otex2, ox, oy, oww, ohh = struct.unpack_from("BBBBBB", b, p); p += 6
            ovl_list.append((blend, otex2, ox, oy, oww, ohh))
        winfos.append((wflags, wtex, wauto, wcol, ovl_list))
    return dict(wall_h=wall_h, flags=flags, c_tex=c_tex, f_tex=f_tex, oinfos=oinfos, winfos=winfos)


class AmbermoonBank:
    """In-memory decoded bank of Ambermoon Advanced 3D graphics + Wolf3D VSWAP."""

    def __init__(self):
        ensure_adv_zip()
        zf = zipfile.ZipFile(ADV_ZIP_PATH, "r")
        self.palettes = [_decode_palette32(p) for p in _decode_amb(zf.read("Palettes.amb"))]
        self.floors = _decode_amb(zf.read("Floors.amb"))
        self.walls = {2: _decode_amb(zf.read("2Wall3D.amb")), 3: _decode_amb(zf.read("3Wall3D.amb"))}
        self.overlays = {2: _decode_amb(zf.read("2Overlay3D.amb")), 3: _decode_amb(zf.read("3Overlay3D.amb"))}
        self.objects = {2: _decode_amb(zf.read("2Object3D.amb")), 3: _decode_amb(zf.read("3Object3D.amb"))}
        labs2 = _decode_amb(zf.read("2Lab_data.amb"))
        labs3 = _decode_amb(zf.read("3Lab_data.amb"))
        maps2 = _decode_amb(zf.read("2Map_data.amb"))
        maps3 = _decode_amb(zf.read("3Map_data.amb"))

        lab_to_pal = {}
        for maps in (maps2, maps3):
            for m in maps:
                if len(m) >= 12 and m[2] == 1:
                    lab_to_pal.setdefault(m[6], set()).add(m[9])

        self.wall_entries = []
        self.wall_by_id = {}
        seen_wall_variants = set()

        # First collect Lab wall+overlay entries and palette mappings
        lab_wall_default_pal = {}
        lab_wall_variants = []
        for cont, labs_set in ((2, labs2), (3, labs3)):
            for li, lb in enumerate(labs_set):
                if not lb:
                    continue
                L = _parse_lab(lb)
                p_set = sorted(lab_to_pal.get(li + 1, []))
                pal_idx = p_set[0] if p_set else (6 if cont == 2 else 15)
                for wf, wt, wa, wc, ovs in L["winfos"]:
                    if (cont, wt) not in lab_wall_default_pal:
                        lab_wall_default_pal[(cont, wt)] = pal_idx
                    if ovs:
                        ov_sig = tuple(ovs)
                        sig = (cont, wt, ov_sig)
                        if sig not in seen_wall_variants:
                            seen_wall_variants.add(sig)
                            lab_wall_variants.append((cont, wt, pal_idx, list(ovs)))

        # Add all clean base walls
        for cont in (2, 3):
            for idx, raw in enumerate(self.walls[cont]):
                if not raw:
                    continue
                wid = f"{cont}W{idx + 1}"
                pal_idx = lab_wall_default_pal.get((cont, idx + 1), 6 if cont == 2 else 15)
                ent = {
                    "id": wid,
                    "kind": "amb_wall",
                    "continent": cont,
                    "texIndex": idx + 1,
                    "overlays": [],
                    "defaultPal": pal_idx,
                    "w": 128,
                    "h": 80,
                    "label": f"{cont}W{idx + 1}",
                }
                self.wall_entries.append(ent)
                self.wall_by_id[wid] = ent

        # Add unique wall+overlay variants (doors, windows, grates, shelves, arches)
        ov_counter = {}
        for cont, wt, pal_idx, ovs in lab_wall_variants:
            if wt < 1 or wt > len(self.walls[cont]) or not self.walls[cont][wt - 1]:
                continue
            ov_counter[(cont, wt)] = ov_counter.get((cont, wt), 0) + 1
            vnum = ov_counter[(cont, wt)]
            wid = f"{cont}W{wt}_V{vnum}"
            ov_desc = "+".join(f"O{ov[1]}" for ov in ovs)
            ent = {
                "id": wid,
                "kind": "amb_wall",
                "continent": cont,
                "texIndex": wt,
                "overlays": ovs,
                "defaultPal": pal_idx,
                "w": 128,
                "h": 80,
                "label": f"{cont}W{wt} ({ov_desc})",
            }
            self.wall_entries.append(ent)
            self.wall_by_id[wid] = ent

        # Floors
        floor_pal = {}
        for labs_set in (labs2, labs3):
            for li, lb in enumerate(labs_set):
                if not lb:
                    continue
                L = _parse_lab(lb)
                p_set = sorted(lab_to_pal.get(li + 1, []))
                pal_idx = p_set[0] if p_set else 6
                if L["f_tex"] and L["f_tex"] not in floor_pal:
                    floor_pal[L["f_tex"]] = pal_idx
                if L["c_tex"] and L["c_tex"] not in floor_pal:
                    floor_pal[L["c_tex"]] = pal_idx

        self.floor_entries = []
        self.floor_by_id = {}
        for idx, raw in enumerate(self.floors):
            if not raw:
                continue
            fid = f"F{idx + 1}"
            ent = {
                "id": fid,
                "kind": "amb_floor",
                "texIndex": idx + 1,
                "defaultPal": floor_pal.get(idx + 1, 6),
                "w": 64,
                "h": 64,
                "label": f"Floor {idx + 1}",
            }
            self.floor_entries.append(ent)
            self.floor_by_id[fid] = ent

        # 3D Objects
        obj_meta = {}
        for cont, labs_set in ((2, labs2), (3, labs3)):
            for li, lb in enumerate(labs_set):
                if not lb:
                    continue
                L = _parse_lab(lb)
                p_set = sorted(lab_to_pal.get(li + 1, []))
                pal_idx = p_set[0] if p_set else (6 if cont == 2 else 15)
                for oflags, otex, nframes, ocol, ow, oh, mw, mh in L["oinfos"]:
                    if (cont, otex) not in obj_meta and ow > 0 and oh > 0 and nframes > 0:
                        obj_meta[(cont, otex)] = (pal_idx, nframes, ow, oh)

        self.object_entries = []
        self.object_by_id = {}
        for cont in (2, 3):
            for idx, raw in enumerate(self.objects[cont]):
                if not raw or (cont, idx + 1) not in obj_meta:
                    continue
                pal_idx, nf, ow, oh = obj_meta[(cont, idx + 1)]
                oid = f"{cont}O{idx + 1}"
                ent = {
                    "id": oid,
                    "kind": "amb_obj",
                    "continent": cont,
                    "texIndex": idx + 1,
                    "nframes": nf,
                    "frameW": ow,
                    "frameH": oh,
                    "defaultPal": pal_idx,
                    "w": ow * nf,
                    "h": oh,
                    "label": f"{cont}O{idx + 1} ({ow}x{oh}" + (f" x{nf}f)" if nf > 1 else ")"),
                }
                self.object_entries.append(ent)
                self.object_by_id[oid] = ent

        # Original Wolf3D VSWAP
        self.wolf_walls = []   # list of (tile_id 1..53, light_rgba_bytes, dark_rgba_bytes)
        self.wolf_sprites = [] # list of (spr_idx 0..N-1, rgba_bytes)
        self.wolf_sounds = []  # list of raw bytes
        if os.path.isfile(ORIG_VSWAP_PATH):
            self._load_orig_vswap(ORIG_VSWAP_PATH)

        # Custom PNG assets bank (custom_assets/<category>/<subfolder>/<file>.png)
        self.custom_entries = []
        self.custom_by_id = {}
        self._custom_rgba_cache = {}
        ensure_custom_assets_dirs()
        self.scan_custom_assets()

    def _load_orig_vswap(self, path):
        raw = open(path, "rb").read()
        n, spr_start, snd_start = struct.unpack_from("<HHH", raw, 0)
        offs = struct.unpack_from(f"<{n}I", raw, 6)
        lens = struct.unpack_from(f"<{n}H", raw, 6 + 4 * n)

        def page_to_rgba(chunk_idx):
            off = offs[chunk_idx]
            ln = lens[chunk_idx]
            out = bytearray(64 * 64 * 4)
            if off == 0 or ln < 4096 or off + 4096 > len(raw):
                return bytes(out)
            for col in range(64):
                for row in range(64):
                    pi = raw[off + col * 64 + row]
                    r, g, b = GAMEPAL_ORIG_RGB255[pi]
                    di = (row * 64 + col) * 4
                    out[di] = r
                    out[di + 1] = g
                    out[di + 2] = b
                    out[di + 3] = 255
            return bytes(out)

        num_tiles = spr_start // 2
        for t in range(1, num_tiles + 1):
            light = page_to_rgba((t - 1) * 2)
            dark = page_to_rgba((t - 1) * 2 + 1)
            self.wolf_walls.append({"id": f"WOLF_W{t}", "tile": t, "light": light, "dark": dark})

        for si in range(spr_start, snd_start):
            chunk = raw[offs[si]:offs[si] + lens[si]] if offs[si] > 0 and lens[si] > 0 else b""
            rgba = decode_vswap_sprite(chunk, GAMEPAL_ORIG_RGB255)
            self.wolf_sprites.append({"id": f"WOLF_S{si - spr_start}", "sprIdx": si - spr_start, "rgba": rgba})

        for si in range(snd_start, n):
            if offs[si] > 0 and lens[si] > 0:
                self.wolf_sounds.append(raw[offs[si]:offs[si] + lens[si]])
            else:
                self.wolf_sounds.append(b"")

    def render_ambermoon_rgba(self, asset_id, pal_override=None):
        """Return (w, h, rgba_bytes) for an Ambermoon wall, floor, or object."""
        if asset_id in self.wall_by_id:
            ent = self.wall_by_id[asset_id]
            pal_i = (pal_override if pal_override is not None else ent["defaultPal"]) - 1
            pal = self.palettes[pal_i] if 0 <= pal_i < len(self.palettes) else self.palettes[0]
            cont = ent["continent"]
            raw = self.walls[cont][ent["texIndex"] - 1]
            pxs = _read_planar(raw, 128, 80, bpp=4, block_w=8)
            rgba = bytearray(128 * 80 * 4)
            for i, pv in enumerate(pxs):
                r, g, b = pal[pv]
                rgba[i * 4:i * 4 + 4] = bytes((r, g, b, 255))
            ovl_bank = self.overlays[cont]
            for blend, otex, opx, opy, ow, oh in ent["overlays"]:
                if 1 <= otex <= len(ovl_bank) and ovl_bank[otex - 1]:
                    opxs = _read_planar(ovl_bank[otex - 1], ow, oh, bpp=4, block_w=8)
                    for yy in range(oh):
                        for xx in range(ow):
                            pv = opxs[yy * ow + xx]
                            if pv != 0 and 0 <= opx + xx < 128 and 0 <= opy + yy < 80:
                                r, g, b = pal[pv]
                                di = ((opy + yy) * 128 + (opx + xx)) * 4
                                rgba[di:di + 4] = bytes((r, g, b, 255))
            return 128, 80, bytes(rgba)

        if asset_id in self.floor_by_id:
            ent = self.floor_by_id[asset_id]
            pal_i = (pal_override if pal_override is not None else ent["defaultPal"]) - 1
            pal = self.palettes[pal_i] if 0 <= pal_i < len(self.palettes) else self.palettes[0]
            raw = self.floors[ent["texIndex"] - 1]
            pxs = _read_planar(raw, 64, 64, bpp=4, block_w=None)
            rgba = bytearray(64 * 64 * 4)
            for i, pv in enumerate(pxs):
                r, g, b = pal[pv]
                rgba[i * 4:i * 4 + 4] = bytes((r, g, b, 255))
            return 64, 64, bytes(rgba)

        if asset_id in self.object_by_id:
            ent = self.object_by_id[asset_id]
            pal_i = (pal_override if pal_override is not None else ent["defaultPal"]) - 1
            pal = self.palettes[pal_i] if 0 <= pal_i < len(self.palettes) else self.palettes[0]
            raw = self.objects[ent["continent"]][ent["texIndex"] - 1]
            ow, oh, nf = ent.get("frameW", ent["w"]), ent.get("frameH", ent["h"]), ent["nframes"]
            bpp = max(1, min(5, round((len(raw) * 8) / (nf * ow * oh))))
            sheet_w = ow * nf
            rgba = bytearray(sheet_w * oh * 4)
            frame_bytes = ((ow + 7) // 8) * bpp * oh
            for f in range(nf):
                chunk = raw[f * frame_bytes:(f + 1) * frame_bytes]
                if len(chunk) < frame_bytes:
                    break
                pxs = _read_planar(chunk, ow, oh, bpp=bpp, block_w=8)
                x_off = f * ow
                for yy in range(oh):
                    src_row = yy * ow
                    dst_row = yy * sheet_w + x_off
                    for xx in range(ow):
                        pv = pxs[src_row + xx]
                        if pv != 0:
                            r, g, b = pal[pv]
                            di = (dst_row + xx) * 4
                            rgba[di:di + 4] = bytes((r, g, b, 255))
            return sheet_w, oh, bytes(rgba)

        raise KeyError(f"Unknown Ambermoon asset ID: {asset_id}")

    def render_wolf_rgba(self, asset_id):
        if asset_id.startswith("WOLF_W"):
            idx = int(asset_id[6:]) - 1
            if 0 <= idx < len(self.wolf_walls):
                return 64, 64, self.wolf_walls[idx]["light"]
        if asset_id.startswith("WOLF_S"):
            idx = int(asset_id[6:])
            if 0 <= idx < len(self.wolf_sprites):
                return 64, 64, self.wolf_sprites[idx]["rgba"]
        raise KeyError(f"Unknown Wolf3D asset ID: {asset_id}")

    def scan_custom_assets(self):
        """Rescan custom_assets/ subfolders and return indexed PNG metadata entries."""
        ensure_custom_assets_dirs()
        entries = []
        by_id = {}
        base_real = os.path.realpath(CUSTOM_ASSETS_DIR)
        if os.path.isdir(base_real):
            for root, dirs, files in os.walk(base_real):
                dirs.sort(key=lambda s: s.lower())
                files.sort(key=lambda s: s.lower())
                for fname in files:
                    if not fname.lower().endswith(".png"):
                        continue
                    full = os.path.join(root, fname)
                    rel = os.path.relpath(full, base_real).replace(os.sep, "/")
                    parts = rel.split("/")
                    cat_dir = "other"
                    subfolder = ""
                    if len(parts) >= 2:
                        p0 = parts[0].lower()
                        if p0 in CUSTOM_CATEGORY_DIRS:
                            cat_dir = CUSTOM_CATEGORY_DIRS[p0]
                            # Preserve top folder name if it was an alias like "mostri" outside entities/
                            if p0 in ("mostri", "monsters", "sprites"):
                                subfolder = "/".join(parts[:-1])
                            else:
                                subfolder = "/".join(parts[1:-1])
                        else:
                            subfolder = "/".join(parts[:-1])
                    dims = read_png_dimensions(full)
                    if not dims:
                        continue
                    w, h = dims
                    stem = os.path.splitext(fname)[0]
                    cid = f"CUSTOM:{rel}"
                    ent = {
                        "id": cid,
                        "relpath": rel,
                        "catDir": cat_dir,
                        "subfolder": subfolder,
                        "name": stem,
                        "label": stem,
                        "w": w,
                        "h": h,
                    }
                    entries.append(ent)
                    by_id[cid] = ent
        self.custom_entries = entries
        self.custom_by_id = by_id
        return entries

    def render_custom_rgba(self, asset_id):
        """Decode a custom PNG asset into (w, h, rgba_bytes), cached by mtime."""
        if not asset_id.startswith("CUSTOM:"):
            raise KeyError(f"Invalid custom asset ID: {asset_id}")
        rel = asset_id[len("CUSTOM:"):].replace("\\", "/").lstrip("/")
        base_real = os.path.realpath(CUSTOM_ASSETS_DIR)
        full = os.path.realpath(os.path.join(base_real, rel))
        if not (full.startswith(base_real + os.sep) and os.path.isfile(full)):
            raise FileNotFoundError(f"Custom asset non trovato: {asset_id}")
        mtime = os.path.getmtime(full)
        cached = self._custom_rgba_cache.get(full)
        if cached and cached[0] == mtime:
            return cached[1], cached[2], cached[3]
        w, h, rgba = load_png_rgba(full)
        self._custom_rgba_cache[full] = (mtime, w, h, rgba)
        return w, h, rgba


def ensure_custom_assets_dirs():
    """Create starter category subfolders under custom_assets/ if absent."""
    for sub in ("walls", "doors", "floors", "entities", "entities/mostri", "entities/oggetti"):
        os.makedirs(os.path.join(CUSTOM_ASSETS_DIR, sub), exist_ok=True)


def read_png_dimensions(path):
    """Fast O(1) PNG header reader returning (width, height) or None."""
    try:
        with open(path, "rb") as f:
            hdr = f.read(24)
        if len(hdr) < 24 or hdr[:8] != b"\x89PNG\r\n\x1a\n" or hdr[12:16] != b"IHDR":
            return None
        w, h = struct.unpack(">II", hdr[16:24])
        if w <= 0 or h <= 0 or w > 16384 or h > 16384:
            return None
        return w, h
    except OSError:
        return None


def _paeth_predictor(a, b, c):
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def _unfilter_scanlines(raw_data, offset, pw, ph, channels, bit_depth):
    bpp = max(1, (channels * bit_depth + 7) // 8)
    row_bytes = (pw * channels * bit_depth + 7) // 8
    rows = []
    prev = bytearray(row_bytes)
    pos = offset
    for _ in range(ph):
        ftype = raw_data[pos]
        pos += 1
        scan = bytearray(raw_data[pos:pos + row_bytes])
        pos += row_bytes
        if ftype == 1:
            for i in range(bpp, row_bytes):
                scan[i] = (scan[i] + scan[i - bpp]) & 0xFF
        elif ftype == 2:
            for i in range(row_bytes):
                scan[i] = (scan[i] + prev[i]) & 0xFF
        elif ftype == 3:
            for i in range(row_bytes):
                a = scan[i - bpp] if i >= bpp else 0
                scan[i] = (scan[i] + ((a + prev[i]) >> 1)) & 0xFF
        elif ftype == 4:
            for i in range(row_bytes):
                a = scan[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                scan[i] = (scan[i] + _paeth_predictor(a, b, c)) & 0xFF
        elif ftype != 0:
            raise ValueError(f"Unsupported PNG filter type {ftype}")
        rows.append(scan)
        prev = scan
    return rows, pos


def _unpack_row_samples(scan, pw, channels, bit_depth):
    total_vals = pw * channels
    if bit_depth == 8:
        return list(scan[:total_vals])
    if bit_depth == 16:
        return [struct.unpack_from(">H", scan, i * 2)[0] for i in range(total_vals)]
    mask = (1 << bit_depth) - 1
    out = []
    bit_pos = 0
    for _ in range(total_vals):
        byte_idx = bit_pos >> 3
        shift = 8 - bit_depth - (bit_pos & 7)
        out.append((scan[byte_idx] >> shift) & mask)
        bit_pos += bit_depth
    return out


def load_png_rgba(path):
    """Pure-Python PNG decoder supporting color types 0, 2, 3 (PLTE+tRNS), 4, 6 & Adam7."""
    with open(path, "rb") as f:
        data = f.read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"Not a PNG file: {path}")

    pos = 8
    ihdr = None
    plte = []
    trns = b""
    idat_parts = []
    while pos + 8 <= len(data):
        length = struct.unpack_from(">I", data, pos)[0]
        tag = data[pos + 4:pos + 8]
        chunk_data = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if tag == b"IHDR":
            ihdr = struct.unpack(">IIBBBBB", chunk_data)
        elif tag == b"PLTE":
            plte = [(chunk_data[i], chunk_data[i + 1], chunk_data[i + 2]) for i in range(0, len(chunk_data) - 2, 3)]
        elif tag == b"tRNS":
            trns = chunk_data
        elif tag == b"IDAT":
            idat_parts.append(chunk_data)
        elif tag == b"IEND":
            break

    if ihdr is None:
        raise ValueError(f"Missing IHDR in PNG: {path}")
    w, h, bit_depth, color_type, comp, flt, interlace = ihdr
    if comp != 0 or flt != 0:
        raise ValueError(f"Unsupported PNG compression/filter in {path}")
    ch_map = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
    if color_type not in ch_map:
        raise ValueError(f"Unsupported PNG color type {color_type} in {path}")
    channels = ch_map[color_type]

    raw_stream = zlib.decompress(b"".join(idat_parts))
    rgba = bytearray(w * h * 4)

    gray_max = (1 << bit_depth) - 1 if bit_depth < 8 else 255
    trns_gray = struct.unpack(">H", trns[:2])[0] if color_type == 0 and len(trns) >= 2 else None
    trns_rgb = struct.unpack(">HHH", trns[:6]) if color_type == 2 and len(trns) >= 6 else None
    scale16 = (lambda v: v >> 8) if bit_depth == 16 else (lambda v: v)

    def put_pixel(x, y, s, idx0):
        di = (y * w + x) * 4
        if color_type == 6:
            rgba[di:di + 4] = bytes((scale16(s[idx0]), scale16(s[idx0 + 1]), scale16(s[idx0 + 2]), scale16(s[idx0 + 3])))
        elif color_type == 4:
            g = scale16(s[idx0])
            rgba[di:di + 4] = bytes((g, g, g, scale16(s[idx0 + 1])))
        elif color_type == 2:
            r0, g0, b0 = s[idx0], s[idx0 + 1], s[idx0 + 2]
            a = 0 if (trns_rgb is not None and (r0, g0, b0) == trns_rgb) else 255
            rgba[di:di + 4] = bytes((scale16(r0), scale16(g0), scale16(b0), a))
        elif color_type == 0:
            v0 = s[idx0]
            a = 0 if (trns_gray is not None and v0 == trns_gray) else 255
            g = scale16(v0) if bit_depth >= 8 else round(v0 * 255 / gray_max)
            rgba[di:di + 4] = bytes((g, g, g, a))
        elif color_type == 3:
            pi = s[idx0]
            r, g, b = plte[pi] if pi < len(plte) else (0, 0, 0)
            a = trns[pi] if pi < len(trns) else 255
            rgba[di:di + 4] = bytes((r, g, b, a))

    if interlace == 0:
        passes = [(0, 0, 1, 1, w, h)]
    elif interlace == 1:
        adam7 = [(0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4), (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2)]
        passes = []
        for x0, y0, dx, dy in adam7:
            pw = (w - x0 + dx - 1) // dx if w > x0 else 0
            ph = (h - y0 + dy - 1) // dy if h > y0 else 0
            if pw > 0 and ph > 0:
                passes.append((x0, y0, dx, dy, pw, ph))
    else:
        raise ValueError(f"Unsupported PNG interlace method {interlace} in {path}")

    off = 0
    for x0, y0, dx, dy, pw, ph in passes:
        rows, off = _unfilter_scanlines(raw_stream, off, pw, ph, channels, bit_depth)
        for py, scan in enumerate(rows):
            samples = _unpack_row_samples(scan, pw, channels, bit_depth)
            yy = y0 + py * dy
            for px in range(pw):
                put_pixel(x0 + px * dx, yy, samples, px * channels)
    return w, h, bytes(rgba)


def apply_chroma_key_rgba(rgba_bytes, w, h, key_spec, ref_xy=(0, 0)):
    """Make matching solid background color transparent for sprite-sheet crops."""
    if not key_spec:
        return rgba_bytes
    if key_spec == "corner":
        rx = max(0, min(w - 1, ref_xy[0]))
        ry = max(0, min(h - 1, ref_xy[1]))
        ri = (ry * w + rx) * 4
        if rgba_bytes[ri + 3] < 128:
            return rgba_bytes
        kr, kg, kb = rgba_bytes[ri], rgba_bytes[ri + 1], rgba_bytes[ri + 2]
    elif isinstance(key_spec, str) and key_spec.startswith("#") and len(key_spec) == 7:
        kr = int(key_spec[1:3], 16)
        kg = int(key_spec[3:5], 16)
        kb = int(key_spec[5:7], 16)
    else:
        return rgba_bytes
    out = bytearray(rgba_bytes)
    for i in range(0, len(out), 4):
        if out[i + 3] >= 128:
            if abs(out[i] - kr) <= 4 and abs(out[i + 1] - kg) <= 4 and abs(out[i + 2] - kb) <= 4:
                out[i] = 0
                out[i + 1] = 0
                out[i + 2] = 0
                out[i + 3] = 0
    return bytes(out)


def decode_vswap_sprite(chunk, pal_rgb255):
    """Decode a Wolf3D compiled t_compshape chunk into 64x64 RGBA bytes."""
    rgba = bytearray(64 * 64 * 4)
    if len(chunk) < 6:
        return bytes(rgba)
    leftpix, rightpix = struct.unpack_from("<HH", chunk, 0)
    if leftpix > rightpix or rightpix >= 64:
        return bytes(rgba)
    num_cols = rightpix - leftpix + 1
    if len(chunk) < 4 + num_cols * 2:
        return bytes(rgba)
    dataofs = struct.unpack_from(f"<{num_cols}H", chunk, 4)
    for ci, col in enumerate(range(leftpix, rightpix + 1)):
        p = dataofs[ci]
        while p + 1 < len(chunk):
            endy2 = struct.unpack_from("<H", chunk, p)[0]
            if endy2 == 0:
                break
            if p + 5 >= len(chunk):
                break
            newstart = struct.unpack_from("<h", chunk, p + 2)[0]
            starty2 = struct.unpack_from("<H", chunk, p + 4)[0]
            p += 6
            starty = starty2 >> 1
            endy = endy2 >> 1
            for row in range(max(0, starty), min(64, endy)):
                pix_off = newstart + row
                if 0 <= pix_off < len(chunk):
                    pi = chunk[pix_off]
                    r, g, b = pal_rgb255[pi]
                    di = (row * 64 + col) * 4
                    rgba[di] = r
                    rgba[di + 1] = g
                    rgba[di + 2] = b
                    rgba[di + 3] = 255
    return bytes(rgba)


def encode_vswap_sprite(indices_64x64):
    """Compile a 64x64 row-major grid of (None | int 0..255) into Wolf3D t_compshape bytes."""
    active_cols = [
        c for c in range(64)
        if any(indices_64x64[r * 64 + c] is not None for r in range(64))
    ]
    if not active_cols:
        # Empty 1-column dummy sprite
        return struct.pack("<HHHH", 0, 0, 6, 0)

    leftpix = active_cols[0]
    rightpix = active_cols[-1]
    num_cols = rightpix - leftpix + 1
    header_sz = 4 + num_cols * 2

    # First collect runs and pixel pool
    col_posts = []
    pix_pool = bytearray()
    for col in range(leftpix, rightpix + 1):
        runs = []
        r = 0
        while r < 64:
            if indices_64x64[r * 64 + col] is None:
                r += 1
                continue
            starty = r
            while r < 64 and indices_64x64[r * 64 + col] is not None:
                r += 1
            endy = r
            pool_off = len(pix_pool)
            for yy in range(starty, endy):
                pix_pool.append(indices_64x64[yy * 64 + col])
            runs.append((starty, endy, pool_off))
        col_posts.append(runs)

    # Pixel pool placed right after header, followed by column command tables
    pix_base = header_sz
    cmds = bytearray()
    dataofs = []
    for runs in col_posts:
        dataofs.append(header_sz + len(pix_pool) + len(cmds))
        for starty, endy, pool_off in runs:
            newstart = (pix_base + pool_off) - starty
            cmds.extend(struct.pack("<HhH", endy * 2, newstart, starty * 2))
        cmds.extend(struct.pack("<H", 0))

    out = bytearray()
    out.extend(struct.pack("<HH", leftpix, rightpix))
    for ofs in dataofs:
        out.extend(struct.pack("<H", ofs))
    out.extend(pix_pool)
    out.extend(cmds)
    return bytes(out)


def crop_and_resize_rgba(rgba, src_w, src_h, crop_x, crop_y, crop_w, crop_h, dst_w=64, dst_h=64, mode="nearest"):
    """Crop (crop_x, crop_y, crop_w, crop_h) from src RGBA and resize to dst_w x dst_h."""
    cx0 = max(0, min(src_w - 1, int(crop_x)))
    cy0 = max(0, min(src_h - 1, int(crop_y)))
    cw = max(1, min(src_w - cx0, int(crop_w)))
    ch = max(1, min(src_h - cy0, int(crop_h)))
    out = bytearray(dst_w * dst_h * 4)

    if mode == "box" and (cw > dst_w or ch > dst_h):
        for dy in range(dst_h):
            sy0 = cy0 + (dy * ch) / dst_h
            sy1 = cy0 + ((dy + 1) * ch) / dst_h
            iy0 = int(sy0)
            iy1 = max(iy0 + 1, min(cy0 + ch, int(sy1 + 0.999)))
            for dx in range(dst_w):
                sx0 = cx0 + (dx * cw) / dst_w
                sx1 = cx0 + ((dx + 1) * cw) / dst_w
                ix0 = int(sx0)
                ix1 = max(ix0 + 1, min(cx0 + cw, int(sx1 + 0.999)))
                sr = sg = sb = sa = cnt = 0
                opaque_cnt = 0
                for sy in range(iy0, iy1):
                    row_off = sy * src_w
                    for sx in range(ix0, ix1):
                        si = (row_off + sx) * 4
                        a = rgba[si + 3]
                        if a >= 128:
                            sr += rgba[si]
                            sg += rgba[si + 1]
                            sb += rgba[si + 2]
                            opaque_cnt += 1
                        sa += a
                        cnt += 1
                di = (dy * dst_w + dx) * 4
                if opaque_cnt * 2 >= cnt and opaque_cnt > 0:
                    out[di] = sr // opaque_cnt
                    out[di + 1] = sg // opaque_cnt
                    out[di + 2] = sb // opaque_cnt
                    out[di + 3] = 255
                else:
                    out[di + 3] = 0
        return bytes(out)

    if mode == "box" and (cw < dst_w or ch < dst_h) and not (cw == dst_w and ch == dst_h):
        # Smooth bilinear upscaling respecting pixel transparency
        for dy in range(dst_h):
            fy = cy0 + ((dy + 0.5) * ch / dst_h) - 0.5
            y0 = max(cy0, min(cy0 + ch - 1, int(fy)))
            y1 = max(cy0, min(cy0 + ch - 1, y0 + 1))
            wy = max(0.0, min(1.0, fy - y0))
            for dx in range(dst_w):
                fx = cx0 + ((dx + 0.5) * cw / dst_w) - 0.5
                x0 = max(cx0, min(cx0 + cw - 1, int(fx)))
                x1 = max(cx0, min(cx0 + cw - 1, x0 + 1))
                wx = max(0.0, min(1.0, fx - x0))
                pts = (
                    ((y0 * src_w + x0) * 4, (1.0 - wx) * (1.0 - wy)),
                    ((y0 * src_w + x1) * 4, wx * (1.0 - wy)),
                    ((y1 * src_w + x0) * 4, (1.0 - wx) * wy),
                    ((y1 * src_w + x1) * 4, wx * wy),
                )
                sr = sg = sb = wa = w_tot = 0.0
                for si, w in pts:
                    a = rgba[si + 3]
                    if a >= 128:
                        sr += rgba[si] * w
                        sg += rgba[si + 1] * w
                        sb += rgba[si + 2] * w
                        wa += w
                    w_tot += w
                di = (dy * dst_w + dx) * 4
                if wa >= 0.5 * w_tot and wa > 0.0:
                    out[di] = min(255, int(round(sr / wa)))
                    out[di + 1] = min(255, int(round(sg / wa)))
                    out[di + 2] = min(255, int(round(sb / wa)))
                    out[di + 3] = 255
                else:
                    out[di + 3] = 0
        return bytes(out)

    # Nearest-neighbor (crisp pixel art)
    for dy in range(dst_h):
        sy = cy0 + (dy * ch) // dst_h
        if sy >= cy0 + ch:
            sy = cy0 + ch - 1
        row_off = sy * src_w
        for dx in range(dst_w):
            sx = cx0 + (dx * cw) // dst_w
            if sx >= cx0 + cw:
                sx = cx0 + cw - 1
            si = (row_off + sx) * 4
            di = (dy * dst_w + dx) * 4
            out[di:di + 4] = rgba[si:si + 4]
    return bytes(out)


def place_on_canvas64(tile_rgba, tw, th, dx=0, dy=0):
    """Composite a tw x th RGBA buffer onto a transparent 64x64 RGBA canvas at (dx, dy)."""
    if tw == 64 and th == 64 and dx == 0 and dy == 0:
        return tile_rgba
    out = bytearray(64 * 64 * 4)
    for y in range(th):
        ny = dy + y
        if ny < 0 or ny >= 64:
            continue
        for x in range(tw):
            nx = dx + x
            if nx < 0 or nx >= 64:
                continue
            si = (y * tw + x) * 4
            di = (ny * 64 + nx) * 4
            out[di:di + 4] = tile_rgba[si:si + 4]
    return bytes(out)


def build_median_cut_palette(color_weights, preserve_menu_colors=False, reserve_shadow=True):
    """Build a 256-color RGB255 palette using weighted Median-Cut."""
    reserved = {0: (0, 0, 0), 15: (255, 255, 255)}
    if preserve_menu_colors:
        for idx in MENU_RESERVED_INDICES:
            reserved[idx] = GAMEPAL_ORIG_RGB255[idx]
    if reserve_shadow:
        reserved[SHADOW_PAL_INDEX] = SHADOW_FALLBACK_RGB

    free_slots = [i for i in range(256) if i not in reserved]
    target_n = len(free_slots)

    # Quantize input colors slightly to speed up clustering while keeping crisp fidelity
    items = [(rgb, w) for rgb, w in color_weights.items() if w > 0]
    if not items:
        return list(GAMEPAL_ORIG_RGB255)

    def box_range(bucket):
        rs = [c[0][0] for c in bucket]
        gs = [c[0][1] for c in bucket]
        bs = [c[0][2] for c in bucket]
        return (max(rs) - min(rs), max(gs) - min(gs), max(bs) - min(bs))

    buckets = [items]
    while len(buckets) < target_n:
        # Pick splittable bucket with largest weighted spread
        best_i = -1
        best_score = -1
        best_axis = 0
        for i, b in enumerate(buckets):
            if len(b) <= 1:
                continue
            dr, dg, db = box_range(b)
            mx = max(dr, dg, db)
            if mx == 0:
                continue
            tw = sum(x[1] for x in b)
            score = mx * (tw ** 0.35)
            if score > best_score:
                best_score = score
                best_i = i
                best_axis = 0 if dr >= dg and dr >= db else (1 if dg >= db else 2)
        if best_i < 0:
            break
        b = buckets.pop(best_i)
        b.sort(key=lambda x: x[0][best_axis])
        total_w = sum(x[1] for x in b)
        half_w = total_w * 0.5
        acc = 0
        split = 1
        for k in range(len(b) - 1):
            acc += b[k][1]
            if acc >= half_w:
                split = k + 1
                break
        buckets.append(b[:split])
        buckets.append(b[split:])

    centers = []
    for b in buckets:
        tw = sum(x[1] for x in b)
        r = round(sum(x[0][0] * x[1] for x in b) / tw)
        g = round(sum(x[0][1] * x[1] for x in b) / tw)
        b_col = round(sum(x[0][2] * x[1] for x in b) / tw)
        centers.append((max(0, min(255, r)), max(0, min(255, g)), max(0, min(255, b_col))))

    while len(centers) < target_n:
        centers.append((0, 0, 0))

    # Snap to VGA 6-bit grid & fill palette
    pal = [(0, 0, 0)] * 256
    for idx, rgb in reserved.items():
        pal[idx] = rgb
    for slot, rgb in zip(free_slots, centers[:target_n]):
        r6 = round(rgb[0] * 63 / 255)
        g6 = round(rgb[1] * 63 / 255)
        b6 = round(rgb[2] * 63 / 255)
        pal[slot] = (round(r6 * 255 / 63), round(g6 * 255 / 63), round(b6 * 255 / 63))
    return pal


def make_pal_matcher(pal_rgb255, exclude_indices=None):
    cache = {}
    excl = set(exclude_indices) if exclude_indices else {SHADOW_PAL_INDEX}
    pal_list = [(i, rgb) for i, rgb in enumerate(pal_rgb255) if i not in excl]

    def match(r, g, b):
        key = (r, g, b)
        hit = cache.get(key)
        if hit is not None:
            return hit
        best_i = 0
        best_d = 10**9
        for i, (pr, pg, pb) in pal_list:
            dr = r - pr
            dg = g - pg
            db = b - pb
            # Slight perceptual weighting
            d = dr * dr * 2 + dg * dg * 4 + db * db
            if d < best_d:
                best_d = d
                best_i = i
                if d == 0:
                    break
        cache[key] = best_i
        return best_i

    return match


def rgba_to_wall_pages(rgba, match_fn, dark_scale=0.80):
    """Convert 64x64 RGBA to (horiz_col_major_bytes, vert_col_major_bytes)."""
    horiz = bytearray(4096)
    vert = bytearray(4096)
    for col in range(64):
        for row in range(64):
            si = (row * 64 + col) * 4
            r, g, b = rgba[si], rgba[si + 1], rgba[si + 2]
            horiz[col * 64 + row] = match_fn(r, g, b)
            vert[col * 64 + row] = match_fn(int(r * dark_scale), int(g * dark_scale), int(b * dark_scale))
    return bytes(horiz), bytes(vert)


def rgba_to_sprite_grid(rgba, match_fn, shadow_index=SHADOW_PAL_INDEX):
    grid = [None] * 4096
    for i in range(4096):
        a = rgba[i * 4 + 3]
        if a >= 128:
            r, g, b = rgba[i * 4], rgba[i * 4 + 1], rgba[i * 4 + 2]
            if shadow_index is not None and is_shadow_key_rgb(r, g, b):
                grid[i] = shadow_index
            else:
                grid[i] = match_fn(r, g, b)
    return grid


def create_default_project(bank):
    """
    Create a clean pure Wolfenstein 3D starter Asset Studio project:
      - Original Wolf3D walls 1..49
      - Original 4 Wolf3D doors
      - Original Wolf3D sprites
    """
    walls = []
    for w in bank.wolf_walls[:49]:
        walls.append({
            "slot": len(walls) + 1,
            "source": w["id"],
            "name": f"Wolf Wall {w['tile']}",
            "category": "generic",
            "upperSlot": 0,
            "crop": [0, 0, 64, 64],
            "resize": "nearest",
            "palOverride": None,
        })

    # Doors (4 slots always kept at the end when exporting)
    doors = []
    for i, w in enumerate(bank.wolf_walls[49:53]):
        doors.append({
            "source": w["id"],
            "name": f"Door {i + 1}",
            "crop": [0, 0, 64, 64],
            "resize": "nearest",
            "palOverride": None,
        })

    sprites = []
    for sp in bank.wolf_sprites:
        sprites.append({
            "slot": sp["sprIdx"],
            "source": sp["id"],
            "name": f"Wolf Sprite {sp['sprIdx']}",
            "crop": [0, 0, 64, 64],
            "resize": "nearest",
            "palOverride": None,
        })

    return {
        "version": 1,
        "preserveMenuColors": False,
        "darkSideFactor": 0.80,
        "walls": walls,
        "doors": doors,
        "sprites": sprites,
    }


def list_packs():
    """Return available saved asset packs in tools/packs/*.json."""
    os.makedirs(PACKS_DIR, exist_ok=True)
    packs = []
    for fname in sorted(os.listdir(PACKS_DIR), key=lambda s: s.lower()):
        if not fname.lower().endswith(".json"):
            continue
        pid = fname[:-5]
        full = os.path.join(PACKS_DIR, fname)
        label = pid
        nw = nd = ns = 0
        try:
            data = json.loads(open(full, "r", encoding="utf-8").read())
            label = data.get("packTitle") or pid
            nw = len(data.get("walls", []))
            nd = len(data.get("doors", []))
            ns = len(data.get("sprites", []))
        except Exception:
            pass
        packs.append({"id": pid, "name": label, "walls": nw, "doors": nd, "sprites": ns})
    return packs


def decode_pixel_mask64(rle_str):
    """Decode compact RLE pixel mask (4096 chars: '.' keep, 'e' erase, 's' shadow #00FF80)."""
    if not rle_str or not isinstance(rle_str, str):
        return None
    out = []
    num = 0
    for ch in rle_str:
        if "0" <= ch <= "9":
            num = num * 10 + (ord(ch) - 48)
        elif ch in (".", "e", "s"):
            cnt = num if num > 0 else 1
            num = 0
            out.append(ch * cnt)
            if sum(len(x) for x in out) >= 4096:
                break
    s = "".join(out)
    if len(s) < 4096:
        s += "." * (4096 - len(s))
    return s[:4096]


def apply_pixel_mask64(rgba64, mask_str):
    """Apply 64x64 erase ('e' -> alpha=0) & fake shadow ('s' -> #00FF80) overrides."""
    if not mask_str or len(mask_str) < 4096:
        return rgba64
    out = bytearray(rgba64)
    for i in range(4096):
        op = mask_str[i]
        if op == "e":
            di = i * 4
            out[di] = 0
            out[di + 1] = 0
            out[di + 2] = 0
            out[di + 3] = 0
        elif op == "s":
            di = i * 4
            out[di] = SHADOW_KEY_RGB[0]
            out[di + 1] = SHADOW_KEY_RGB[1]
            out[di + 2] = SHADOW_KEY_RGB[2]
            out[di + 3] = 255
    return bytes(out)


def _resolve_tile_rgba(bank, item):
    src = item["source"]
    pal_ov = item.get("palOverride")
    if src.startswith("WOLF_"):
        sw, sh, raw_rgba = bank.render_wolf_rgba(src)
    elif src.startswith("CUSTOM:"):
        sw, sh, raw_rgba = bank.render_custom_rgba(src)
    else:
        sw, sh, raw_rgba = bank.render_ambermoon_rgba(src, pal_override=pal_ov)
    crop = item.get("crop") or [0, 0, sw, sh]
    mode = item.get("resize") or "nearest"
    ck = item.get("chromaKey")
    if ck:
        cx0 = max(0, min(sw - 1, int(crop[0])))
        cy0 = max(0, min(sh - 1, int(crop[1])))
        raw_rgba = apply_chroma_key_rgba(raw_rgba, sw, sh, ck, ref_xy=(cx0, cy0))
    dest = item.get("destRect") or [0, 0, 64, 64]
    dx = int(dest[0])
    dy = int(dest[1])
    dw = max(1, min(64, int(dest[2])))
    dh = max(1, min(64, int(dest[3])))
    scaled = crop_and_resize_rgba(raw_rgba, sw, sh, crop[0], crop[1], crop[2], crop[3], dw, dh, mode=mode)
    out64 = place_on_canvas64(scaled, dw, dh, dx, dy)
    pm = decode_pixel_mask64(item.get("pixelMask"))
    if pm:
        out64 = apply_pixel_mask64(out64, pm)
    return out64


def build_and_export(bank, project, out_game_dir=None, out_src_dir=None, out_tools_dir=None):
    out_game_dir = out_game_dir or os.path.join(PROJECT_DIR, "game")
    out_src_dir = out_src_dir or os.path.join(PROJECT_DIR, "src")
    out_tools_dir = out_tools_dir or TOOLS_DIR

    walls = project.get("walls", [])
    doors = project.get("doors", [])
    sprites = project.get("sprites", [])
    preserve_menu = bool(project.get("preserveMenuColors", False))
    dark_factor = float(project.get("darkSideFactor", 0.80))

    # Max 1019 walls + 4 doors = 1023 slots (MAXWALLTILES = 1024)
    if len(walls) + len(doors) >= 1024:
        raise ValueError(f"Troppi muri/pavimenti ({len(walls) + len(doors)} >= 1024)")

    wall_rgbas = [_resolve_tile_rgba(bank, w) for w in walls]
    door_rgbas = [_resolve_tile_rgba(bank, d) for d in doors]
    spr_rgbas = [_resolve_tile_rgba(bank, s) for s in sprites]

    # Collect weighted RGB histogram (give walls/floors slightly higher weight; exclude #00FF80 shadow key)
    color_weights = {}
    for rgba in wall_rgbas + door_rgbas:
        for i in range(0, len(rgba), 4):
            rgb = (rgba[i], rgba[i + 1], rgba[i + 2])
            color_weights[rgb] = color_weights.get(rgb, 0) + 2
    for rgba in spr_rgbas:
        for i in range(0, len(rgba), 4):
            if rgba[i + 3] >= 128:
                r, g, b = rgba[i], rgba[i + 1], rgba[i + 2]
                if not is_shadow_key_rgb(r, g, b):
                    rgb = (r, g, b)
                    color_weights[rgb] = color_weights.get(rgb, 0) + 1

    pal_rgb255 = build_median_cut_palette(color_weights, preserve_menu_colors=preserve_menu, reserve_shadow=True)
    pal_vga63 = []
    for r, g, b in pal_rgb255:
        pal_vga63.extend((round(r * 63 / 255), round(g * 63 / 255), round(b * 63 / 255)))

    matcher = make_pal_matcher(pal_rgb255)

    # Assemble VSWAP chunks:
    #   [0 .. (len(walls)+len(doors))*2 - 1] = wall/floor/door horiz+vert 4096B pages
    #   [spr_start .. snd_start - 1]        = compiled sprites
    #   [snd_start .. num_chunks - 1]       = original sounds
    chunks = []
    for rgba in wall_rgbas:
        hp, vp = rgba_to_wall_pages(rgba, matcher, dark_scale=dark_factor)
        chunks.append(hp)
        chunks.append(vp)
    for rgba in door_rgbas:
        hp, vp = rgba_to_wall_pages(rgba, matcher, dark_scale=dark_factor)
        chunks.append(hp)
        chunks.append(vp)

    spr_start = len(chunks)
    for rgba in spr_rgbas:
        grid = rgba_to_sprite_grid(rgba, matcher)
        chunks.append(encode_vswap_sprite(grid))

    snd_start = len(chunks)
    for snd in bank.wolf_sounds:
        chunks.append(snd)

    num_chunks = len(chunks)
    header_bytes = 6 + num_chunks * 4 + num_chunks * 2
    cur_off = header_bytes
    offsets = []
    lengths = []
    for ch in chunks:
        if len(ch) == 0:
            offsets.append(0)
            lengths.append(0)
        else:
            offsets.append(cur_off)
            lengths.append(len(ch))
            cur_off += len(ch)

    vswap_out = bytearray()
    vswap_out.extend(struct.pack("<HHH", num_chunks, spr_start, snd_start))
    for o in offsets:
        vswap_out.extend(struct.pack("<I", o))
    for ln in lengths:
        vswap_out.extend(struct.pack("<H", ln))
    for ch in chunks:
        if len(ch) > 0:
            vswap_out.extend(ch)
    # Pad tail by 4096 bytes so PM_Startup fread(Pages+i*4096, 4096, 1) never hits EOF short read
    vswap_out.extend(b"\x00" * 4096)

    vswap_path = os.path.join(out_game_dir, "VSWAP.WL6")
    tmp = vswap_path + ".tmp"
    open(tmp, "wb").write(vswap_out)
    os.replace(tmp, vswap_path)

    # Write WMPAL.WL6 (768 bytes VGA 0..63)
    wmpal_path = os.path.join(out_game_dir, "WMPAL.WL6")
    tmp = wmpal_path + ".tmp"
    open(tmp, "wb").write(bytes(pal_vga63))
    os.replace(tmp, wmpal_path)

    # Write src/GAMEPAL.CPP
    gamepal_cpp = ["//#define SODPAL\n\nunsigned char gamepal[768]={\n"]
    for i in range(0, 768, 16):
        row_vals = ",".join(f"{v:3d}" for v in pal_vga63[i:i + 16])
        sep = "," if i + 16 < 768 else "};"
        gamepal_cpp.append(f"  {row_vals}{sep}\n")
    gamepal_path = os.path.join(out_src_dir, "GAMEPAL.CPP")
    tmp = gamepal_path + ".tmp"
    open(tmp, "w", encoding="utf-8").write("".join(gamepal_cpp))
    os.replace(tmp, gamepal_path)

    # Write WMUPTEX.WL6 ("WMUP" + uint16 ver=1 + uint16 count + count * (uint16 upper_id, byte cat, byte flags))
    # followed by optional "SPAN" sprite animation & property trailer.
    cat_map = {"generic": 0, "base": 1, "upper": 2, "floor": 3, "door": 4}
    total_wall_slots = len(walls) + len(doors)
    wmuptex = bytearray()
    wmuptex.extend(struct.pack("<4sHH", b"WMUP", 1, total_wall_slots + 1))
    # slot 0 unused
    wmuptex.extend(struct.pack("<HBB", 0, 0, 0))
    for w in walls:
        up = int(w.get("upperSlot") or 0)
        cat = cat_map.get(w.get("category", "generic"), 0)
        wmuptex.extend(struct.pack("<HBB", up, cat, 0))
    for _ in doors:
        wmuptex.extend(struct.pack("<HBB", 0, 4, 0))

    span_records = []
    for i, sp in enumerate(sprites):
        nf = max(1, min(255, int(sp.get("animFrames") or 1)))
        seq_start = int(sp.get("animStart") if sp.get("animStart") is not None else i)
        tics = max(1, min(255, int(sp.get("animTics") or 6)))
        flg = (1 if sp.get("blocking") else 0) | (2 if sp.get("isLight") else 0) | (4 if sp.get("animPingPong") else 0)
        if nf > 1 or flg != 0:
            span_records.append((i, seq_start, nf, tics, flg, 0))
    wmuptex.extend(struct.pack("<4sH", b"SPAN", len(span_records)))
    for rec in span_records:
        wmuptex.extend(struct.pack("<HHBBBB", *rec))

    wmuptex_path = os.path.join(out_game_dir, "WMUPTEX.WL6")
    tmp = wmuptex_path + ".tmp"
    open(tmp, "wb").write(wmuptex)
    os.replace(tmp, wmuptex_path)

    # Write wolfmoon_pal.json & wolfmoon_assets_meta.json for web editor
    pal_json = {
        "rgb255": [list(c) for c in pal_rgb255],
        "vga63": pal_vga63,
    }
    open(os.path.join(out_tools_dir, "wolfmoon_pal.json"), "w", encoding="utf-8").write(json.dumps(pal_json))

    meta_walls = [
        {
            "slot": i + 1,
            "name": w.get("name", f"Wall {i + 1}"),
            "source": w["source"],
            "category": w.get("category", "generic"),
            "upperSlot": int(w.get("upperSlot") or 0),
        }
        for i, w in enumerate(walls)
    ] + [
        {
            "slot": len(walls) + i + 1,
            "name": d.get("name", f"Door {i + 1}"),
            "source": d["source"],
            "category": "door",
            "upperSlot": 0,
        }
        for i, d in enumerate(doors)
    ]
    meta_sprites = [
        {
            "slot": i,
            "name": sp.get("name", f"Sprite {i}"),
            "source": sp["source"],
            "animFrames": max(1, int(sp.get("animFrames") or 1)),
            "animStart": int(sp.get("animStart") if sp.get("animStart") is not None else i),
            "animTics": max(1, int(sp.get("animTics") or 6)),
            "animPingPong": bool(sp.get("animPingPong")),
            "blocking": bool(sp.get("blocking")),
            "isLight": bool(sp.get("isLight")),
        }
        for i, sp in enumerate(sprites)
    ]
    open(os.path.join(out_tools_dir, "wolfmoon_assets_meta.json"), "w", encoding="utf-8").write(
        json.dumps({"walls": meta_walls, "sprites": meta_sprites, "numWallTiles": total_wall_slots, "numSprites": len(sprites)}, indent=2)
    )

    return {
        "numChunks": num_chunks,
        "numWallTiles": total_wall_slots,
        "numCustomWalls": len(walls),
        "numDoors": len(doors),
        "numSprites": len(sprites),
        "numSounds": len(bank.wolf_sounds),
        "vswapBytes": len(vswap_out),
    }


if __name__ == "__main__":
    bank = AmbermoonBank()
    print(
        f"Loaded bank: {len(bank.wall_entries)} Ambermoon walls/variants, "
        f"{len(bank.floor_entries)} floors, {len(bank.object_entries)} objects, "
        f"{len(bank.wolf_walls)} Wolf walls, {len(bank.wolf_sprites)} Wolf sprites, "
        f"{len(bank.wolf_sounds)} sounds."
    )
