#!/usr/bin/env python3
"""Comprehensive extractor for all graphic assets in Ambermoon Advanced (adv_data.zip).

Decodes all graphic containers, single-LOB files, and AM2_CPU hunk UI graphics into
organized PNGs + contact sheets + manifest.json inside /home/gaijin/wolf4gw/wolfmoon3d/ambermoon_assets/.
"""

import json
import re
import struct
import sys
import zipfile
import zlib
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import ambermoon_extract as ae  # noqa: E402

OUT_ROOT = Path("/home/gaijin/wolf4gw/wolfmoon3d/ambermoon_assets")

# Extra 32-color palette (index 57, used by 3bpp combat / windgate / special effects)
# Directly extracted from Ambermoon.Data.Legacy GraphicProvider..ctor
EXTRA_UI_PAL_RGBA = [
    (0, 0, 0), (0, 17, 0), (51, 17, 0), (136, 119, 170),
    (102, 85, 136), (153, 136, 119), (187, 187, 153), (0, 0, 0),
    (0, 17, 0), (0, 17, 17), (0, 17, 34), (0, 17, 51),
    (0, 17, 68), (0, 17, 85), (0, 17, 102), (0, 17, 119),
    (0, 17, 136), (0, 17, 153), (0, 17, 170), (0, 17, 187),
    (0, 17, 204), (0, 17, 221), (0, 17, 238), (0, 17, 255),
    (0, 0, 0), (0, 0, 0), (102, 102, 85), (68, 68, 51),
    (34, 34, 34), (136, 136, 119), (170, 170, 153), (204, 204, 187),
]

# Daytime palette ID (1-based into Palettes.amb) per 1-based Combat_background.amb index (1..18)
COMBAT_BG_PALETTES = {
    1: 37, 2: 20, 3: 17, 4: 4, 5: 5, 6: 25,
    7: 22, 8: 23, 9: 26, 10: 25, 11: 26, 12: 37,
    13: 35, 14: 34, 15: 39, 16: 41, 17: 40, 18: 18,
}

# Exact CombatGraphics layout table (index 0..42): (frames, width, height, pal_index, fmt)
COMBAT_GFX_SPECS = [
    (8, 16, 16, 18, 0), (8, 16, 32, 18, 0), (6, 16, 16, 18, 0), (24, 32, 32, 18, 0),
    (12, 32, 32, 18, 0), (4, 32, 64, 18, 0), (4, 32, 32, 18, 0), (5, 16, 16, 18, 0),
    (5, 16, 16, 18, 0), (1, 32, 64, 18, 0), (1, 16, 1, 18, 0), (1, 16, 19, 18, 0),
    (1, 16, 19, 18, 0), (1, 16, 20, 18, 0), (1, 16, 20, 18, 0), (1, 16, 16, 18, 0),
    (1, 16, 15, 18, 0), (1, 16, 16, 18, 0), (1, 32, 16, 18, 0), (1, 64, 32, 18, 0),
    (1, 64, 32, 18, 0), (1, 16, 16, 18, 0), (1, 16, 16, 18, 0), (1, 32, 32, 18, 0),
    (1, 16, 16, 18, 0), (1, 16, 16, 18, 0), (1, 16, 16, 18, 0), (1, 16, 16, 18, 0),
    (1, 16, 16, 18, 0), (1, 16, 16, 18, 0), (1, 16, 16, 18, 0), (1, 16, 16, 18, 0),
    (1, 16, 16, 18, 0), (1, 16, 16, 18, 0), (1, 16, 16, 18, 0), (14, 48, 59, 18, 0),
    (4, 32, 32, 18, 0), (2, 16, 32, 18, 0), (3, 16, 43, 18, 0), (4, 32, 32, 18, 0),
    (4, 16, 13, 18, 0), (1, 32, 36, 1, 1),
    # 42: status icons (16x14 frames read until EOF)
]


# ---------------------------------------------------------------------------
# PNG encoding and composition utilities
# ---------------------------------------------------------------------------

def encode_png_rgba(w, h, rgba):
    """Encode tight RGBA bytearray/bytes (4*w*h bytes) as a PNG."""
    raw = bytearray()
    stride = w * 4
    for y in range(h):
        raw.append(0)
        raw.extend(rgba[y * stride:(y + 1) * stride])

    def chunk(tag, data):
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(raw), 6)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def write_png(path, w, h, rgba):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encode_png_rgba(w, h, rgba))


def indices_to_rgba(indices, w, h, palette, alpha=False, transparent_idx=0):
    out = bytearray(w * h * 4)
    plen = len(palette)
    for i, idx in enumerate(indices):
        o = i * 4
        if alpha and idx == transparent_idx:
            out[o:o + 4] = b"\x00\x00\x00\x00"
        else:
            r, g, b = palette[idx % plen]
            out[o] = r
            out[o + 1] = g
            out[o + 2] = b
            out[o + 3] = 255
    return out


def blit_rgba(dst, dst_w, dst_h, dx, dy, src, src_w, src_h):
    for sy in range(src_h):
        ty = dy + sy
        if ty < 0 or ty >= dst_h:
            continue
        for sx in range(src_w):
            tx = dx + sx
            if tx < 0 or tx >= dst_w:
                continue
            so = (sy * src_w + sx) * 4
            a = src[so + 3]
            if a == 0:
                continue
            do = (ty * dst_w + tx) * 4
            if a == 255:
                dst[do:do + 4] = src[so:so + 4]
            else:
                inv = 255 - a
                dst[do] = (src[so] * a + dst[do] * inv) // 255
                dst[do + 1] = (src[so + 1] * a + dst[do + 1] * inv) // 255
                dst[do + 2] = (src[so + 2] * a + dst[do + 2] * inv) // 255
                dst[do + 3] = min(255, dst[do + 3] + a)


def scale_nn_rgba(src, w, h, scale):
    if scale <= 1:
        return w, h, src
    nw, nh = w * scale, h * scale
    out = bytearray(nw * nh * 4)
    for y in range(nh):
        sy = y // scale
        for x in range(nw):
            sx = x // scale
            so = (sy * w + sx) * 4
            do = (y * nw + x) * 4
            out[do:do + 4] = src[so:so + 4]
    return nw, nh, out


def make_contact_sheet(tiles, cols, cell_w, cell_h, pad=2, bg=(22, 24, 34, 255), checker=True):
    """Build RGBA contact sheet from list of (w, h, rgba) items."""
    if not tiles:
        return 1, 1, bytearray([0, 0, 0, 0])
    rows = (len(tiles) + cols - 1) // cols
    sw = cols * (cell_w + pad) + pad
    sh = rows * (cell_h + pad) + pad
    canvas = bytearray(sw * sh * 4)
    for y in range(sh):
        for x in range(sw):
            o = (y * sw + x) * 4
            canvas[o:o + 4] = bytes(bg)
    for i, (tw, th, trgba) in enumerate(tiles):
        r, c = divmod(i, cols)
        cx = pad + c * (cell_w + pad)
        cy = pad + r * (cell_h + pad)
        if checker:
            for py in range(cell_h):
                for px in range(cell_w):
                    chk = 38 if ((px // 4 + py // 4) & 1) == 0 else 48
                    co = ((cy + py) * sw + (cx + px)) * 4
                    canvas[co] = chk
                    canvas[co + 1] = chk + 2
                    canvas[co + 2] = chk + 8
                    canvas[co + 3] = 255
        ox = cx + max(0, (cell_w - tw) // 2)
        oy = cy + max(0, (cell_h - th) // 2)
        blit_rgba(canvas, sw, sh, ox, oy, trgba, tw, th)
    return sw, sh, canvas


# ---------------------------------------------------------------------------
# Compression & Planar decoding
# ---------------------------------------------------------------------------

def decode_single_file(raw):
    """Decode single-file JH / LOB compressed Ambermoon file."""
    data = raw
    if len(data) >= 4 and data[:2] == b"JH":
        w0, w1 = struct.unpack_from(">HH", data, 0)
        data = ae._jh_crypt(data[4:], w0 ^ w1)
    if len(data) >= 12 and (data[:4] == b"\x01LOB" or data[:4] == b"VOL1"):
        val = struct.unpack_from(">I", data, 4)[0]
        usz = val & 0x00FFFFFF
        lob_type = (val >> 24) & 0xFF
        if lob_type not in (16, 17, 18):
            return ae._lob_decomp(data[12:], usz)
        raise ValueError(f"Unsupported lob_type={lob_type}")
    return data


def read_planar_graphic(buf, offset, w, h, bpp, block_w=None, palette_offset=0, alpha=False, color_key=0):
    """Exact port of Ambermoon GraphicReader.ReadPaletteGraphic."""
    bw = w if block_w is None else block_w
    bw_al = (bw + 15) & ~15
    w_al = (w + 15) & ~15
    row_bytes_block = bw_al // 8
    total_bytes = (w_al * bpp * h + 7) // 8
    chunk = buf[offset:offset + total_bytes]
    pixels = bytearray(w * h)
    bit_pos = 0
    byte_pos = 0
    row_off = 0
    num_blocks = 1 if bw == w else (w + bw - 1) // bw
    for y in range(h):
        for blk in range(num_blocks):
            for bx in range(bw):
                x = blk * bw + bx
                if x >= w:
                    break
                val = 0
                shift = 7 - bit_pos
                for p in range(bpp):
                    if chunk[row_off + p * row_bytes_block + byte_pos] & (1 << shift):
                        val |= (1 << p)
                c = (val + palette_offset) & 0xFF
                if alpha and c == palette_offset:
                    c = color_key
                pixels[y * w + x] = c
                bit_pos += 1
                if bit_pos == 8:
                    bit_pos = 0
                    byte_pos += 1
        if bit_pos != 0:
            bit_pos = 0
            byte_pos += 1
        row_off += byte_pos * bpp
        byte_pos = 0
    return pixels, offset + total_bytes


def decode_planar_rgba(buf, offset, w, h, bpp, palette, palette_offset=0, alpha=False, block_w=None, color_key=0):
    px, nxt = read_planar_graphic(buf, offset, w, h, bpp, block_w=block_w,
                                  palette_offset=palette_offset, alpha=alpha, color_key=color_key)
    return indices_to_rgba(px, w, h, palette, alpha=alpha, transparent_idx=color_key), nxt


# ---------------------------------------------------------------------------
# AM2_CPU Amiga Hunk Parser & UI Extractors
# ---------------------------------------------------------------------------

def parse_am2_cpu(raw_am2):
    pos = 0
    magic, z0, num_hunks, _first, _last = struct.unpack_from(">IIIII", raw_am2, pos)
    pos += 20
    if magic != 0x3F3 or z0 != 0:
        raise ValueError("Invalid AM2_CPU header")
    for _ in range(num_hunks):
        v = struct.unpack_from(">I", raw_am2, pos)[0]
        pos += 4
        if (v & 0xC0000000) == 0xC0000000:
            pos += 4
    code_hunks, data_hunks = [], []
    while pos < len(raw_am2):
        ht = struct.unpack_from(">I", raw_am2, pos)[0] & 0x1FFFFFFF
        pos += 4
        if ht in (1001, 1002):
            sz = struct.unpack_from(">I", raw_am2, pos)[0] * 4
            pos += 4
            blob = raw_am2[pos:pos + sz]
            pos += sz
            if ht == 1001:
                code_hunks.append(blob)
            else:
                data_hunks.append(blob)
        elif ht == 1003:
            pos += 4
        elif ht == 1004:
            while True:
                cnt = struct.unpack_from(">I", raw_am2, pos)[0]
                pos += 4
                if cnt == 0:
                    break
                pos += 4 + cnt * 4
        elif ht == 1010:
            pass
        else:
            raise ValueError(f"Unknown AM2_CPU hunk type {ht}")
    return code_hunks, data_hunks


def extract_am2_assets(code_hunks, data_hunks):
    """Extract BuiltinPalettes (54..56), UIGraphics, DigitGlyphs, Glyphs, and Cursors."""
    h0 = code_hunks[0]
    dh0 = data_hunks[0]
    dh1 = data_hunks[1]

    def find_ptr(seq, start):
        idx = h0.find(seq, start)
        if idx < 0:
            raise RuntimeError(f"Pattern not found: {seq.hex()}")
        return struct.unpack_from(">I", h0, idx + len(seq))[0]

    dig_off = find_ptr(bytes.fromhex("34 3c 03 e7 41 f9"), 115000)
    gly_off = find_ptr(bytes.fromhex("22 48 41 f9"), 140000)

    # 1. DigitGlyphs (10 × 5x5 1bpp)
    digits = []
    p = dig_off
    for _ in range(10):
        px = bytearray(25)
        for y in range(5):
            b = dh1[p]; p += 1
            for x in range(5):
                if b & (0x80 >> x):
                    px[y * 5 + x] = 28
        digits.append((5, 5, px))

    # 2. Glyphs (94 × 6x6 1bpp, 5 bytes/glyph)
    glyphs = []
    p = gly_off
    for _ in range(94):
        px = bytearray(36)
        for y in range(5):
            b = dh1[p]; p += 1
            for x in range(6):
                if b & (0x80 >> x):
                    px[y * 6 + x] = 1
        glyphs.append((6, 6, px))

    # 3. Cursors (28 × (hotspotX, hotspotY, 16x16 3bpp PaletteOffset=24 Alpha=True))
    cursors = []
    for _ in range(28):
        hx, hy = struct.unpack_from(">hh", dh1, p)
        p += 4
        px, p = read_planar_graphic(dh1, p, 16, 16, 3, palette_offset=24, alpha=True)
        cursors.append((16, 16, px, (hx, hy)))

    # 4. 3 BuiltinPalettes (indices 54 PrimaryUI, 55 Automap, 56 SecondaryUI)
    builtin_pals = []
    for _ in range(3):
        builtin_pals.append(ae._decode_palette32(dh1[p:p + 64]))
        p += 64

    # 5. UIGraphics in dh0 starting at byte 160
    pal_ui = builtin_pals[0]
    ui_entries = []
    up = 160

    def add_planar(w, h, bpp, pal_off=0, alpha=True):
        nonlocal up
        px, up = read_planar_graphic(dh0, up, w, h, bpp, palette_offset=pal_off, alpha=alpha)
        if not alpha:
            # ReadOpaqueGraphic sets alpha=True during read, then ReplaceColor(0, 32)
            pass
        ui_entries.append((w, h, indices_to_rgba(px, w, h, pal_ui, alpha=alpha)))

    def add_opaque_planar(w, h, bpp, pal_off=24):
        nonlocal up
        px, up = read_planar_graphic(dh0, up, w, h, bpp, palette_offset=pal_off, alpha=True)
        # color 0 in UIGraphics opaque mode renders opaque index 0 (black)
        ui_entries.append((w, h, indices_to_rgba(px, w, h, pal_ui, alpha=False)))

    # 0: 16x16 1bpp word-per-row
    px0 = bytearray(256)
    for y in range(16):
        w = struct.unpack_from(">H", dh0, up)[0]; up += 2
        for x in range(16):
            if w & (0x8000 >> x):
                px0[y * 16 + x] = 28
    ui_entries.append((16, 16, indices_to_rgba(px0, 16, 16, pal_ui, alpha=True)))

    # 1..8: 16x16 3bpp palOff=24
    for _ in range(8):
        add_planar(16, 16, 3, 24, True)
    # 9..31: 16x16 5bpp palOff=0
    for _ in range(23):
        add_planar(16, 16, 5, 0, True)
    # 32: 32x29 5bpp, 33: 32x26 5bpp, 34: 32x23 3bpp palOff=24
    add_planar(32, 29, 5, 0, True)
    add_planar(32, 26, 5, 0, True)
    add_planar(32, 23, 3, 24, True)
    # 35: 4x(16x9) 5bpp horizontal strip (64x9)
    strip35 = bytearray(64 * 9 * 4)
    for k in range(4):
        px, up = read_planar_graphic(dh0, up, 16, 9, 5, palette_offset=0, alpha=True)
        blit_rgba(strip35, 64, 9, k * 16, 0, indices_to_rgba(px, 16, 9, pal_ui, True), 16, 9)
    ui_entries.append((64, 9, strip35))
    # 36..41
    add_planar(16, 40, 3, 24, True)
    for _ in range(3):
        add_planar(16, 36, 3, 24, True)
    for _ in range(2):
        add_planar(16, 1, 3, 24, True)
    # 42..47: 16x16 3bpp opaque
    for _ in range(6):
        add_opaque_planar(16, 16, 3, 24)
    # 48: 32x15 3bpp opaque
    add_opaque_planar(32, 15, 3, 24)
    # 49..54: 32x32 3bpp opaque
    for _ in range(6):
        add_opaque_planar(32, 32, 3, 24)
    # 55..56: 32x17 3bpp alpha
    for _ in range(2):
        add_planar(32, 17, 3, 24, True)
    # 57: 32x11 1bpp dword-per-row
    px57 = bytearray(32 * 11)
    for y in range(11):
        dw = struct.unpack_from(">I", dh0, up)[0]; up += 4
        for x in range(32):
            if dw & (0x80000000 >> x):
                px57[y * 32 + x] = 28
    ui_entries.append((32, 11, indices_to_rgba(px57, 32, 11, pal_ui, True)))
    # 58: 32x32 3bpp opaque
    add_opaque_planar(32, 32, 3, 24)
    # 59..60: 16x9 3bpp alpha
    for _ in range(2):
        add_planar(16, 9, 3, 24, True)
    # 61: 32x34 3bpp alpha (key=25), 62: 32x34 3bpp opaque
    px61, up = read_planar_graphic(dh0, up, 32, 34, 3, palette_offset=24, alpha=True, color_key=25)
    ui_entries.append((32, 34, indices_to_rgba(px61, 32, 34, pal_ui, alpha=False)))
    add_opaque_planar(32, 34, 3, 24)
    # 63: 11x(16x16) 3bpp palOff=0 horizontal strip (176x16)
    strip63 = bytearray(176 * 16 * 4)
    for k in range(11):
        px, up = read_planar_graphic(dh0, up, 16, 16, 3, palette_offset=0, alpha=True)
        blit_rgba(strip63, 176, 16, k * 16, 0, indices_to_rgba(px, 16, 16, pal_ui, True), 16, 16)
    ui_entries.append((176, 16, strip63))
    # 64: 32x29 5bpp alpha
    add_planar(32, 29, 5, 0, True)
    # 65: 16x13 1bpp word-per-row
    px65 = bytearray(16 * 13)
    for y in range(13):
        w = struct.unpack_from(">H", dh0, up)[0]; up += 2
        for x in range(16):
            if w & (0x8000 >> x):
                px65[y * 16 + x] = 28
    ui_entries.append((16, 13, indices_to_rgba(px65, 16, 13, pal_ui, True)))
    # 66: 16x16 1bpp word-per-row (color 26)
    px66 = bytearray(256)
    for y in range(16):
        w = struct.unpack_from(">H", dh0, up)[0]; up += 2
        for x in range(16):
            if w & (0x8000 >> x):
                px66[y * 16 + x] = 26
    ui_entries.append((16, 16, indices_to_rgba(px66, 16, 16, pal_ui, True)))
    # 67: optional header 0xCA75
    if struct.unpack_from(">H", dh0, up)[0] == 51829:
        up += 2
        px67, up = read_planar_graphic(dh0, up, 32, 34, 3, palette_offset=24, alpha=True, color_key=25)
        ui_entries.append((32, 34, indices_to_rgba(px67, 32, 34, pal_ui, alpha=False)))

    return {
        "digits": digits,
        "glyphs": glyphs,
        "cursors": cursors,
        "builtin_palettes": builtin_pals,
        "ui_entries": ui_entries,
    }


def safe_slug(text):
    text = text.strip().replace(" ", "_")
    text = re.sub(r"[^A-Za-z0-9_+\-]", "", text)
    return text[:28] or "unnamed"


def decode_objects_names(raw_objects):
    """Best-effort decode of Objects.amb item table for descriptive filenames."""
    try:
        dec = decode_single_file(raw_objects)
        cnt = struct.unpack_from(">H", dec, 0)[0]
        item_sz = (len(dec) - 2) // cnt
        items = []
        for i in range(cnt):
            rec = dec[2 + i * item_sz:2 + (i + 1) * item_sz]
            # Name is in the last 20 bytes (null terminated ASCII/Atari)
            nm = rec[-20:].split(b"\x00", 1)[0].decode("latin-1", "replace").strip()
            items.append((i + 1, rec[0], nm))
        return items
    except Exception:
        return []


def main():
    z = zipfile.ZipFile(ae.ensure_adv_zip())
    manifest = {"categories": {}}
    OUT_ROOT.mkdir(parents=True, exist_ok=True)

    # --- 00. Palettes (1..53 from Palettes.amb + 54..57 Builtin) ---
    pals_raw = [p for p in ae._decode_amb(z.read("Palettes.amb")) if p]
    pals = {i + 1: ae._decode_palette32(p) for i, p in enumerate(pals_raw)}
    am2 = extract_am2_assets(*parse_am2_cpu(z.read("AM2_CPU")))
    pals[54] = am2["builtin_palettes"][0]  # PrimaryUI
    pals[55] = am2["builtin_palettes"][1]  # Automap
    pals[56] = am2["builtin_palettes"][2]  # SecondaryUI
    pals[57] = EXTRA_UI_PAL_RGBA           # Extra combat/effect UI palette

    pal_dir = OUT_ROOT / "00_palettes"
    pal_dir.mkdir(parents=True, exist_ok=True)
    pal_tiles = []
    for pid in sorted(pals):
        pw, ph = 32 * 8, 16
        pr = bytearray(pw * ph * 4)
        for ci, (r, g, b) in enumerate(pals[pid]):
            for y in range(ph):
                for x in range(8):
                    o = (y * pw + ci * 8 + x) * 4
                    pr[o], pr[o + 1], pr[o + 2], pr[o + 3] = r, g, b, 255
        pal_tiles.append((pw, ph, pr))
    sw, sh, sc = make_contact_sheet(pal_tiles, 2, 256, 16, pad=4, checker=False)
    write_png(pal_dir / "palettes_all.png", sw, sh, sc)
    (pal_dir / "palettes.json").write_text(json.dumps({str(k): v for k, v in sorted(pals.items())}, indent=2))
    manifest["categories"]["00_palettes"] = {"count": len(pals), "sheet": "00_palettes/palettes_all.png"}

    pal_ui = pals[54]
    pal_auto = pals[55]
    pal_2d = pals[1]

    # --- 01-03. 3D Dungeon Walls, Floors, Objects, Lab Backgrounds ---
    bank = ae.AmbermoonBank()

    wall_dir = OUT_ROOT / "01_walls_3d"
    wall_tiles = []
    for ent in bank.wall_entries:
        wid = ent["id"]
        pid = ent["defaultPal"]
        w, h, rgba = bank.render_ambermoon_rgba(wid)
        fname = f"wall_{wid}_pal{pid:02d}.png"
        write_png(wall_dir / fname, w, h, rgba)
        tw, th = w // 2, h // 2
        trgba = bytearray(tw * th * 4)
        for y in range(th):
            for x in range(tw):
                so = ((y * 2) * w + (x * 2)) * 4
                do = (y * tw + x) * 4
                trgba[do:do + 4] = rgba[so:so + 4]
        wall_tiles.append((tw, th, trgba))
    sw, sh, sc = make_contact_sheet(wall_tiles, 16, 64, 40, pad=2, checker=False)
    write_png(wall_dir / "walls_3d_sheet.png", sw, sh, sc)
    manifest["categories"]["01_walls_3d"] = {"count": len(bank.wall_entries), "size": "128x80"}

    fl_dir = OUT_ROOT / "02_floors_and_lab_bg" / "floors"
    fl_tiles = []
    for ent in bank.floor_entries:
        fid = ent["id"]
        pid = ent["defaultPal"]
        fw, fh, rgba = bank.render_ambermoon_rgba(fid)
        write_png(fl_dir / f"floor_{fid}_pal{pid:02d}.png", fw, fh, rgba)
        fl_tiles.append((fw, fh, rgba))
    sw, sh, sc = make_contact_sheet(fl_tiles, 6, 64, 64, pad=4, checker=False)
    write_png(OUT_ROOT / "02_floors_and_lab_bg" / "floors_sheet.png", sw, sh, sc)

    lb_dir = OUT_ROOT / "02_floors_and_lab_bg" / "lab_backgrounds"
    lb_raw = [x for x in ae._decode_amb(z.read("Lab_background.amb")) if x]
    lb_tiles = []
    for li, b in enumerate(lb_raw):
        rgba, _ = decode_planar_rgba(b, 0, 144, 20, 4, pals[17], alpha=False)
        write_png(lb_dir / f"lab_bg_{li:02d}.png", 144, 20, rgba)
        lb_tiles.append((144, 20, rgba))
    sw, sh, sc = make_contact_sheet(lb_tiles, 1, 144, 20, pad=4, checker=False)
    write_png(OUT_ROOT / "02_floors_and_lab_bg" / "lab_backgrounds_sheet.png", sw, sh, sc)
    manifest["categories"]["02_floors_and_lab_bg"] = {"floors": len(fl_tiles), "lab_backgrounds": len(lb_tiles)}

    obj3d_dir = OUT_ROOT / "03_objects_3d"
    obj3d_tiles = []
    for ent in bank.object_entries:
        oid = ent["id"]
        pid = ent["defaultPal"]
        pal = pals.get(pid, pals[27])
        raw_obj = bank.objects[ent["continent"]][ent["texIndex"] - 1]
        ow, oh, nf = ent["w"], ent["h"], ent["nframes"]
        bpp = max(1, min(5, round((len(raw_obj) * 8) / (nf * ow * oh))))
        fbytes = (len(raw_obj) // nf)
        strip = bytearray((ow * nf) * oh * 4)
        first_rgba = None
        for fi in range(nf):
            pxs = ae._read_planar(raw_obj[fi * fbytes:(fi + 1) * fbytes], ow, oh, bpp=bpp, block_w=8)
            frgba = indices_to_rgba(pxs, ow, oh, pal, alpha=True)
            if fi == 0:
                first_rgba = frgba
            blit_rgba(strip, ow * nf, oh, fi * ow, 0, frgba, ow, oh)
        write_png(obj3d_dir / f"obj3d_{oid}_f{nf}_{ow}x{oh}_pal{pid:02d}.png", ow * nf, oh, strip)
        tw, th = min(64, ow), min(64, oh)
        thumb = bytearray(tw * th * 4)
        for y in range(th):
            sy = (y * oh) // th
            for x in range(tw):
                sx = (x * ow) // tw
                so = (sy * ow + sx) * 4
                do = (y * tw + x) * 4
                thumb[do:do + 4] = first_rgba[so:so + 4]
        obj3d_tiles.append((tw, th, thumb))
    sw, sh, sc = make_contact_sheet(obj3d_tiles, 20, 64, 64, pad=2)
    write_png(obj3d_dir / "objects_3d_sheet.png", sw, sh, sc)
    manifest["categories"]["03_objects_3d"] = {"count": len(bank.object_entries)}

    # --- 04. Monsters (Monster_gfx.amb 27 base sheets + Monster_char.amb 96 variants) ---
    mon_chars = ae._decode_amb(z.read("Monster_char.amb"))
    mon_gfx = ae._decode_amb(z.read("Monster_gfx.amb"))
    mon_dir = OUT_ROOT / "04_monsters"

    # Build base combat-gfx -> canonical dims & palette mapping from first matching monster
    base_meta = {}
    mon_variants = []
    for mi, mc in enumerate(mon_chars):
        if not mc:
            continue
        gidx = mc[12]  # 1-based into Monster_gfx.amb
        fw, fh, mw, mh = struct.unpack_from(">HHHH", mc, len(mc) - 8)
        mpal_map = list(mc[len(mc) - 42:len(mc) - 10])
        raw_name = mc[274:290].split(b"\x00", 1)[0].decode("latin-1", "replace").strip()
        if gidx not in base_meta:
            base_meta[gidx] = (fw, fh)
        mon_variants.append((mi + 1, raw_name, gidx, fw, fh, mw, mh, mpal_map))

    # Decode base 27 Monster_gfx using CombatBG palette 37 (or pal 18) for clean inspection
    pal_mon_default = pals[37]
    base_tiles = []
    for gi, raw_g in enumerate(mon_gfx, start=1):
        fw, fh = base_meta[gi]
        fbytes = (fw * fh * 5 + 7) // 8
        nframes = len(raw_g) // fbytes
        strip = bytearray((fw * nframes) * fh * 4)
        f0 = None
        for fi in range(nframes):
            rgba, _ = decode_planar_rgba(raw_g, fi * fbytes, fw, fh, 5, pal_mon_default, alpha=True)
            if fi == 0:
                f0 = rgba
            blit_rgba(strip, fw * nframes, fh, fi * fw, 0, rgba, fw, fh)
        write_png(mon_dir / "base_27" / f"monster_gfx_{gi:02d}_{fw}x{fh}_f{nframes}.png", fw * nframes, fh, strip)
        tw, th = min(96, fw), min(96, fh)
        thumb = bytearray(tw * th * 4)
        for y in range(th):
            sy = (y * fh) // th
            for x in range(tw):
                sx = (x * fw) // tw
                thumb[(y * tw + x) * 4:(y * tw + x + 1) * 4] = f0[(sy * fw + sx) * 4:(sy * fw + sx + 1) * 4]
        base_tiles.append((tw, th, thumb))
    sw, sh, sc = make_contact_sheet(base_tiles, 9, 96, 96, pad=3)
    write_png(mon_dir / "monsters_base27_sheet.png", sw, sh, sc)

    # Decode all 96 named variants with their MonsterPalette remap
    var_tiles = []
    for mid, mname, gidx, fw, fh, mw, mh, mpal_map in mon_variants:
        raw_g = mon_gfx[gidx - 1]
        fbytes = (fw * fh * 5 + 7) // 8
        nframes = len(raw_g) // fbytes
        strip = bytearray((fw * nframes) * fh * 4)
        f0 = None
        for fi in range(nframes):
            px, _ = read_planar_graphic(raw_g, fi * fbytes, fw, fh, 5, alpha=True)
            remapped = bytearray(mpal_map[v & 31] if v != 0 else 0 for v in px)
            rgba = indices_to_rgba(remapped, fw, fh, pal_mon_default, alpha=True)
            if fi == 0:
                f0 = rgba
            blit_rgba(strip, fw * nframes, fh, fi * fw, 0, rgba, fw, fh)
        slug = safe_slug(mname)
        write_png(mon_dir / "variants_96" / f"mon_{mid:03d}_{slug}_g{gidx:02d}_{fw}x{fh}_map{mw}x{mh}.png",
                  fw * nframes, fh, strip)
        tw, th = min(96, fw), min(96, fh)
        thumb = bytearray(tw * th * 4)
        for y in range(th):
            sy = (y * fh) // th
            for x in range(tw):
                sx = (x * fw) // tw
                thumb[(y * tw + x) * 4:(y * tw + x + 1) * 4] = f0[(sy * fw + sx) * 4:(sy * fw + sx + 1) * 4]
        var_tiles.append((tw, th, thumb))
    sw, sh, sc = make_contact_sheet(var_tiles, 12, 96, 96, pad=3)
    write_png(mon_dir / "monsters_variants96_sheet.png", sw, sh, sc)
    manifest["categories"]["04_monsters"] = {"base_sheets": len(mon_gfx), "variants": len(mon_variants)}

    # --- 05. Party, NPCs, Travel sprites ---
    pnpc_dir = OUT_ROOT / "05_party_and_npcs"

    # Party_gfx.amb (3 characters x 17 frames of 16x32 = 320 bytes/frame)
    party_raw = [x for x in ae._decode_amb(z.read("Party_gfx.amb")) if x]
    party_tiles = []
    for pi, pb in enumerate(party_raw):
        nf = len(pb) // 320
        strip = bytearray((16 * nf) * 32 * 4)
        for fi in range(nf):
            rgba, _ = decode_planar_rgba(pb, fi * 320, 16, 32, 5, pal_2d, alpha=True)
            blit_rgba(strip, 16 * nf, 32, fi * 16, 0, rgba, 16, 32)
        write_png(pnpc_dir / "party" / f"party_{pi:02d}_{nf}frames.png", 16 * nf, 32, strip)
        w2, h2, s2 = scale_nn_rgba(strip, 16 * nf, 32, 2)
        party_tiles.append((w2, h2, s2))
    sw, sh, sc = make_contact_sheet(party_tiles, 1, 16 * 17 * 2, 32 * 2, pad=4)
    write_png(pnpc_dir / "party_sheet.png", sw, sh, sc)

    # NPC_gfx.amb
    npc_raw = [x for x in ae._decode_amb(z.read("NPC_gfx.amb")) if x]
    npc_tiles = []
    npc_idx = 0
    for fi_file, nb in enumerate(npc_raw):
        pos = 0
        while pos < len(nb):
            nf = nb[pos]; pos += 1
            if nf == 0:
                break
            if pos & 1:
                pos += 1
            strip = bytearray((16 * nf) * 32 * 4)
            f0 = None
            for k in range(nf):
                rgba, pos = decode_planar_rgba(nb, pos, 16, 32, 5, pal_2d, alpha=True)
                if k == 0:
                    f0 = rgba
                blit_rgba(strip, 16 * nf, 32, k * 16, 0, rgba, 16, 32)
            write_png(pnpc_dir / "npcs" / f"npc_{npc_idx:03d}_bank{fi_file}_f{nf}.png", 16 * nf, 32, strip)
            w2, h2, s2 = scale_nn_rgba(f0, 16, 32, 2)
            npc_tiles.append((w2, h2, s2))
            npc_idx += 1
    sw, sh, sc = make_contact_sheet(npc_tiles, 12, 32, 64, pad=3)
    write_png(pnpc_dir / "npcs_sheet.png", sw, sh, sc)

    # Travel_gfx.amb (12 transports x 4 directions)
    tr_raw = [x for x in ae._decode_amb(z.read("Travel_gfx.amb")) if x]
    tr_tiles = []
    dirs = ["N", "E", "S", "W"]
    for ti, tb in enumerate(tr_raw):
        pos = 0
        for d in range(4):
            w16, h, ox, oy = struct.unpack_from(">HHHH", tb, pos)
            pos += 8
            w = w16 * 16
            rgba, pos = decode_planar_rgba(tb, pos, w, h, 5, pal_2d, alpha=True)
            write_png(pnpc_dir / "travel" / f"travel_{ti:02d}_{dirs[d]}_{w}x{h}.png", w, h, rgba)
            tr_tiles.append((w, h, rgba))
    sw, sh, sc = make_contact_sheet(tr_tiles, 4, 64, 64, pad=3)
    write_png(pnpc_dir / "travel_sheet.png", sw, sh, sc)
    manifest["categories"]["05_party_and_npcs"] = {
        "party_sets": len(party_raw), "npc_animations": npc_idx, "travel_sprites": len(tr_tiles),
    }

    # --- 06. Portraits (Portraits.amb, 108 x 32x34 5bpp) ---
    port_raw = [x for x in ae._decode_amb(z.read("Portraits.amb")) if x]
    port_dir = OUT_ROOT / "06_portraits"
    port_tiles = []
    port_alpha_tiles = []
    for i, b in enumerate(port_raw):
        px, _ = read_planar_graphic(b, 0, 32, 34, 5, alpha=False)
        rgba = indices_to_rgba(px, 32, 34, pal_ui, alpha=False)
        write_png(port_dir / f"portrait_{i:03d}.png", 32, 34, rgba)
        w2, h2, s2 = scale_nn_rgba(rgba, 32, 34, 2)
        port_tiles.append((w2, h2, s2))
        # Also export cutout with Ambermoon color-key 25 transparent for HUD pasting
        rgba_a = indices_to_rgba(px, 32, 34, pal_ui, alpha=True, transparent_idx=25)
        write_png(port_dir / "transparent" / f"portrait_{i:03d}_alpha.png", 32, 34, rgba_a)
        aw2, ah2, as2 = scale_nn_rgba(rgba_a, 32, 34, 2)
        port_alpha_tiles.append((aw2, ah2, as2))
    sw, sh, sc = make_contact_sheet(port_tiles, 12, 64, 68, pad=3, checker=False)
    write_png(port_dir / "portraits_sheet.png", sw, sh, sc)
    sw, sh, sc = make_contact_sheet(port_alpha_tiles, 12, 64, 68, pad=3, checker=True)
    write_png(port_dir / "portraits_alpha_sheet.png", sw, sh, sc)
    manifest["categories"]["06_portraits"] = {"count": len(port_raw), "size": "32x34"}

    # --- 07. Items & UI Graphics ---
    ui_dir = OUT_ROOT / "07_items_and_ui"

    # Object_icons (239 x 16x16 5bpp alpha, PrimaryUI palette)
    obj_icons_dec = decode_single_file(z.read("Object_icons"))
    item_meta = decode_objects_names(z.read("Objects.amb"))
    gfx_to_names = {}
    for iid, igfx, iname in item_meta:
        gfx_to_names.setdefault(igfx, []).append(iname)

    n_icons = len(obj_icons_dec) // 160
    icon_tiles = []
    icon_manifest = []
    for i in range(n_icons):
        rgba, _ = decode_planar_rgba(obj_icons_dec, i * 160, 16, 16, 5, pal_ui, alpha=True)
        names = gfx_to_names.get(i + 1, [])
        sfx = "_" + safe_slug(names[0]) if names else ""
        fname = f"icon_{i:03d}{sfx}.png"
        write_png(ui_dir / "object_icons" / fname, 16, 16, rgba)
        w2, h2, s2 = scale_nn_rgba(rgba, 16, 16, 2)
        icon_tiles.append((w2, h2, s2))
        icon_manifest.append({"index": i, "file": fname, "used_by_items": names[:4]})
    sw, sh, sc = make_contact_sheet(icon_tiles, 16, 32, 32, pad=2)
    write_png(ui_dir / "object_icons_sheet.png", sw, sh, sc)

    # Layouts.amb (11 x 320x163 3bpp palOff=24 alpha)
    lay_raw = [x for x in ae._decode_amb(z.read("Layouts.amb")) if x]
    lay_tiles = []
    for i, b in enumerate(lay_raw):
        rgba, _ = decode_planar_rgba(b, 0, 320, 163, 3, pal_ui, palette_offset=24, alpha=True)
        write_png(ui_dir / "layouts" / f"layout_{i:02d}_320x163.png", 320, 163, rgba)
        lay_tiles.append((320, 163, rgba))
    sw, sh, sc = make_contact_sheet(lay_tiles, 3, 320, 163, pad=6)
    write_png(ui_dir / "layouts_sheet.png", sw, sh, sc)

    # Button_graphics (78 x 32x13 3bpp palOff=24 alpha)
    btn_dec = decode_single_file(z.read("Button_graphics"))
    n_btns = len(btn_dec) // 156
    btn_tiles = []
    for i in range(n_btns):
        rgba, _ = decode_planar_rgba(btn_dec, i * 156, 32, 13, 3, pal_ui, palette_offset=24, alpha=True)
        write_png(ui_dir / "buttons" / f"button_{i:02d}_32x13.png", 32, 13, rgba)
        w2, h2, s2 = scale_nn_rgba(rgba, 32, 13, 2)
        btn_tiles.append((w2, h2, s2))
    sw, sh, sc = make_contact_sheet(btn_tiles, 10, 64, 26, pad=3)
    write_png(ui_dir / "buttons_sheet.png", sw, sh, sc)

    # AM2_CPU UIGraphics
    ui_el_tiles = []
    max_uw = max(w for w, _, _ in am2["ui_entries"])
    for i, (w, h, rgba) in enumerate(am2["ui_entries"]):
        write_png(ui_dir / "ui_elements" / f"ui_{i:02d}_{w}x{h}.png", w, h, rgba)
        tw, th = min(64, w), min(40, h)
        if w <= 64 and h <= 40:
            ui_el_tiles.append((w, h, rgba))
        else:
            crop = bytearray(64 * h * 4)
            blit_rgba(crop, 64, h, 0, 0, rgba, w, h)
            ui_el_tiles.append((64, h, crop))
    sw, sh, sc = make_contact_sheet(ui_el_tiles, 10, 64, 40, pad=3)
    write_png(ui_dir / "ui_elements_sheet.png", sw, sh, sc)

    # Cursors & Fonts
    cur_tiles = []
    for i, (w, h, px, (hx, hy)) in enumerate(am2["cursors"]):
        rgba = indices_to_rgba(px, w, h, pal_ui, alpha=True)
        write_png(ui_dir / "cursors" / f"cursor_{i:02d}_hot{hx}_{hy}.png", w, h, rgba)
        w2, h2, s2 = scale_nn_rgba(rgba, w, h, 2)
        cur_tiles.append((w2, h2, s2))
    sw, sh, sc = make_contact_sheet(cur_tiles, 7, 32, 32, pad=3)
    write_png(ui_dir / "cursors_sheet.png", sw, sh, sc)

    dig_tiles = [scale_nn_rgba(indices_to_rgba(px, w, h, pal_ui, True), w, h, 4) for w, h, px in am2["digits"]]
    sw, sh, sc = make_contact_sheet(dig_tiles, 10, 20, 20, pad=4)
    write_png(ui_dir / "font_digits_sheet.png", sw, sh, sc)

    gly_tiles = [scale_nn_rgba(indices_to_rgba(px, w, h, pal_ui, True), w, h, 3) for w, h, px in am2["glyphs"]]
    sw, sh, sc = make_contact_sheet(gly_tiles, 16, 18, 18, pad=2)
    write_png(ui_dir / "font_glyphs_sheet.png", sw, sh, sc)

    # Automap_graphics (first 256 bytes skipped -> 43 entries)
    amap_dec = decode_single_file(z.read("Automap_graphics"))
    apos = 256
    amap_specs = [
        (4, 32, 32, 2, 1, False),
        (4, 16, 32, 2, 1, False),
        (2, 32, 32, 2, 1, False),
        (4, 16, 32, 2, 1, False),
        (2, 32, 32, 2, 1, False),
        (10, 16, 16, 0, 1, True),
        (7, 16, 16, 0, 4, True),  # 7 x 4 frames
        (9, 16, 16, 0, 1, True),
        (1, 16, 16, 0, 8, True),  # 1 x 8 frames
    ]
    amap_tiles = []
    amap_idx = 0
    bpp_map = {0: 5, 1: 4, 2: 3}
    for cnt, aw, ah, fmt, nf, al in amap_specs:
        bpp = bpp_map[fmt]
        for _ in range(cnt):
            strip = bytearray((aw * nf) * ah * 4)
            f0 = None
            for k in range(nf):
                rgba, apos = decode_planar_rgba(amap_dec, apos, aw, ah, bpp, pal_auto, alpha=al)
                if k == 0:
                    f0 = rgba
                blit_rgba(strip, aw * nf, ah, k * aw, 0, rgba, aw, ah)
            write_png(ui_dir / "automap" / f"automap_{amap_idx:02d}_{aw}x{ah}_f{nf}.png", aw * nf, ah, strip)
            amap_tiles.append((aw, ah, f0))
            amap_idx += 1
    sw, sh, sc = make_contact_sheet(amap_tiles, 8, 32, 32, pad=3)
    write_png(ui_dir / "automap_sheet.png", sw, sh, sc)

    # Riddlemouth_graphics (4x 48x9 + 7x 48x15, 3bpp palOff=24)
    rid_dec = decode_single_file(z.read("Riddlemouth_graphics"))
    rpos = 0
    for name, nf, rw, rh in [("mouth", 4, 48, 9), ("eyes", 7, 48, 15)]:
        strip = bytearray((rw * nf) * rh * 4)
        for k in range(nf):
            rgba, rpos = decode_planar_rgba(rid_dec, rpos, rw, rh, 3, pal_ui, palette_offset=24, alpha=False)
            blit_rgba(strip, rw * nf, rh, k * rw, 0, rgba, rw, rh)
        write_png(ui_dir / "riddlemouth" / f"riddlemouth_{name}_{rw}x{rh}_f{nf}.png", rw * nf, rh, strip)

    # Stationary (5 icons)
    stat_dec = decode_single_file(z.read("Stationary"))
    spos = 0
    stat_tiles = []
    for skey, sw0, sh0 in [(1, 32, 22), (2, 32, 11), (3, 48, 34), (9, 48, 21), (10, 48, 39)]:
        rgba, spos = decode_planar_rgba(stat_dec, spos, sw0, sh0, 5, pal_ui, alpha=True)
        write_png(ui_dir / "stationary" / f"stationary_{skey:02d}_{sw0}x{sh0}.png", sw0, sh0, rgba)
        stat_tiles.append((sw0, sh0, rgba))
    sw, sh, sc = make_contact_sheet(stat_tiles, 5, 48, 39, pad=4)
    write_png(ui_dir / "stationary_sheet.png", sw, sh, sc)

    # Combat_graphics (entries 0..41 + entry 42 battle-grid tokens 35 x 16x14)
    cbg_dec = decode_single_file(z.read("Combat_graphics"))
    cpos = 0
    cbg_tiles = []
    for ci, (nf, cw, ch, pid, _fmt) in enumerate(COMBAT_GFX_SPECS):
        pal = pals.get(pid, pals[18])
        strip = bytearray((cw * nf) * ch * 4)
        f0 = None
        for k in range(nf):
            rgba, cpos = decode_planar_rgba(cbg_dec, cpos, cw, ch, 5, pal, alpha=True)
            if k == 0:
                f0 = rgba
            blit_rgba(strip, cw * nf, ch, k * cw, 0, rgba, cw, ch)
        write_png(ui_dir / "combat_fx" / f"combat_fx_{ci:02d}_{cw}x{ch}_f{nf}.png", cw * nf, ch, strip)
        tw, th = min(48, cw), min(48, ch)
        thumb = bytearray(tw * th * 4)
        blit_rgba(thumb, tw, th, 0, 0, f0, cw, ch)
        cbg_tiles.append((tw, th, thumb))
    sw, sh, sc = make_contact_sheet(cbg_tiles, 9, 48, 48, pad=3)
    write_png(ui_dir / "combat_fx_sheet.png", sw, sh, sc)

    # Entry 42: 35 battle-grid hero/monster/object tokens (16x14 x 5bpp, exact aligned tail 35*140=4900B)
    tok_base = len(cbg_dec) - 35 * 140
    tok_tiles = []
    for ti in range(35):
        rgba, _ = decode_planar_rgba(cbg_dec, tok_base + ti * 140, 16, 14, 5, pal_ui, alpha=True)
        write_png(ui_dir / "combat_fx" / "battle_tokens" / f"token_{ti:02d}_16x14.png", 16, 14, rgba)
        tok_tiles.append(scale_nn_rgba(rgba, 16, 14, 2))
    sw, sh, sc = make_contact_sheet(tok_tiles, 7, 32, 28, pad=3)
    write_png(ui_dir / "battle_tokens_sheet.png", sw, sh, sc)
    st_idx = 35

    manifest["categories"]["07_items_and_ui"] = {
        "object_icons": n_icons,
        "layouts": len(lay_raw),
        "buttons": n_btns,
        "ui_elements": len(am2["ui_entries"]),
        "cursors": len(am2["cursors"]),
        "automap_icons": amap_idx,
        "combat_fx": len(COMBAT_GFX_SPECS),
        "status_icons": st_idx,
        "item_sample": icon_manifest[:20],
    }

    # --- 08. Screens & Pics (Pics_80x80, Event_pix, Combat_background) ---
    scr_dir = OUT_ROOT / "08_screens_and_pics"

    pics_raw = [x for x in ae._decode_amb(z.read("Pics_80x80.amb")) if x]
    pic_tiles = []
    for i, b in enumerate(pics_raw):
        rgba, _ = decode_planar_rgba(b, 0, 80, 80, 5, pal_ui, alpha=False)
        write_png(scr_dir / "pics_80x80" / f"pic_{i:02d}_80x80.png", 80, 80, rgba)
        pic_tiles.append((80, 80, rgba))
    sw, sh, sc = make_contact_sheet(pic_tiles, 6, 80, 80, pad=4, checker=False)
    write_png(scr_dir / "pics_80x80_sheet.png", sw, sh, sc)

    ev_raw = [x for x in ae._decode_amb(z.read("Event_pix.amb")) if x]
    ev_pals = {0: 52, 10: 52}
    ev_tiles = []
    for i, b in enumerate(ev_raw):
        pid = ev_pals.get(i, 54)
        rgba, _ = decode_planar_rgba(b, 0, 320, 92, 5, pals[pid], alpha=False)
        write_png(scr_dir / "event_pix" / f"event_{i:02d}_320x92_pal{pid:02d}.png", 320, 92, rgba)
        ev_tiles.append((320, 92, rgba))
    sw, sh, sc = make_contact_sheet(ev_tiles, 2, 320, 92, pad=6, checker=False)
    write_png(scr_dir / "event_pix_sheet.png", sw, sh, sc)

    cb_raw = [x for x in ae._decode_amb(z.read("Combat_background.amb")) if x]
    cb_tiles = []
    for i, b in enumerate(cb_raw):
        pid = COMBAT_BG_PALETTES.get(i + 1, 37)
        rgba, _ = decode_planar_rgba(b, 0, 320, 95, 5, pals[pid], alpha=False)
        write_png(scr_dir / "combat_backgrounds" / f"combat_bg_{i + 1:02d}_pal{pid:02d}.png", 320, 95, rgba)
        cb_tiles.append((320, 95, rgba))
    sw, sh, sc = make_contact_sheet(cb_tiles, 3, 320, 95, pad=6, checker=False)
    write_png(scr_dir / "combat_backgrounds_sheet.png", sw, sh, sc)

    manifest["categories"]["08_screens_and_pics"] = {
        "pics_80x80": len(pics_raw),
        "event_pix": len(ev_raw),
        "combat_backgrounds": len(cb_raw),
    }

    # --- 09. 2D Map Tilesets (1Icon_gfx, 2Icon_gfx, 3Icon_gfx) ---
    tiles_dir = OUT_ROOT / "09_tiles_2d"
    icon_bank_pal = {1: 1, 2: 1, 3: 3, 4: 4, 5: 6, 6: 7, 7: 1, 8: 13, 9: 50, 10: 51}
    t2d_info = []
    for fn in ["1Icon_gfx.amb", "2Icon_gfx.amb", "3Icon_gfx.amb"]:
        banks = ae._decode_amb(z.read(fn))
        for bi, b in enumerate(banks, start=1):
            if not b:
                continue
            nf = len(b) // 160
            pid = icon_bank_pal.get(bi, 1)
            pal = pals[pid]
            ts_tiles = []
            for k in range(nf):
                rgba, _ = decode_planar_rgba(b, k * 160, 16, 16, 5, pal, alpha=(bi >= 9))
                ts_tiles.append((16, 16, rgba))
            sw, sh, sc = make_contact_sheet(ts_tiles, 32, 16, 16, pad=1, checker=False)
            out_name = f"{fn.replace('.amb', '')}_bank{bi:02d}_pal{pid:02d}_{nf}tiles.png"
            write_png(tiles_dir / out_name, sw, sh, sc)
            t2d_info.append({"file": out_name, "tiles": nf, "palette": pid})
    manifest["categories"]["09_tiles_2d"] = t2d_info

    (OUT_ROOT / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False))
    print(json.dumps(manifest["categories"], indent=2))


if __name__ == "__main__":
    main()
