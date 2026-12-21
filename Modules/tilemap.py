"""Chunked 2.5D tilemap, animated GIF, and world-object renderer for Stardust.

Designed to drop directly into `Modules/tilemap.py` with full parity for both
`game_3.py` and `tilemap_editor.html`:
- Reads `Maps/world.json`, `Maps/objects.json`, and 16x16 `.txt` chunk grids.
- Supports optional legacy ASCII object symbols (`T`, `H`, `R`) inside `.txt`
  files, automatically placing them on their `ground_symbol`.
- Applies seamless cross-chunk auto-sand, priority blending, sunken water
  banks, and south-facing wall drop shadows across 3x3 active chunk areas.
- Renders raised 2.5D walls, ground shadows, static/animated object sprites
  (PNG/GIF with Pillow when available), and external entities in unified
  Y-sorted order.
- Provides procedural pixel-textured tile & object fallbacks matching the
  editor palette if image assets are missing.
"""

import json
import math
from pathlib import Path
import random
import pygame

try:
    from PIL import Image, ImageSequence  # type: ignore[reportMissingImports]
    _HAS_PIL = True
except ImportError:
    _HAS_PIL = False


# ---------------------------------------------------------------------------
# Constants & Legends (Matches tilemap_editor.html verbatim)
# ---------------------------------------------------------------------------

DEFAULT_TILE_SIZE = 48
DEFAULT_CHUNK_SIZE = 16
AUTO_SAND_ENABLED = True

DIRECTIONS = ("north", "south", "east", "west")
DIR_OFFSETS = {
    "north": (0, -1),
    "south": (0, 1),
    "east": (1, 0),
    "west": (-1, 0),
}
SURROUNDING_OFFSETS = (
    (-1, -1), (0, -1), (1, -1),
    (-1, 0),  (0, 0),  (1, 0),
    (-1, 1),  (0, 1),  (1, 1),
)

# Optional image paths inside `BASE_DIR` are checked first; otherwise clean
# procedural textures matching tilemap_editor.html are generated.
TILE_LEGEND = {
    ".": {
        "name": "Grass",
        "image": "Images/tiles/grass.png",
        "color": (45, 52, 74),
        "side_color": (29, 34, 50),
        "solid": False,
        "height": 0,
        "priority": 3,
        "sunken": False,
        "transition_size": 12,
    },
    "s": {
        "name": "Sand",
        "image": "Images/tiles/sand.png",
        "color": (218, 198, 138),
        "side_color": (181, 159, 100),
        "solid": False,
        "height": 0,
        "priority": 1,
        "sunken": False,
        "transition_size": 14,
    },
    "#": {
        "name": "Wall",
        "image": "Images/tiles/wall.png",
        "color": (105, 118, 152),
        "side_color": (68, 76, 102),
        "solid": True,
        "height": 32,
        "priority": 0,
        "sunken": False,
        "transition_size": 12,
    },
    "~": {
        "name": "Water",
        "image": "Images/tiles/water.gif",
        "color": (35, 90, 145),
        "side_color": (24, 61, 99),
        "solid": True,
        "height": 0,
        "priority": 0,
        "sunken": True,
        "transition_size": 12,
    },
    "*": {
        "name": "Stardust",
        "image": None,
        "color": (190, 175, 90),
        "side_color": (141, 128, 62),
        "solid": False,
        "height": 0,
        "priority": 4,
        "sunken": False,
        "transition_size": 12,
    },
    "P": {
        "name": "Spawn",
        "image": None,
        "color": (72, 76, 98),
        "side_color": (49, 52, 71),
        "solid": False,
        "height": 0,
        "priority": 2,
        "sunken": False,
        "transition_size": 12,
    },
    " ": {
        "name": "Void",
        "image": None,
        "color": (14, 17, 26),
        "side_color": (8, 10, 16),
        # Solid so players cannot wander off the map into empty void space.
        "solid": True,
        "height": 0,
        "priority": -1,
        "sunken": False,
        "transition_size": 0,
    },
}

OBJECT_LEGEND = {
    "tree": {
        "image": "Images/objects/tree.png",
        "width": 84 * 3,
        "height": 112 * 3,
        "hitbox": (56, 28),
        "hitbox_offset": (0, 0),
        "solid": True,
        "shadow": True,
        "shadow_size": (56, 18),
        "symbol": "T",
        "ground_symbol": ".",
    },
    "house": {
        "image": "Images/objects/house.png",
        "width": 144 *2,
        "height": 132*2,
        "hitbox": (220, 48),
        "hitbox_offset": (0, 0),
        "solid": True,
        "shadow": True,
        "shadow_size": (138, 22),
        "symbol": "H",
        "ground_symbol": ".",
    },
    "rock": {
        "image": "Images/objects/rock.png",
        "width": 48,
        "height": 42,
        "hitbox": (40, 22),
        "hitbox_offset": (0, 0),
        "solid": True,
        "shadow": True,
        "shadow_size": (44, 14),
        "symbol": "R",
        "ground_symbol": ".",
    },
    "sign": {
        "image": "Images/objects/sign.png",
        "width": 44,
        "height": 48,
        "hitbox": (24, 18),
        "hitbox_offset": (0, 0),
        "solid": True,
        "shadow": True,
        "shadow_size": (36, 12),
        "symbol": "!",
        "ground_symbol": ".",
        "interactable": True,
        "speaker": "Sign",
        "text": ["..."],
    },
    "flaming_piano": {
        "image": "Images/objects/piano_on_fire.png",
        "width": 96,
        "height": 96,
        "hitbox": (68, 28),
        "hitbox_offset": (0, 0),
        "solid": True,
        "shadow": True,
        "shadow_size": (72, 18),
        "interactable": True,
        "speaker": "Flaming Piano",
        "text": ["The keys glow with violent heat."],
        "battle_trigger": True,
        "battle_enemy": "flaming_piano",
    },
    "lila": {
        "image": "Images/characters/Lila/Animations/idle_s.gif",
        "width": 96,
        "height": 96,
        "animation_dir": "Images/characters/Lila/Animations",
        "anchor": "tile_bottom",
        "offset": (0, 0),
        "foot_offset": 15,
        "hitbox": (40, 30),
        "hitbox_offset": (0, 0),
        "solid": False,
        "shadow": True,
        "shadow_size": (44, 14),
        "interactable": True,
        "speaker": "Lila",
        "text": ["Hi, I'm Lila."],
    },
}

# Maps legacy ASCII object symbols (e.g. "T", "H", "R") to OBJECT_LEGEND keys.
_OBJECT_SYMBOL_MAP = {
    cfg["symbol"]: obj_type
    for obj_type, cfg in OBJECT_LEGEND.items()
    if cfg.get("symbol")
}

# Fallback starter room used only if Maps/ has no readable .txt files.
_FALLBACK_ROOM_ROWS = [
    "######....######",
    "#..............#",
    "#..*........*..#",
    "#......##...s..#",
    "#......##..s~s.#",
    "#..........s~s.#",
    "...P........s...",
    "................",
    "................",
    "................",
    "#..##..........#",
    "#..##..*.......#",
    "#..............#",
    "#...*..........#",
    "#..............#",
    "######....######",
]


# ---------------------------------------------------------------------------
# Module Caches
# ---------------------------------------------------------------------------

_tile_tex_cache = {}
_tile_img_cache = {}
_wall_surf_cache = {}
_grad_cache = {}
_shadow_cache = {}
_fallback_obj_cache = {}
_sprite_anim_cache = {}


def clear_cache():
    """Clears cached surfaces and animations (useful during hot reload)."""
    _tile_tex_cache.clear()
    _tile_img_cache.clear()
    _wall_surf_cache.clear()
    _grad_cache.clear()
    _shadow_cache.clear()
    _fallback_obj_cache.clear()
    _sprite_anim_cache.clear()


# ---------------------------------------------------------------------------
# Surface Conversion & Animated GIF Helpers
# ---------------------------------------------------------------------------

def _convert_alpha(surf):
    """Converts a Surface with alpha only when a display surface is active."""
    if pygame.display.get_surface() is not None:
        try:
            return surf.convert_alpha()
        except pygame.error:
            pass
    return surf


def _surface_for_smoothscale(surf):
    """Return a 24/32-bit surface suitable for pygame smooth scaling."""
    if surf.get_bitsize() in (24, 32):
        return surf

    converted = pygame.Surface(surf.get_size(), pygame.SRCALPHA, 32)
    converted.blit(surf, (0, 0))
    return converted


def _scale_to_fit(surf, max_size, smooth=False):
    """Scales a Surface proportionally so it fits within `max_size`."""
    if max_size is None:
        return surf
    if isinstance(max_size, (int, float)):
        max_w = max_h = max(1, int(max_size))
    else:
        max_w = max(1, int(max_size[0]))
        max_h = max(1, int(max_size[1]))

    rw, rh = max(1, surf.get_width()), max(1, surf.get_height())
    scale = min(max_w / rw, max_h / rh)
    if abs(scale - 1.0) < 1e-4:
        return surf
    new_size = (max(1, round(rw * scale)), max(1, round(rh * scale)))
    if smooth:
        return pygame.transform.smoothscale(_surface_for_smoothscale(surf), new_size)
    return pygame.transform.scale(surf, new_size)


def _scale_exact(surf, size, smooth=False):
    """Scales a Surface to an exact `(w, h)` size."""
    tw, th = max(1, int(size[0])), max(1, int(size[1]))
    if surf.get_size() == (tw, th):
        return surf
    if smooth:
        return pygame.transform.smoothscale(_surface_for_smoothscale(surf), (tw, th))
    return pygame.transform.scale(surf, (tw, th))


def load_gif_frames(path, max_size=None, warn_missing=True, smooth=True):
    """Loads an animated GIF (or static image fallback) into an anim dict.

    Returns:
        dict with keys `frames`, `durations`, `total`, `path`, or None on failure.
    """
    path = Path(path)
    if not path.exists():
        if warn_missing:
            print(f"[Warning] Animation not found: {path}")
        return None

    frames = []
    durations = []

    if _HAS_PIL and path.suffix.lower() == ".gif":
        try:
            with Image.open(path) as img:
                for raw_frame in ImageSequence.Iterator(img):
                    rgba = raw_frame.convert("RGBA")
                    surf = pygame.image.frombuffer(
                        rgba.tobytes(), rgba.size, "RGBA"
                    ).copy()
                    surf = _convert_alpha(_scale_to_fit(surf, max_size, smooth=smooth))
                    dur_ms = raw_frame.info.get("duration", img.info.get("duration", 100))
                    try:
                        dur_sec = max(0.02, float(dur_ms) / 1000.0)
                    except (TypeError, ValueError):
                        dur_sec = 0.1
                    frames.append(surf)
                    durations.append(dur_sec)
        except Exception as err:
            print(f"[Warning] Could not decode GIF {path} with Pillow: {err}")
            frames.clear()
            durations.clear()

    if not frames:
        try:
            raw = pygame.image.load(str(path))
            surf = _convert_alpha(_scale_to_fit(raw, max_size, smooth=smooth))
            frames = [surf]
            durations = [1.0]
        except (pygame.error, OSError) as err:
            print(f"[Warning] Could not load image {path}: {err}")
            return None

    total = sum(durations)
    return {
        "frames": frames,
        "durations": durations,
        "total": total if total > 0.0 else 1.0,
        "path": str(path),
    }


def get_gif_frame(anim, elapsed_time=0.0):
    """Returns the looped pygame.Surface frame for `elapsed_time` seconds."""
    frames = anim["frames"]
    if len(frames) == 1:
        return frames[0]
    total = anim.get("total", 1.0)
    t = float(elapsed_time) % total if total > 0.0 else 0.0
    acc = 0.0
    for frame, dur in zip(frames, anim["durations"]):
        acc += dur
        if t < acc:
            return frame
    return frames[-1]


def _load_sprite_anim_exact(base_dir, rel_path, target_size, smooth=False):
    """Loads an image or animated GIF scaled to exact `(w, h)` pixels, cached."""
    if not rel_path:
        return None
    full_path = Path(rel_path)
    if not full_path.is_absolute():
        full_path = Path(base_dir) / rel_path
    if not full_path.exists():
        return None

    tw, th = max(1, int(target_size[0])), max(1, int(target_size[1]))
    cache_key = (str(full_path), tw, th, bool(smooth))
    if cache_key in _sprite_anim_cache:
        return _sprite_anim_cache[cache_key]

    raw_anim = load_gif_frames(full_path, max_size=None, warn_missing=False, smooth=smooth)
    if raw_anim is None:
        _sprite_anim_cache[cache_key] = None
        return None

    scaled_frames = [
        _convert_alpha(_scale_exact(frame, (tw, th), smooth=smooth))
        for frame in raw_anim["frames"]
    ]
    anim = {
        "frames": scaled_frames,
        "durations": raw_anim["durations"],
        "total": raw_anim["total"],
        "path": raw_anim["path"],
    }
    _sprite_anim_cache[cache_key] = anim
    return anim


# ---------------------------------------------------------------------------
# Procedural Tile & Object Artwork (Matches tilemap_editor.html)
# ---------------------------------------------------------------------------

def _get_tile_def(symbol):
    return TILE_LEGEND.get(symbol)


def _get_tile_surface(base_dir, symbol, tile_size):
    """Returns a cached Surface for a tile symbol (PNG/GIF frame 0 or procedural)."""
    tile_def = _get_tile_def(symbol) or TILE_LEGEND["."]
    img_rel = tile_def.get("image")

    if img_rel and symbol != "~":
        anim = _load_sprite_anim_exact(base_dir, img_rel, (tile_size, tile_size), smooth=False)
        if anim is not None:
            return anim["frames"][0]

    key = (symbol, tile_def["color"], tile_def["side_color"], tile_size)
    if key in _tile_tex_cache:
        return _tile_tex_cache[key]

    surf = pygame.Surface((tile_size, tile_size), pygame.SRCALPHA)
    surf.fill(tile_def["color"])

    rng = random.Random(ord(symbol[0]) * 131 + 19)
    scale = tile_size / 48.0

    if symbol == ".":
        for _ in range(38):
            col = (85, 120, 105, 56) if rng.random() > 0.5 else (15, 20, 30, 62)
            px = int(rng.random() * tile_size)
            py = int(rng.random() * tile_size)
            sz = max(1, round(2 * scale))
            surf.fill(col, (px, py, sz, sz))
    elif symbol == "s":
        for _ in range(48):
            col = (255, 248, 215, 107) if rng.random() > 0.5 else (155, 128, 70, 87)
            px = int(rng.random() * tile_size)
            py = int(rng.random() * tile_size)
            sz = max(1, round(2 * scale))
            surf.fill(col, (px, py, sz, sz))
    elif symbol == "#":
        edge = max(2, round(3 * scale))
        hi = pygame.Surface((tile_size, edge), pygame.SRCALPHA)
        hi.fill((255, 255, 255, 24))
        surf.blit(hi, (0, 0))
        hi_v = pygame.Surface((edge, tile_size), pygame.SRCALPHA)
        hi_v.fill((255, 255, 255, 24))
        surf.blit(hi_v, (0, 0))
        lo = pygame.Surface((tile_size, edge), pygame.SRCALPHA)
        lo.fill((0, 0, 0, 42))
        surf.blit(lo, (0, tile_size - edge))
        lo_v = pygame.Surface((edge, tile_size), pygame.SRCALPHA)
        lo_v.fill((0, 0, 0, 42))
        surf.blit(lo_v, (tile_size - edge, 0))
    elif symbol == "P":
        inset = max(2, round(3 * scale))
        pygame.draw.rect(
            surf,
            (255, 230, 100, 140),
            (inset, inset, tile_size - inset * 2, tile_size - inset * 2),
            width=2,
        )

    surf = _convert_alpha(surf)
    _tile_tex_cache[key] = surf
    return surf


def _get_wall_surface(base_dir, symbol, tile_size):
    """Returns a cached 2.5D extruded wall surface of size `(tile_size, tile_size + height)`."""
    tile_def = _get_tile_def(symbol)
    height = int(tile_def.get("height", 0)) if tile_def else 0
    key = (str(base_dir), symbol, tile_size, height)
    if key in _wall_surf_cache:
        return _wall_surf_cache[key]

    surf = pygame.Surface((tile_size, tile_size + height), pygame.SRCALPHA)
    top = _get_tile_surface(base_dir, symbol, tile_size)
    surf.blit(top, (0, 0))

    if height > 0:
        side_col = tile_def.get("side_color", (68, 76, 102))
        pygame.draw.rect(surf, side_col, (0, tile_size, tile_size, height))
        # Subtle top seam highlight & grounded bottom shadow line.
        seam = pygame.Surface((tile_size, 1), pygame.SRCALPHA)
        seam.fill((0, 0, 0, 64))
        surf.blit(seam, (0, tile_size))
        foot = pygame.Surface((tile_size, 2), pygame.SRCALPHA)
        foot.fill((0, 0, 0, 88))
        surf.blit(foot, (0, tile_size + height - 2))

    surf = _convert_alpha(surf)
    _wall_surf_cache[key] = surf
    return surf


def _get_edge_gradient(rgb, tile_size, depth, side):
    """Returns a cached directional alpha gradient surface for priority blending."""
    key = (rgb, tile_size, depth, side)
    if key in _grad_cache:
        return _grad_cache[key]

    vertical = side in ("N", "S")
    w = tile_size if vertical else depth
    h = depth if vertical else tile_size
    surf = pygame.Surface((w, h), pygame.SRCALPHA)

    span = max(1, depth)
    for i in range(span):
        if side in ("N", "W"):
            frac = 1.0 - (i / span)
        else:
            frac = (i + 1) / span
        alpha = max(0, min(255, round(frac * 0.65 * 255)))
        if vertical:
            pygame.draw.line(surf, (*rgb, alpha), (0, i), (w - 1, i))
        else:
            pygame.draw.line(surf, (*rgb, alpha), (i, 0), (i, h - 1))

    surf = _convert_alpha(surf)
    _grad_cache[key] = surf
    return surf


def _get_shadow_ellipse(w, h):
    """Returns a cached translucent ground shadow ellipse."""
    tw, th = max(4, round(w)), max(4, round(h))
    key = (tw, th)
    if key in _shadow_cache:
        return _shadow_cache[key]
    surf = pygame.Surface((tw, th), pygame.SRCALPHA)
    pygame.draw.ellipse(surf, (0, 0, 0, 82), (0, 0, tw, th))
    surf = _convert_alpha(surf)
    _shadow_cache[key] = surf
    return surf


def _make_fallback_object(obj_type, obj_def):
    """Generates procedural fallback artwork matching tilemap_editor.html."""
    if obj_type in _fallback_obj_cache:
        return _fallback_obj_cache[obj_type]

    if obj_type == "tree":
        surf = pygame.Surface((84, 112), pygame.SRCALPHA)
        pygame.draw.rect(surf, (78, 50, 32), (31, 64, 22, 48), border_radius=3)
        pygame.draw.rect(surf, (112, 74, 46), (34, 64, 16, 46), border_radius=2)
        pygame.draw.circle(surf, (28, 76, 40), (42, 48), 32)
        pygame.draw.circle(surf, (34, 90, 48), (22, 56), 20)
        pygame.draw.circle(surf, (34, 90, 48), (62, 56), 20)
        pygame.draw.circle(surf, (52, 128, 62), (42, 40), 28)
        pygame.draw.circle(surf, (52, 128, 62), (26, 48), 18)
        pygame.draw.circle(surf, (52, 128, 62), (58, 48), 18)
        pygame.draw.circle(surf, (82, 168, 78), (36, 28), 18)
        pygame.draw.circle(surf, (82, 168, 78), (52, 34), 13)
    elif obj_type == "house":
        surf = pygame.Surface((144, 132), pygame.SRCALPHA)
        pygame.draw.rect(surf, (142, 122, 98), (12, 54, 120, 78), border_radius=2)
        pygame.draw.rect(surf, (226, 212, 184), (16, 58, 112, 70))
        pygame.draw.rect(surf, (116, 94, 72), (12, 118, 120, 14))
        pygame.draw.rect(surf, (84, 52, 32), (56, 86, 32, 46), border_radius=3)
        pygame.draw.rect(surf, (124, 78, 46), (60, 90, 24, 42), border_radius=2)
        pygame.draw.circle(surf, (242, 210, 102), (78, 111), 3)
        for wx in (26, 96):
            pygame.draw.rect(surf, (88, 64, 46), (wx, 74, 22, 24), border_radius=2)
            pygame.draw.rect(surf, (248, 228, 138), (wx + 3, 77, 16, 18))
            pygame.draw.line(surf, (88, 64, 46), (wx + 11, 77), (wx + 11, 95), 2)
            pygame.draw.line(surf, (88, 64, 46), (wx + 3, 86), (wx + 19, 86), 2)
        pygame.draw.polygon(surf, (116, 38, 34), ((2, 64), (72, 6), (142, 64)))
        pygame.draw.polygon(surf, (178, 64, 56), ((10, 58), (72, 12), (134, 58)))
        pygame.draw.polygon(surf, (210, 92, 76), ((24, 48), (72, 16), (120, 48)))
        pygame.draw.rect(surf, (120, 42, 38), (104, 16, 16, 26))
        pygame.draw.rect(surf, (162, 66, 56), (102, 14, 20, 6))
    elif obj_type == "rock":
        surf = pygame.Surface((48, 42), pygame.SRCALPHA)
        pygame.draw.polygon(surf, (72, 78, 90), ((3, 33), (9, 13), (24, 6), (39, 14), (45, 32), (35, 40), (12, 40)))
        pygame.draw.polygon(surf, (118, 126, 138), ((6, 30), (12, 15), (24, 9), (36, 16), (41, 29), (32, 36), (13, 36)))
        pygame.draw.polygon(surf, (164, 172, 184), ((12, 16), (24, 10), (32, 16), (26, 24), (14, 22)))
    else:
        w = max(16, int(obj_def.get("width", 48)))
        h = max(16, int(obj_def.get("height", 48)))
        surf = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.rect(surf, (165, 130, 200), (2, 2, w - 4, h - 4), border_radius=8)
        pygame.draw.rect(surf, (40, 28, 52), (2, 2, w - 4, h - 4), width=3, border_radius=8)

    surf = _convert_alpha(surf)
    _fallback_obj_cache[obj_type] = surf
    return surf


def _draw_water_tile(screen, x, y, ts, t, water_anim=None):
    """Draws an animated water tile (custom GIF/PNG if present, else shimmer)."""
    if water_anim is not None:
        screen.blit(get_gif_frame(water_anim, t), (x, y))
        return
    pygame.draw.rect(screen, (35, 90, 145), (x, y, ts, ts))
    wave_h = max(2, round(ts * 0.05))
    for i in range(3):
        ox = math.sin(t * 2.1 + i * 2.0 + y * 0.04) * (ts * 0.12)
        wy = round(y + ((i + 0.5) / 3.0) * ts)
        wx = round(max(x, x + ts * 0.15 + ox + (ts * 0.16 if i % 2 else 0.0)))
        ww = round(min(x + ts - wx, ts * 0.42))
        if ww > 0:
            wave = pygame.Surface((ww, wave_h), pygame.SRCALPHA)
            wave.fill((130, 205, 255, 72))
            screen.blit(wave, (wx, wy))


def _draw_stardust_tile(screen, x, y, ts, t):
    """Draws the pulsing 4-point stardust crystal marker."""
    pulse = 0.88 + math.sin(t * 3.4 + x * 0.05 + y * 0.05) * 0.12
    cx = x + ts * 0.5
    cy = y + ts * 0.5
    outer_r = ts * 0.34 * pulse
    inner_r = outer_r * 0.30
    pts = []
    for i in range(8):
        ang = (i * math.pi) / 4.0 - math.pi / 2.0
        r = outer_r if i % 2 == 0 else inner_r
        pts.append((cx + math.cos(ang) * r, cy + math.sin(ang) * r))
    pygame.draw.polygon(screen, (255, 230, 100), pts)


# ---------------------------------------------------------------------------
# File Loading & Normalization
# ---------------------------------------------------------------------------

def _normalize_grid(rows, chunk_size, pad="."):
    """Pads or trims text rows into an exact `chunk_size x chunk_size` char grid."""
    grid = []
    for r in range(chunk_size):
        line = rows[r] if r < len(rows) else ""
        grid.append([line[c] if c < len(line) else pad for c in range(chunk_size)])
    return grid


def _read_chunk_file(path, chunk_size):
    """Reads a single chunk `.txt` file safely."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as err:
        print(f"[Warning] Could not read chunk file {path}: {err}")
        return _normalize_grid([], chunk_size)
    return _normalize_grid(lines, chunk_size)


def _read_json(path):
    """Safely parses a JSON file, returning None on missing or invalid JSON."""
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as err:
        print(f"[Warning] Could not parse {path.name}: {err}")
        return None


def _parse_pair(value, default=None):
    """Converts a 2-element list/tuple into `(float, float)` or returns default."""
    if isinstance(value, (list, tuple)) and len(value) == 2:
        try:
            return (float(value[0]), float(value[1]))
        except (TypeError, ValueError):
            pass
    return default


def create_world(maps_dir, base_dir, tile_size=DEFAULT_TILE_SIZE, chunk_size=DEFAULT_CHUNK_SIZE):
    """Loads `world.json`, `objects.json`, and all chunk `.txt` files into a world dict."""
    maps_dir = Path(maps_dir)
    base_dir = Path(base_dir)
    tile_size = max(8, int(tile_size))
    chunk_size = max(4, int(chunk_size))

    raw_grids = {}
    if maps_dir.exists():
        for txt_path in sorted(maps_dir.glob("*.txt")):
            if txt_path.name.startswith("."):
                continue
            raw_grids[txt_path.name] = _read_chunk_file(txt_path, chunk_size)

    if not raw_grids:
        print(f"[Warning] No chunk .txt files found in {maps_dir}. Using fallback start_room.txt.")
        raw_grids["start_room.txt"] = _normalize_grid(_FALLBACK_ROOM_ROWS, chunk_size)

    # Load world.json connections & start chunk
    world_json = _read_json(maps_dir / "world.json") or {}
    if isinstance(world_json.get("chunk_size"), int) and world_json["chunk_size"] > 0:
        chunk_size = world_json["chunk_size"]
        # Re-normalize if world.json specifies a custom chunk size
        raw_grids = {
            cid: _normalize_grid(["".join(row) for row in grid], chunk_size)
            for cid, grid in raw_grids.items()
        }

    links = {}
    raw_links = world_json.get("chunks", {})
    if isinstance(raw_links, dict):
        for cid, neighbors in raw_links.items():
            if not isinstance(neighbors, dict):
                continue
            entry = {}
            for direction in DIRECTIONS:
                target = neighbors.get(direction)
                if isinstance(target, str) and target in raw_grids:
                    entry[direction] = target
                elif target is None and direction in neighbors:
                    entry[direction] = None
            links[cid] = entry

    start_chunk = world_json.get("start_chunk")
    if not isinstance(start_chunk, str) or start_chunk not in raw_grids:
        start_chunk = "start_room.txt" if "start_room.txt" in raw_grids else next(iter(raw_grids))

    # Load objects.json (supports {"chunks": {...}} or flat {chunk_id: [...]})
    raw_objects = {}
    obj_json = _read_json(maps_dir / "objects.json")
    if isinstance(obj_json, dict):
        source = obj_json.get("chunks", obj_json)
        if isinstance(source, dict):
            for cid, entries in source.items():
                if isinstance(entries, list):
                    raw_objects[cid] = [dict(item) for item in entries if isinstance(item, dict)]

    # Pre-load optional animated water texture if provided in Images/tiles/
    water_anim = _load_sprite_anim_exact(
        base_dir,
        TILE_LEGEND["~"].get("image"),
        (tile_size, tile_size),
        smooth=False,
    )
    if water_anim is None:
        # Also allow static PNG fallback for water.
        water_anim = _load_sprite_anim_exact(
            base_dir,
            "Images/tiles/water.png",
            (tile_size, tile_size),
            smooth=False,
        )

    return {
        "maps_dir": maps_dir,
        "base_dir": base_dir,
        "tile_size": tile_size,
        "chunk_size": chunk_size,
        "chunk_px": tile_size * chunk_size,
        "start_chunk": start_chunk,
        "links": links,
        "raw_grids": raw_grids,
        "raw_objects": raw_objects,
        "built_cache": {},
        "water_anim": water_anim,
        "anim_time": 0.0,
    }


def has_chunk(world, chunk_id):
    """Returns True if `chunk_id` exists in the loaded world."""
    return bool(world) and chunk_id in world.get("raw_grids", {})


def get_neighbor_id(world, chunk_id, direction):
    """Returns the linked neighbor chunk ID for `direction`, or None."""
    if not world or not chunk_id:
        return None
    target = world.get("links", {}).get(chunk_id, {}).get(direction)
    if isinstance(target, str) and target in world.get("raw_grids", {}):
        return target
    return None


def get_surrounding_chunks(world, center_id):
    """Returns a dict mapping `(dx, dy)` in {-1, 0, 1}^2 to chunk ID or None."""
    n = get_neighbor_id(world, center_id, "north")
    s = get_neighbor_id(world, center_id, "south")
    w = get_neighbor_id(world, center_id, "west")
    e = get_neighbor_id(world, center_id, "east")

    def _diag(a, d1, b, d2):
        return (get_neighbor_id(world, a, d1) if a else None) or (
            get_neighbor_id(world, b, d2) if b else None
        )

    return {
        (0, 0): center_id if has_chunk(world, center_id) else None,
        (0, -1): n,
        (0, 1): s,
        (-1, 0): w,
        (1, 0): e,
        (-1, -1): _diag(n, "west", w, "north"),
        (1, -1): _diag(n, "east", e, "north"),
        (-1, 1): _diag(s, "west", w, "south"),
        (1, 1): _diag(s, "east", e, "south"),
    }


# ---------------------------------------------------------------------------
# Chunk Building (Auto-Sand, Blending, Shadows, Walls & Objects)
# ---------------------------------------------------------------------------

def _extract_ground_and_legacy_objects(grid):
    """Copies `grid`, turning legacy T/H/R symbols into object dicts on ground tiles."""
    clean = [row[:] for row in grid]
    legacy_objs = []
    for r, row in enumerate(clean):
        for c, sym in enumerate(row):
            obj_type = _OBJECT_SYMBOL_MAP.get(sym)
            if obj_type is not None:
                cfg = OBJECT_LEGEND[obj_type]
                clean[r][c] = cfg.get("ground_symbol", ".")
                legacy_objs.append({"type": obj_type, "x": float(c), "y": float(r)})
    return clean, legacy_objs


def _build_virtual_grid(world, center_id):
    """Builds a `(chunk_size + 2) x (chunk_size + 2)` grid with neighbor seam tiles."""
    cs = world["chunk_size"]
    surrounding = get_surrounding_chunks(world, center_id)
    cleaned_cache = {}

    def _get_clean(cid):
        if cid not in cleaned_cache:
            cleaned_cache[cid], _ = _extract_ground_and_legacy_objects(world["raw_grids"][cid])
        return cleaned_cache[cid]

    total = cs + 2
    vgrid = [[None] * total for _ in range(total)]
    for vr in range(total):
        r = vr - 1
        dr = -1 if r < 0 else (1 if r >= cs else 0)
        lr = r % cs
        for vc in range(total):
            c = vc - 1
            dc = -1 if c < 0 else (1 if c >= cs else 0)
            lc = c % cs
            nb_id = surrounding.get((dc, dr))
            if nb_id is not None:
                vgrid[vr][vc] = _get_clean(nb_id)[lr][lc]
    return vgrid


def _apply_auto_sand(vgrid):
    """Converts grass tiles (`.`) touching water (`~`) in 8 directions into sand (`s`)."""
    h = len(vgrid)
    w = len(vgrid[0])
    out = [row[:] for row in vgrid]
    offs = ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1))
    for r in range(h):
        for c in range(w):
            if vgrid[r][c] != ".":
                continue
            for dr, dc in offs:
                nr, nc = r + dr, c + dc
                if 0 <= nr < h and 0 <= nc < w and vgrid[nr][nc] == "~":
                    out[r][c] = "s"
                    break
    return out


def _compile_object(base_dir, inst, tile_size):
    """Resolves sprite, anchor, draw bounds, hitbox, shadow, and Y-sort key."""
    obj_type = str(inst.get("type", "")).strip()
    if not obj_type:
        return None
    obj_def = OBJECT_LEGEND.get(
        obj_type,
        {
            "image": inst.get("image") or f"Images/objects/{obj_type}.png",
            "width": 48,
            "height": 48,
            "hitbox": None,
            "hitbox_offset": (0, 0),
            "solid": True,
            "shadow": True,
            "shadow_size": None,
        },
    )

    try:
        tx = float(inst.get("x", 0.0))
        ty = float(inst.get("y", 0.0))
        scale = float(inst.get("scale", 1.0)) if inst.get("scale") is not None else 1.0
    except (TypeError, ValueError):
        return None
    if scale <= 0.0:
        scale = 1.0

    # Support optional width/height overrides matching tilemap_editor.html
    try:
        w = max(4, round(float(inst["width"]))) if inst.get("width") is not None else max(4, round(obj_def["width"] * scale))
        h = max(4, round(float(inst["height"]))) if inst.get("height") is not None else max(4, round(obj_def["height"] * scale))
    except (TypeError, ValueError):
        w = max(4, round(obj_def["width"] * scale))
        h = max(4, round(obj_def["height"] * scale))

    offset = _parse_pair(inst.get("offset"), _parse_pair(obj_def.get("offset"), (0.0, 0.0)))
    ax = (tx + 0.5) * tile_size + offset[0]
    anchor = str(inst.get("anchor", obj_def.get("anchor", "tile_center"))).lower()
    ay = ((ty + 1.0) if anchor == "tile_bottom" else (ty + 0.5)) * tile_size + offset[1]
    foot_offset = float(inst.get("foot_offset", obj_def.get("foot_offset", 0.0))) * scale
    draw_x = round(ax - w / 2.0)
    draw_y = round(ay - h + foot_offset)

    hb_raw = _parse_pair(inst.get("hitbox"), obj_def.get("hitbox")) if "hitbox" in inst else obj_def.get("hitbox")
    hb_off = _parse_pair(inst.get("hitbox_offset"), obj_def.get("hitbox_offset", (0.0, 0.0)))
    hitbox = None
    if hb_raw is not None and hb_raw[0] > 0 and hb_raw[1] > 0:
        hw = float(hb_raw[0]) * scale
        hh = float(hb_raw[1]) * scale
        # Object anchors use the center of their placement tile. Keep
        # hitboxes bottom-center anchored there instead of allowing their
        # top-left position to drift with size or scale changes.
        off_x, off_y = hb_off
        hitbox = pygame.Rect(
            round(ax - hw / 2.0 + off_x * scale),
            round(ay - hh + off_y * scale),
            max(1, round(hw)),
            max(1, round(hh)),
        )

    sort_y = float(hitbox.bottom) if hitbox is not None else ay
    is_solid = bool(inst.get("solid", obj_def.get("solid", True)))
    has_shadow = bool(inst.get("shadow", obj_def.get("shadow", True)))

    sh_raw = _parse_pair(inst.get("shadow_size"), obj_def.get("shadow_size")) if "shadow_size" in inst else obj_def.get("shadow_size")
    if sh_raw is not None and sh_raw[0] > 0 and sh_raw[1] > 0:
        shadow_w, shadow_h = float(sh_raw[0]), float(sh_raw[1])
    else:
        shadow_w = max(16.0, w * 0.65)
        shadow_h = max(10.0, (hitbox.height if hitbox is not None else 16.0) * 0.85)

    img_rel = inst.get("image") or obj_def.get("image")
    anim = _load_sprite_anim_exact(base_dir, img_rel, (w, h), smooth=False)
    if anim is None:
        fallback_base = _make_fallback_object(obj_type, obj_def)
        fallback_surf = _convert_alpha(_scale_exact(fallback_base, (w, h), smooth=False))
    else:
        fallback_surf = None

    idle_anims = {}
    walk_anims = {}
    animation_dir = inst.get("animation_dir", obj_def.get("animation_dir"))
    if animation_dir:
        direction_map = {
            "n": "n",
            "ne": "ne",
            "e": "e",
            "se": "se",
            "s": "s",
            "sw": "sw",
            "w": "w",
            "nw": "nw",
        }
        for code in direction_map:
            idle = _load_sprite_anim_exact(base_dir, f"{animation_dir}/idle_{code}.gif", (w, h), smooth=False)
            walk = _load_sprite_anim_exact(base_dir, f"{animation_dir}/char_{code}.gif", (w, h), smooth=False)
            if idle is not None:
                idle_anims[code] = idle
            if walk is not None:
                walk_anims[code] = walk

    raw_dialogue = inst.get("dialogue", obj_def.get("dialogue"))
    raw_text = inst.get("text", inst.get("lines", obj_def.get("text")))
    is_interactable = bool(
        inst.get("interactable", obj_def.get("interactable", bool(raw_dialogue is not None or raw_text)))
    )
    if is_interactable:
        if isinstance(raw_dialogue, (list, tuple)):
            msg_lines = [dict(item) if isinstance(item, dict) else {"text": str(item)} for item in raw_dialogue]
        elif isinstance(raw_text, (list, tuple)):
            msg_lines = [str(s) for s in raw_text if str(s).strip()]
        elif isinstance(raw_text, str) and raw_text.strip():
            msg_lines = [
                s.strip()
                for s in raw_text.replace("\\n", "|").replace("\n", "|").split("|")
                if s.strip()
            ]
        else:
            msg_lines = ["..."]
        msg_lines = msg_lines or ["..."]
        speaker = inst.get("speaker", obj_def.get("speaker"))
        character = inst.get("character", obj_def.get("character", speaker))
        expression = inst.get("expression", obj_def.get("expression"))
    else:
        msg_lines = []
        speaker = None
        character = None
        expression = None

    move_points = inst.get("move_points", obj_def.get("move_points", []))
    if not isinstance(move_points, (list, tuple)):
        move_points = []

    return {
        "type": obj_type,
        "_chunk_id": None,
        "ax": ax,
        "ay": ay,
        "base_ax": ax,
        "base_ay": ay,
        "draw_x": draw_x,
        "draw_y": draw_y,
        "foot_offset": foot_offset,
        "w": w,
        "h": h,
        "sort_y": sort_y,
        "hitbox": hitbox,
        "hitbox_size": None if hitbox is None else (hitbox.w, hitbox.h),
        "hitbox_offset": hb_off,
        "move_points": [tuple(point) for point in move_points if isinstance(point, (list, tuple)) and len(point) >= 2],
        "follow_player": bool(inst.get("follow_player", obj_def.get("follow_player", False))),
        "move_speed": float(inst.get("move_speed", obj_def.get("move_speed", 60.0))),
        "move_loop": bool(inst.get("move_loop", obj_def.get("move_loop", True))),
        "_runtime": {"target_index": 0},
        "solid": is_solid,
        "has_shadow": has_shadow,
        "shadow_w": shadow_w,
        "shadow_h": shadow_h,
        "anim": anim,
        "idle_anims": idle_anims,
        "walk_anims": walk_anims,
        "direction": "s",
        "moving": False,
        "fallback": fallback_surf,
        "interactable": is_interactable,
        "speaker": speaker,
        "character": character,
        "expression": expression,
        "lines": msg_lines,
        "dialogue": raw_dialogue if isinstance(raw_dialogue, (list, tuple)) else None,
        "battle_trigger": inst.get("battle_trigger", obj_def.get("battle_trigger")),
        "battle_enemy": inst.get("battle_enemy", obj_def.get("battle_enemy")),
    }


def _is_moving_npc(obj):
    """Characters that walk/follow should have hitboxes but never block movement."""
    return bool(obj.get("interactable")) and bool(obj.get("move_points") or obj.get("follow_player"))


def _build_chunk(world, chunk_id):
    """Builds the cached floor surface, collisions, wall items, and objects for a chunk."""
    ts = world["tile_size"]
    cs = world["chunk_size"]
    chunk_px = world["chunk_px"]
    base_dir = world["base_dir"]

    clean_grid, legacy_objs = _extract_ground_and_legacy_objects(world["raw_grids"][chunk_id])
    v_raw = _build_virtual_grid(world, chunk_id)
    v_eff = _apply_auto_sand(v_raw) if AUTO_SAND_ENABLED else v_raw

    def _eff(r, c):
        return v_eff[r + 1][c + 1]

    def _def(r, c):
        sym = _eff(r, c)
        return _get_tile_def(sym) if sym is not None else None

    def _is_flat(d):
        return d is not None and d.get("height", 0) <= 0

    floor_surf = pygame.Surface((chunk_px, chunk_px))
    floor_surf.fill(TILE_LEGEND[" "]["color"])

    water_slots = []
    stardust_slots = []
    solid_rects = []
    wall_items = []
    spawn_px = None
    fallback_spawn = None
    top_pad = 32  # Matches default 2.5D wall extrusion height

    # 1. Ground tiles, solid rects, raised wall items, and spawn lookup
    for r in range(cs):
        for c in range(cs):
            raw_sym = clean_grid[r][c]
            sym = _eff(r, c) or raw_sym
            tdef = _get_tile_def(sym) or TILE_LEGEND["."]
            x, y = c * ts, r * ts

            if raw_sym == "P" and spawn_px is None:
                spawn_px = (x, y)
            elif fallback_spawn is None and not tdef.get("solid", False):
                fallback_spawn = (x, y)

            if tdef.get("solid", False):
                # Solid tiles use the full tile footprint (twice the old
                # half-tile hitbox), so walls line up with what you see.
                solid_rects.append(pygame.Rect(x, y, ts, ts))

            if sym == "~":
                water_slots.append((x, y))
                floor_surf.blit(_get_tile_surface(base_dir, ".", ts), (x, y))
            elif sym == "*":
                stardust_slots.append((x, y))
                floor_surf.blit(_get_tile_surface(base_dir, ".", ts), (x, y))
            elif sym == " ":
                # Subtle void checkerboard matching editor
                void_col = (13, 16, 25) if (r + c) % 2 == 0 else (19, 24, 38)
                pygame.draw.rect(floor_surf, void_col, (x, y, ts, ts))
            elif tdef.get("height", 0) > 0:
                # Draw grass under walls in case any edge pixels peek around
                floor_surf.blit(_get_tile_surface(base_dir, ".", ts), (x, y))
                height = int(tdef["height"])
                wall_surf = _get_wall_surface(base_dir, sym, ts)
                wall_items.append((float(y + ts), x, y - height, wall_surf))
                if r == 0 and height > top_pad:
                    top_pad = height
            else:
                floor_surf.blit(_get_tile_surface(base_dir, sym, ts), (x, y))

    # 2. Priority edge blending & sunken water banks
    blend_depth = max(4, round(12 * (ts / 48.0)))
    lip = max(2, round(4 * (ts / 48.0)))
    blend_dirs = (("N", -1, 0), ("S", 1, 0), ("W", 0, -1), ("E", 0, 1))

    for r in range(cs):
        for c in range(cs):
            def_b = _def(r, c)
            if not _is_flat(def_b) or _eff(r, c) == " ":
                continue
            x, y = c * ts, r * ts

            for side, dr, dc in blend_dirs:
                def_a = _def(r + dr, c + dc)
                sym_a = _eff(r + dr, c + dc)
                if not _is_flat(def_a) or sym_a == " ":
                    continue

                if def_b.get("sunken") and not def_a.get("sunken"):
                    if side == "N":
                        bank = pygame.Surface((ts, lip), pygame.SRCALPHA)
                        bank.fill((72, 58, 42, 192))
                        floor_surf.blit(bank, (x, y))
                        foam = pygame.Surface((ts, 1), pygame.SRCALPHA)
                        foam.fill((195, 235, 255, 72))
                        floor_surf.blit(foam, (x, y + lip))
                    elif side == "S":
                        bank = pygame.Surface((ts, lip), pygame.SRCALPHA)
                        bank.fill((0, 12, 26, 82))
                        floor_surf.blit(bank, (x, y + ts - lip))
                    elif side == "W":
                        bank = pygame.Surface((lip, ts), pygame.SRCALPHA)
                        bank.fill((0, 12, 26, 72))
                        floor_surf.blit(bank, (x, y))
                    else:
                        bank = pygame.Surface((lip, ts), pygame.SRCALPHA)
                        bank.fill((0, 12, 26, 72))
                        floor_surf.blit(bank, (x + ts - lip, y))

                if def_a.get("priority", 0) > def_b.get("priority", 0):
                    # Skip blending opaque edges directly over water centers to keep shoreline crisp
                    if _eff(r, c) == "~":
                        continue
                    blend_rgb = TILE_LEGEND["."]["color"] if sym_a == "*" else def_a["color"]
                    grad = _get_edge_gradient(blend_rgb, ts, blend_depth, side)
                    if side == "N":
                        floor_surf.blit(grad, (x, y))
                    elif side == "S":
                        floor_surf.blit(grad, (x, y + ts - blend_depth))
                    elif side == "W":
                        floor_surf.blit(grad, (x, y))
                    else:
                        floor_surf.blit(grad, (x + ts - blend_depth, y))

    # 3. South-facing drop shadows cast by taller walls
    sh_h = max(4, round(12 * (ts / 48.0)))
    shadow_grad = _get_edge_gradient((0, 0, 0), ts, sh_h, "N")
    for r in range(cs):
        for c in range(cs):
            n_def = _def(r - 1, c)
            h_def = _def(r, c)
            if not n_def or not h_def:
                continue
            if n_def.get("height", 0) <= h_def.get("height", 0):
                continue
            floor_surf.blit(shadow_grad, (c * ts, r * ts))

    # 4. Compile world objects (legacy T/H/R + objects.json)
    object_items = []
    interactables = []
    tile_solid_rects = list(solid_rects)
    all_raw_objs = legacy_objs + world.get("raw_objects", {}).get(chunk_id, [])
    for inst in all_raw_objs:
        compiled = _compile_object(base_dir, inst, ts)
        if compiled is None:
            continue
        compiled["_chunk_id"] = chunk_id
        object_items.append(compiled)
        if compiled["solid"] and compiled["hitbox"] is not None and not _is_moving_npc(compiled):
            solid_rects.append(compiled["hitbox"])
        if compiled["draw_y"] < 0:
            top_pad = max(top_pad, min(96, -compiled["draw_y"]))
        if compiled["interactable"]:
            if compiled["hitbox"] is not None:
                int_rect = compiled["hitbox"].copy()
            else:
                int_rect = pygame.Rect(
                    round(compiled["ax"] - 32), round(compiled["ay"] - 64), 64, 64
                )
            interactables.append({
                "type": compiled["type"],
                "rect": int_rect,
                "speaker": compiled["speaker"],
                "character": compiled["character"],
                "expression": compiled["expression"],
                "lines": compiled["lines"],
                "dialogue": compiled["dialogue"],
                "battle_trigger": compiled["battle_trigger"],
                "battle_enemy": compiled["battle_enemy"],
            })

    if spawn_px is None:
        spawn_px = fallback_spawn if fallback_spawn is not None else (chunk_px // 2, chunk_px // 2)

    return {
        "id": chunk_id,
        "tile_size": ts,
        "chunk_size": cs,
        "width": chunk_px,
        "height": chunk_px,
        "top_pad": top_pad,
        "spawn": spawn_px,
        "floor_surf": floor_surf.convert() if pygame.display.get_surface() is not None else floor_surf,
        "water_slots": water_slots,
        "stardust_slots": stardust_slots,
        "solid_rects": solid_rects,
        "tile_solid_rects": tile_solid_rects,
        "wall_items": wall_items,
        "object_items": object_items,
        "interactables": interactables,
    }


def load_active_area(world, center_id):
    """Builds and caches the 3x3 chunk neighborhood around `center_id`."""
    if not has_chunk(world, center_id):
        center_id = world["start_chunk"]

    surrounding = get_surrounding_chunks(world, center_id)
    keep = {cid for cid in surrounding.values() if cid is not None}
    cache = world["built_cache"]

    # Prune chunks outside the active 3x3 window
    for stale_id in list(cache.keys()):
        if stale_id not in keep:
            del cache[stale_id]

    for cid in keep:
        if cid not in cache:
            cache[cid] = _build_chunk(world, cid)

    return cache[center_id]


# ---------------------------------------------------------------------------
# Runtime Update, Collisions & Rendering API (Used by game_3.py)
# ---------------------------------------------------------------------------

def get_world_solid_rects(world, center_id):
    """Returns solid tile & object rects across the 3x3 area in center-chunk coords."""
    chunk_px = world["chunk_px"]
    surrounding = get_surrounding_chunks(world, center_id)
    cache = world["built_cache"]
    rects = []

    for (dc, dr), cid in surrounding.items():
        if cid is None:
            continue
        tm = cache.get(cid)
        if tm is None:
            tm = _build_chunk(world, cid)
            cache[cid] = tm
        ox = dc * chunk_px
        oy = dr * chunk_px
        if ox == 0 and oy == 0:
            rects.extend(tm["solid_rects"])
        else:
            for r in tm["solid_rects"]:
                rects.append(r.move(ox, oy))
    return rects


def update_world(world, dt, player=None, active_chunk=None):
    """Advances animation clocks and configurable moving NPC objects."""
    if world is None:
        return
    dt = min(max(float(dt), 0.0), 0.1)
    world["anim_time"] = world.get("anim_time", 0.0) + dt
    ts = world["tile_size"]

    for tm in world["built_cache"].values():
        if not isinstance(tm, dict):
            continue
        for obj in tm.get("object_items", []):
            runtime = obj.setdefault("_runtime", {"target_index": 0})
            target = None
            if obj.get("follow_player") and player is not None and obj.get("_chunk_id") == active_chunk:
                rect = player.get("rect")
                if rect is not None:
                    target = (float(rect.centerx), float(rect.bottom))
            elif obj.get("move_points"):
                points = obj["move_points"]
                target_index = max(0, min(int(runtime.get("target_index", 0)), len(points) - 1))
                px, py = points[target_index]
                target = ((float(px) + 0.5) * ts, (float(py) + 1.0) * ts)

            if target is not None:
                dx = target[0] - obj["ax"]
                dy = target[1] - obj["ay"]
                distance = math.hypot(dx, dy)
                step = float(obj.get("move_speed", 60.0)) * dt
                obj["moving"] = distance > max(step, 2.0)
                if distance > 0:
                    angle = math.atan2(dy, dx)
                    octant = round(angle / (math.pi / 4)) % 8
                    obj["direction"] = ("e", "se", "s", "sw", "w", "nw", "n", "ne")[octant]
                if distance <= max(step, 2.0):
                    obj["ax"] = target[0]
                    obj["ay"] = target[1]
                    obj["moving"] = False
                    if not obj.get("follow_player") and obj.get("move_points"):
                        points = obj["move_points"]
                        target_index = int(runtime.get("target_index", 0))
                        if target_index + 1 < len(points) or obj.get("move_loop"):
                            runtime["target_index"] = (target_index + 1) % len(points)
                elif distance > 0:
                    amount = min(step, distance)
                    obj["ax"] += dx / distance * amount
                    obj["ay"] += dy / distance * amount

            obj["draw_x"] = round(obj["ax"] - obj["w"] / 2.0)
            obj["draw_y"] = round(obj["ay"] - obj["h"] + obj.get("foot_offset", 0.0))
            obj["sort_y"] = float(obj["hitbox"].bottom) if obj.get("hitbox") is not None else obj["ay"]
            hitbox_size = obj.get("hitbox_size")
            if hitbox_size is not None:
                hw, hh = hitbox_size
                off_x, off_y = obj.get("hitbox_offset", (0.0, 0.0))
                obj["hitbox"] = pygame.Rect(
                    round(obj["ax"] - hw / 2.0 + off_x),
                    round(obj["ay"] - hh + off_y),
                    max(1, round(hw)),
                    max(1, round(hh)),
                )
                obj["sort_y"] = float(obj["hitbox"].bottom)
        tm["solid_rects"] = list(tm.get("tile_solid_rects", []))
        for obj in tm.get("object_items", []):
            if obj.get("solid") and obj.get("hitbox") is not None and not _is_moving_npc(obj):
                tm["solid_rects"].append(obj["hitbox"].copy())


def draw_world_floor(screen, world, center_id, camera=(0.0, 0.0)):
    """Draws the floor layer, animated water/stardust, and object ground shadows."""
    if world is None:
        return
    sw, sh = screen.get_size()
    cam_x = round(camera[0])
    cam_y = round(camera[1])
    chunk_px = world["chunk_px"]
    ts = world["tile_size"]
    anim_time = world.get("anim_time", 0.0)
    water_anim = world.get("water_anim")
    surrounding = get_surrounding_chunks(world, center_id)
    cache = world["built_cache"]

    # Pass 1: Floor surfaces + animated water & stardust tiles
    for (dc, dr), cid in surrounding.items():
        if cid is None:
            continue
        tm = cache.get(cid)
        if tm is None:
            continue
        ox = dc * chunk_px - cam_x
        oy = dr * chunk_px - cam_y
        if ox + chunk_px <= 0 or ox >= sw or oy + chunk_px <= 0 or oy >= sh:
            continue

        screen.blit(tm["floor_surf"], (ox, oy))

        for wx, wy in tm["water_slots"]:
            sx, sy = ox + wx, oy + wy
            if sx + ts <= 0 or sx >= sw or sy + ts <= 0 or sy >= sh:
                continue
            _draw_water_tile(screen, sx, sy, ts, anim_time, water_anim=water_anim)

        for stx, sty in tm["stardust_slots"]:
            sx, sy = ox + stx, oy + sty
            if sx + ts <= 0 or sx >= sw or sy + ts <= 0 or sy >= sh:
                continue
            _draw_stardust_tile(screen, sx, sy, ts, anim_time)

    # Pass 2: Object ground shadows (drawn across chunk borders without clipping)
    for (dc, dr), cid in surrounding.items():
        if cid is None:
            continue
        tm = cache.get(cid)
        if tm is None:
            continue
        ox = dc * chunk_px - cam_x
        oy = dr * chunk_px - cam_y
        for obj in tm["object_items"]:
            if not obj["has_shadow"]:
                continue
            sh_w = obj["shadow_w"]
            sh_h = obj["shadow_h"]
            sx = round(ox + obj["ax"] - sh_w / 2.0)
            sy = round(oy + obj["sort_y"] - sh_h * 0.65)
            if sx + sh_w <= 0 or sx >= sw or sy + sh_h <= 0 or sy >= sh:
                continue
            screen.blit(_get_shadow_ellipse(sh_w, sh_h), (sx, sy))


def draw_world_depth_sorted(screen, world, center_id, entities=None, camera=(0.0, 0.0)):
    """Draws walls, objects, and entities sorted by foot Y coordinate."""
    if world is None:
        return
    sw, sh = screen.get_size()
    cam_x = round(camera[0])
    cam_y = round(camera[1])
    chunk_px = world["chunk_px"]
    anim_time = world.get("anim_time", 0.0)
    surrounding = get_surrounding_chunks(world, center_id)
    cache = world["built_cache"]

    draw_list = []

    for (dc, dr), cid in surrounding.items():
        if cid is None:
            continue
        tm = cache.get(cid)
        if tm is None:
            continue
        ox = dc * chunk_px
        oy = dr * chunk_px

        for sort_y, x, y, surf in tm["wall_items"]:
            sx = ox + x - cam_x
            sy = oy + y - cam_y
            if sx + surf.get_width() <= 0 or sx >= sw or sy + surf.get_height() <= 0 or sy >= sh:
                continue
            draw_list.append((oy + sort_y, sx, sy, surf))

        for obj in tm["object_items"]:
            sx = ox + obj["draw_x"] - cam_x
            sy = oy + obj["draw_y"] - cam_y
            if sx + obj["w"] <= 0 or sx >= sw or sy + obj["h"] <= 0 or sy >= sh:
                continue
            direction = obj.get("direction", "s")
            if obj.get("moving") and obj.get("walk_anims"):
                anim = obj["walk_anims"].get(direction) or obj["walk_anims"].get("s")
            else:
                anim = obj.get("idle_anims", {}).get(direction) or obj.get("idle_anims", {}).get("s")
            if anim is None:
                anim = obj["anim"]
            surf = get_gif_frame(anim, anim_time) if anim is not None else obj["fallback"]
            draw_list.append((oy + obj["sort_y"], sx, sy, surf))

    if entities:
        for sort_y, x, y, surf in entities:
            if surf is None:
                continue
            sx = round(x - cam_x)
            sy = round(y - cam_y)
            if sx + surf.get_width() <= 0 or sx >= sw or sy + surf.get_height() <= 0 or sy >= sh:
                continue
            draw_list.append((sort_y, sx, sy, surf))

    # Sort strictly by Y so Pygame Surface objects are never compared on ties.
    draw_list.sort(key=lambda item: item[0])
    for _, sx, sy, surf in draw_list:
        screen.blit(surf, (sx, sy))

from pathlib import Path
import pygame

_orig_load_gif_frames = load_gif_frames
_orig_get_gif_frame = globals().get("get_gif_frame")


def _v2_scale_surface(surface, size, smooth=False):
    if surface.get_size() == size:
        return surface
    if smooth and surface.get_bitsize() in (24, 32):
        return pygame.transform.smoothscale(surface, size)
    return pygame.transform.scale(surface, size)


def _v2_target_size_from_max(orig_size, max_size):
    w, h = orig_size
    longest = max(w, h, 1)
    scale = max_size / longest
    return (max(1, round(w * scale)), max(1, round(h * scale)))


def _load_gif_frames_v2(path, size=None, max_size=None, warn_missing=True, smooth=False):
    img_path = Path(path)
    if not img_path.exists():
        if warn_missing:
            print(f"[Warning] GIF not found at {img_path}.")
        return None

    def _fit(surf):
        if size is not None:
            return _v2_scale_surface(surf, size, smooth=smooth)
        if max_size is not None:
            return _v2_scale_surface(
                surf, _v2_target_size_from_max(surf.get_size(), max_size), smooth=smooth
            )
        return surf

    try:
        import importlib

        Image = importlib.import_module("PIL.Image")
    except ImportError:
        Image = None

    if Image is None:
        print(
            f"[Warning] '{img_path.name}' needs Pillow to animate. "
            "Run: pip install pillow (showing first frame only)."
        )
        try:
            first = pygame.image.load(str(img_path))
            if pygame.display.get_surface() is not None:
                first = first.convert_alpha()
            return {"frames": [(_fit(first), 1.0)], "total": 1.0, "_v2": True}
        except (pygame.error, OSError) as err:
            print(f"[Warning] Could not load GIF {img_path}: {err}")
            return None

    try:
        frames = []
        with Image.open(img_path) as gif:
            default_ms = gif.info.get("duration", 100) or 100
            frame_count = getattr(gif, "n_frames", 1)
            for i in range(frame_count):
                gif.seek(i)
                duration_ms = gif.info.get("duration", default_ms) or default_ms
                duration = max(float(duration_ms), 20.0) / 1000.0
                rgba = gif.convert("RGBA")
                surf = pygame.image.frombuffer(rgba.tobytes(), rgba.size, "RGBA")
                if pygame.display.get_surface() is not None:
                    surf = surf.convert_alpha()
                else:
                    surf = surf.copy()
                frames.append((_fit(surf), duration))

        if not frames:
            return None
        return {"frames": frames, "total": sum(d for _s, d in frames), "_v2": True}
    except (OSError, ValueError, pygame.error) as err:
        print(f"[Warning] Could not load GIF {img_path}: {err}")
        return None


def load_gif_frames(*args, **kwargs):
    if "size" in kwargs:
        return _load_gif_frames_v2(*args, **kwargs)
    return _orig_load_gif_frames(*args, **kwargs)


def get_gif_frame(anim, anim_time):
    is_v2_fmt = isinstance(anim, dict) and (
        anim.get("_v2")
        or _orig_get_gif_frame is None
        or (
            "total" in anim
            and anim.get("frames")
            and isinstance(anim["frames"][0], tuple)
        )
    )
    if is_v2_fmt:
        frames = anim["frames"]
        if not frames:
            return None
        if len(frames) == 1 or anim["total"] <= 0.0:
            return frames[0][0]
        t = anim_time % anim["total"]
        for surf, duration in frames:
            if t < duration:
                return surf
            t -= duration
        return frames[-1][0]
    return _orig_get_gif_frame(anim, anim_time)


def make_encounter_state(cooldown=1.5):
    return {
        "step_accum": 0.0,
        "steps_taken": 0,
        "cooldown": max(0.0, float(cooldown)),
    }


def reset_encounter_state(enc_state, cooldown=1.5):
    if enc_state is None:
        return make_encounter_state(cooldown=cooldown)
    enc_state["step_accum"] = 0.0
    enc_state["steps_taken"] = 0
    enc_state["cooldown"] = max(0.0, float(cooldown))
    return enc_state


def update_encounter_cooldown(enc_state, dt):
    if enc_state is None:
        return
    enc_state["cooldown"] = max(
        0.0, enc_state.get("cooldown", 0.0) - min(max(dt, 0.0), 0.1)
    )


def get_chunk_encounters(world, chunk_id):
    return {
        "enabled": False,
        "rate": 0.0,
        "step_distance": world.get("tile_size", 48) if isinstance(world, dict) else 48,
        "min_steps": 3,
        "cooldown": 1.5,
        "tiles": None,
        "enemies": [],
    }


def check_random_encounter(
    world, chunk_id, enc_state, moved_px, foot_pos, rng=None, global_enabled=None
):
    return None