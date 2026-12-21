import copy
import math
from pathlib import Path
import re
import shlex
import pygame
from Modules import battle, game as _base_game, tilemap
import json

# ---------------------------------------------------------------------------
# Developer Live Tilemap Editor wrapper around Modules.game
# ---------------------------------------------------------------------------

SECTION_ALIASES = {
    "meta": "meta",
    "info": "meta",
    "settings": "meta",
    "links": "links",
    "neighbors": "links",
    "exits": "links",
    "encounters": "encounters",
    "battles": "encounters",
    "layout": "layout",
    "map": "layout",
    "tiles": "layout",
    "objects": "objects",
    "props": "objects",
}

DIR_OFFSETS = {
    "north": (0, -1),
    "south": (0, 1),
    "east": (1, 0),
    "west": (-1, 0),
}

OPPOSITE_DIR = {
    "north": "south",
    "south": "north",
    "east": "west",
    "west": "east",
}

FALLBACK_TILE_LEGEND = {
    ".": {"color": (45, 52, 74), "solid": False},
    "s": {"color": (218, 198, 138), "solid": False},
    "#": {"color": (105, 118, 152), "solid": True},
    "~": {"color": (35, 90, 145), "solid": True},
    "*": {"color": (190, 175, 90), "solid": False},
    "P": {"color": (72, 76, 98), "solid": False},
}

TILE_LABELS = {
    ".": "Grass",
    "s": "Sand",
    "#": "Wall",
    "~": "Water",
    "*": "Stardust",
    "P": "Floor",
}

FALLBACK_OBJECT_LEGEND = {
    "tree": {"symbol": "T", "ground_symbol": ".", "hitbox": (56, 28), "solid": True},
    "house": {"symbol": "H", "ground_symbol": ".", "hitbox": (220, 48), "solid": True},
    "rock": {"symbol": "R", "ground_symbol": ".", "hitbox": (40, 22), "solid": True},
    "flaming_piano": {
        "image": "Images/Objects/piano_on_fire.png",
        "width": 96,
        "height": 96,
        "hitbox": (68, 28),
        "solid": True,
        "interactable": True,
    },
}

OBJECT_COLORS = {
    "tree": (52, 130, 68),
    "house": (176, 104, 72),
    "rock": (132, 138, 152),
    "flaming_piano": (255, 92, 48),
}

# Colors used by the developer hitbox overlay.
HITBOX_TILE_COLOR = (255, 70, 70)
HITBOX_SOLID_COLOR = (255, 155, 70)
HITBOX_NPC_COLOR = (110, 210, 255)
HITBOX_PLAYER_COLOR = (255, 240, 90)

BRUSH_SIZES = (1, 3, 5)
EDITOR_MODES = ("tiles", "objects", "paths", "cutscenes")
MODE_LABELS = {"tiles": "TILE", "objects": "OBJ", "paths": "PATH", "cutscenes": "CUT"}
CUTSCENE_CONFIRM_KEYS = (pygame.K_z, pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE)
MAX_UNDO = 40
TOP_BAR_H = 42
BOTTOM_BAR_H = 74

_SECTION_RE = re.compile(r"^\s*\[([^\[\]]+)\]\s*$")


def _maps_dir():
    return Path(getattr(_base_game, "MAPS_DIR", Path(__file__).resolve().parent.parent / "Maps"))


def _tile_size(world=None):
    if isinstance(world, dict) and world.get("tile_size"):
        return int(world["tile_size"])
    return int(getattr(_base_game, "TILE_SIZE", 48))


def _chunk_size(world=None):
    if isinstance(world, dict) and world.get("chunk_size"):
        return int(world["chunk_size"])
    return int(getattr(_base_game, "CHUNK_SIZE", 16))


def _ignored_files():
    raw = getattr(tilemap, "IGNORED_MAP_TXT_FILES", {"readme.txt", "notes.txt", "credits.txt"})
    return {str(name).lower() for name in raw}


def _tile_legend():
    legend = getattr(tilemap, "TILE_LEGEND", None)
    if isinstance(legend, dict) and legend:
        return legend
    return FALLBACK_TILE_LEGEND


def _object_legend():
    legend = getattr(tilemap, "OBJECT_LEGEND", None)
    if isinstance(legend, dict) and legend:
        return legend
    return FALLBACK_OBJECT_LEGEND


def _tile_items():
    return list(_tile_legend().items())


def _object_items():
    return list(_object_legend().items())


def _project_dir():
    return Path(getattr(_base_game, "BASE_DIR", Path(__file__).resolve().parent.parent))


def _register_discovered_assets():
    """Add image assets under Images/tiles and Images/Objects to editor/runtime legends."""
    project_dir = _project_dir()
    known_tile_names = {
        "grass": ".",
        "sand": "s",
        "wall": "#",
        "water": "~",
        "stardust": "*",
        "spawn": "P",
    }
    used_tile_symbols = set(tilemap.TILE_LEGEND)
    candidates = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789!$%&+=-@?"

    tile_dir = project_dir / "Images" / "tiles"
    if tile_dir.exists():
        for path in sorted(tile_dir.iterdir(), key=lambda p: p.name.lower()):
            if not path.is_file() or path.suffix.lower() not in (".png", ".jpg", ".jpeg", ".gif"):
                continue
            name = path.stem.lower()
            symbol = known_tile_names.get(name)
            if symbol is None:
                for candidate in candidates:
                    if candidate not in used_tile_symbols:
                        symbol = candidate
                        break
                if symbol is None:
                    continue
            used_tile_symbols.add(symbol)
            if symbol not in tilemap.TILE_LEGEND:
                tilemap.TILE_LEGEND[symbol] = {
                    "name": path.stem.replace("_", " ").title(),
                    "image": f"Images/tiles/{path.name}",
                    "color": (120, 130, 150),
                    "side_color": (78, 86, 104),
                    "solid": False,
                    "height": 0,
                    "priority": 3,
                    "sunken": False,
                    "transition_size": 12,
                }

    object_dir = project_dir / "Images" / "Objects"
    if not object_dir.exists():
        object_dir = project_dir / "Images" / "objects"
    if object_dir.exists():
        for path in sorted(object_dir.iterdir(), key=lambda p: p.name.lower()):
            if not path.is_file() or path.suffix.lower() not in (".png", ".jpg", ".jpeg", ".gif"):
                continue
            obj_type = path.stem.lower().replace("-", "_").replace(" ", "_")
            # Keep the discoverable asset name aligned with the runtime object
            # type used by the flaming-piano encounter.
            if obj_type == "piano_on_fire":
                obj_type = "flaming_piano"
            if obj_type not in tilemap.OBJECT_LEGEND:
                tilemap.OBJECT_LEGEND[obj_type] = {
                    "image": f"Images/Objects/{path.name}",
                    "width": 48,
                    "height": 48,
                    "hitbox": (40, 24),
                    "hitbox_offset": (0, 0),
                    "solid": True,
                    "shadow": True,
                    "shadow_size": (44, 14),
                }


def _toolbox_items():
    tiles = [(f"tile:{sym}", name, sym, info) for sym, info in _tile_items() for name in [info.get("name", TILE_LABELS.get(sym, sym))]]
    objects = [(f"object:{otype}", otype, otype, info) for otype, info in _object_items()]
    # Objects are placed first so world props (including newly added ones) are
    # immediately reachable instead of being pushed below the tile palette.
    return objects + tiles


def _add_hotbar_item(dev, kind, item_id):
    hotbar = dev.setdefault("hotbar", [])
    entry = {"kind": kind, "id": item_id}
    if entry in hotbar:
        return
    if len(hotbar) < 9:
        hotbar.append(entry)
    else:
        slot = min(max(int(dev.get("hotbar_selected_slot", 0)), 0), 8)
        hotbar[slot] = entry


def _fmt_num(val):
    try:
        f = float(val)
    except (TypeError, ValueError):
        return str(val)
    if math.isfinite(f) and f.is_integer():
        return str(int(f))
    return f"{f:.2f}".rstrip("0").rstrip(".")


def _normalize_rows(rows, size, pad="."):
    out = []
    for r in range(size):
        if r < len(rows):
            row = list(rows[r][:size])
            if len(row) < size:
                row.extend([pad] * (size - len(row)))
        else:
            row = [pad] * size
        out.append(row)
    return out


def _sanitize_chunk_name(raw):
    name = str(raw or "").strip().replace("\\", "/").split("/")[-1]
    name = re.sub(r"\s+", "_", name)
    name = re.sub(r"[^A-Za-z0-9_.\-]", "", name)
    if not name:
        return None
    if not name.lower().endswith(".txt"):
        name += ".txt"
    if name.lower() in _ignored_files():
        return None
    return name


def _strip_comment(line):
    in_quote = None
    out = []
    for ch in line:
        if ch in ('"', "'"):
            if in_quote == ch:
                in_quote = None
            elif in_quote is None:
                in_quote = ch
        elif ch in ("#", ";") and in_quote is None:
            break
        out.append(ch)
    return "".join(out).strip()


def _parse_object_entry(raw_line):
    cleaned = _strip_comment(raw_line)
    if not cleaned:
        return None
    try:
        tokens = shlex.split(cleaned, posix=True)
    except ValueError:
        tokens = cleaned.split()
    if not tokens:
        return None

    pos_tokens = []
    kv = {}
    for tok in tokens:
        if "=" in tok:
            k, v = tok.split("=", 1)
            kv[k.strip().lower()] = v.strip()
        else:
            pos_tokens.append(tok)

    obj_type = kv.get("type") or kv.get("name") or (pos_tokens[0] if pos_tokens else "")
    if not obj_type:
        return None

    try:
        if "x" in kv:
            x = float(kv["x"])
        elif len(pos_tokens) >= 2:
            x = float(pos_tokens[1])
        else:
            return None

        if "y" in kv:
            y = float(kv["y"])
        elif len(pos_tokens) >= 3:
            y = float(pos_tokens[2])
        else:
            return None
    except ValueError:
        return None

    return {
        "type": obj_type,
        "x": x,
        "y": y,
        "raw": raw_line.rstrip("\r\n"),
    }


def _format_object_entry(entry):
    if entry.get("raw"):
        return entry["raw"]
    return f"{entry['type']} {_fmt_num(entry['x'])} {_fmt_num(entry['y'])}"


def _console_help():
    return (
        "Commands: set maxhp <n>, set hp <n>, set stardust <n>, "
        "set atk|def|spd|level|xp <n>, give item <id> [n], "
        "give weapon <id>, equip <id>, heal [n], full, list items/weapons, "
        "hitbox [on|off]"
    )


def _execute_console_command(data, command):
    try:
        parts = shlex.split(command.strip())
    except ValueError as exc:
        return f"Console error: {exc}"
    if not parts:
        return ""

    verb = parts[0].lower()
    args = [part.lower() for part in parts[1:]]
    p = battle._ensure_player_stats(data)

    if verb == "help":
        return _console_help()
    if verb in ("hitbox", "hitboxes"):
        if not args or args[0] in ("toggle", "t"):
            enabled = set_hitbox_overlay(data)
        elif args[0] in ("on", "true", "1", "show"):
            enabled = set_hitbox_overlay(data, True)
        elif args[0] in ("off", "false", "0", "hide"):
            enabled = set_hitbox_overlay(data, False)
        else:
            return "Usage: hitbox [on|off]"
        return f"Hitbox overlay is now {'ON' if enabled else 'OFF'}."
    if verb == "list":
        if args and args[0] == "items":
            return "Items: " + ", ".join(sorted(battle.ITEMS))
        if args and args[0] in ("weapons", "weapon"):
            return "Weapons: " + ", ".join(sorted(battle.WEAPONS))
        return "Usage: list items | list weapons"
    if verb == "set" and len(args) >= 2:
        field, raw_value = args[0], args[1]
        try:
            value = int(raw_value)
        except ValueError:
            return "Value must be an integer."
        field_aliases = {
            "maxhp": "max_hp", "max_hp": "max_hp", "hp": "hp",
            "stardust": "stardust", "maxstardust": "max_stardust",
            "max_stardust": "max_stardust", "atk": "atk", "def": "def",
            "spd": "spd", "level": "level", "xp": "xp",
        }
        stat = field_aliases.get(field)
        if stat is None:
            return f"Unknown stat '{field}'."
        if stat == "max_hp":
            p["max_hp"] = max(1, value)
            p["hp"] = min(p["hp"], p["max_hp"])
        elif stat == "max_stardust":
            p["max_stardust"] = max(1, value)
            p["stardust"] = min(p["stardust"], p["max_stardust"])
        elif stat == "hp":
            p["hp"] = max(0, min(value, p["max_hp"]))
        elif stat == "stardust":
            p["stardust"] = max(0, min(value, p["max_stardust"]))
        else:
            p[stat] = max(0, value)
        data["player_stats"] = battle.normalize_player_stats(p)
        return f"Set {field} to {value}."
    if verb == "give" and len(args) >= 2:
        kind = args[0]
        item_id = args[1]
        qty = int(args[2]) if len(args) >= 3 and args[2].isdigit() else 1
        if kind == "item":
            if battle.add_item(data, item_id, qty):
                return f"Gave {qty}x {battle.ITEMS[item_id]['name']}."
            return f"Unknown item '{item_id}'."
        if kind in ("weapon", "weapons"):
            ok, message = battle.add_weapon(data, item_id)
            return message
        return "Usage: give item <id> [n] | give weapon <id>"
    if verb == "equip" and args:
        return battle.equip_weapon(data, args[0])[1]
    if verb == "heal":
        amount = int(args[0]) if args and args[0].isdigit() else p["max_hp"] - p["hp"]
        p["hp"] = min(p["max_hp"], p["hp"] + max(0, amount))
        return f"HP is now {p['hp']}/{p['max_hp']}."
    if verb == "full":
        p["hp"] = p["max_hp"]
        p["stardust"] = p["max_stardust"]
        return "HP and Stardust restored."
    if verb == "giveitem" and args:
        qty = int(args[1]) if len(args) >= 2 and args[1].isdigit() else 1
        if battle.add_item(data, args[0], qty):
            return f"Gave {qty}x {battle.ITEMS[args[0]]['name']}."
        return f"Unknown item '{args[0]}'."
    return "Unknown command. Type 'help' for commands."


def _obj_key(entry):
    return (str(entry["type"]), round(float(entry["x"]), 2), round(float(entry["y"]), 2))


# ---------------------------------------------------------------------------
# Cutscene data (stored in Maps/cutscenes.json so it works with every tilemap)
# ---------------------------------------------------------------------------

def _cutscenes_json_path():
    return _maps_dir() / "cutscenes.json"


def _load_cutscenes_json(world=None):
    path = _cutscenes_json_path()
    if path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(raw, dict):
                chunks = raw.get("chunks", raw)
                if isinstance(chunks, dict):
                    return {
                        "chunks": {
                            str(k): [dict(e) for e in v if isinstance(e, dict)]
                            for k, v in chunks.items()
                            if isinstance(v, list)
                        }
                    }
        except (OSError, ValueError, json.JSONDecodeError):
            pass
    return {"chunks": {}}


def _save_cutscene_entries(world, chunk_id, entries):
    del world  # kept for symmetry with the other map writers
    path = _cutscenes_json_path()
    data = _load_cutscenes_json()
    data.setdefault("chunks", {})[str(chunk_id)] = [
        {"id": str(e.get("id", "cut")), "steps": list(e.get("steps", []))}
        for e in entries
        if isinstance(e, dict)
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _normalize_cutscene_step(raw):
    if not isinstance(raw, dict):
        return None
    kind = str(raw.get("kind", "text")).strip().lower()
    if kind == "code":
        kind = "trigger"
    if kind not in ("text", "dialogue", "wait", "move", "trigger"):
        kind = "text"
    step = {"kind": kind}
    if kind == "wait":
        try:
            step["seconds"] = max(0.1, min(30.0, float(raw.get("seconds", 1.0))))
        except (TypeError, ValueError):
            step["seconds"] = 1.0
    elif kind == "move":
        step["character"] = str(raw.get("character") or "player")[:40]
        try:
            step["x"] = float(raw.get("x", 0))
            step["y"] = float(raw.get("y", 0))
            step["duration"] = max(0.1, min(30.0, float(raw.get("duration", 1.0))))
        except (TypeError, ValueError):
            step["x"], step["y"], step["duration"] = 0.0, 0.0, 1.0
        step["wait"] = bool(raw.get("wait", True))
    elif kind == "trigger":
        step["code"] = str(raw.get("code") or raw.get("trigger") or "")[:500]
    else:
        step["text"] = str(raw.get("text", ""))[:800]
        if kind == "dialogue":
            step["speaker"] = str(raw.get("speaker") or "")[:40]
            character = str(raw.get("character") or "").strip()
            if character:
                step["character"] = character[:40]
            expression = str(raw.get("expression") or "").strip()
            if expression:
                step["expression"] = expression[:40]
    return step


def _cutscene_dialogue_prompt(step):
    step = step if isinstance(step, dict) else {}
    fields = {
        "text": str(step.get("text") or ""),
        "speaker": str(step.get("speaker") or ""),
        "character": str(step.get("character") or ""),
        "expression": str(step.get("expression") or ""),
    }
    return {
        "kind": "cutscene_dialogue",
        "fields": fields,
        "field": "text",
        "text": fields["text"],
    }


def _cutscene_entries(doc):
    """Reads cutscenes from the editor doc, which mirrors cutscenes.json."""
    lines = doc.get("extra_sections", {}).get("cutscenes", [])
    entries = []
    for line in lines:
        if not isinstance(line, str) or not line.strip() or line.lstrip().startswith(("#", ";")):
            continue
        name, sep, raw = line.partition("=")
        if not sep or not name.strip():
            continue
        try:
            payload = json.loads(raw.strip())
        except (ValueError, json.JSONDecodeError):
            payload = None
        if not isinstance(payload, dict):
            payload = {}
        raw_steps = payload.get("steps", [])
        steps = []
        if isinstance(raw_steps, list):
            for item in raw_steps:
                step = _normalize_cutscene_step(item)
                if step is not None:
                    steps.append(step)
        entries.append({"id": name.strip(), "steps": steps})
    return entries


def _write_cutscene_entries(doc, entries):
    lines = []
    for entry in entries:
        payload = {"steps": entry.get("steps", [])}
        lines.append(f"{entry['id']} = {json.dumps(payload, ensure_ascii=False)}")
    sections = doc.setdefault("section_order", [])
    if lines:
        doc.setdefault("extra_sections", {})["cutscenes"] = lines
        if "cutscenes" not in sections:
            sections.append("cutscenes")
    else:
        doc.get("extra_sections", {}).pop("cutscenes", None)
        if "cutscenes" in sections:
            sections.remove("cutscenes")


# ---------------------------------------------------------------------------
# Section-preserving chunk .txt reader & writer
# ---------------------------------------------------------------------------

def _read_chunk_doc(chunk_id, world):
    csize = _chunk_size(world)
    path = _maps_dir() / chunk_id

    doc = {
        "chunk_id": chunk_id,
        "has_sections": False,
        "section_order": [],
        "extra_sections": {},   # sec_name -> list[str]
        "links": {},            # dir -> chunk_id
        "rows": [["." for _ in range(csize)] for _ in range(csize)],
        "objects": [],
    }

    if path.exists():
        text = path.read_text(encoding="utf-8")
        raw_lines = text.splitlines()
        saw_section = False
        cur_sec = None
        layout_lines = []
        object_lines = []
        link_lines = []

        for line in raw_lines:
            m = _SECTION_RE.match(line)
            if m:
                saw_section = True
                raw_name = m.group(1).strip().lower()
                cur_sec = SECTION_ALIASES.get(raw_name, raw_name)
                if cur_sec not in doc["section_order"]:
                    doc["section_order"].append(cur_sec)
                if cur_sec not in ("layout", "objects", "links"):
                    doc["extra_sections"].setdefault(cur_sec, [])
                continue

            if not saw_section:
                if line.strip():
                    layout_lines.append(line.strip())
                continue

            if cur_sec == "layout":
                if line.strip():
                    layout_lines.append(line.strip())
            elif cur_sec == "objects":
                if line.strip():
                    object_lines.append(line)
            elif cur_sec == "links":
                if line.strip():
                    link_lines.append(line)
            elif cur_sec is not None:
                doc["extra_sections"].setdefault(cur_sec, []).append(line)

        doc["has_sections"] = saw_section
        doc["rows"] = _normalize_rows(layout_lines, csize) if layout_lines else doc["rows"]

        for ol in object_lines:
            if ol.lstrip().startswith(("#", ";")):
                continue
            parsed = _parse_object_entry(ol)
            if parsed is not None:
                doc["objects"].append(parsed)

        for ll in link_lines:
            cleaned = _strip_comment(ll)
            if not cleaned or "=" not in cleaned:
                continue
            k, v = cleaned.split("=", 1)
            d = k.strip().lower()
            d = {"n": "north", "s": "south", "e": "east", "w": "west"}.get(d, d)
            target = v.strip()
            if d in DIR_OFFSETS and target:
                doc["links"][d] = target
    else:
        # Fallback for built-in chunks not yet exported to disk.
        getter = getattr(tilemap, "get_chunk_raw_rows", None)
        if callable(getter) and world is not None:
            try:
                raw_rows = getter(world, chunk_id)
                if raw_rows:
                    doc["rows"] = _normalize_rows(raw_rows, csize)
            except Exception:
                pass
        doc["has_sections"] = True
        doc["section_order"] = ["meta", "links", "encounters", "layout", "objects"]
        doc["extra_sections"]["meta"] = ["auto_sand = true"]
        doc["extra_sections"]["encounters"] = ["enabled = false"]

    # Sync any reciprocal links the loaded world already knows about.
    if world is not None and not doc["links"]:
        for d in DIR_OFFSETS:
            try:
                nb = tilemap.get_neighbor_id(world, chunk_id, d)
            except Exception:
                nb = None
            if nb:
                doc["links"][d] = nb

    # objects.json is the canonical object store for the current tilemap runtime.
    # Merge it into the editor document instead of replacing/overwriting it with
    # only objects found in a chunk file.
    try:
        object_data = _load_or_seed_objects_json(world)
        json_objects = object_data.get("chunks", {}).get(chunk_id, [])
    except Exception:
        json_objects = []

    merged_objects = []
    seen_object_keys = set()
    for obj in list(doc["objects"]) + [dict(o) for o in json_objects if isinstance(o, dict)]:
        try:
            key = _obj_key(obj)
        except (KeyError, TypeError, ValueError):
            continue
        if key in seen_object_keys:
            continue
        seen_object_keys.add(key)
        merged_objects.append(dict(obj))
    doc["objects"] = merged_objects

    # Cutscenes live in their own JSON file so they survive with any tilemap
    # version (including layout-only .txt chunks).
    _write_cutscene_entries(doc, _load_cutscenes_json(world).get("chunks", {}).get(chunk_id, []))

    return doc


def _supports_sections():
    """True when Modules/tilemap.py supports [meta]/[links]/[layout]/[objects] headers."""
    return callable(getattr(tilemap, "parse_chunk_text", None))


def _world_json_path():
    wf = getattr(tilemap, "WORLD_FILE", "world.json")
    return _maps_dir() / wf


def _load_or_seed_world_json(world):
    path = _world_json_path()
    csize = _chunk_size(world)
    if path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                raw.setdefault("chunk_size", csize)
                raw.setdefault("start_chunk", world.get("start_chunk", "start_room.txt"))
                raw.setdefault("chunks", {})
                return raw
        except (OSError, ValueError, json.JSONDecodeError):
            pass

    cfg = world.get("config", {}) if isinstance(world, dict) else {}
    src_chunks = cfg.get("chunks") or getattr(tilemap, "DEFAULT_WORLD", {}).get("chunks", {})
    chunks = {
        str(cid): {str(d): str(t) for d, t in (links or {}).items() if t}
        for cid, links in src_chunks.items()
    }
    return {
        "chunk_size": csize,
        "start_chunk": world.get("start_chunk") or cfg.get("start_chunk") or "start_room.txt",
        "chunks": chunks,
    }


def _save_world_json_link(world, cur_id, direction, new_id):
    data = _load_or_seed_world_json(world)
    chunks = data.setdefault("chunks", {})
    chunks.setdefault(cur_id, {})
    chunks.setdefault(new_id, {})
    if direction in DIR_OFFSETS:
        chunks[cur_id][direction] = new_id
        chunks[new_id][OPPOSITE_DIR[direction]] = cur_id
    path = _world_json_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _materialize_world_chunks_to_disk(world):
    """Exports any in-memory default chunks to Maps/ before writing a new file,
    so adding one chunk never disables the rest of the built-in world.
    """
    if not isinstance(world, dict):
        return
    maps_dir = _maps_dir()
    maps_dir.mkdir(parents=True, exist_ok=True)
    csize = _chunk_size(world)
    tsize = _tile_size(world)

    cfg_chunks = world.get("config", {}).get("chunks") or getattr(
        tilemap, "DEFAULT_WORLD", {}
    ).get("chunks", {})
    if not cfg_chunks:
        return

    if _supports_sections():
        exporter = getattr(tilemap, "export_default_chunks", None)
        if callable(exporter):
            exporter(maps_dir, overwrite=False, include_comments=False, default_tile_size=tsize)
            return

    default_chunks = getattr(tilemap, "DEFAULT_CHUNKS", {})
    getter = getattr(tilemap, "get_chunk_raw_rows", None)
    for cid in cfg_chunks:
        dest = maps_dir / cid
        if dest.exists():
            continue
        rows = default_chunks.get(cid)
        if rows is None and callable(getter):
            rows = getter(world, cid)
        if not rows:
            continue
        norm = _normalize_rows(rows, csize)
        dest.write_text("\n".join("".join(r) for r in norm) + "\n", encoding="utf-8")

    if not _supports_sections() and not _world_json_path().exists():
        wdata = _load_or_seed_world_json(world)
        _world_json_path().write_text(json.dumps(wdata, indent=2) + "\n", encoding="utf-8")


def _write_chunk_doc(chunk_id, doc, csize):
    maps_dir = _maps_dir()
    maps_dir.mkdir(parents=True, exist_ok=True)
    path = maps_dir / chunk_id

    rows = _normalize_rows(doc["rows"], csize)
    row_lines = ["".join(r) for r in rows]

    # Never write [meta]/[links]/[layout]/[objects] to an older layout-only tilemap.py.
    if not _supports_sections():
        path.write_text("\n".join(row_lines) + "\n", encoding="utf-8")
        return path

    use_sections = doc["has_sections"] or bool(doc["objects"]) or bool(doc["links"])
    if not use_sections:
        path.write_text("\n".join(row_lines) + "\n", encoding="utf-8")
        return path

    order = list(doc.get("section_order") or [])
    for required in ("meta", "links", "encounters", "layout", "objects"):
        if required not in order:
            if required == "meta":
                order.insert(0, required)
            elif required == "links":
                idx = order.index("meta") + 1 if "meta" in order else 0
                order.insert(idx, required)
            elif required == "encounters":
                idx = order.index("links") + 1 if "links" in order else 0
                order.insert(idx, required)
            else:
                order.append(required)

    out = []
    for sec in order:
        out.append(f"[{sec}]")
        if sec == "layout":
            out.extend(row_lines)
        elif sec == "objects":
            for obj in doc["objects"]:
                out.append(_format_object_entry(obj))
        elif sec == "links":
            for d in ("north", "south", "east", "west"):
                target = doc["links"].get(d)
                if target:
                    out.append(f"{d} = {target}")
        else:
            sec_lines = list(doc.get("extra_sections", {}).get(sec, []))
            while sec_lines and not sec_lines[-1].strip():
                sec_lines.pop()
            if sec == "meta" and not sec_lines:
                sec_lines = ["auto_sand = true"]
            elif sec == "encounters" and not sec_lines:
                sec_lines = ["enabled = false"]
            out.extend(sec_lines)
        out.append("")

    while out and not out[-1]:
        out.pop()
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return path


def _objects_json_path():
    of = getattr(tilemap, "OBJECTS_FILE", "objects.json")
    return _maps_dir() / of


def _load_or_seed_objects_json(world):
    path = _objects_json_path()
    if path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(raw, dict):
                raw_chunks = raw.get("chunks", raw)
                if isinstance(raw_chunks, dict):
                    return {
                        "chunks": {
                            str(k): [dict(e) for e in v if isinstance(e, dict)]
                            for k, v in raw_chunks.items()
                            if isinstance(v, list)
                        }
                    }
        except (OSError, ValueError, json.JSONDecodeError):
            pass

    src_chunks = {}
    if isinstance(world, dict):
        src_chunks = world.get("objects_config", {}).get("chunks") or {}
    if not src_chunks:
        src_chunks = getattr(tilemap, "DEFAULT_OBJECTS", {}).get("chunks") or {}
    return {
        "chunks": {
            str(k): [dict(e) for e in v if isinstance(e, dict)]
            for k, v in src_chunks.items()
            if isinstance(v, list)
        }
    }


def _save_objects_json_entries(world, updates_by_chunk):
    if not updates_by_chunk:
        return None
    data = _load_or_seed_objects_json(world)
    chunks = data.setdefault("chunks", {})
    for cid, objs in updates_by_chunk.items():
        chunks[cid] = [copy.deepcopy(o) for o in (objs or []) if isinstance(o, dict)]
    path = _objects_json_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return path


def _save_all_dirty(screen, data, dev):
    world = data["world"]
    csize = _chunk_size(world)
    dirty_ids = [cid for cid, buf in dev["buffers"].items() if buf["dirty"]]
    if not dirty_ids:
        _reload_world_live(screen, data)
        _base_game.set_status(data, "Reloaded world (no unsaved edits).")
        return

    _materialize_world_chunks_to_disk(world)
    use_sec = _supports_sections()
    has_obj_json = _objects_json_path().exists()
    obj_updates = {}

    for cid in dirty_ids:
        buf = dev["buffers"][cid]
        _write_chunk_doc(cid, buf["doc"], csize)
        if not use_sec:
            obj_updates[cid] = buf["doc"]["objects"]
        elif has_obj_json and not buf["doc"]["has_sections"] and not buf["doc"]["links"] and not buf["doc"]["objects"]:
            obj_updates[cid] = []
        buf["disk_rows"] = [list(r) for r in buf["doc"]["rows"]]
        buf["disk_objs"] = copy.deepcopy(buf["doc"]["objects"])
        _save_cutscene_entries(world, cid, _cutscene_entries(buf["doc"]))
        buf["dirty"] = False

    if obj_updates:
        _save_objects_json_entries(world, obj_updates)

    _reload_world_live(screen, data)
    label = dirty_ids[0] if len(dirty_ids) == 1 else f"{len(dirty_ids)} chunks"
    _base_game.set_status(data, f"Saved & rebuilt {label}!")


def _create_linked_chunk(screen, data, dev, raw_name, direction=None):
    new_id = _sanitize_chunk_name(raw_name)
    if not new_id:
        _base_game.set_status(data, "Invalid chunk filename.")
        return False

    maps_dir = _maps_dir()
    maps_dir.mkdir(parents=True, exist_ok=True)
    world = data["world"]
    csize = _chunk_size(world)
    cur_id = data["active_chunk"]
    target_path = maps_dir / new_id

    # Keep all existing built-in chunks on disk BEFORE adding the new file.
    _materialize_world_chunks_to_disk(world)

    use_sec = _supports_sections()
    if not target_path.exists():
        new_doc = {
            "chunk_id": new_id,
            "has_sections": use_sec,
            "section_order": ["meta", "links", "encounters", "layout", "objects"],
            "extra_sections": {
                "meta": ["auto_sand = true"],
                "encounters": ["enabled = false"],
            },
            "links": {},
            "rows": [["." for _ in range(csize)] for _ in range(csize)],
            "objects": [],
        }
        if direction in OPPOSITE_DIR:
            new_doc["links"][OPPOSITE_DIR[direction]] = cur_id
        _write_chunk_doc(new_id, new_doc, csize)
    elif use_sec and direction in OPPOSITE_DIR:
        existing = _read_chunk_doc(new_id, world)
        existing["links"][OPPOSITE_DIR[direction]] = cur_id
        _write_chunk_doc(new_id, existing, csize)

    if use_sec:
        if direction in DIR_OFFSETS:
            cur_buf = _get_buffer(dev, cur_id, world)
            cur_buf["doc"]["links"][direction] = new_id
            _write_chunk_doc(cur_id, cur_buf["doc"], csize)
            cur_buf["disk_rows"] = [list(r) for r in cur_buf["doc"]["rows"]]
            cur_buf["disk_objs"] = copy.deepcopy(cur_buf["doc"]["objects"])
            cur_buf["dirty"] = False
    else:
        _save_world_json_link(world, cur_id, direction, new_id)

    dev["buffers"].pop(new_id, None)
    _reload_world_live(screen, data, target_chunk=new_id, move_player=True, center_cam=True)
    _get_buffer(dev, new_id, data["world"])
    _base_game.set_status(data, f"Created & linked {new_id}!")
    return True


# ---------------------------------------------------------------------------
# Editor state, buffers, undo/redo, live reload
# ---------------------------------------------------------------------------

def _get_fonts(dev):
    if "_fonts" not in dev:
        try:
            ui_font = pygame.font.SysFont("consolas", 14, bold=True)
            tiny_font = pygame.font.SysFont("consolas", 12)
            big_font = pygame.font.SysFont("consolas", 18, bold=True)
        except Exception:
            ui_font = pygame.font.Font(None, 18)
            tiny_font = pygame.font.Font(None, 16)
            big_font = pygame.font.Font(None, 24)
        dev["_fonts"] = {"ui": ui_font, "tiny": tiny_font, "big": big_font}
    return dev["_fonts"]


def _ensure_dev(data):
    dev = data.get("_dev")
    if dev is None:
        _register_discovered_assets()
        tile_list = _tile_items()
        obj_list = _object_items()
        dev = {
            "active": False,
            "mode": "tiles",           # "tiles" or "objects"
            "object_tool": "place",    # "place" or "delete"
            "toolbox_open": False,
            "hotbar": [],
            "hotbar_selected_slot": 0,
            "selected_tile": tile_list[0][0] if tile_list else ".",
            "selected_obj": obj_list[0][0] if obj_list else "tree",
            "brush_idx": 0,
            "selected_obj_index": -1,
            "path_drag_idx": -1,
            "await_path_select": False,
            "cutscene_index": 0,
            "cutscene_step": 0,
            "cutscene_play": None,
            "show_grid": True,
            "show_collisions": False,
            "show_hitboxes": False,
            "show_chunk_list": False,
            "prompt": None,            # None or {"kind": "new_chunk", "dir": str|None, "text": str}
            "buffers": {},             # chunk_id -> {"doc", "disk_rows", "disk_objs", "dirty", "undo", "redo"}
            "painting": None,          # None, "paint", "erase", "pan"
            "last_pan_pos": (0, 0),
            "last_paint_cell": None,
            "ui_rects": {},            # populated each draw for click hit-testing
        }
        for sym, _info in tile_list[:9]:
            dev["hotbar"].append({"kind": "tile", "id": sym})
        data["_dev"] = dev
    else:
        dev.setdefault("toolbox_open", False)
        dev.setdefault("hotbar", [])
        dev.setdefault("hotbar_selected_slot", 0)
        dev.setdefault("object_tool", "place")
        dev.setdefault("selected_obj_index", -1)
        dev.setdefault("path_drag_idx", -1)
        dev.setdefault("await_path_select", False)
        dev.setdefault("cutscene_index", 0)
        dev.setdefault("cutscene_step", 0)
        dev.setdefault("cutscene_play", None)
        dev.setdefault("show_hitboxes", False)
        _register_discovered_assets()
        if not dev["hotbar"]:
            dev["hotbar"] = [
                {"kind": "tile", "id": sym}
                for sym, _info in _tile_items()[:9]
            ]
    return dev


def set_hitbox_overlay(data, enabled=None):
    """Turns the developer hitbox overlay on/off (toggles when ``enabled`` is None)."""
    dev = _ensure_dev(data)
    if enabled is None:
        dev["show_hitboxes"] = not dev.get("show_hitboxes", False)
    else:
        dev["show_hitboxes"] = bool(enabled)
    state = "ON" if dev["show_hitboxes"] else "OFF"
    _base_game.set_status(data, f"Hitbox overlay: {state}")
    return dev["show_hitboxes"]


def toggle_hitbox_overlay(data):
    """Convenience wrapper for the dev launcher's keyboard shortcut."""
    return set_hitbox_overlay(data)


# ---------------------------------------------------------------------------
# Editor tool helpers: modes, object selection, NPC paths, cutscenes
# ---------------------------------------------------------------------------

def _set_editor_mode(dev, mode):
    if mode not in EDITOR_MODES:
        return
    dev["mode"] = mode
    dev["painting"] = None
    dev["path_drag_idx"] = -1
    dev["await_path_select"] = False
    dev["cutscene_play"] = None
    if mode in ("paths", "cutscenes"):
        dev["show_chunk_list"] = False


def _cycle_editor_mode(dev):
    current = dev.get("mode", "tiles")
    idx = EDITOR_MODES.index(current) if current in EDITOR_MODES else 0
    _set_editor_mode(dev, EDITOR_MODES[(idx + 1) % len(EDITOR_MODES)])


def _find_object_near(buf, world_x, world_y, tsize, max_dist=None):
    objects = buf["doc"]["objects"]
    if max_dist is None:
        max_dist = tsize * 1.1
    best_i, best_d = None, max_dist
    for i, obj in enumerate(objects):
        try:
            ox = (float(obj["x"]) + 0.5) * tsize
            oy = (float(obj["y"]) + 0.5) * tsize
        except (KeyError, TypeError, ValueError):
            continue
        dist = math.hypot(ox - world_x, oy - world_y)
        if dist < best_d:
            best_i, best_d = i, dist
    return best_i


def _object_doc_world_pos(obj, tsize):
    x = (float(obj["x"]) + 0.5) * tsize
    y_off = 1.0 if str(obj.get("anchor", "tile_bottom")) == "tile_bottom" else 0.5
    return x, (float(obj["y"]) + y_off) * tsize


def _sync_npc_live(data, doc_obj, tsize):
    """Pushes unsaved path changes into the live compiled world for preview."""
    world = data.get("world")
    if world is None or not isinstance(doc_obj, dict):
        return
    try:
        surrounding = tilemap.get_surrounding_chunks(world, data.get("active_chunk"))
    except Exception:
        return
    expected_ax, expected_ay = _object_doc_world_pos(doc_obj, tsize)
    best_obj, best_dist = None, 2.0
    for cid in surrounding.values():
        if not cid:
            continue
        chunk = world.get("built_cache", {}).get(cid)
        if not isinstance(chunk, dict):
            continue
        for obj in chunk.get("object_items", ()):
            if obj.get("type") != doc_obj.get("type"):
                continue
            ax, ay = obj.get("base_ax", 1e9), obj.get("base_ay", 1e9)
            dist = min(
                abs(ax - expected_ax) + abs(ay - expected_ay),
                abs(ax - expected_ax) + abs(ay - (expected_ay + tsize / 2.0)),
            )
            if dist < best_dist:
                best_obj, best_dist = obj, dist
    if best_obj is None:
        return
    points = doc_obj.get("move_points")
    best_obj["move_points"] = (
        [tuple(float(v) for v in p[:2]) for p in points if isinstance(p, (list, tuple)) and len(p) >= 2]
        if isinstance(points, list) else []
    )
    best_obj["move_loop"] = bool(doc_obj.get("move_loop", True))
    try:
        best_obj["move_speed"] = float(doc_obj.get("move_speed", 60.0))
    except (TypeError, ValueError):
        best_obj["move_speed"] = 60.0
    best_obj.setdefault("_runtime", {})["target_index"] = 0


def _selected_doc_object(dev, buf):
    objects = buf["doc"]["objects"]
    idx = dev.get("selected_obj_index", -1)
    if 0 <= idx < len(objects):
        return idx, objects[idx]
    return -1, None


def _append_path_point(dev, buf, data, col, row, csize, tsize):
    idx, obj = _selected_doc_object(dev, buf)
    if obj is None:
        return False
    col = max(0, min(csize - 1, int(col)))
    row = max(0, min(csize - 1, int(row)))
    points = obj.get("move_points")
    points = [list(p) for p in points if isinstance(p, (list, tuple)) and len(p) >= 2] if isinstance(points, list) else []
    if points and [float(points[-1][0]), float(points[-1][1])] == [float(col), float(row)]:
        return False
    _push_undo(buf)
    obj["move_points"] = points + [[col, row]]
    buf["dirty"] = True
    _sync_npc_live(data, obj, tsize)
    return True


def _set_path_point(dev, buf, data, point_idx, col, row, csize, tsize):
    idx, obj = _selected_doc_object(dev, buf)
    points = obj.get("move_points") if obj is not None else None
    if not isinstance(points, list) or not 0 <= point_idx < len(points):
        return False
    col = max(0, min(csize - 1, int(col)))
    row = max(0, min(csize - 1, int(row)))
    if list(points[point_idx]) == [col, row]:
        return False
    _push_undo(buf)
    points[point_idx] = [col, row]
    buf["dirty"] = True
    _sync_npc_live(data, obj, tsize)
    return True


def _remove_path_point_near(dev, buf, data, world_x, world_y, tsize):
    idx, obj = _selected_doc_object(dev, buf)
    points = obj.get("move_points") if obj is not None else None
    if not isinstance(points, list) or not points:
        return False
    best_i, best_d = None, tsize * 0.55
    for i, point in enumerate(points):
        if not isinstance(point, (list, tuple)) or len(point) < 2:
            continue
        px = (float(point[0]) + 0.5) * tsize
        py = (float(point[1]) + 1.0) * tsize
        dist = math.hypot(px - world_x, py - world_y)
        if dist < best_d:
            best_i, best_d = i, dist
    if best_i is None:
        return False
    _push_undo(buf)
    points.pop(best_i)
    buf["dirty"] = True
    _sync_npc_live(data, obj, tsize)
    return True


def _update_npc_field(dev, buf, data, key, value, tsize):
    idx, obj = _selected_doc_object(dev, buf)
    if obj is None or obj.get(key) == value:
        return False
    _push_undo(buf)
    obj[key] = value
    buf["dirty"] = True
    _sync_npc_live(data, obj, tsize)
    return True


def _step_label(step, index):
    kind = str(step.get("kind", "text"))
    if kind == "wait":
        return f"{index + 1}. Wait {_fmt_num(step.get('seconds', 1.0))}s"
    if kind == "move":
        return f"{index + 1}. Move {step.get('character', 'character')} to ({_fmt_num(step.get('x', 0))}, {_fmt_num(step.get('y', 0))})"
    if kind == "trigger":
        code = str(step.get("code") or "").strip()
        return f"{index + 1}. Trigger: {code or '(none)'}"
    speaker = str(step.get("speaker") or "").strip()
    text = str(step.get("text") or "").replace("\n", " ")[:34]
    expression = str(step.get("expression") or "").strip()
    if expression:
        speaker = f"{speaker} [{expression}]"
    prefix = f"{speaker}: " if speaker else ""
    return f"{index + 1}. {kind.title()}: {prefix}{text}"


def _start_cutscene_preview(dev, index):
    dev["cutscene_play"] = {"idx": int(index), "step": 0, "timer": 0.0}


def _advance_cutscene_preview(dev, buf, dt):
    play = dev.get("cutscene_play")
    if not isinstance(play, dict):
        return
    entries = _cutscene_entries(buf["doc"])
    idx = play.get("idx", -1)
    if not 0 <= idx < len(entries):
        dev["cutscene_play"] = None
        return
    steps = entries[idx].get("steps", [])
    step_idx = play.get("step", 0)
    if not 0 <= step_idx < len(steps):
        dev["cutscene_play"] = None
        return
    step = steps[step_idx]
    if step.get("kind") == "wait":
        play["timer"] = float(play.get("timer", 0.0)) + max(0.0, dt)
        if play["timer"] >= float(step.get("seconds", 1.0)):
            play["step"] = step_idx + 1
            play["timer"] = 0.0
            if play["step"] >= len(steps):
                dev["cutscene_play"] = None
    elif step.get("kind") in ("move", "trigger"):
        duration = float(step.get("duration", 0.1)) if step.get("kind") == "move" else 0.0
        play["timer"] = float(play.get("timer", 0.0)) + max(0.0, dt)
        if step.get("kind") == "trigger" or play["timer"] >= duration:
            play["step"] = step_idx + 1
            play["timer"] = 0.0
            if play["step"] >= len(steps):
                dev["cutscene_play"] = None


def _get_buffer(dev, chunk_id, world):
    buf = dev["buffers"].get(chunk_id)
    if buf is None:
        doc = _read_chunk_doc(chunk_id, world)
        buf = {
            "doc": doc,
            "disk_rows": [list(r) for r in doc["rows"]],
            "disk_objs": copy.deepcopy(doc["objects"]),
            "dirty": False,
            "undo": [],
            "redo": [],
        }
        dev["buffers"][chunk_id] = buf
    return buf


def _snapshot(doc):
    return {
        "rows": [list(r) for r in doc["rows"]],
        "objects": copy.deepcopy(doc["objects"]),
        "links": dict(doc["links"]),
        "extra_sections": copy.deepcopy(doc.get("extra_sections", {})),
        "section_order": list(doc.get("section_order", [])),
    }


def _apply_snapshot(buf, snap):
    buf["doc"]["rows"] = [list(r) for r in snap["rows"]]
    buf["doc"]["objects"] = copy.deepcopy(snap["objects"])
    buf["doc"]["links"] = dict(snap["links"])
    if "extra_sections" in snap:
        buf["doc"]["extra_sections"] = copy.deepcopy(snap["extra_sections"])
    if "section_order" in snap:
        buf["doc"]["section_order"] = list(snap["section_order"])
    buf["dirty"] = True


def _push_undo(buf):
    buf["undo"].append(_snapshot(buf["doc"]))
    if len(buf["undo"]) > MAX_UNDO:
        buf["undo"].pop(0)
    buf["redo"].clear()


def _paint_cells(buf, col, row, sym, brush_size, csize):
    half = brush_size // 2
    changed = False
    rows = buf["doc"]["rows"]
    for dr in range(-half, half + 1):
        for dc in range(-half, half + 1):
            rr = row + dr
            cc = col + dc
            if 0 <= rr < csize and 0 <= cc < csize:
                if rows[rr][cc] != sym:
                    rows[rr][cc] = sym
                    changed = True
    if changed:
        buf["dirty"] = True
    return changed


def _flood_fill(buf, start_col, start_row, new_sym, csize):
    rows = buf["doc"]["rows"]
    if not (0 <= start_row < csize and 0 <= start_col < csize):
        return False
    target = rows[start_row][start_col]
    if target == new_sym:
        return False
    _push_undo(buf)
    stack = [(start_col, start_row)]
    visited = set()
    changed = False
    while stack:
        c, r = stack.pop()
        if (c, r) in visited or not (0 <= r < csize and 0 <= c < csize):
            continue
        visited.add((c, r))
        if rows[r][c] != target:
            continue
        rows[r][c] = new_sym
        changed = True
        stack.extend(((c + 1, r), (c - 1, r), (c, r + 1), (c, r - 1)))
    if changed:
        buf["dirty"] = True
    return changed


def _place_object(buf, obj_type, x, y, csize):
    x = max(0.0, min(float(csize - 0.05), round(x, 2)))
    y = max(0.0, min(float(csize - 0.05), round(y, 2)))
    _push_undo(buf)
    buf["doc"]["objects"].append({"type": obj_type, "x": x, "y": y, "raw": ""})
    buf["dirty"] = True


def _remove_object_near(buf, world_x, world_y, tsize):
    objs = buf["doc"]["objects"]
    best_i = None
    best_d = tsize * 1.1
    for i, obj in enumerate(objs):
        ox = (float(obj["x"]) + 0.5) * tsize
        oy = (float(obj["y"]) + 0.5) * tsize
        d = math.hypot(ox - world_x, oy - world_y)
        if d < best_d:
            best_d = d
            best_i = i
    if best_i is not None:
        _push_undo(buf)
        removed = objs.pop(best_i)
        buf["dirty"] = True
        return removed
    return None


def _list_all_chunks(world):
    found = set()
    maps_dir = _maps_dir()
    ignored = _ignored_files()
    if maps_dir.exists():
        for p in maps_dir.glob("*.txt"):
            if p.name.lower() not in ignored:
                found.add(p.name)
    if isinstance(world, dict):
        sc = world.get("start_chunk")
        if sc:
            found.add(sc)
    return sorted(found)


def _move_player_to_chunk_center(data, world):
    player = data.get("player")
    if player is None:
        return
    chunk_px = world.get("chunk_px", _chunk_size(world) * _tile_size(world))
    rect = player["rect"]
    player["x"] = float(chunk_px // 2 - rect.width // 2)
    player["y"] = float(chunk_px // 2 - rect.height // 2)
    rect.topleft = (round(player["x"]), round(player["y"]))


def _center_camera_on_chunk(screen, data):
    world = data.get("world")
    if not world:
        return
    sw, sh = screen.get_size()
    chunk_px = world.get("chunk_px", _chunk_size(world) * _tile_size(world))
    data["cam_x"] = chunk_px / 2.0 - sw / 2.0
    data["cam_y"] = chunk_px / 2.0 - sh / 2.0


def _reload_world_live(screen, data, target_chunk=None, move_player=False, center_cam=False):
    old_cam = (data.get("cam_x", 0.0), data.get("cam_y", 0.0))
    cid = target_chunk or data.get("active_chunk")
    new_world = _base_game.load_world()
    if not tilemap.has_chunk(new_world, cid):
        cid = new_world["start_chunk"]
    data["world"] = new_world
    data["active_chunk"] = cid
    data["map_file"] = cid
    tilemap.load_active_area(new_world, cid)

    if move_player:
        _move_player_to_chunk_center(data, new_world)

    if center_cam:
        _center_camera_on_chunk(screen, data)
    else:
        data["cam_x"], data["cam_y"] = old_cam




def _switch_to_chunk(screen, data, dev, target_id, dir_step=None):
    world = data["world"]
    if not tilemap.has_chunk(world, target_id) and not (_maps_dir() / target_id).exists():
        _base_game.set_status(data, f"Chunk not found: {target_id}")
        return
    data["active_chunk"] = target_id
    data["map_file"] = target_id
    tilemap.load_active_area(world, target_id)
    _get_buffer(dev, target_id, world)
    _move_player_to_chunk_center(data, world)
    _center_camera_on_chunk(screen, data)
    _base_game.set_status(data, f"Editing {Path(target_id).stem}")





def _toggle_editor(screen, data, dev):
    dev["active"] = not dev["active"]
    dev["painting"] = None
    dev["prompt"] = None
    dev["show_chunk_list"] = False
    if dev["active"]:
        _get_buffer(dev, data["active_chunk"], data["world"])
        _center_camera_on_chunk(screen, data)
        _base_game.set_status(data, "Live Editor ON  (Ctrl+S: Save | F1: Play)")
    else:
        _base_game.snap_camera(screen, data)
        dirty_n = sum(1 for b in dev["buffers"].values() if b["dirty"])
        if dirty_n:
            _base_game.set_status(data, f"Editor OFF ({dirty_n} chunk(s) unsaved — Ctrl+S in editor)")
        else:
            _base_game.set_status(data, "Back to play mode")


# ---------------------------------------------------------------------------
# Event handling
# ---------------------------------------------------------------------------

def _world_pos_from_screen(data, sx, sy):
    return sx + data.get("cam_x", 0.0), sy + data.get("cam_y", 0.0)


_UI_CONTAINER_KEYS = {"top_bar", "bottom_bar", "chunk_panel", "toolbox", "modal", "tool_rail", "context_panel"}


def _hit_ui(dev, pos):
    ui_rects = dev["ui_rects"]

    # 1. Chunk list drawer items sit above the map and edge buttons.
    for item in ui_rects.get("chunk_items", ()):
        if item["rect"].collidepoint(pos):
            return f"chunk:{item['id']}"
    chunk_panel = ui_rects.get("chunk_panel")
    if isinstance(chunk_panel, pygame.Rect) and chunk_panel.collidepoint(pos):
        return "chunk_panel"

    # 2. Specific top-bar buttons and bottom-bar palette swatches/cards.
    for key, rect in ui_rects.items():
        if key in _UI_CONTAINER_KEYS:
            continue
        if isinstance(rect, pygame.Rect) and rect.collidepoint(pos):
            return key
    for item in ui_rects.get("palette_items", ()):
        if item["rect"].collidepoint(pos):
            return f"pal:{item['id']}"
    for item in ui_rects.get("toolbox_items", ()):
        if item["rect"].collidepoint(pos):
            return f"toolbox:{item['kind']}:{item['id']}"

    # 3. Container bars swallow stray clicks so you don't paint behind them.
    for key in ("top_bar", "bottom_bar", "toolbox", "modal"):
        rect = ui_rects.get(key)
        if isinstance(rect, pygame.Rect) and rect.collidepoint(pos):
            return key

    # 4. World-space edge jump / "+ Create" buttons.
    for item in ui_rects.get("edge_btns", ()):
        if item["rect"].collidepoint(pos):
            return f"edge:{item['dir']}:{item.get('target') or ''}"
    return None


def _handle_editor_events(screen, events, dt, data, dev):
    world = data["world"]
    tsize = _tile_size(world)
    csize = _chunk_size(world)
    cur_id = data["active_chunk"]
    buf = _get_buffer(dev, cur_id, world)

    # Smooth keyboard camera panning (when not typing in a prompt).
    if dev["prompt"] is None:
        keys = pygame.key.get_pressed()
        mods = pygame.key.get_mods()
        if not (mods & pygame.KMOD_CTRL):
            pan_speed = 540.0 * (1.8 if mods & pygame.KMOD_SHIFT else 1.0)
            px = (keys[pygame.K_d] or keys[pygame.K_RIGHT]) - (keys[pygame.K_a] or keys[pygame.K_LEFT])
            py = (keys[pygame.K_s] or keys[pygame.K_DOWN]) - (keys[pygame.K_w] or keys[pygame.K_UP])
            if px or py:
                data["cam_x"] += px * pan_speed * min(dt, 0.1)
                data["cam_y"] += py * pan_speed * min(dt, 0.1)

    for event in events:
        # Cutscene preview swallows input until it finishes or is cancelled.
        if dev.get("cutscene_play") is not None:
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    dev["cutscene_play"] = None
                elif event.key in CUTSCENE_CONFIRM_KEYS:
                    play = dev["cutscene_play"]
                    entries = _cutscene_entries(buf["doc"])
                    idx = play.get("idx", -1)
                    if 0 <= idx < len(entries):
                        play["step"] = int(play.get("step", 0)) + 1
                        play["timer"] = 0.0
                        if play["step"] >= len(entries[idx].get("steps", [])):
                            dev["cutscene_play"] = None
                    else:
                        dev["cutscene_play"] = None
            continue

        if event.type == pygame.KEYDOWN:
            mods = event.mod

            # Modal text prompt consumes typing events first.
            if dev["prompt"] is not None:
                p = dev["prompt"]
                if event.key == pygame.K_ESCAPE:
                    dev["prompt"] = None
                elif p.get("kind") == "cutscene_dialogue" and event.key == pygame.K_TAB:
                    fields = p.setdefault("fields", {})
                    field = str(p.get("field", "text"))
                    fields[field] = p.get("text", "")
                    order = ("text", "speaker", "character", "expression")
                    index = order.index(field) if field in order else 0
                    field = order[(index + (1 if not (mods & pygame.KMOD_SHIFT) else -1)) % len(order)]
                    p["field"] = field
                    p["text"] = str(fields.get(field, ""))
                elif event.key == pygame.K_RETURN:
                    if p.get("kind") == "console":
                        result = _execute_console_command(data, p["text"])
                        if result:
                            dev.setdefault("console_lines", []).append(f"> {p['text']}")
                            dev["console_lines"].append(result)
                            dev["console_lines"] = dev["console_lines"][-8:]
                        p["text"] = ""
                    elif p.get("kind") == "new_chunk":
                        if _create_linked_chunk(screen, data, dev, p["text"], p.get("dir")):
                            dev["prompt"] = None
                    elif p.get("kind") == "npc_props":
                        try:
                            props = json.loads(p["text"])
                        except json.JSONDecodeError as exc:
                            _base_game.set_status(data, f"Invalid NPC JSON: {exc}")
                        else:
                            obj_index = dev.get("_npc_edit_obj")
                            if isinstance(obj_index, int) and 0 <= obj_index < len(buf["doc"]["objects"]):
                                _push_undo(buf)
                                for key in (
                                    "speaker", "character", "expression", "dialogue", "text",
                                    "move_points", "move_loop", "move_speed", "follow_player",
                                    "anchor", "offset", "hitbox", "hitbox_offset",
                                ):
                                    if key in props:
                                        buf["doc"]["objects"][obj_index][key] = props[key]
                                buf["dirty"] = True
                                _sync_npc_live(data, buf["doc"]["objects"][obj_index], tsize)
                                _base_game.set_status(data, "Updated NPC properties.")
                        dev["prompt"] = None
                    elif p.get("kind") == "cutscene_new":
                        raw_id = re.sub(r"[^A-Za-z0-9_ -]", "", p["text"]).strip()
                        cut_id = raw_id.replace(" ", "_").lower() or f"cut_{len(_cutscene_entries(buf['doc'])) + 1}"
                        entries = _cutscene_entries(buf["doc"])
                        if any(e["id"] == cut_id for e in entries):
                            _base_game.set_status(data, f"Cutscene '{cut_id}' already exists.")
                        else:
                            _push_undo(buf)
                            entries.append({"id": cut_id, "steps": []})
                            _write_cutscene_entries(buf["doc"], entries)
                            buf["dirty"] = True
                            dev["cutscene_index"] = len(entries) - 1
                            dev["cutscene_step"] = 0
                            _base_game.set_status(data, f"Created cutscene '{cut_id}'.")
                        dev["prompt"] = None
                    elif p.get("kind") == "cutscene_dialogue":
                        fields = p.setdefault("fields", {})
                        fields[str(p.get("field", "text"))] = p.get("text", "")
                        target = dev.get("_cutscene_edit")
                        if isinstance(target, (tuple, list)) and len(target) == 2:
                            entries = _cutscene_entries(buf["doc"])
                            cidx, sidx = int(target[0]), int(target[1])
                            if 0 <= cidx < len(entries) and 0 <= sidx < len(entries[cidx]["steps"]):
                                step = {
                                    "kind": "dialogue",
                                    "speaker": str(fields.get("speaker") or "")[:40],
                                    "character": str(fields.get("character") or "")[:40],
                                    "expression": str(fields.get("expression") or "")[:40],
                                    "text": str(fields.get("text") or "")[:800],
                                }
                                _push_undo(buf)
                                entries[cidx]["steps"][sidx] = _normalize_cutscene_step(step)
                                _write_cutscene_entries(buf["doc"], entries)
                                buf["dirty"] = True
                                _base_game.set_status(data, "Updated dialogue.")
                        dev["prompt"] = None
                    elif p.get("kind") == "cutscene_step":
                        target = dev.get("_cutscene_edit")
                        try:
                            step = json.loads(p["text"])
                        except json.JSONDecodeError as exc:
                            _base_game.set_status(data, f"Invalid step JSON: {exc}")
                        else:
                            step = _normalize_cutscene_step(step)
                            if step is None or not isinstance(target, (tuple, list)) or len(target) != 2:
                                _base_game.set_status(data, "No cutscene step selected.")
                            else:
                                entries = _cutscene_entries(buf["doc"])
                                cidx, sidx = int(target[0]), int(target[1])
                                if 0 <= cidx < len(entries) and 0 <= sidx < len(entries[cidx]["steps"]):
                                    _push_undo(buf)
                                    entries[cidx]["steps"][sidx] = step
                                    _write_cutscene_entries(buf["doc"], entries)
                                    buf["dirty"] = True
                                    _base_game.set_status(data, "Updated cutscene step.")
                        dev["prompt"] = None
                elif event.key == pygame.K_BACKSPACE:
                    p["text"] = p["text"][:-1]
                elif event.unicode and event.unicode.isprintable():
                    limit = 1200 if p.get("kind") in ("console", "npc_props", "cutscene_step", "cutscene_dialogue") else 36
                    if len(p["text"]) < limit:
                        p["text"] += event.unicode
                continue

            if event.key == pygame.K_F1:
                _toggle_editor(screen, data, dev)
                return
            if event.key == pygame.K_ESCAPE:
                if dev["show_chunk_list"]:
                    dev["show_chunk_list"] = False
                else:
                    _toggle_editor(screen, data, dev)
                return

            if (mods & pygame.KMOD_CTRL) and event.key == pygame.K_s:
                _save_all_dirty(screen, data, dev)
                continue
            if (mods & pygame.KMOD_CTRL) and event.key == pygame.K_r:
                dev["buffers"].pop(cur_id, None)
                _reload_world_live(screen, data)
                _get_buffer(dev, cur_id, data["world"])
                _base_game.set_status(data, f"Reverted {cur_id} from disk.")
                continue
            if (mods & pygame.KMOD_CTRL) and event.key == pygame.K_z:
                if mods & pygame.KMOD_SHIFT:
                    if buf["redo"]:
                        buf["undo"].append(_snapshot(buf["doc"]))
                        _apply_snapshot(buf, buf["redo"].pop())
                        _base_game.set_status(data, "Redid edit")
                elif buf["undo"]:
                    buf["redo"].append(_snapshot(buf["doc"]))
                    _apply_snapshot(buf, buf["undo"].pop())
                    _base_game.set_status(data, "Undid edit")
                continue
            if (mods & pygame.KMOD_CTRL) and event.key == pygame.K_y:
                if buf["redo"]:
                    buf["undo"].append(_snapshot(buf["doc"]))
                    _apply_snapshot(buf, buf["redo"].pop())
                    _base_game.set_status(data, "Redid edit")
                continue

            if event.key == pygame.K_o:
                _cycle_editor_mode(dev)
                _base_game.set_status(data, f"Editor mode: {MODE_LABELS[dev['mode']]}")
            elif event.key == pygame.K_p and dev["mode"] == "paths":
                mx, my = pygame.mouse.get_pos()
                wx, wy = _world_pos_from_screen(data, mx, my)
                idx = _find_object_near(buf, wx, wy, tsize)
                if idx is None:
                    _base_game.set_status(data, "Hover near an NPC to select its path.")
                else:
                    dev["selected_obj_index"] = idx
                    dev["path_drag_idx"] = -1
                    _base_game.set_status(data, f"Editing path for {buf['doc']['objects'][idx].get('type', 'object')}")
            elif event.key == pygame.K_DELETE and dev["mode"] == "paths":
                mx, my = pygame.mouse.get_pos()
                wx, wy = _world_pos_from_screen(data, mx, my)
                if _remove_path_point_near(dev, buf, data, wx, wy, tsize):
                    _base_game.set_status(data, "Removed waypoint")
            elif event.key == pygame.K_RETURN and dev["mode"] == "paths":
                mx, my = pygame.mouse.get_pos()
                wx, wy = _world_pos_from_screen(data, mx, my)
                pcol, prow = math.floor(wx / tsize), math.floor(wy / tsize)
                if _append_path_point(dev, buf, data, pcol, prow, csize, tsize):
                    _base_game.set_status(data, "Added path waypoint")
            elif event.key == pygame.K_l and dev["mode"] == "paths":
                idx, obj = _selected_doc_object(dev, buf)
                if obj is not None:
                    value = not bool(obj.get("move_loop", True))
                    _update_npc_field(dev, buf, data, "move_loop", value, tsize)
                    _base_game.set_status(data, f"Path loop: {'ON' if value else 'OFF'}")
            elif event.key == pygame.K_k and dev["mode"] == "paths":
                idx, obj = _selected_doc_object(dev, buf)
                if obj is not None:
                    try:
                        current = float(obj.get("move_speed", 60.0))
                    except (TypeError, ValueError):
                        current = 60.0
                    value = max(10.0, min(600.0, current + (10.0 if not (mods & pygame.KMOD_SHIFT) else -10.0)))
                    _update_npc_field(dev, buf, data, "move_speed", value, tsize)
                    _base_game.set_status(data, f"Path speed: {_fmt_num(value)}")
            elif event.key == pygame.K_n and dev["mode"] == "cutscenes":
                dev["prompt"] = {"kind": "cutscene_new", "text": ""}
            elif event.key in (pygame.K_1, pygame.K_2, pygame.K_3, pygame.K_4, pygame.K_5) and dev["mode"] == "cutscenes":
                entries = _cutscene_entries(buf["doc"])
                cidx = int(dev.get("cutscene_index", 0))
                if 0 <= cidx < len(entries):
                    presets = {
                        pygame.K_1: {"kind": "dialogue", "speaker": "", "text": "New dialogue"},
                        pygame.K_2: {"kind": "move", "character": "player", "x": 0, "y": 0, "duration": 1.0},
                        pygame.K_3: {"kind": "trigger", "code": "on_cutscene_event"},
                        pygame.K_4: {"kind": "wait", "seconds": 1.0},
                        pygame.K_5: {"kind": "text", "text": "New text"},
                    }
                    step = presets[event.key]
                    _push_undo(buf)
                    entries[cidx]["steps"].append(step)
                    _write_cutscene_entries(buf["doc"], entries)
                    buf["dirty"] = True
                    dev["cutscene_step"] = len(entries[cidx]["steps"]) - 1
                    dev["_cutscene_edit"] = (cidx, dev["cutscene_step"])
                    if step.get("kind") == "dialogue":
                        dev["prompt"] = _cutscene_dialogue_prompt(step)
                    else:
                        dev["prompt"] = {"kind": "cutscene_step", "text": json.dumps(step, ensure_ascii=False)}
            elif event.key == pygame.K_DELETE and dev["mode"] == "cutscenes":
                entries = _cutscene_entries(buf["doc"])
                cidx = int(dev.get("cutscene_index", 0))
                if 0 <= cidx < len(entries):
                    _push_undo(buf)
                    removed = entries.pop(cidx)
                    _write_cutscene_entries(buf["doc"], entries)
                    buf["dirty"] = True
                    dev["cutscene_index"] = max(0, min(cidx, len(entries) - 1))
                    dev["cutscene_step"] = 0
                    dev["cutscene_play"] = None
                    _base_game.set_status(data, f"Deleted cutscene {removed['id']}")
            elif event.key in (pygame.K_UP, pygame.K_DOWN) and dev["mode"] == "cutscenes":
                entries = _cutscene_entries(buf["doc"])
                cidx = int(dev.get("cutscene_index", 0))
                step_idx = int(dev.get("cutscene_step", 0))
                if entries:
                    cidx = max(0, min(cidx + (1 if event.key == pygame.K_DOWN else -1), len(entries) - 1))
                    dev["cutscene_index"] = cidx
                    dev["cutscene_step"] = max(0, min(step_idx, len(entries[cidx]["steps"]) - 1))
                elif event.key == pygame.K_DOWN:
                    dev["cutscene_index"] = 0
            elif event.key in (pygame.K_LEFT, pygame.K_RIGHT) and dev["mode"] == "cutscenes":
                entries = _cutscene_entries(buf["doc"])
                cidx = int(dev.get("cutscene_index", 0))
                if 0 <= cidx < len(entries):
                    steps = entries[cidx]["steps"]
                    step_idx = int(dev.get("cutscene_step", 0))
                    step_idx = max(0, min(step_idx + (1 if event.key == pygame.K_RIGHT else -1), max(0, len(steps) - 1)))
                    dev["cutscene_step"] = step_idx
            elif event.key == pygame.K_RETURN and dev["mode"] == "cutscenes":
                entries = _cutscene_entries(buf["doc"])
                cidx = int(dev.get("cutscene_index", 0))
                if 0 <= cidx < len(entries):
                    step_idx = int(dev.get("cutscene_step", 0))
                    if step_idx >= len(entries[cidx]["steps"]):
                        _push_undo(buf)
                        entries[cidx]["steps"].append({"kind": "dialogue", "speaker": "", "text": "New dialogue"})
                        _write_cutscene_entries(buf["doc"], entries)
                        buf["dirty"] = True
                        step_idx = len(entries[cidx]["steps"]) - 1
                        dev["cutscene_step"] = step_idx
                    default_step = entries[cidx]["steps"][step_idx]
                    dev["_cutscene_edit"] = (cidx, step_idx)
                    if str(default_step.get("kind", "")).lower() == "dialogue":
                        dev["prompt"] = _cutscene_dialogue_prompt(default_step)
                    else:
                        dev["prompt"] = {"kind": "cutscene_step", "text": json.dumps(default_step, ensure_ascii=False)}
            elif event.key == pygame.K_SPACE and dev["mode"] == "cutscenes":
                entries = _cutscene_entries(buf["doc"])
                cidx = int(dev.get("cutscene_index", 0))
                if 0 <= cidx < len(entries):
                    _start_cutscene_preview(dev, cidx)
            elif event.key == pygame.K_v and dev["mode"] in ("objects", "paths"):
                mx, my = pygame.mouse.get_pos()
                world_x = (mx + data["cam_x"]) / tsize
                world_y = (my + data["cam_y"]) / tsize
                best_index = None
                best_distance = 1.5
                for i, obj in enumerate(buf["doc"]["objects"]):
                    obj_x, obj_y = _object_doc_world_pos(obj, tsize)
                    distance = math.hypot(obj_x - wx, obj_y - wy)
                    if distance < best_distance:
                        best_distance = distance
                        best_index = i
                if best_index is None:
                    _base_game.set_status(data, "Hover near an object to edit NPC properties.")
                else:
                    dev["_npc_edit_obj"] = best_index
                    dev["prompt"] = {
                        "kind": "npc_props",
                        "text": json.dumps({
                            key: buf["doc"]["objects"][best_index][key]
                            for key in (
                                "speaker", "character", "expression", "dialogue", "text",
                                "move_points", "move_loop", "move_speed", "follow_player",
                                "anchor", "offset", "hitbox", "hitbox_offset",
                            )
                            if key in buf["doc"]["objects"][best_index]
                        }, ensure_ascii=False),
                    }
            elif event.key == pygame.K_d and dev["mode"] == "objects":
                dev["object_tool"] = "delete" if dev["object_tool"] == "place" else "place"
                _base_game.set_status(data, f"Object tool: {dev['object_tool'].title()}")
            elif event.key == pygame.K_g:
                dev["show_grid"] = not dev["show_grid"]
            elif event.key == pygame.K_c:
                dev["show_collisions"] = not dev["show_collisions"]
            elif event.key == pygame.K_l:
                dev["show_chunk_list"] = not dev["show_chunk_list"]
            elif event.key == pygame.K_n:
                dev["prompt"] = {"kind": "new_chunk", "dir": None, "text": ""}
            elif event.key == pygame.K_BACKQUOTE:
                dev["prompt"] = {"kind": "console", "text": ""}
            elif event.key in (pygame.K_HOME, pygame.K_SPACE):
                _center_camera_on_chunk(screen, data)
            elif event.key == pygame.K_LEFTBRACKET:
                dev["brush_idx"] = max(0, dev["brush_idx"] - 1)
            elif event.key == pygame.K_RIGHTBRACKET:
                dev["brush_idx"] = min(len(BRUSH_SIZES) - 1, dev["brush_idx"] + 1)
            elif event.key == pygame.K_f and dev["mode"] == "tiles":
                mx, my = pygame.mouse.get_pos()
                wx, wy = _world_pos_from_screen(data, mx, my)
                col, row = math.floor(wx / tsize), math.floor(wy / tsize)
                if _flood_fill(buf, col, row, dev["selected_tile"], csize):
                    _base_game.set_status(data, "Flood filled!")
            elif event.key == pygame.K_t:
                mx, my = pygame.mouse.get_pos()
                wx, wy = _world_pos_from_screen(data, mx, my)
                player = data.get("player")
                if player is not None:
                    rect = player["rect"]
                    player["x"] = wx - rect.width / 2.0
                    player["y"] = wy - rect.height / 2.0
                    rect.topleft = (round(player["x"]), round(player["y"]))
                    _base_game.set_status(data, "Teleported player to cursor")
            elif pygame.K_1 <= event.key <= pygame.K_9:
                idx = event.key - pygame.K_1
                if idx < len(dev["hotbar"]):
                    entry = dev["hotbar"][idx]
                    dev["hotbar_selected_slot"] = idx
                    if entry["kind"] == "tile":
                        dev["mode"] = "tiles"
                        dev["selected_tile"] = entry["id"]
                    else:
                        dev["mode"] = "objects"
                        dev["selected_obj"] = entry["id"]

        elif event.type == pygame.MOUSEBUTTONDOWN:
            if dev["prompt"] is not None:
                p = dev["prompt"]
                if p.get("kind") == "cutscene_dialogue" and event.button == 1:
                    for field in ("text", "speaker", "character", "expression"):
                        rect = dev["ui_rects"].get(f"cutscene_field:{field}")
                        if rect is not None and rect.collidepoint(event.pos):
                            fields = p.setdefault("fields", {})
                            current = str(p.get("field", "text"))
                            fields[current] = p.get("text", "")
                            p["field"] = field
                            p["text"] = str(fields.get(field, ""))
                            break
                continue

            pos = event.pos
            hit = _hit_ui(dev, pos)
            if hit:
                if hit.startswith("ctx_"):
                    hit = "btn_" + hit[4:]
                if event.button != 1:
                    continue
                if hit == "btn_mode":
                    _cycle_editor_mode(dev)
                    _base_game.set_status(data, f"Editor mode: {MODE_LABELS[dev['mode']]}")
                elif hit.startswith("mode:"):
                    _set_editor_mode(dev, hit.split(":", 1)[1])
                    _base_game.set_status(data, f"Editor mode: {MODE_LABELS[dev['mode']]}")
                elif hit == "btn_path_select":
                    dev["await_path_select"] = True
                    _base_game.set_status(data, "Click an NPC on the map to select its path.")
                elif hit == "btn_path_clear":
                    idx, obj = _selected_doc_object(dev, buf)
                    if obj is not None:
                        _push_undo(buf)
                        obj["move_points"] = []
                        buf["dirty"] = True
                        _sync_npc_live(data, obj, tsize)
                        _base_game.set_status(data, "Cleared NPC path")
                elif hit == "btn_path_loop":
                    idx, obj = _selected_doc_object(dev, buf)
                    if obj is not None:
                        value = not bool(obj.get("move_loop", True))
                        _update_npc_field(dev, buf, data, "move_loop", value, tsize)
                        _base_game.set_status(data, f"Path loop: {'ON' if value else 'OFF'}")
                elif hit == "btn_path_speed":
                    idx, obj = _selected_doc_object(dev, buf)
                    if obj is not None:
                        try:
                            current = float(obj.get("move_speed", 60.0))
                        except (TypeError, ValueError):
                            current = 60.0
                        value = max(10.0, min(600.0, current + 10.0))
                        _update_npc_field(dev, buf, data, "move_speed", value, tsize)
                        _base_game.set_status(data, f"Path speed: {_fmt_num(value)}")
                elif hit == "btn_cut_new":
                    dev["prompt"] = {"kind": "cutscene_new", "text": ""}
                elif hit == "btn_cut_prev" or hit == "btn_cut_next":
                    entries = _cutscene_entries(buf["doc"])
                    if entries:
                        delta = -1 if hit == "btn_cut_prev" else 1
                        cidx = int(dev.get("cutscene_index", 0))
                        cidx = max(0, min(cidx + delta, len(entries) - 1))
                        dev["cutscene_index"] = cidx
                        dev["cutscene_step"] = 0
                        dev["cutscene_play"] = None
                elif hit == "btn_cut_del":
                    entries = _cutscene_entries(buf["doc"])
                    cidx = int(dev.get("cutscene_index", 0))
                    if 0 <= cidx < len(entries):
                        _push_undo(buf)
                        removed = entries.pop(cidx)
                        _write_cutscene_entries(buf["doc"], entries)
                        buf["dirty"] = True
                        dev["cutscene_index"] = max(0, min(cidx, len(entries) - 1))
                        dev["cutscene_step"] = 0
                        dev["cutscene_play"] = None
                        _base_game.set_status(data, f"Deleted cutscene {removed['id']}")
                elif hit == "btn_cut_edit":
                    entries = _cutscene_entries(buf["doc"])
                    cidx = int(dev.get("cutscene_index", 0))
                    if 0 <= cidx < len(entries):
                        step_idx = int(dev.get("cutscene_step", 0))
                        if step_idx >= len(entries[cidx]["steps"]):
                            _push_undo(buf)
                            entries[cidx]["steps"].append({"kind": "dialogue", "speaker": "", "text": "New dialogue"})
                            _write_cutscene_entries(buf["doc"], entries)
                            buf["dirty"] = True
                            step_idx = len(entries[cidx]["steps"]) - 1
                            dev["cutscene_step"] = step_idx
                        default_step = entries[cidx]["steps"][step_idx]
                        dev["_cutscene_edit"] = (cidx, step_idx)
                        if str(default_step.get("kind", "")).lower() == "dialogue":
                            dev["prompt"] = _cutscene_dialogue_prompt(default_step)
                        else:
                            dev["prompt"] = {"kind": "cutscene_step", "text": json.dumps(default_step, ensure_ascii=False)}
                elif hit in ("btn_cut_add", "btn_cut_add_dialogue", "btn_cut_add_move", "btn_cut_add_trigger", "btn_cut_add_wait", "btn_cut_add_text"):
                    entries = _cutscene_entries(buf["doc"])
                    cidx = int(dev.get("cutscene_index", 0))
                    if 0 <= cidx < len(entries):
                        _push_undo(buf)
                        if hit in ("btn_cut_add", "btn_cut_add_dialogue"):
                            step = {"kind": "dialogue", "speaker": "", "text": "New dialogue"}
                        elif hit == "btn_cut_add_move":
                            step = {"kind": "move", "character": "player", "x": 0, "y": 0, "duration": 1.0}
                        elif hit == "btn_cut_add_trigger":
                            step = {"kind": "trigger", "code": "on_cutscene_event"}
                        elif hit == "btn_cut_add_wait":
                            step = {"kind": "wait", "seconds": 1.0}
                        else:
                            step = {"kind": "text", "text": "New text"}
                        entries[cidx]["steps"].append(step)
                        _write_cutscene_entries(buf["doc"], entries)
                        buf["dirty"] = True
                        dev["cutscene_step"] = len(entries[cidx]["steps"]) - 1
                        dev["_cutscene_edit"] = (cidx, dev["cutscene_step"])
                        if step.get("kind") == "dialogue":
                            dev["prompt"] = _cutscene_dialogue_prompt(step)
                        else:
                            dev["prompt"] = {"kind": "cutscene_step", "text": json.dumps(step, ensure_ascii=False)}
                elif hit == "btn_cut_delstep":
                    entries = _cutscene_entries(buf["doc"])
                    cidx = int(dev.get("cutscene_index", 0))
                    step_idx = int(dev.get("cutscene_step", 0))
                    if 0 <= cidx < len(entries) and 0 <= step_idx < len(entries[cidx]["steps"]):
                        _push_undo(buf)
                        entries[cidx]["steps"].pop(step_idx)
                        _write_cutscene_entries(buf["doc"], entries)
                        buf["dirty"] = True
                        dev["cutscene_step"] = max(0, min(step_idx, len(entries[cidx]["steps"]) - 1))
                        dev["cutscene_play"] = None
                elif hit in ("btn_step_prev", "btn_step_next"):
                    entries = _cutscene_entries(buf["doc"])
                    cidx = int(dev.get("cutscene_index", 0))
                    if 0 <= cidx < len(entries):
                        delta = -1 if hit == "btn_step_prev" else 1
                        step_idx = int(dev.get("cutscene_step", 0))
                        step_idx = max(0, min(step_idx + delta, max(0, len(entries[cidx]["steps"]) - 1)))
                        dev["cutscene_step"] = step_idx
                        dev["cutscene_play"] = None
                elif hit == "btn_cut_preview":
                    entries = _cutscene_entries(buf["doc"])
                    cidx = int(dev.get("cutscene_index", 0))
                    if 0 <= cidx < len(entries):
                        _start_cutscene_preview(dev, cidx)
                elif hit == "btn_toolbox":
                    dev["toolbox_open"] = not dev["toolbox_open"]
                elif hit == "btn_object_tool":
                    dev["object_tool"] = "delete" if dev["object_tool"] == "place" else "place"
                    _base_game.set_status(data, f"Object tool: {dev['object_tool'].title()}")
                elif hit == "btn_brush":
                    dev["brush_idx"] = (dev["brush_idx"] + 1) % len(BRUSH_SIZES)
                elif hit == "btn_grid":
                    dev["show_grid"] = not dev["show_grid"]
                elif hit == "btn_col":
                    dev["show_collisions"] = not dev["show_collisions"]
                elif hit == "btn_hitbox":
                    set_hitbox_overlay(data)
                elif hit == "btn_chunks":
                    dev["show_chunk_list"] = not dev["show_chunk_list"]
                elif hit == "btn_new":
                    dev["prompt"] = {"kind": "new_chunk", "dir": None, "text": ""}
                elif hit == "btn_console":
                    dev["prompt"] = {"kind": "console", "text": ""}
                elif hit == "btn_undo":
                    if buf["undo"]:
                        buf["redo"].append(_snapshot(buf["doc"]))
                        _apply_snapshot(buf, buf["undo"].pop())
                elif hit == "btn_save":
                    _save_all_dirty(screen, data, dev)
                elif hit == "btn_exit":
                    _toggle_editor(screen, data, dev)
                elif hit.startswith("pal:"):
                    pid = hit[4:]
                    if dev["mode"] == "tiles":
                        dev["selected_tile"] = pid
                    else:
                        dev["selected_obj"] = pid
                elif hit.startswith("hotbar:"):
                    slot = int(hit.split(":", 1)[1])
                    if slot < len(dev["hotbar"]):
                        dev["hotbar_selected_slot"] = slot
                        entry = dev["hotbar"][slot]
                        if entry["kind"] == "tile":
                            dev["mode"] = "tiles"
                            dev["selected_tile"] = entry["id"]
                        else:
                            dev["mode"] = "objects"
                            dev["selected_obj"] = entry["id"]
                elif hit.startswith("toolbox:"):
                    _, kind, item_id = hit.split(":", 2)
                    _add_hotbar_item(dev, kind, item_id)
                    dev["toolbox_open"] = False
                    if kind == "tile":
                        dev["mode"] = "tiles"
                        dev["selected_tile"] = item_id
                    else:
                        dev["mode"] = "objects"
                        dev["selected_obj"] = item_id
                    _base_game.set_status(data, f"Added {item_id} to hotbar")
                elif hit.startswith("edge:"):
                    _, direction, target = hit.split(":", 2)
                    if target:
                        _switch_to_chunk(screen, data, dev, target, dir_step=direction)
                    else:
                        dev["prompt"] = {"kind": "new_chunk", "dir": direction, "text": ""}
                elif hit.startswith("chunk:"):
                    dev["show_chunk_list"] = False
                    _switch_to_chunk(screen, data, dev, hit[6:])
                continue

            mods = pygame.key.get_mods()
            wx, wy = _world_pos_from_screen(data, pos[0], pos[1])
            col, row = math.floor(wx / tsize), math.floor(wy / tsize)

            # Middle-click or Alt+click eyedrops a tile.
            if event.button == 2 or (event.button == 1 and (mods & pygame.KMOD_ALT)):
                if 0 <= row < csize and 0 <= col < csize:
                    picked = buf["doc"]["rows"][row][col]
                    dev["mode"] = "tiles"
                    dev["selected_tile"] = picked
                    _base_game.set_status(data, f"Picked tile '{picked}'")
                continue

            # Shift + Left-drag pans the camera smoothly.
            if event.button == 1 and (mods & pygame.KMOD_SHIFT) and dev["mode"] == "tiles":
                dev["painting"] = "pan"
                dev["last_pan_pos"] = pos
                continue

            if event.button == 1:
                if dev["mode"] == "tiles":
                    if 0 <= row < csize and 0 <= col < csize:
                        _push_undo(buf)
                        _paint_cells(buf, col, row, dev["selected_tile"], BRUSH_SIZES[dev["brush_idx"]], csize)
                        dev["painting"] = "paint"
                        dev["last_paint_cell"] = (col, row)
                elif dev["mode"] == "objects":
                    if dev["object_tool"] == "delete":
                        removed = _remove_object_near(buf, wx, wy, tsize)
                        if removed:
                            _base_game.set_status(data, f"Removed {removed['type']}")
                    elif 0 <= row < csize and 0 <= col < csize:
                        ox = (wx / tsize - 0.5) if (mods & pygame.KMOD_SHIFT) else float(col)
                        oy = (wy / tsize - 0.5) if (mods & pygame.KMOD_SHIFT) else float(row)
                        _place_object(buf, dev["selected_obj"], ox, oy, csize)
                        _base_game.set_status(data, f"Placed {dev['selected_obj']} ({_fmt_num(ox)}, {_fmt_num(oy)})")
                elif dev["mode"] == "paths":
                    if dev.get("await_path_select"):
                        obj_idx = _find_object_near(buf, wx, wy, tsize)
                        if obj_idx is None:
                            _base_game.set_status(data, "No NPC there. Click nearer to an NPC.")
                            continue
                        dev["selected_obj_index"] = obj_idx
                        dev["await_path_select"] = False
                        dev["path_drag_idx"] = -1
                        _base_game.set_status(data, f"Editing path for {buf['doc']['objects'][obj_idx].get('type', 'object')}")
                        continue
                    idx, obj = _selected_doc_object(dev, buf)
                    if obj is None:
                        obj_idx = _find_object_near(buf, wx, wy, tsize)
                        if obj_idx is None:
                            _base_game.set_status(data, "Click near an NPC to select its path.")
                        else:
                            dev["selected_obj_index"] = obj_idx
                            _base_game.set_status(data, f"Editing path for {buf['doc']['objects'][obj_idx].get('type', 'object')}")
                        continue
                    obj_x, obj_y = _object_doc_world_pos(obj, tsize)
                    drag_idx = -1
                    points = obj.get("move_points")
                    if isinstance(points, list):
                        for i, point in enumerate(points):
                            if not isinstance(point, (list, tuple)) or len(point) < 2:
                                continue
                            px = (float(point[0]) + 0.5) * tsize
                            py = (float(point[1]) + 1.0) * tsize
                            if math.hypot(px - wx, py - wy) < tsize * 0.55:
                                drag_idx = i
                                break
                    if drag_idx >= 0:
                        dev["path_drag_idx"] = drag_idx
                        dev["painting"] = "path_drag"
                    elif math.hypot(obj_x - wx, obj_y - wy) < tsize * 1.1 or _append_path_point(dev, buf, data, col, row, csize, tsize):
                        _base_game.set_status(data, "Click a tile to add a waypoint; drag a waypoint to move it")
                    else:
                        _base_game.set_status(data, "Waypoint unchanged")
                elif dev["mode"] == "cutscenes":
                    entries = _cutscene_entries(buf["doc"])
                    if not 0 <= int(dev.get("cutscene_index", 0)) < len(entries):
                        _base_game.set_status(data, "Create a cutscene first (N).")
            elif event.button == 3:
                if dev["mode"] == "tiles":
                    if 0 <= row < csize and 0 <= col < csize:
                        _push_undo(buf)
                        _paint_cells(buf, col, row, ".", BRUSH_SIZES[dev["brush_idx"]], csize)
                        dev["painting"] = "erase"
                        dev["last_paint_cell"] = (col, row)
                elif dev["mode"] in ("objects", "paths"):
                    if dev["mode"] == "paths" and _remove_path_point_near(dev, buf, data, wx, wy, tsize):
                        _base_game.set_status(data, "Removed waypoint")
                    else:
                        removed = _remove_object_near(buf, wx, wy, tsize)
                        if removed:
                            _base_game.set_status(data, f"Removed {removed['type']}")

        elif event.type == pygame.MOUSEBUTTONUP:
            dev["painting"] = None
            dev["last_paint_cell"] = None
            dev["path_drag_idx"] = -1

        elif event.type == pygame.MOUSEMOTION:
            if dev["painting"] == "pan":
                dx = event.pos[0] - dev["last_pan_pos"][0]
                dy = event.pos[1] - dev["last_pan_pos"][1]
                data["cam_x"] -= dx
                data["cam_y"] -= dy
                dev["last_pan_pos"] = event.pos
            elif dev["painting"] == "path_drag" and dev["mode"] == "paths":
                if _hit_ui(dev, event.pos):
                    continue
                wx, wy = _world_pos_from_screen(data, event.pos[0], event.pos[1])
                col, row = math.floor(wx / tsize), math.floor(wy / tsize)
                if _set_path_point(dev, buf, data, int(dev.get("path_drag_idx", -1)), col, row, csize, tsize):
                    dev["last_paint_cell"] = (col, row)
            elif dev["painting"] in ("paint", "erase") and dev["mode"] == "tiles":
                if _hit_ui(dev, event.pos):
                    continue
                wx, wy = _world_pos_from_screen(data, event.pos[0], event.pos[1])
                col, row = math.floor(wx / tsize), math.floor(wy / tsize)
                if (col, row) != dev["last_paint_cell"]:
                    sym = dev["selected_tile"] if dev["painting"] == "paint" else "."
                    _paint_cells(buf, col, row, sym, BRUSH_SIZES[dev["brush_idx"]], csize)
                    dev["last_paint_cell"] = (col, row)


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

def _draw_btn(screen, font, rect, label, bg=(42, 46, 62), border=(110, 120, 150), fg=(235, 240, 250)):
    hover = rect.collidepoint(pygame.mouse.get_pos())
    fill = tuple(min(255, c + 24) for c in bg) if hover else bg
    pygame.draw.rect(screen, fill, rect, border_radius=6)
    pygame.draw.rect(screen, border, rect, width=1, border_radius=6)
    surf = font.render(label, True, fg)
    screen.blit(surf, surf.get_rect(center=rect.center))
    return rect


def _draw_wrapped_text(screen, text, rect, font, color=(225, 232, 245)):
    lines = []
    current = ""
    for word in str(text).split():
        candidate = f"{current} {word}".strip()
        if current and font.size(candidate)[0] > rect.width:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    line_h = font.get_height() + 3
    for i, line in enumerate(lines):
        if rect.y + i * line_h + line_h > rect.bottom:
            break
        screen.blit(font.render(line, True, color), (rect.x, rect.y + i * line_h))


def _draw_path_overlay(screen, data, dev, buf, tsize):
    if dev.get("mode") != "paths":
        return
    cam_x, cam_y = round(data.get("cam_x", 0.0)), round(data.get("cam_y", 0.0))
    selected_idx = int(dev.get("selected_obj_index", -1))
    fonts = _get_fonts(dev)
    tiny_font = fonts["tiny"]
    overlay = pygame.Surface(screen.get_size(), pygame.SRCALPHA)

    for i, obj in enumerate(buf["doc"]["objects"]):
        points = obj.get("move_points")
        if not isinstance(points, list) or not points:
            continue
        obj_x, obj_y = _object_doc_world_pos(obj, tsize)
        screen_pts = [
            (round((float(p[0]) + 0.5) * tsize - cam_x), round((float(p[1]) + 1.0) * tsize - cam_y))
            for p in points
            if isinstance(p, (list, tuple)) and len(p) >= 2
        ]
        route = [(round(obj_x - cam_x), round(obj_y - cam_y))] + screen_pts
        if bool(obj.get("move_loop", True)) and len(route) > 2:
            route.append(route[0])
        color = (255, 225, 90, 210) if i == selected_idx else (110, 200, 255, 125)
        if len(route) >= 2:
            pygame.draw.lines(overlay, color, False, route, 2 if i == selected_idx else 1)
        for j, (sx, sy) in enumerate(screen_pts):
            r = 8 if i == selected_idx else 5
            pygame.draw.circle(overlay, color, (sx, sy), r)
            pygame.draw.circle(overlay, (15, 18, 28, 230), (sx, sy), r, 1)
            if i == selected_idx:
                label = tiny_font.render(str(j + 1), True, (20, 22, 30))
                overlay.blit(label, (sx - label.get_width() // 2, sy - label.get_height() // 2))

    screen.blit(overlay, (0, 0))


def _hitbox_screen_rect(rect, cam_x, cam_y, transform=None):
    """Maps a world-space rect to screen space (editor: 1:1, game: scaled viewport)."""
    x = float(rect.x) - cam_x
    y = float(rect.y) - cam_y
    if transform is None:
        return pygame.Rect(round(x), round(y), max(1, round(rect.width)), max(1, round(rect.height)))
    sx, sy, off_x, off_y = transform
    return pygame.Rect(
        round(x * sx + off_x),
        round(y * sy + off_y),
        max(1, round(rect.width * sx)),
        max(1, round(rect.height * sy)),
    )


def _iter_world_chunks(world, center_id):
    """Yields (compiled_chunk, offset_x, offset_y) for the loaded 3x3 area."""
    try:
        surrounding = tilemap.get_surrounding_chunks(world, center_id)
    except Exception:
        return
    chunk_px = world["chunk_px"]
    cache = world.get("built_cache", {})
    for (dc, dr), cid in surrounding.items():
        if cid is None:
            continue
        chunk = cache.get(cid)
        if not isinstance(chunk, dict):
            continue
        yield chunk, dc * chunk_px, dr * chunk_px


def _draw_hitbox_overlay(screen, data, dev, transform=None):
    """Draws solid tiles, object hitboxes and the player hitbox for debugging."""
    world = data.get("world")
    if world is None:
        return

    # The tilemap renderer rounds the camera before drawing; match it here so
    # debug outlines line up exactly with the sprites they belong to.
    cam_x, cam_y = round(data.get("cam_x", 0.0)), round(data.get("cam_y", 0.0))
    center_id = data.get("active_chunk")
    screen_rect = screen.get_rect()
    tiny_font = _get_fonts(dev)["tiny"]
    overlay = pygame.Surface(screen.get_size(), pygame.SRCALPHA)

    def visible(rect):
        return rect.width > 0 and rect.height > 0 and rect.colliderect(screen_rect)

    # Solid tiles: the same rectangles the player is blocked by.
    for chunk, ox, oy in _iter_world_chunks(world, center_id):
        for tile_rect in chunk.get("tile_solid_rects", ()):
            sr = _hitbox_screen_rect(tile_rect.move(ox, oy), cam_x, cam_y, transform)
            if visible(sr):
                pygame.draw.rect(overlay, (*HITBOX_TILE_COLOR, 45), sr)
                pygame.draw.rect(overlay, (*HITBOX_TILE_COLOR, 185), sr, 1)

    # Object / NPC hitboxes, including moving objects from the live tilemap cache.
    for chunk, ox, oy in _iter_world_chunks(world, center_id):
        for obj in chunk.get("object_items", ()):
            hb = obj.get("hitbox")
            if hb is None:
                continue
            sr = _hitbox_screen_rect(hb.move(ox, oy), cam_x, cam_y, transform)
            if not visible(sr):
                continue
            color = HITBOX_SOLID_COLOR if obj.get("solid") else HITBOX_NPC_COLOR
            pygame.draw.rect(overlay, (*color, 45), sr)
            pygame.draw.rect(overlay, (*color, 245), sr, 2)
            label = tiny_font.render(str(obj.get("type", "obj"))[:14], True, (255, 255, 255))
            label_y = sr.top - label.get_height() - 2
            if label_y >= 0:
                overlay.blit(label, (sr.centerx - label.get_width() // 2, label_y))

    # Player collision rectangle.
    player = data.get("player")
    rect = player.get("rect") if isinstance(player, dict) else None
    if isinstance(rect, pygame.Rect):
        sr = _hitbox_screen_rect(rect, cam_x, cam_y, transform)
        if visible(sr):
            pygame.draw.rect(overlay, (*HITBOX_PLAYER_COLOR, 60), sr)
            pygame.draw.rect(overlay, (*HITBOX_PLAYER_COLOR, 255), sr, 2)

    screen.blit(overlay, (0, 0))


def _draw_hitbox_legend(screen, dev):
    tiny_font = _get_fonts(dev)["tiny"]
    entries = (
        ("Tile solid", HITBOX_TILE_COLOR),
        ("Obj solid", HITBOX_SOLID_COLOR),
        ("NPC", HITBOX_NPC_COLOR),
        ("Player", HITBOX_PLAYER_COLOR),
    )
    x = 12
    y = TOP_BAR_H + 6
    for text, color in entries:
        surf = tiny_font.render(text, True, color)
        screen.blit(surf, (x, y))
        x += surf.get_width() + 12


def _explore_world_transform(screen, data):
    """Matches the world->screen scaling used by game.draw_explore_scene."""
    logical = getattr(_base_game, "LOGICAL_VIEW_SIZE", screen.get_size())
    try:
        viewport = _base_game._zoom_viewport_size(screen, data)
    except Exception:
        viewport = logical
    sw, sh = screen.get_size()
    scale = min(sw / max(1, logical[0]), sh / max(1, logical[1]))
    scaled = (max(1, round(logical[0] * scale)), max(1, round(logical[1] * scale)))
    off_x = (sw - scaled[0]) // 2
    off_y = (sh - scaled[1]) // 2
    return (
        scaled[0] / max(1, viewport[0]),
        scaled[1] / max(1, viewport[1]),
        off_x,
        off_y,
    )


def _draw_editor(screen, data, dev):
    sw, sh = screen.get_size()
    world = data["world"]
    cur_id = data["active_chunk"]
    buf = _get_buffer(dev, cur_id, world)
    tsize = _tile_size(world)
    csize = _chunk_size(world)
    chunk_px = csize * tsize
    cam_x, cam_y = data["cam_x"], data["cam_y"]
    fonts = _get_fonts(dev)
    ui_font, tiny_font, big_font = fonts["ui"], fonts["tiny"], fonts["big"]

    screen.fill((14, 17, 26))
    tilemap.draw_world_floor(screen, world, cur_id, camera=(cam_x, cam_y))

    # 1. Live unsaved tile delta preview directly over floor.
    tlegend = _tile_legend()
    rows = buf["doc"]["rows"]
    disk_rows = buf["disk_rows"]
    for r in range(csize):
        for c in range(csize):
            sym = rows[r][c]
            if sym != disk_rows[r][c]:
                sx = round(c * tsize - cam_x)
                sy = round(r * tsize - cam_y)
                rect = pygame.Rect(sx, sy, tsize, tsize)
                info = tlegend.get(sym, {})
                col = info.get("color", (180, 90, 200))
                pygame.draw.rect(screen, col, rect)
                pygame.draw.rect(screen, (255, 245, 130), rect, width=2)
                tag = tiny_font.render(sym, True, (255, 255, 255))
                screen.blit(tag, (sx + 4, sy + 2))

    # 2. World objects & player (Y-sorted).
    player = data.get("player")
    entities = []
    if player is not None and player.get("image") is not None:
        p_img = player["image"]
        entities.append((
            player["rect"].bottom,
            player["rect"].centerx - p_img.get_width() // 2,
            player["rect"].bottom - p_img.get_height(),
            p_img,
        ))
    tilemap.draw_world_depth_sorted(screen, world, cur_id, entities=entities, camera=(cam_x, cam_y))

    # 3. Live unsaved object delta overlay (added / removed).
    disk_counts = {}
    for obj in buf["disk_objs"]:
        k = _obj_key(obj)
        disk_counts[k] = disk_counts.get(k, 0) + 1
    cur_counts = {}
    for obj in buf["doc"]["objects"]:
        k = _obj_key(obj)
        cur_counts[k] = cur_counts.get(k, 0) + 1

    # Show removed objects with red X marker.
    for obj in buf["disk_objs"]:
        k = _obj_key(obj)
        if cur_counts.get(k, 0) < disk_counts.get(k, 0):
            disk_counts[k] -= 1
            cx = round((float(obj["x"]) + 0.5) * tsize - cam_x)
            cy = round((float(obj["y"]) + 0.5) * tsize - cam_y)
            r = pygame.Rect(cx - 16, cy - 16, 32, 32)
            pygame.draw.rect(screen, (210, 55, 55), r, width=2)
            pygame.draw.line(screen, (255, 90, 90), r.topleft, r.bottomright, 2)
            pygame.draw.line(screen, (255, 90, 90), r.topright, r.bottomleft, 2)

    # Show newly added objects with labeled preview badge.
    seen_disk = {}
    for obj in buf["disk_objs"]:
        k = _obj_key(obj)
        seen_disk[k] = seen_disk.get(k, 0) + 1
    for obj in buf["doc"]["objects"]:
        k = _obj_key(obj)
        if seen_disk.get(k, 0) > 0:
            seen_disk[k] -= 1
            continue
        cx = round((float(obj["x"]) + 0.5) * tsize - cam_x)
        cy = round((float(obj["y"]) + 0.5) * tsize - cam_y)
        oc = OBJECT_COLORS.get(obj["type"], (90, 210, 175))
        pygame.draw.ellipse(screen, (0, 0, 0), (cx - 18, cy + 4, 36, 12))
        pygame.draw.circle(screen, oc, (cx, cy - 6), 16)
        pygame.draw.circle(screen, (255, 250, 160), (cx, cy - 6), 16, 2)
        lbl = tiny_font.render(obj["type"], True, (255, 255, 255))
        screen.blit(lbl, lbl.get_rect(center=(cx, cy - 28)))

    # 4. Optional collision hitbox overlays.
    if dev["show_collisions"] and not dev["show_hitboxes"]:
        col_surf = pygame.Surface((sw, sh), pygame.SRCALPHA)
        for solid in tilemap.get_world_solid_rects(world, cur_id):
            sr = solid.move(-round(cam_x), -round(cam_y))
            if sr.right >= 0 and sr.bottom >= 0 and sr.left <= sw and sr.top <= sh:
                pygame.draw.rect(col_surf, (255, 65, 65, 85), sr)
                pygame.draw.rect(col_surf, (255, 110, 110, 210), sr, 1)
        screen.blit(col_surf, (0, 0))
    if dev["show_hitboxes"]:
        _draw_hitbox_overlay(screen, data, dev)
        _draw_hitbox_legend(screen, dev)

    # 5. Grid & active chunk border.
    ox = round(-cam_x)
    oy = round(-cam_y)
    if dev["show_grid"]:
        grid_col = (255, 255, 255, 48)
        g_surf = pygame.Surface((chunk_px + 1, chunk_px + 1), pygame.SRCALPHA)
        for i in range(csize + 1):
            p = i * tsize
            pygame.draw.line(g_surf, grid_col, (p, 0), (p, chunk_px))
            pygame.draw.line(g_surf, grid_col, (0, p), (chunk_px, p))
        screen.blit(g_surf, (ox, oy))
    pygame.draw.rect(screen, (255, 230, 100), (ox, oy, chunk_px, chunk_px), width=2)

    # Subtle outlines for loaded neighboring chunks.
    try:
        surrounding = tilemap.get_surrounding_chunks(world, cur_id)
    except Exception:
        surrounding = {}
    for (dc, dr), nid in surrounding.items():
        if (dc, dr) != (0, 0) and nid:
            pygame.draw.rect(
                screen,
                (90, 195, 235),
                (ox + dc * chunk_px, oy + dr * chunk_px, chunk_px, chunk_px),
                width=1,
            )

    # 6. Path routes for the NPC path tool.
    _draw_path_overlay(screen, data, dev, buf, tsize)

    # 7. Cursor brush preview.
    dev["ui_rects"] = {
        "palette_items": [],
        "hotbar_items": [],
        "toolbox_items": [],
        "edge_btns": [],
        "chunk_items": [],
    }
    mx, my = pygame.mouse.get_pos()
    wx, wy = _world_pos_from_screen(data, mx, my)
    hcol, hrow = math.floor(wx / tsize), math.floor(wy / tsize)
    if TOP_BAR_H < my < sh - BOTTOM_BAR_H and 0 <= hcol < csize and 0 <= hrow < csize and dev["prompt"] is None:
        if dev["mode"] == "tiles":
            bsize = BRUSH_SIZES[dev["brush_idx"]]
            half = bsize // 2
            bx = round((hcol - half) * tsize - cam_x)
            by = round((hrow - half) * tsize - cam_y)
            pygame.draw.rect(screen, (255, 255, 160), (bx, by, bsize * tsize, bsize * tsize), width=2)
        else:
            cx = round((hcol + 0.5) * tsize - cam_x)
            cy = round((hrow + 0.5) * tsize - cam_y)
            pygame.draw.circle(screen, (110, 255, 190), (cx, cy), 14, 2)

    # 7. Edge neighbor jump / "+ Create" buttons.
    edge_specs = (
        ("north", ox + chunk_px // 2, oy - 22),
        ("south", ox + chunk_px // 2, oy + chunk_px + 22),
        ("west", ox - 76, oy + chunk_px // 2),
        ("east", ox + chunk_px + 76, oy + chunk_px // 2),
    )
    arrows = {"north": "↑", "south": "↓", "west": "←", "east": "→"}
    for direction, ex, ey in edge_specs:
        target = buf["doc"]["links"].get(direction) or tilemap.get_neighbor_id(world, cur_id, direction)
        label = f"{arrows[direction]} {Path(target).stem[:12]}" if target else f"+ {direction.title()}"
        bw = max(84, ui_font.size(label)[0] + 20)
        er = pygame.Rect(ex - bw // 2, ey - 14, bw, 28)
        # Keep inside visible play area (between top and bottom bars).
        if er.bottom > TOP_BAR_H and er.top < sh - BOTTOM_BAR_H and er.right > 0 and er.left < sw:
            bg = (36, 78, 108) if target else (44, 88, 56)
            bd = (110, 210, 255) if target else (120, 235, 145)
            _draw_btn(screen, tiny_font, er, label, bg=bg, border=bd)
            dev["ui_rects"]["edge_btns"].append({"dir": direction, "target": target, "rect": er})

    # 8. Top toolbar.
    top_rect = pygame.Rect(0, 0, sw, TOP_BAR_H)
    pygame.draw.rect(screen, (22, 26, 38), top_rect)
    pygame.draw.line(screen, (95, 108, 140), (0, TOP_BAR_H), (sw, TOP_BAR_H), 1)
    dev["ui_rects"]["top_bar"] = top_rect

    dirty_tag = " *" if buf["dirty"] else ""
    title_surf = ui_font.render(
        f"DEV: {Path(cur_id).stem}{dirty_tag}",
        True,
        (255, 220, 100) if buf["dirty"] else (225, 232, 245),
    )
    screen.blit(title_surf, (12, (TOP_BAR_H - title_surf.get_height()) // 2))

    x = max(190, title_surf.get_width() + 28)
    btns = [
        ("btn_mode", f"Mode:{'TILE' if dev['mode'] == 'tiles' else 'OBJ'}", (58, 74, 118)),
        ("btn_toolbox", "Toolbox", (86, 68, 118)),
    ]
    if dev["mode"] == "tiles":
        btns.append(("btn_brush", f"{BRUSH_SIZES[dev['brush_idx']]}x{BRUSH_SIZES[dev['brush_idx']]}", (48, 54, 74)))
    else:
        tool_label = "Delete(D)" if dev["object_tool"] == "place" else "Place(D)"
        btns.append(("btn_object_tool", tool_label, (150, 68, 68)))
    btns.extend([
        ("btn_console", "Console(`)", (92, 74, 118)),
        ("btn_grid", "Grid" if dev["show_grid"] else "grid", (46, 86, 62) if dev["show_grid"] else (42, 46, 62)),
        ("btn_col", "Cols" if dev["show_collisions"] else "cols", (128, 48, 48) if dev["show_collisions"] else (42, 46, 62)),
        ("btn_hitbox", "Hitbox" if dev["show_hitboxes"] else "hitbox", (48, 92, 118) if dev["show_hitboxes"] else (42, 46, 62)),
        ("btn_chunks", "Chunks", (58, 54, 88)),
        ("btn_new", "+Chunk", (44, 92, 58)),
        ("btn_undo", f"Undo({len(buf['undo'])})", (58, 58, 72)),
        ("btn_save", "Save!", (56, 136, 72) if buf["dirty"] else (48, 86, 58)),
        ("btn_exit", "Play(F1)", (148, 58, 58)),
    ])
    for key, label, bg in btns:
        bw = ui_font.size(label)[0] + 16
        if x + bw > sw - 8:
            break
        r = pygame.Rect(x, 7, bw, TOP_BAR_H - 14)
        _draw_btn(screen, tiny_font, r, label, bg=bg)
        dev["ui_rects"][key] = r
        x += bw + 6

    # 9. Bottom hotbar.
    bot_rect = pygame.Rect(0, sh - BOTTOM_BAR_H, sw, BOTTOM_BAR_H)
    pygame.draw.rect(screen, (22, 26, 38), bot_rect)
    pygame.draw.line(screen, (95, 108, 140), (0, sh - BOTTOM_BAR_H), (sw, sh - BOTTOM_BAR_H), 1)
    dev["ui_rects"]["bottom_bar"] = bot_rect
    dev["ui_rects"]["hotbar_items"] = []
    hotbar = dev["hotbar"]
    slot_w = 78
    gap = 8
    total_w = 9 * slot_w + 8 * gap
    px = max(12, (sw - total_w) // 2)
    py = sh - BOTTOM_BAR_H + 8
    for slot in range(9):
        rect = pygame.Rect(px + slot * (slot_w + gap), py, slot_w, BOTTOM_BAR_H - 16)
        selected = slot == dev["hotbar_selected_slot"]
        pygame.draw.rect(screen, (55, 61, 82) if selected else (32, 36, 50), rect, border_radius=7)
        pygame.draw.rect(screen, (255, 230, 100) if selected else (92, 105, 135), rect, width=2 if selected else 1, border_radius=7)
        number = tiny_font.render(str(slot + 1), True, (255, 255, 255))
        screen.blit(number, (rect.x + 5, rect.y + 4))
        if slot < len(hotbar):
            entry = hotbar[slot]
            if entry["kind"] == "tile":
                info = tilemap.TILE_LEGEND.get(entry["id"], {})
                label = info.get("name", TILE_LABELS.get(entry["id"], entry["id"]))
                pygame.draw.rect(screen, info.get("color", (120, 120, 120)), (rect.x + 8, rect.y + 22, 20, 20), border_radius=3)
                short = str(label)[:10]
            else:
                short = str(entry["id"])[:10]
                pygame.draw.circle(screen, OBJECT_COLORS.get(entry["id"], (90, 210, 175)), (rect.x + 18, rect.y + 32), 9)
            text = tiny_font.render(short, True, (225, 232, 245))
            screen.blit(text, text.get_rect(center=(rect.centerx, rect.bottom - 10)))
        dev["ui_rects"]["hotbar_items"].append({"slot": slot, "rect": rect})

    dev["ui_rects"]["toolbox_items"] = []
    if dev["toolbox_open"]:
        toolbox_w = min(330, sw - 24)
        toolbox_h = min(420, sh - TOP_BAR_H - BOTTOM_BAR_H - 20)
        toolbox_rect = pygame.Rect(sw - toolbox_w - 12, TOP_BAR_H + 10, toolbox_w, toolbox_h)
        pygame.draw.rect(screen, (25, 29, 44), toolbox_rect, border_radius=8)
        pygame.draw.rect(screen, (110, 125, 165), toolbox_rect, width=2, border_radius=8)
        dev["ui_rects"]["toolbox"] = toolbox_rect
        hdr = ui_font.render("Toolbox — click to add", True, (255, 230, 100))
        screen.blit(hdr, (toolbox_rect.x + 12, toolbox_rect.y + 10))
        cy = toolbox_rect.y + 42
        for kind, label, item_id, _info in _toolbox_items():
            if cy + 34 > toolbox_rect.bottom - 10:
                break
            item_rect = pygame.Rect(toolbox_rect.x + 12, cy, toolbox_w - 24, 28)
            pygame.draw.rect(screen, (43, 48, 68), item_rect, border_radius=5)
            pygame.draw.rect(screen, (82, 92, 122), item_rect, width=1, border_radius=5)
            kind_label = "TILE" if kind.startswith("tile:") else "OBJ"
            kind_surf = tiny_font.render(kind_label, True, (255, 230, 100) if kind_label == "TILE" else (120, 235, 185))
            screen.blit(kind_surf, (item_rect.x + 8, item_rect.centery - kind_surf.get_height() // 2))
            name_surf = tiny_font.render(str(label)[:24], True, (225, 232, 245))
            screen.blit(name_surf, (item_rect.x + 52, item_rect.centery - name_surf.get_height() // 2))
            dev["ui_rects"]["toolbox_items"].append({
                "kind": kind.split(":", 1)[0],
                "id": item_id,
                "rect": item_rect,
            })
            cy += 34

    # Coordinate readout on bottom-right.
    if 0 <= hcol < csize and 0 <= hrow < csize:
        hsym = rows[hrow][hcol]
        info_txt = f"Tile ({hcol},{hrow}) '{hsym}' | O:Mode F:Fill T:TP H:Hbox Ctrl+S:Save"
    else:
        info_txt = "Outside chunk | O:Mode H:Hbox Ctrl+S:Save | F1:Play"
    info_surf = tiny_font.render(info_txt, True, (185, 196, 220))
    screen.blit(info_surf, (sw - info_surf.get_width() - 14, sh - 22))

    # 10. Chunk list drawer (L key / Chunks button).
    if dev["show_chunk_list"]:
        chunks = _list_all_chunks(world)
        pw = 250
        ph = min(sh - TOP_BAR_H - BOTTOM_BAR_H - 20, 44 + len(chunks) * 30)
        panel = pygame.Rect(12, TOP_BAR_H + 10, pw, max(90, ph))
        pygame.draw.rect(screen, (26, 30, 46), panel, border_radius=8)
        pygame.draw.rect(screen, (130, 145, 185), panel, width=2, border_radius=8)
        hdr = ui_font.render("Maps/*.txt (click to jump)", True, (255, 230, 100))
        screen.blit(hdr, (panel.x + 12, panel.y + 10))
        dev["ui_rects"]["chunk_panel"] = panel
        cy = panel.y + 36
        for cid in chunks:
            if cy + 26 > panel.bottom - 6:
                break
            cr = pygame.Rect(panel.x + 10, cy, pw - 20, 25)
            is_cur = cid == cur_id
            dirty = dev["buffers"].get(cid, {}).get("dirty", False)
            lbl = f"{'> ' if is_cur else ''}{cid}{' *' if dirty else ''}"
            _draw_btn(
                screen,
                tiny_font,
                cr,
                lbl,
                bg=(64, 78, 118) if is_cur else (38, 42, 60),
                border=(255, 230, 100) if is_cur else (85, 95, 120),
            )
            dev["ui_rects"]["chunk_items"].append({"id": cid, "rect": cr})
            cy += 29

    # 11. Tool rail + contextual inspector.
    rail_w = 142
    rail = pygame.Rect(10, TOP_BAR_H + 12, rail_w, 34 + len(EDITOR_MODES) * 36 + 8)
    pygame.draw.rect(screen, (24, 28, 42), rail, border_radius=8)
    pygame.draw.rect(screen, (105, 120, 160), rail, width=2, border_radius=8)
    dev["ui_rects"]["tool_rail"] = rail
    rail_title = tiny_font.render("TOOLS", True, (255, 230, 100))
    screen.blit(rail_title, (rail.x + 12, rail.y + 9))
    for i, mode in enumerate(EDITOR_MODES):
        rr = pygame.Rect(rail.x + 8, rail.y + 32 + i * 36, rail.width - 16, 30)
        active = dev["mode"] == mode
        _draw_btn(
            screen,
            tiny_font,
            rr,
            MODE_LABELS[mode],
            bg=(70, 110, 175) if active else (36, 41, 58),
            border=(255, 230, 100) if active else (80, 92, 122),
        )
        dev["ui_rects"][f"mode:{mode}"] = rr

    panel = pygame.Rect(rail.x, rail.bottom + 10, 292, 298 if dev["mode"] == "cutscenes" else 214)
    pygame.draw.rect(screen, (24, 28, 42), panel, border_radius=8)
    pygame.draw.rect(screen, (105, 120, 160), panel, width=2, border_radius=8)
    dev["ui_rects"]["context_panel"] = panel
    panel_hdr = ui_font.render(f"{MODE_LABELS[dev['mode']]} TOOLS", True, (255, 230, 100))
    screen.blit(panel_hdr, (panel.x + 10, panel.y + 8))

    def ctx_btn(key, label, x, y, w, h=25):
        rect = pygame.Rect(panel.x + x, panel.y + y, w, h)
        _draw_btn(screen, tiny_font, rect, label)
        dev["ui_rects"][key] = rect
        return rect

    info_rect = pygame.Rect(panel.x + 10, panel.y + 34, panel.width - 20, 50)

    if dev["mode"] == "tiles":
        _draw_wrapped_text(
            screen,
            "Left-click paint, right-click erase. O cycles tools, [ ] change brush size, F flood fills, Alt+click eyedrops.",
            info_rect,
            tiny_font,
        )
        ctx_btn("ctx_grid", "Grid", 10, 92, 84)
        ctx_btn("ctx_brush", f"Brush {BRUSH_SIZES[dev['brush_idx']]}", 102, 92, 84)
        ctx_btn("ctx_toolbox", "Toolbox", 194, 92, 84)
        _draw_wrapped_text(screen, f"Tile: {dev['selected_tile']}", pygame.Rect(panel.x + 10, panel.y + 126, 268, 62), tiny_font)

    elif dev["mode"] == "objects":
        _draw_wrapped_text(
            screen,
            "Left-click places the selected object. D toggles delete mode, right-click deletes, V edits NPC/dialogue JSON.",
            info_rect,
            tiny_font,
        )
        del_label = "Delete" if dev["object_tool"] == "place" else "Place"
        ctx_btn("ctx_object_tool", del_label, 10, 92, 84)
        ctx_btn("ctx_toolbox", "Toolbox", 102, 92, 84)
        _draw_wrapped_text(screen, f"Object: {dev['selected_obj']}", pygame.Rect(panel.x + 10, panel.y + 126, 268, 62), tiny_font)

    elif dev["mode"] == "paths":
        _, selected = _selected_doc_object(dev, buf)
        points = selected.get("move_points") if isinstance(selected, dict) else None
        point_count = len(points) if isinstance(points, list) else 0
        loop = bool(selected.get("move_loop", True)) if isinstance(selected, dict) else True
        speed = _fmt_num(selected.get("move_speed", 60.0)) if isinstance(selected, dict) else "-"
        selected_name = str(selected.get("type", "none")) if isinstance(selected, dict) else "none"
        _draw_wrapped_text(
            screen,
            f"NPC: {selected_name} | Waypoints: {point_count} | Speed: {speed} | Loop: {'ON' if loop else 'OFF'}",
            info_rect,
            tiny_font,
        )
        ctx_btn("btn_path_select", "Select NPC (P)", 10, 92, 132)
        ctx_btn("btn_path_clear", "Clear Path", 150, 92, 128)
        ctx_btn("btn_path_loop", f"Loop: {'ON' if loop else 'OFF'}", 10, 124, 132)
        ctx_btn("btn_path_speed", "Speed +10", 150, 124, 128)
        _draw_wrapped_text(
            screen,
            "Click a tile to append a waypoint. Drag a waypoint to move it. Right-click/Delete removes one. K lowers speed with Shift.",
            pygame.Rect(panel.x + 10, panel.y + 158, 268, 48),
            tiny_font,
        )

    else:  # cutscenes
        entries = _cutscene_entries(buf["doc"])
        cidx = int(dev.get("cutscene_index", 0))
        entry = entries[cidx] if 0 <= cidx < len(entries) else None
        steps = entry.get("steps", []) if entry else []
        step_idx = int(dev.get("cutscene_step", 0))
        label = _step_label(steps[step_idx], step_idx) if 0 <= step_idx < len(steps) else "No step selected"
        _draw_wrapped_text(
            screen,
            f"{entry['id'] if entry else 'No cutscenes'} | {len(steps)} step(s) | {label}",
            info_rect,
            tiny_font,
        )
        ctx_btn("btn_cut_prev", "< Cut", 10, 92, 60)
        ctx_btn("btn_cut_next", "Cut >", 78, 92, 60)
        ctx_btn("btn_cut_new", "+ Cut", 146, 92, 60)
        ctx_btn("btn_cut_del", "Del Cut", 214, 92, 64)
        ctx_btn("btn_step_prev", "< Step", 10, 124, 60)
        ctx_btn("btn_step_next", "Step >", 78, 124, 60)
        ctx_btn("btn_cut_add_dialogue", "+ Dialogue", 146, 124, 132)
        ctx_btn("btn_cut_add_move", "+ Move", 10, 156, 84)
        ctx_btn("btn_cut_add_trigger", "+ Trigger", 102, 156, 84)
        ctx_btn("btn_cut_delstep", "Del", 194, 156, 84)
        ctx_btn("btn_cut_edit", "Edit Step", 10, 188, 132)
        ctx_btn("btn_cut_preview", "Preview", 150, 188, 128)
        ctx_btn("btn_cut_add_wait", "+ Wait", 10, 220, 84)
        ctx_btn("btn_cut_add_text", "+ Text", 102, 220, 84)
        _draw_wrapped_text(
            screen,
            "Keys 1-5 add dialogue/move/trigger/wait/text. 4 waits 1s; 5 adds text.",
            pygame.Rect(panel.x + 10, panel.y + 252, 268, 38),
            tiny_font,
        )

    # 12. Modal prompt for creating a new chunk or running dev console commands.
    if dev["prompt"] is not None:
        shade = pygame.Surface((sw, sh), pygame.SRCALPHA)
        shade.fill((0, 0, 0, 145))
        screen.blit(shade, (0, 0))
        p = dev["prompt"]
        if p.get("kind") == "console":
            mr = pygame.Rect(sw // 2 - 330, sh // 2 - 190, 660, 380)
            pygame.draw.rect(screen, (24, 28, 42), mr, border_radius=12)
            pygame.draw.rect(screen, (255, 230, 100), mr, width=2, border_radius=12)
            dev["ui_rects"]["modal"] = mr
            title = big_font.render("Developer Console", True, (255, 230, 100))
            screen.blit(title, title.get_rect(center=(mr.centerx, mr.top + 28)))

            lines = dev.setdefault("console_lines", [])
            cy = mr.top + 54
            for line in lines[-8:]:
                text = ui_font.render(str(line)[:82], True, (210, 220, 235))
                screen.blit(text, (mr.x + 18, cy))
                cy += 22

            inp = pygame.Rect(mr.x + 18, mr.bottom - 58, mr.width - 36, 36)
            pygame.draw.rect(screen, (12, 15, 24), inp, border_radius=6)
            pygame.draw.rect(screen, (140, 160, 210), inp, width=2, border_radius=6)
            cursor = "_" if (pygame.time.get_ticks() // 450) % 2 == 0 else ""
            txt_surf = ui_font.render(f"{p['text']}{cursor}", True, (255, 255, 255))
            screen.blit(txt_surf, (inp.x + 10, inp.y + 10))
            hint = tiny_font.render("Enter: Run | Esc: Close | help: commands", True, (185, 196, 220))
            screen.blit(hint, hint.get_rect(center=(mr.centerx, mr.bottom - 10)))
            return

        if p.get("kind") == "npc_props":
            mr = pygame.Rect(sw // 2 - 440, sh // 2 - 230, 880, 460)
            pygame.draw.rect(screen, (24, 28, 42), mr, border_radius=12)
            pygame.draw.rect(screen, (255, 230, 100), mr, width=2, border_radius=12)
            dev["ui_rects"]["modal"] = mr
            title = big_font.render("NPC Properties JSON", True, (255, 230, 100))
            screen.blit(title, title.get_rect(center=(mr.centerx, mr.top + 28)))
            inp = pygame.Rect(mr.x + 18, mr.top + 58, mr.width - 36, mr.height - 92)
            pygame.draw.rect(screen, (12, 15, 24), inp, border_radius=6)
            pygame.draw.rect(screen, (140, 160, 210), inp, width=2, border_radius=6)
            cursor = "_" if (pygame.time.get_ticks() // 450) % 2 == 0 else ""
            wrapped = p["text"][-1200:].replace("\n", " ")
            txt_surf = ui_font.render(wrapped[:180] + cursor, True, (255, 255, 255))
            screen.blit(txt_surf, (inp.x + 10, inp.y + 10))
            hint = tiny_font.render("Enter: Apply JSON | Esc: Cancel | V: Edit nearest NPC", True, (185, 196, 220))
            screen.blit(hint, hint.get_rect(center=(mr.centerx, mr.bottom - 12)))
            return

        if p.get("kind") == "cutscene_dialogue":
            mr = pygame.Rect(sw // 2 - 440, sh // 2 - 250, 880, 500)
            pygame.draw.rect(screen, (24, 28, 42), mr, border_radius=12)
            pygame.draw.rect(screen, (255, 230, 100), mr, width=2, border_radius=12)
            dev["ui_rects"]["modal"] = mr
            title = big_font.render("Edit Dialogue", True, (255, 230, 100))
            screen.blit(title, title.get_rect(center=(mr.centerx, mr.top + 28)))

            active = str(p.get("field", "text"))
            labels = (
                ("text", "Dialogue text", pygame.Rect(mr.x + 18, mr.top + 70, mr.width - 36, 150)),
                ("speaker", "Speaker", pygame.Rect(mr.x + 18, mr.top + 238, mr.width - 36, 42)),
                ("character", "Character", pygame.Rect(mr.x + 18, mr.top + 298, mr.width - 36, 42)),
                ("expression", "Expression", pygame.Rect(mr.x + 18, mr.top + 358, mr.width - 36, 42)),
            )
            fields = p.setdefault("fields", {})
            for field, label, rect in labels:
                dev["ui_rects"][f"cutscene_field:{field}"] = rect
                value = p["text"] if field == active else str(fields.get(field, ""))
                pygame.draw.rect(screen, (12, 15, 24), rect, border_radius=6)
                pygame.draw.rect(
                    screen,
                    (255, 230, 100) if field == active else (140, 160, 210),
                    rect,
                    width=2,
                    border_radius=6,
                )
                screen.blit(tiny_font.render(label, True, (255, 230, 100)), (rect.x + 8, rect.y - 17))
                cursor = "_" if field == active and (pygame.time.get_ticks() // 450) % 2 == 0 else ""
                text = str(value)[-240:] + cursor
                _draw_wrapped_text(
                    screen,
                    text,
                    pygame.Rect(rect.x + 8, rect.y + 8, rect.width - 16, rect.height - 16),
                    ui_font,
                )
            hint = tiny_font.render("Tab: Next field | Enter: Save | Esc: Cancel | Expressions are names like happy, sad, angry", True, (185, 196, 220))
            screen.blit(hint, hint.get_rect(center=(mr.centerx, mr.bottom - 12)))
            return

        if p.get("kind") == "cutscene_step":
            mr = pygame.Rect(sw // 2 - 440, sh // 2 - 230, 880, 460)
            pygame.draw.rect(screen, (24, 28, 42), mr, border_radius=12)
            pygame.draw.rect(screen, (255, 230, 100), mr, width=2, border_radius=12)
            dev["ui_rects"]["modal"] = mr
            title = big_font.render("Edit Cutscene Step", True, (255, 230, 100))
            screen.blit(title, title.get_rect(center=(mr.centerx, mr.top + 28)))
            inp = pygame.Rect(mr.x + 18, mr.top + 58, mr.width - 36, mr.height - 92)
            pygame.draw.rect(screen, (12, 15, 24), inp, border_radius=6)
            pygame.draw.rect(screen, (140, 160, 210), inp, width=2, border_radius=6)
            cursor = "_" if (pygame.time.get_ticks() // 450) % 2 == 0 else ""
            wrapped = p["text"][-1200:].replace("\n", " ")
            txt_surf = ui_font.render(wrapped[:180] + cursor, True, (255, 255, 255))
            screen.blit(txt_surf, (inp.x + 10, inp.y + 10))
            hint = tiny_font.render("Enter: Save step | Esc: Cancel | Types: dialogue, move, trigger, wait", True, (185, 196, 220))
            screen.blit(hint, hint.get_rect(center=(mr.centerx, mr.bottom - 12)))
            return

        if p.get("kind") == "cutscene_new":
            mr = pygame.Rect(sw // 2 - 210, sh // 2 - 74, 420, 148)
            pygame.draw.rect(screen, (30, 34, 52), mr, border_radius=12)
            pygame.draw.rect(screen, (255, 230, 100), mr, width=2, border_radius=12)
            dev["ui_rects"]["modal"] = mr
            title = big_font.render("New Cutscene", True, (255, 230, 100))
            screen.blit(title, title.get_rect(center=(mr.centerx, mr.top + 30)))
            inp = pygame.Rect(mr.x + 28, mr.top + 56, mr.width - 56, 36)
            pygame.draw.rect(screen, (18, 22, 34), inp, border_radius=6)
            pygame.draw.rect(screen, (140, 160, 210), inp, width=2, border_radius=6)
            cursor = "_" if (pygame.time.get_ticks() // 450) % 2 == 0 else ""
            txt_surf = ui_font.render(f"{p['text']}{cursor}", True, (255, 255, 255))
            screen.blit(txt_surf, (inp.x + 10, inp.y + 10))
            hint = tiny_font.render("Enter: Create | Esc: Cancel", True, (185, 196, 220))
            screen.blit(hint, hint.get_rect(center=(mr.centerx, mr.bottom - 24)))
            return

        mr = pygame.Rect(sw // 2 - 210, sh // 2 - 74, 420, 148)
        pygame.draw.rect(screen, (30, 34, 52), mr, border_radius=12)
        pygame.draw.rect(screen, (255, 230, 100), mr, width=2, border_radius=12)
        dev["ui_rects"]["modal"] = mr

        d_lbl = f" (link {p['dir'].upper()})" if p.get("dir") else ""
        t_surf = big_font.render(f"New Chunk{d_lbl}", True, (255, 230, 100))
        screen.blit(t_surf, t_surf.get_rect(center=(mr.centerx, mr.top + 30)))

        inp = pygame.Rect(mr.x + 28, mr.top + 56, mr.width - 56, 36)
        pygame.draw.rect(screen, (18, 22, 34), inp, border_radius=6)
        pygame.draw.rect(screen, (140, 160, 210), inp, width=2, border_radius=6)
        cursor = "_" if (pygame.time.get_ticks() // 450) % 2 == 0 else ""
        txt_surf = ui_font.render(f"{p['text']}{cursor}", True, (255, 255, 255))
        screen.blit(txt_surf, (inp.x + 10, inp.y + 10))

        hint = tiny_font.render("Enter: Create & Link (.txt added) | Esc: Cancel", True, (185, 196, 220))
        screen.blit(hint, hint.get_rect(center=(mr.centerx, mr.bottom - 24)))

    # 13. Cutscene preview overlay (only when nothing else is modal).
    play = dev.get("cutscene_play")
    if isinstance(play, dict):
        entries = _cutscene_entries(buf["doc"])
        pidx = int(play.get("idx", -1))
        entry = entries[pidx] if 0 <= pidx < len(entries) else None
        steps = entry.get("steps", []) if entry else []
        sidx = int(play.get("step", 0))
        step = steps[sidx] if 0 <= sidx < len(steps) else None
        pr = pygame.Rect(max(160, sw // 2 - 420), sh - BOTTOM_BAR_H - 170, min(840, sw - 320), 142)
        panel_surf = pygame.Surface(pr.size, pygame.SRCALPHA)
        panel_surf.fill((14, 17, 28, 236))
        screen.blit(panel_surf, pr.topleft)
        pygame.draw.rect(screen, (255, 230, 100), pr, width=2, border_radius=10)
        header = ui_font.render(
            f"CUTSCENE PREVIEW: {entry['id'] if entry else '?'}  ({min(sidx + 1, len(steps))}/{len(steps)})",
            True,
            (255, 230, 100),
        )
        screen.blit(header, (pr.x + 14, pr.y + 12))
        if step is None:
            body = "No steps to preview."
        elif step.get("kind") == "wait":
            body = f"Wait {_fmt_num(step.get('seconds', 1.0))}s"
        elif step.get("kind") == "move":
            body = (
                f"Move {step.get('character', 'character')} to "
                f"({_fmt_num(step.get('x', 0))}, {_fmt_num(step.get('y', 0))}) "
                f"over {_fmt_num(step.get('duration', 1.0))}s"
            )
        elif step.get("kind") == "trigger":
            body = f"Code trigger: {step.get('code', '') or '(none)'}"
        else:
            speaker = str(step.get("speaker") or "").strip()
            expression = str(step.get("expression") or "").strip()
            if speaker and expression:
                speaker = f"{speaker} [{expression}]"
            elif expression:
                speaker = f"[{expression}]"
            body = f"{speaker}: {step.get('text', '')}" if speaker else str(step.get("text", ""))
        _draw_wrapped_text(screen, body, pygame.Rect(pr.x + 14, pr.y + 44, pr.width - 28, 72), ui_font)
        hint = tiny_font.render("Enter/Space: Next | Esc: Cancel", True, (185, 196, 220))
        screen.blit(hint, (pr.x + 14, pr.bottom - 22))


# ---------------------------------------------------------------------------
# Public game module entry points (matches Modules/game.py)
# ---------------------------------------------------------------------------

def setup(screen):
    data = _base_game.setup(screen)
    _ensure_dev(data)
    return data


def on_reload(screen, data):
    _base_game.on_reload(screen, data)
    _ensure_dev(data)


def update_and_draw(screen, events, dt, data):
    dev = _ensure_dev(data)

    # H toggles hitboxes in both the editor and regular play (unless typing).
    if dev.get("prompt") is None:
        for event in events:
            if event.type == pygame.KEYDOWN and event.key == pygame.K_h:
                set_hitbox_overlay(data)
                break

    # Allow F1 toggle anytime while exploring (or while editor is active).
    if data.get("state") == "explore" and not dev["active"]:
        for event in events:
            if event.type == pygame.KEYDOWN and event.key == pygame.K_F1:
                _toggle_editor(screen, data, dev)
                return True

    if dev["active"]:
        world = data.get("world")
        if world is not None:
            tilemap.update_world(world, dt)
        _handle_editor_events(screen, events, dt, data, dev)
        if dev["active"] and dev.get("cutscene_play") is not None:
            _advance_cutscene_preview(dev, _get_buffer(dev, data["active_chunk"], world), dt)
        if dev["active"]:
            if data.get("status_timer", 0.0) > 0.0:
                data["status_timer"] = max(0.0, data["status_timer"] - dt)
            _draw_editor(screen, data, dev)
            if data.get("status_timer", 0.0) > 0.0 and data.get("status_msg"):
                fonts = _get_fonts(dev)
                msg = fonts["ui"].render(data["status_msg"], True, (255, 235, 120))
                pad_rect = msg.get_rect(center=(screen.get_width() // 2, TOP_BAR_H + 22)).inflate(18, 10)
                pygame.draw.rect(screen, (20, 24, 36), pad_rect, border_radius=6)
                pygame.draw.rect(screen, (255, 230, 100), pad_rect, width=1, border_radius=6)
                screen.blit(msg, msg.get_rect(center=pad_rect.center))
            return True

    result = _base_game.update_and_draw(screen, events, dt, data)
    if dev["show_hitboxes"] and data.get("state") == "explore" and data.get("world") is not None:
        _draw_hitbox_overlay(screen, data, dev, transform=_explore_world_transform(screen, data))
    return result


def __getattr__(name):
    return getattr(_base_game, name)