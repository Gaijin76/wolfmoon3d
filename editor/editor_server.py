#!/usr/bin/env python3
"""
Local HTTP static + game integration server for Wolfmoon3D Map Editor.
Serves editor/ static files and exposes /api/* endpoints to load/save
MAPHEAD.WL6 / GAMEMAPS.WL6 directly into a game subfolder (e.g. ../game)
and launch DOSBox when game data resides in a subfolder under the project.
"""

import base64
import functools
import http.server
import json
import os
import random
import re
import shutil
import socketserver
import struct
import subprocess
import sys
import tempfile
import time
import urllib.parse
import zlib


EDITOR_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(EDITOR_DIR)
TOOLS_DIR = os.path.join(PROJECT_ROOT, "tools")
DUNGEON_GEN_DIR = os.path.join(TOOLS_DIR, "dungeon_gen")
SAVED_MAPS_DIR = os.path.join(TOOLS_DIR, "saved_maps")
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

RUNNING_DOSBOX_PROC = None
ASSET_BANK = None
CUSTOM_WSL_DIRS = {}


def get_asset_bank():
    global ASSET_BANK
    if ASSET_BANK is None:
        import ambermoon_extract
        ASSET_BANK = ambermoon_extract.AmbermoonBank()
    return ASSET_BANK


def encode_png_rgba(w, h, rgba_bytes):
    def chunk(tag, data):
        c = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", c)
    raw = bytearray()
    stride = w * 4
    for y in range(h):
        raw.append(0)
        raw.extend(rgba_bytes[y * stride:(y + 1) * stride])
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw), 4)) + chunk(b"IEND", b"")


def find_case_insensitive_file(directory, target_lower):
    try:
        for entry in os.listdir(directory):
            if entry.lower() == target_lower:
                full = os.path.join(directory, entry)
                if os.path.isfile(full):
                    return entry, full
    except OSError:
        pass
    return None, None


def inspect_game_dir(dir_path, name, full_path_label=""):
    mh_name, _ = find_case_insensitive_file(dir_path, "maphead.wl6")
    gm_name, _ = find_case_insensitive_file(dir_path, "gamemaps.wl6")
    vs_name, _ = find_case_insensitive_file(dir_path, "vswap.wl6")
    exe_name, _ = find_case_insensitive_file(dir_path, "wolf3da.exe")
    if not exe_name:
        exe_name, _ = find_case_insensitive_file(dir_path, "wolf3d.exe")
    dosbox_bin = shutil.which("dosbox")
    return {
        "name": name,
        "path": dir_path,
        "label": full_path_label or name,
        "hasMaps": bool(mh_name and gm_name),
        "hasVswap": bool(vs_name),
        "hasExe": bool(exe_name),
        "exeName": exe_name or "",
        "canLaunch": bool(mh_name and gm_name and exe_name and dosbox_bin),
    }


def discover_game_subdirs():
    subdirs = []
    try:
        entries = sorted(os.listdir(PROJECT_ROOT))
    except OSError:
        entries = []

    # Prioritize 'game' first if present
    entries.sort(key=lambda n: (0 if n.lower() == "game" else 1, n.lower()))

    for name in entries:
        full = os.path.join(PROJECT_ROOT, name)
        if not os.path.isdir(full) or name.startswith(".") or name in ("src", "obj", "editor", "tools"):
            continue
        info = inspect_game_dir(full, name)
        if info["hasMaps"]:
            subdirs.append(info)

    for key, dir_path in CUSTOM_WSL_DIRS.items():
        if os.path.isdir(dir_path):
            info = inspect_game_dir(dir_path, key, dir_path)
            if info["hasMaps"]:
                subdirs.append(info)

    backup_dir = os.path.join(TOOLS_DIR, "backup_maps")
    if os.path.isdir(backup_dir):
        binfo = inspect_game_dir(backup_dir, "tools/backup_maps", "tools/backup_maps")
        if binfo["hasMaps"]:
            subdirs.append(binfo)
    return subdirs


def resolve_subdir(rel_name):
    if not rel_name:
        return None
    if rel_name == "tools/backup_maps":
        backup_dir = os.path.join(TOOLS_DIR, "backup_maps")
        if os.path.isdir(backup_dir):
            binfo = inspect_game_dir(backup_dir, "tools/backup_maps", "tools/backup_maps")
            if binfo["hasMaps"]:
                return binfo, backup_dir
    if rel_name in CUSTOM_WSL_DIRS:
        dir_path = CUSTOM_WSL_DIRS[rel_name]
        if os.path.isdir(dir_path):
            info = inspect_game_dir(dir_path, rel_name, dir_path)
            if info["hasMaps"]:
                return info, dir_path
    if "/" in rel_name or "\\" in rel_name or rel_name in (".", ".."):
        return None
    for info in discover_game_subdirs():
        if info["name"] == rel_name:
            return info, os.path.join(PROJECT_ROOT, rel_name)
    return None


class EditorHandler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store, must-revalidate")
        super().end_headers()

    def log_message(self, fmt, *args):
        sys.stderr.write("[editor] " + (fmt % args) + "\n")

    def send_json(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/status":
            subdirs = discover_game_subdirs()
            default_sub = subdirs[0]["name"] if subdirs else ""
            self.send_json(200, {
                "ok": True,
                "projectRoot": PROJECT_ROOT,
                "gameSubdirs": subdirs,
                "defaultSubdir": default_sub,
                "dosboxAvailable": bool(shutil.which("dosbox")),
            })
            return

        if parsed.path == "/api/file":
            qs = urllib.parse.parse_qs(parsed.query)
            sub_name = (qs.get("dir") or [""])[0]
            file_req = (qs.get("name") or [""])[0].lower()
            if file_req not in ("maphead.wl6", "gamemaps.wl6", "vswap.wl6", "wmtex.wl6", "wmpal.wl6", "wmuptex.wl6"):
                self.send_json(400, {"ok": False, "error": "Nome file non consentito"})
                return
            resolved = resolve_subdir(sub_name)
            if not resolved:
                self.send_json(404, {"ok": False, "error": f"Sottocartella gioco non trovata: {sub_name}"})
                return
            _, dir_path = resolved
            _, full_path = find_case_insensitive_file(dir_path, file_req)
            if not full_path:
                self.send_json(404, {"ok": False, "error": f"File non trovato: {file_req}"})
                return
            with open(full_path, "rb") as f:
                data = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        if parsed.path == "/api/prefabs":
            prefabs_dir = os.path.join(TOOLS_DIR, "prefabs")
            os.makedirs(prefabs_dir, exist_ok=True)
            items = []
            for fname in sorted(os.listdir(prefabs_dir), key=lambda s: s.lower()):
                if not fname.lower().endswith(".w3p"):
                    continue
                full = os.path.join(prefabs_dir, fname)
                if not os.path.isfile(full):
                    continue
                info = {"id": fname[:-4], "name": fname[:-4], "role": "GENERIC", "w": 0, "h": 0, "sockets": 0}
                try:
                    with open(full, "r", encoding="utf-8", errors="ignore") as pf:
                        for raw_line in pf:
                            ln = raw_line.strip()
                            if ln.startswith("MASK") or ln.startswith("PLANE0"):
                                break
                            if ln.startswith("NAME "):
                                info["name"] = ln[5:].strip()
                            elif ln.startswith("ROLE "):
                                info["role"] = ln[5:].strip()
                            elif ln.startswith("SIZE "):
                                parts = ln.split()
                                if len(parts) >= 3:
                                    info["w"] = int(parts[1])
                                    info["h"] = int(parts[2])
                            elif ln.startswith("SOCKETS "):
                                info["sockets"] = int(ln.split()[1])
                except Exception:
                    pass
                items.append(info)
            self.send_json(200, {"ok": True, "dir": prefabs_dir, "prefabs": items})
            return

        if parsed.path == "/api/prefabs/load":
            qs = urllib.parse.parse_qs(parsed.query)
            pname = (qs.get("name") or [""])[0].strip()
            if not re.fullmatch(r"[A-Za-z0-9_-]+", pname):
                self.send_json(400, {"ok": False, "error": "Nome prefab non valido"})
                return
            full = os.path.join(TOOLS_DIR, "prefabs", pname + ".w3p")
            if not os.path.isfile(full):
                self.send_json(404, {"ok": False, "error": f"Prefab non trovato: {pname}"})
                return
            content = open(full, "r", encoding="utf-8", errors="ignore").read()
            self.send_json(200, {"ok": True, "name": pname, "content": content})
            return

        if parsed.path == "/api/saved_maps":
            os.makedirs(SAVED_MAPS_DIR, exist_ok=True)
            items = []
            for fname in sorted(os.listdir(SAVED_MAPS_DIR), key=lambda s: s.lower()):
                if not fname.lower().endswith(".json"):
                    continue
                full = os.path.join(SAVED_MAPS_DIR, fname)
                if not os.path.isfile(full):
                    continue
                info = {"id": fname[:-5], "name": fname[:-5], "seed": "", "savedAt": ""}
                try:
                    obj = json.loads(open(full, "r", encoding="utf-8", errors="ignore").read())
                    info["name"] = str(obj.get("name") or info["id"])
                    info["seed"] = str(obj.get("seed") or "")
                    info["savedAt"] = str(obj.get("savedAt") or "")
                except Exception:
                    pass
                items.append(info)
            self.send_json(200, {"ok": True, "dir": SAVED_MAPS_DIR, "maps": items})
            return

        if parsed.path == "/api/saved_maps/load":
            qs = urllib.parse.parse_qs(parsed.query)
            mid = (qs.get("name") or [""])[0].strip()
            if not re.fullmatch(r"[A-Za-z0-9_-]+", mid):
                self.send_json(400, {"ok": False, "error": "Nome mappa salvata non valido"})
                return
            full = os.path.join(SAVED_MAPS_DIR, mid + ".json")
            if not os.path.isfile(full):
                self.send_json(404, {"ok": False, "error": f"Mappa salvata non trovata: {mid}"})
                return
            try:
                obj = json.loads(open(full, "r", encoding="utf-8", errors="ignore").read())
            except Exception as exc:
                self.send_json(500, {"ok": False, "error": f"JSON corrotto: {exc}"})
                return
            self.send_json(200, {"ok": True, "id": mid, "map": obj})
            return

        if parsed.path == "/api/wsl_browse":
            qs = urllib.parse.parse_qs(parsed.query)
            req_path = (qs.get("path") or [""])[0].strip()
            cur = os.path.abspath(os.path.expanduser(req_path)) if req_path else os.path.dirname(PROJECT_ROOT)
            if not os.path.isdir(cur):
                cur = PROJECT_ROOT
            parent = os.path.dirname(cur)
            dirs = []
            try:
                for entry in sorted(os.listdir(cur), key=lambda s: s.lower()):
                    if entry.startswith("."):
                        continue
                    fp = os.path.join(cur, entry)
                    if os.path.isdir(fp):
                        d_info = inspect_game_dir(fp, entry, fp)
                        dirs.append({
                            "name": entry,
                            "path": fp,
                            "hasMaps": d_info["hasMaps"],
                            "hasExe": d_info["hasExe"],
                        })
            except OSError as exc:
                self.send_json(403, {"ok": False, "error": f"Impossibile leggere {cur}: {exc}"})
                return
            cur_info = inspect_game_dir(cur, os.path.basename(cur) or cur, cur)
            self.send_json(200, {
                "ok": True,
                "current": cur,
                "parent": parent if parent != cur else "",
                "hasMaps": cur_info["hasMaps"],
                "hasExe": cur_info["hasExe"],
                "dirs": dirs,
            })
            return

        if parsed.path == "/api/assets/meta":
            meta_path = os.path.join(TOOLS_DIR, "wolfmoon_assets_meta.json")
            pal_path = os.path.join(TOOLS_DIR, "wolfmoon_pal.json")
            meta = json.loads(open(meta_path, "r", encoding="utf-8").read()) if os.path.isfile(meta_path) else {"walls": []}
            pal = json.loads(open(pal_path, "r", encoding="utf-8").read()) if os.path.isfile(pal_path) else None
            self.send_json(200, {"ok": True, "meta": meta, "palette": pal})
            return

        if parsed.path == "/api/assets/catalog":
            import ambermoon_extract
            bank = get_asset_bank()
            custom_entries = bank.scan_custom_assets()
            proj_path = ambermoon_extract.DEFAULT_PROJECT_PATH
            if os.path.isfile(proj_path):
                project = json.loads(open(proj_path, "r", encoding="utf-8").read())
            else:
                project = ambermoon_extract.create_default_project(bank)
            self.send_json(200, {
                "ok": True,
                "customRoot": ambermoon_extract.CUSTOM_ASSETS_DIR,
                "customAssets": custom_entries,
                "packs": ambermoon_extract.list_packs(),
                "amberWalls": [
                    {
                        "id": w["id"], "label": w["label"], "w": w["w"], "h": w["h"],
                        "defaultPal": w["defaultPal"], "hasOverlay": bool(w["overlays"]),
                    }
                    for w in bank.wall_entries
                ],
                "amberFloors": [
                    {"id": f["id"], "label": f["label"], "w": f["w"], "h": f["h"], "defaultPal": f["defaultPal"]}
                    for f in bank.floor_entries
                ],
                "amberObjects": [
                    {
                        "id": o["id"], "label": o["label"], "w": o["w"], "h": o["h"],
                        "frameW": o.get("frameW", o["w"]), "frameH": o.get("frameH", o["h"]),
                        "nframes": o["nframes"], "defaultPal": o["defaultPal"],
                    }
                    for o in bank.object_entries
                ],
                "amberPalettes": [[list(c) for c in pal] for pal in bank.palettes],
                "wolfWalls": [{"id": w["id"], "tile": w["tile"]} for w in bank.wolf_walls],
                "wolfSprites": [{"id": s["id"], "sprIdx": s["sprIdx"]} for s in bank.wolf_sprites],
                "project": project,
            })
            return

        if parsed.path == "/api/assets/image":
            qs = urllib.parse.parse_qs(parsed.query)
            aid = (qs.get("id") or [""])[0]
            pal_s = (qs.get("pal") or [""])[0]
            pal_ov = int(pal_s) if pal_s.isdigit() else None
            try:
                bank = get_asset_bank()
                if aid.startswith("WOLF_"):
                    w, h, rgba = bank.render_wolf_rgba(aid)
                elif aid.startswith("CUSTOM:"):
                    w, h, rgba = bank.render_custom_rgba(aid)
                else:
                    w, h, rgba = bank.render_ambermoon_rgba(aid, pal_override=pal_ov)
                png = encode_png_rgba(w, h, rgba)
            except Exception as exc:
                self.send_json(404, {"ok": False, "error": str(exc)})
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            if aid.startswith("CUSTOM:"):
                self.send_header("Cache-Control", "no-store, must-revalidate")
            else:
                self.send_header("Cache-Control", "no-cache, must-revalidate")
            self.send_header("Content-Length", str(len(png)))
            self.end_headers()
            self.wfile.write(png)
            return

        return super().do_GET()

    def do_POST(self):
        global RUNNING_DOSBOX_PROC
        parsed = urllib.parse.urlparse(self.path)
        length = int(self.headers.get("Content-Length") or "0")
        raw_body = self.rfile.read(length) if length > 0 else b"{}"
        try:
            body = json.loads(raw_body.decode("utf-8"))
        except Exception as exc:
            self.send_json(400, {"ok": False, "error": f"JSON non valido: {exc}"})
            return

        if parsed.path == "/api/save":
            qs = urllib.parse.parse_qs(parsed.query)
            sub_name = (qs.get("dir") or [body.get("dir", "")])[0]
            resolved = resolve_subdir(sub_name)
            if not resolved:
                self.send_json(404, {"ok": False, "error": f"Sottocartella gioco non trovata: {sub_name}"})
                return
            _, dir_path = resolved
            try:
                mh_bytes = base64.b64decode(body["mapheadB64"], validate=True)
                gm_bytes = base64.b64decode(body["gamemapsB64"], validate=True)
            except Exception as exc:
                self.send_json(400, {"ok": False, "error": f"Payload base64 non valido: {exc}"})
                return

            if len(mh_bytes) < 402 or not gm_bytes.startswith(b"TED5v1.0"):
                self.send_json(400, {"ok": False, "error": "Header MAPHEAD/GAMEMAPS non valido"})
                return

            mh_existing, _ = find_case_insensitive_file(dir_path, "maphead.wl6")
            gm_existing, _ = find_case_insensitive_file(dir_path, "gamemaps.wl6")
            mh_target = os.path.join(dir_path, mh_existing or "MAPHEAD.WL6")
            gm_target = os.path.join(dir_path, gm_existing or "GAMEMAPS.WL6")

            for target, payload in ((mh_target, mh_bytes), (gm_target, gm_bytes)):
                tmp_path = target + ".tmp"
                with open(tmp_path, "wb") as f:
                    f.write(payload)
                os.replace(tmp_path, target)

            wmtex_bytes = 0
            if body.get("wmtexB64"):
                try:
                    wt_bytes = base64.b64decode(body["wmtexB64"], validate=True)
                    wt_existing, _ = find_case_insensitive_file(dir_path, "wmtex.wl6")
                    wt_target = os.path.join(dir_path, wt_existing or "WMTEX.WL6")
                    tmp_wt = wt_target + ".tmp"
                    with open(tmp_wt, "wb") as f:
                        f.write(wt_bytes)
                    os.replace(tmp_wt, wt_target)
                    wmtex_bytes = len(wt_bytes)
                except Exception as exc:
                    self.send_json(400, {"ok": False, "error": f"Payload wmtexB64 non valido: {exc}"})
                    return

            self.send_json(200, {
                "ok": True,
                "dir": sub_name,
                "path": dir_path,
                "mapheadBytes": len(mh_bytes),
                "gamemapsBytes": len(gm_bytes),
                "wmtexBytes": wmtex_bytes,
            })
            return

        if parsed.path == "/api/assets/project":
            import ambermoon_extract
            action = body.get("action")
            if action == "load_pack":
                pack_id = (body.get("pack") or "").strip()
                if not re.fullmatch(r"[A-Za-z0-9_-]+", pack_id):
                    self.send_json(400, {"ok": False, "error": "Nome pack non valido"})
                    return
                pack_path = os.path.join(ambermoon_extract.PACKS_DIR, pack_id + ".json")
                if not os.path.isfile(pack_path):
                    self.send_json(404, {"ok": False, "error": f"Pack non trovato: {pack_id}"})
                    return
                proj = json.loads(open(pack_path, "r", encoding="utf-8").read())
                tmp = ambermoon_extract.DEFAULT_PROJECT_PATH + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(proj, f, indent=2)
                os.replace(tmp, ambermoon_extract.DEFAULT_PROJECT_PATH)
                self.send_json(200, {"ok": True, "pack": pack_id, "project": proj})
                return
            if action == "save_pack":
                raw_name = (body.get("pack") or "").strip()
                safe = re.sub(r"[^A-Za-z0-9_-]+", "_", raw_name).strip("_")
                if not safe:
                    self.send_json(400, {"ok": False, "error": "Inserisci un nome pack valido (lettere/numeri/_/-)"})
                    return
                proj = body.get("project")
                if not isinstance(proj, dict):
                    self.send_json(400, {"ok": False, "error": "Progetto mancante"})
                    return
                os.makedirs(ambermoon_extract.PACKS_DIR, exist_ok=True)
                if body.get("title"):
                    proj["packTitle"] = str(body["title"])
                pack_path = os.path.join(ambermoon_extract.PACKS_DIR, safe + ".json")
                tmp = pack_path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(proj, f, indent=2)
                os.replace(tmp, pack_path)
                self.send_json(200, {"ok": True, "pack": safe, "packs": ambermoon_extract.list_packs()})
                return
            proj = body.get("project") if "project" in body else body
            if proj is None:
                if os.path.isfile(ambermoon_extract.DEFAULT_PROJECT_PATH):
                    os.remove(ambermoon_extract.DEFAULT_PROJECT_PATH)
                self.send_json(200, {"ok": True, "reset": True})
                return
            tmp = ambermoon_extract.DEFAULT_PROJECT_PATH + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(proj, f, indent=2)
            os.replace(tmp, ambermoon_extract.DEFAULT_PROJECT_PATH)
            self.send_json(200, {"ok": True, "path": ambermoon_extract.DEFAULT_PROJECT_PATH})
            return

        if parsed.path == "/api/assets/build":
            import ambermoon_extract
            bank = get_asset_bank()
            proj = body.get("project")
            if proj is None:
                if os.path.isfile(ambermoon_extract.DEFAULT_PROJECT_PATH):
                    proj = json.loads(open(ambermoon_extract.DEFAULT_PROJECT_PATH, "r", encoding="utf-8").read())
                else:
                    proj = ambermoon_extract.create_default_project(bank)
            else:
                tmp = ambermoon_extract.DEFAULT_PROJECT_PATH + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(proj, f, indent=2)
                os.replace(tmp, ambermoon_extract.DEFAULT_PROJECT_PATH)
            try:
                stats = ambermoon_extract.build_and_export(bank, proj)
            except Exception as exc:
                self.send_json(400, {"ok": False, "error": str(exc)})
                return
            self.send_json(200, {"ok": True, "stats": stats})
            return

        if parsed.path == "/api/prefabs/save":
            raw_name = (body.get("name") or "").strip()
            safe = re.sub(r"[^A-Za-z0-9_-]+", "_", raw_name).strip("_")
            if not safe:
                self.send_json(400, {"ok": False, "error": "Inserisci un nome prefab valido (lettere/numeri/_/-)"})
                return
            content = body.get("content")
            if not isinstance(content, str) or "PLANE0" not in content:
                self.send_json(400, {"ok": False, "error": "Contenuto .w3p non valido"})
                return
            prefabs_dir = os.path.join(TOOLS_DIR, "prefabs")
            os.makedirs(prefabs_dir, exist_ok=True)
            target = os.path.join(prefabs_dir, safe + ".w3p")
            tmp = target + ".tmp"
            with open(tmp, "w", encoding="utf-8") as pf:
                pf.write(content)
            os.replace(tmp, target)
            self.send_json(200, {"ok": True, "id": safe, "path": target})
            return

        if parsed.path == "/api/generate":
            gen_bin = os.path.join(DUNGEON_GEN_DIR, "w3d_gen")
            if not os.path.isfile(gen_bin):
                self.send_json(500, {"ok": False, "error": "Eseguibile w3d_gen non trovato in tools/dungeon_gen/"})
                return
            raw_seed = body.get("seed")
            seed_val = None
            if raw_seed is not None and str(raw_seed).strip() != "":
                try:
                    seed_val = int(str(raw_seed).strip(), 0) & 0xFFFFFFFF
                    if seed_val == 0:
                        seed_val = 1
                except ValueError:
                    self.send_json(400, {"ok": False, "error": f"Seed non valido: {raw_seed}"})
                    return
            else:
                seed_val = random.randint(1, 0xFFFFFFFF)

            try:
                with tempfile.TemporaryDirectory(prefix="wm_gen_") as tmpdir:
                    cmd = [
                        gen_bin,
                        "--cfg", "data/dungeon_block.cfg",
                        "--prefab-dir", "..",
                        "--out", tmpdir,
                        "--seed", str(seed_val),
                    ]
                    proc = subprocess.run(
                        cmd,
                        cwd=DUNGEON_GEN_DIR,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                        text=True,
                        timeout=30,
                    )
                    if proc.returncode != 0:
                        self.send_json(500, {"ok": False, "error": f"Generatore fallito (exit {proc.returncode}): {proc.stdout}"})
                        return

                    mh_bytes = open(os.path.join(tmpdir, "MAPHEAD.WL6"), "rb").read()
                    gm_bytes = open(os.path.join(tmpdir, "GAMEMAPS.WL6"), "rb").read()
                    wt_path = os.path.join(tmpdir, "WMTEX.WL6")
                    wt_bytes = open(wt_path, "rb").read() if os.path.isfile(wt_path) else b""

                    level_seeds = []
                    for m in re.finditer(r"Level\s+(\d+)\s+\[([^\]]*)\]\s+seed=(0x[0-9A-Fa-f]+)", proc.stdout):
                        level_seeds.append({
                            "index": int(m.group(1)) - 1,
                            "name": m.group(2),
                            "seed": m.group(3),
                        })

                    self.send_json(200, {
                        "ok": True,
                        "seed": f"0x{seed_val:08X}",
                        "seedDec": seed_val,
                        "levelSeeds": level_seeds,
                        "log": proc.stdout,
                        "mapheadB64": base64.b64encode(mh_bytes).decode("ascii"),
                        "gamemapsB64": base64.b64encode(gm_bytes).decode("ascii"),
                        "wmtexB64": base64.b64encode(wt_bytes).decode("ascii") if wt_bytes else "",
                    })
            except Exception as exc:
                self.send_json(500, {"ok": False, "error": f"Errore esecuzione w3d_gen: {exc}"})
            return

        if parsed.path == "/api/saved_maps/save":
            raw_id = (body.get("id") or body.get("name") or "").strip()
            safe = re.sub(r"[^A-Za-z0-9_-]+", "_", raw_id).strip("_")
            if not safe:
                safe = f"map_{int(time.time())}"
            map_obj = body.get("map")
            if not isinstance(map_obj, dict) or not isinstance(map_obj.get("p0"), list) or len(map_obj["p0"]) != 4096:
                self.send_json(400, {"ok": False, "error": "Payload mappa non valido (attesi 4096 tile)"})
                return
            os.makedirs(SAVED_MAPS_DIR, exist_ok=True)
            map_obj["savedAt"] = time.strftime("%Y-%m-%d %H:%M:%S")
            if body.get("seed"):
                map_obj["seed"] = str(body["seed"])
            target = os.path.join(SAVED_MAPS_DIR, safe + ".json")
            tmp = target + ".tmp"
            with open(tmp, "w", encoding="utf-8") as mf:
                json.dump(map_obj, mf)
            os.replace(tmp, target)
            self.send_json(200, {"ok": True, "id": safe, "path": target})
            return

        if parsed.path == "/api/saved_maps/delete":
            mid = (body.get("id") or "").strip()
            if not re.fullmatch(r"[A-Za-z0-9_-]+", mid):
                self.send_json(400, {"ok": False, "error": "ID mappa salvata non valido"})
                return
            target = os.path.join(SAVED_MAPS_DIR, mid + ".json")
            if os.path.isfile(target):
                os.remove(target)
            self.send_json(200, {"ok": True, "id": mid})
            return

        if parsed.path == "/api/wsl_select":
            raw_path = (body.get("path") or "").strip()
            target_dir = os.path.abspath(os.path.expanduser(raw_path))
            if not os.path.isdir(target_dir):
                self.send_json(400, {"ok": False, "error": f"Cartella WSL inesistente: {target_dir}"})
                return
            probe = inspect_game_dir(target_dir, "custom", target_dir)
            if not probe["hasMaps"]:
                self.send_json(400, {"ok": False, "error": f"La cartella non contiene MAPHEAD.WL6 e GAMEMAPS.WL6: {target_dir}"})
                return
            existing_key = None
            for k, v in CUSTOM_WSL_DIRS.items():
                if os.path.abspath(v) == target_dir:
                    existing_key = k
                    break
            if not existing_key:
                base = re.sub(r"[^A-Za-z0-9_-]+", "_", os.path.basename(target_dir) or "wsl").strip("_") or "wsl"
                existing_key = f"wsl_{base}"
                suffix = 2
                while existing_key in CUSTOM_WSL_DIRS:
                    existing_key = f"wsl_{base}_{suffix}"
                    suffix += 1
                CUSTOM_WSL_DIRS[existing_key] = target_dir
            subdirs = discover_game_subdirs()
            self.send_json(200, {
                "ok": True,
                "selectedName": existing_key,
                "path": target_dir,
                "gameSubdirs": subdirs,
            })
            return

        if parsed.path == "/api/launch":
            qs = urllib.parse.parse_qs(parsed.query)
            sub_name = (qs.get("dir") or [body.get("dir", "")])[0]
            force = bool(body.get("force", False))
            resolved = resolve_subdir(sub_name)
            if not resolved:
                self.send_json(404, {"ok": False, "error": f"Sottocartella gioco non trovata: {sub_name}"})
                return
            info, dir_path = resolved
            if not info["canLaunch"]:
                self.send_json(400, {"ok": False, "error": f"Impossibile avviare in {sub_name}: dosbox o WOLF3D.EXE mancante"})
                return

            if RUNNING_DOSBOX_PROC is not None and RUNNING_DOSBOX_PROC.poll() is None:
                if force:
                    try:
                        RUNNING_DOSBOX_PROC.terminate()
                        RUNNING_DOSBOX_PROC.wait(timeout=3)
                    except Exception:
                        pass
                else:
                    self.send_json(200, {
                        "ok": False,
                        "alreadyRunning": True,
                        "pid": RUNNING_DOSBOX_PROC.pid,
                        "error": f"DOSBox e' gia' in esecuzione (PID {RUNNING_DOSBOX_PROC.pid}).",
                    })
                    return

            raw_ted = body.get("tedlevel")
            if raw_ted is None and "tedlevel" in qs:
                raw_ted = qs["tedlevel"][0]
            ted_level = None
            if raw_ted is not None and str(raw_ted).strip() != "":
                try:
                    tl = int(str(raw_ted).strip())
                    if 0 <= tl <= 99:
                        ted_level = tl
                except ValueError:
                    pass

            dosbox_conf = os.path.join(PROJECT_ROOT, "dosbox.conf")
            exe = info["exeName"] or "WOLF3D.EXE"
            exe_cmd = f"{exe} TEDLEVEL {ted_level} NOWAIT" if ted_level is not None else exe
            if sub_name == "game" and ted_level is None and os.path.isfile(dosbox_conf):
                cmd = ["dosbox", "-conf", dosbox_conf]
                cwd = PROJECT_ROOT
            else:
                if os.path.isfile(dosbox_conf):
                    cmd = ["dosbox", "-conf", dosbox_conf, "-noautoexec", "-c", f"mount w {dir_path}", "-c", "w:", "-c", exe_cmd]
                else:
                    cmd = ["dosbox", "-c", f"mount w {dir_path}", "-c", "w:", "-c", exe_cmd]
                cwd = PROJECT_ROOT

            launch_env = os.environ.copy()
            launch_env["vblank_mode"] = "0"
            launch_env["__GL_SYNC_TO_VBLANK"] = "0"

            log_path = "/tmp/wolfmoon_dosbox.log"
            log_file = open(log_path, "wb")
            try:
                RUNNING_DOSBOX_PROC = subprocess.Popen(
                    cmd,
                    cwd=cwd,
                    env=launch_env,
                    stdout=log_file,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                )
            except Exception as exc:
                log_file.close()
                self.send_json(500, {"ok": False, "error": f"Errore avvio DOSBox: {exc}"})
                return

            self.send_json(200, {
                "ok": True,
                "pid": RUNNING_DOSBOX_PROC.pid,
                "dir": sub_name,
                "cmd": " ".join(cmd),
            })
            return

        self.send_json(404, {"ok": False, "error": "Endpoint non trovato"})


class ReuseTCPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    handler = functools.partial(EditorHandler, directory=EDITOR_DIR)
    with ReuseTCPServer(("0.0.0.0", port), handler) as httpd:
        sys.stdout.write(f"Wolfmoon3D Editor Server su http://localhost:{port}/wolfmoon_editor.html\n")
        sys.stdout.write(f"Project root: {PROJECT_ROOT}\n")
        sys.stdout.flush()
        httpd.serve_forever()


if __name__ == "__main__":
    main()
