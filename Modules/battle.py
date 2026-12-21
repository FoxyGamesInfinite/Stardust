import colorsys
import copy
import math
from pathlib import Path
import random
from array import array
import pygame
from Modules.rich_text import draw_rich_text, parse_rich_text

BASE_DIR = Path(__file__).resolve().parent.parent
FONT_PATH = BASE_DIR / "Fonts" / "PressStart2P.ttf"
FONT_PATH_TITLE = BASE_DIR / "Fonts" / "Starborn.ttf"
BUTTON_SPRITE_DIR = BASE_DIR / "Images" / "ui" / "buttons"

CONFIRM_KEYS = (pygame.K_z, pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE)
BACK_KEYS = (pygame.K_x, pygame.K_BACKSPACE, pygame.K_ESCAPE)
TAB_KEYS = (pygame.K_TAB, pygame.K_q, pygame.K_e)

# Undertale-inspired Black & White Palette
BG_TOP = (0, 0, 0)
BG_MID = (0, 0, 0)
BG_BOT = (0, 0, 0)
PANEL_FILL = (0, 0, 0, 255)
PANEL_ALT_FILL = (0, 0, 0, 255)
PANEL_BORDER = (255, 255, 255)
PANEL_BEVEL = (0, 0, 0, 0)

WHITE = (255, 255, 255)
SOFT_TEXT = (210, 210, 210)
DIM_GRAY = (130, 130, 130)
STAR_GOLD = (255, 255, 255)
STAR_AMBER = (185, 185, 185)
ASTRAL_CYAN = (225, 225, 225)
MINT_GREEN = (230, 230, 230)
WARP_VIOLET = (205, 205, 205)
CORAL_RED = (155, 155, 155)
CHIP_CREAM = (145, 145, 145)

HP_GREEN = (255, 255, 255)
HP_YELLOW = (215, 215, 215)
HP_RED = (165, 165, 165)

# (label, icon_kind, border/accent, inverted_active_fill)
CMD_SPECS = (
    ("STRIKE", "strike", WHITE, (255, 255, 255)),
    ("TUNE", "tune", WHITE, (255, 255, 255)),
    ("PACK", "pack", WHITE, (255, 255, 255)),
    ("WARP", "warp", WHITE, (255, 255, 255)),
)

TYPE_COLORS = {
    "STAR": (255, 215, 90),
    "SHADOW": (150, 95, 190),
    "NATURE": (90, 190, 95),
    "FLAME": (245, 95, 70),
    "WATER": (85, 165, 245),
    "STEEL": (175, 185, 195),
    "PIANO": (210, 120, 170),
    "LIGHT": (255, 245, 150),
    "DEMON": (185, 55, 75),
    "LIGHTNING": (255, 225, 65),
    "AIR": (155, 225, 235),
    "NECROMANCY": (115, 70, 145),
    "ICE": (170, 235, 255),
    "ELEMENTAL": (120, 175, 115),
    "TIME": (170, 120, 235),
}


def _contrast_text_color(rgb):
    r, g, b = rgb
    luminance = (0.299 * r + 0.587 * g + 0.114 * b)
    return (0, 0, 0) if luminance >= 160 else (255, 255, 255)


def _rainbow_color(time_sec, offset=0.0):
    hue = (time_sec * 0.65 + offset) % 1.0
    r, g, b = colorsys.hsv_to_rgb(hue, 0.85, 1.0)
    return (
        max(0, min(255, round(r * 255))),
        max(0, min(255, round(g * 255))),
        max(0, min(255, round(b * 255))),
    )


def _type_color(type_name, time_sec=0.0):
    if type_name == "ELEMENTAL":
        return _rainbow_color(time_sec)
    return TYPE_COLORS.get(type_name, WHITE)

# Multiplier lookup: attacker_type -> defender_type -> multiplier
TYPE_CHART = {
    "STAR": {"SHADOW": 1.5, "TIME": 1.5, "STEEL": 0.75, "STAR": 1.0},
    "SHADOW": {"STAR": 1.25, "LIGHT": 1.5, "NATURE": 0.75, "SHADOW": 0.5},
    "NATURE": {"WATER": 1.5, "STEEL": 1.5, "FLAME": 0.7, "ICE": 0.7},
    "FLAME": {"NATURE": 1.5, "ICE": 1.5, "STEEL": 1.5, "WATER": 0.7, "FLAME": 0.5},
    "WATER": {"FLAME": 1.5, "STEEL": 1.5, "NATURE": 0.7, "LIGHTNING": 0.7},
    "STEEL": {"ICE": 1.5, "AIR": 1.5, "FLAME": 0.7, "LIGHTNING": 0.7, "STEEL": 0.5},
    "PIANO": {"STAR": 1.5, "SHADOW": 1.5, "DEMON": 0.3, "PIANO": 0.5},
    "LIGHT": {"SHADOW": 1.5, "DEMON": 1.5, "NECROMANCY": 1.5, "LIGHT": 0.5},
    "DEMON": {"SHADOW": 1.5, "NECROMANCY": 1.25, "LIGHT": 0.5, "DEMON": 0.5},
    "LIGHTNING": {"WATER": 1.5, "STEEL": 1.5, "AIR": 1.25, "LIGHTNING": 0.5, "NATURE": 0.5},
    "AIR": {"NATURE": 1.5, "LIGHTNING": 1.5, "ICE": 0.7, "STEEL": 0.7},
    "NECROMANCY": {"SHADOW": 1.5, "NATURE": 1.25, "LIGHT": 0.5, "NECROMANCY": 0.5},
    "ICE": {"NATURE": 1.5, "AIR": 1.5, "ELEMENTAL": 1.5, "FLAME": 0.5, "STEEL": 0.7},
    "ELEMENTAL": {"FLAME": 1.5, "WATER": 1.5, "NATURE": 1.25, "ELEMENTAL": 0.5},
    "TIME": {"STAR": 1.5, "ELEMENTAL": 1.5, "TIME": 0.5, "DEMON": 0.7},
}

_PIANO_LOUDNESS_CACHE = None


def _piano_loudness_buckets():
    global _PIANO_LOUDNESS_CACHE
    if _PIANO_LOUDNESS_CACHE is not None:
        return _PIANO_LOUDNESS_CACHE

    path = BASE_DIR / "Audio" / "piano_song.mp3"
    try:
        sound = pygame.mixer.Sound(str(path))
        raw = sound.get_buffer().raw
        samples = array("h")
        samples.frombytes(raw)
        channels = max(1, sound.get_num_channels())
        mixer_init = pygame.mixer.get_init()
        if not mixer_init:
            raise pygame.error("mixer is not initialized")
        rate = mixer_init[0]
        bucket_frames = max(1, rate // 10)
        buckets = []
        frame_count = len(samples) // channels
        for start in range(0, frame_count, bucket_frames):
            block = samples[start * channels:min(frame_count, start + bucket_frames) * channels]
            if not block:
                buckets.append(0.0)
                continue
            rms = math.sqrt(sum((sample * sample) for sample in block) / len(block))
            buckets.append(rms / 32768.0)
        peak = max(buckets, default=0.0)
        _PIANO_LOUDNESS_CACHE = [min(1.0, value / peak) if peak > 0 else 0.0 for value in buckets]
    except (pygame.error, AttributeError, TypeError, ValueError, OverflowError):
        _PIANO_LOUDNESS_CACHE = []
    return _PIANO_LOUDNESS_CACHE


def _piano_loudness_at(seconds):
    buckets = _piano_loudness_buckets()
    if not buckets:
        t = max(0.0, seconds)
        return 0.35 + 0.55 * (0.5 + 0.5 * math.sin(t * 3.1)) * (0.6 + 0.4 * math.sin(t * 7.7))
    index = max(0, min(len(buckets) - 1, int(seconds * 10)))
    return buckets[index]

MOVES = {
    # --- Starlight Wand (STAR) ---
    "star_bolt": {
        "name": "Star Bolt",
        "type": "STAR",
        "power": 38,
        "cost": 0,
        "sd_gain": 4,
        "speed": 1.12,
        "crit_half": 0.08,
        "good_half": 0.18,
        "ok_half": 0.32,
        "desc": "Steady beam. Restores +4 SD.",
    },
    "guard_pulse": {
        "name": "Guard Pulse",
        "type": "STAR",
        "power": 0,
        "cost": 8,
        "buff": "def",
        "speed": 1.06,
        "crit_half": 0.09,
        "good_half": 0.20,
        "ok_half": 0.34,
        "skillcheck": "hold",
        "desc": "Raises DEF. Nova heals +8!",
    },
    "astral_lance": {
        "name": "Astral Lance",
        "type": "STAR",
        "power": 64,
        "cost": 12,
        "speed": 1.32,
        "crit_half": 0.07,
        "good_half": 0.16,
        "ok_half": 0.29,
        "skillcheck": "rapid",
        "desc": "Piercing spear of gold light.",
    },
    "nova_burst": {
        "name": "Nova Burst",
        "type": "STAR",
        "power": 86,
        "cost": 20,
        "speed": 1.50,
        "crit_half": 0.06,
        "good_half": 0.14,
        "ok_half": 0.26,
        "desc": "Explosive starlight blast.",
    },
    "buckshot": {
        "name": "Buckshot",
        "type": "STEEL",
        "power": 72,
        "cost": 12,
        "speed": 1.48,
        "crit_half": 0.065,
        "good_half": 0.15,
        "ok_half": 0.27,
        "desc": "A close-range scatter blast.",
    },
    "steady_aim": {
        "name": "Steady Aim",
        "type": "STEEL",
        "power": 48,
        "cost": 6,
        "speed": 1.24,
        "crit_half": 0.075,
        "good_half": 0.17,
        "ok_half": 0.30,
        "skillcheck": "hold",
        "desc": "Hold for a focused shot.",
    },
    "flashbang": {
            "name": "THINK FAST, CHUCKLENUTS!",
            "type": "STEEL",
            "power": 28,
            "cost": 2,
            "speed": 1.24,
            "crit_half": 0.075,
            "good_half": 0.17,
            "ok_half": 0.30,
            "skillcheck": "rapid",
            "desc": "FLASHBANG!",
        },
    # --- Comet Blade (FLAME) ---
    "ember_cut": {
        "name": "Ember Cut",
        "type": "FLAME",
        "power": 42,
        "cost": 0,
        "sd_gain": 4,
        "speed": 1.18,
        "crit_half": 0.078,
        "good_half": 0.175,
        "ok_half": 0.31,
        "desc": "Quick slash. Restores +4 SD.",
    },
    "comet_slash": {
        "name": "Comet Slash",
        "type": "FLAME",
        "power": 66,
        "cost": 10,
        "speed": 1.38,
        "crit_half": 0.068,
        "good_half": 0.155,
        "ok_half": 0.28,
        "desc": "Fast blazing strike.",
    },
    "flare_guard": {
        "name": "Flare Stance",
        "type": "FLAME",
        "power": 0,
        "cost": 8,
        "buff": "atk",
        "speed": 1.10,
        "crit_half": 0.085,
        "good_half": 0.19,
        "ok_half": 0.33,
        "desc": "Raises ATK. Nova +DEF too!",
    },
    "meteor_cleave": {
        "name": "Meteor Cleave",
        "type": "FLAME",
        "power": 92,
        "cost": 22,
        "speed": 1.62,
        "crit_half": 0.056,
        "good_half": 0.13,
        "ok_half": 0.24,
        "desc": "Heavy falling-star cleave!",
    },
    # --- Tide Harp (WATER) ---
    "ripple_note": {
        "name": "Ripple Note",
        "type": "WATER",
        "power": 34,
        "cost": 0,
        "sd_gain": 6,
        "speed": 1.08,
        "crit_half": 0.085,
        "good_half": 0.19,
        "ok_half": 0.33,
        "desc": "Soft chord. Restores +6 SD.",
    },
    "focus_wave": {
        "name": "Focus Wave",
        "type": "WATER",
        "power": 76,
        "cost": 14,
        "speed": 1.54,
        "crit_half": 0.058,
        "good_half": 0.135,
        "ok_half": 0.25,
        "desc": "Heavy tide. Tight timing!",
    },
    "star_hymn": {
        "name": "Star Hymn",
        "type": "WATER",
        "power": 0,
        "cost": 12,
        "heal_self": 24,
        "speed": 1.05,
        "crit_half": 0.09,
        "good_half": 0.20,
        "ok_half": 0.35,
        "desc": "Heals 24 HP. Nova heals +10!",
    },
    "maelstrom": {
        "name": "Maelstrom",
        "type": "WATER",
        "power": 90,
        "cost": 20,
        "speed": 1.52,
        "crit_half": 0.06,
        "good_half": 0.14,
        "ok_half": 0.26,
        "desc": "Swirling astral vortex!",
    },
    # --- Eclipse Staff (SHADOW) ---
    "dusk_flick": {
        "name": "Dusk Flick",
        "type": "SHADOW",
        "power": 40,
        "cost": 0,
        "sd_gain": 5,
        "speed": 1.15,
        "crit_half": 0.08,
        "good_half": 0.18,
        "ok_half": 0.32,
        "desc": "Shadow spark. Restores +5 SD.",
    },
    "void_pin": {
        "name": "Void Pin",
        "type": "SHADOW",
        "power": 58,
        "cost": 10,
        "enemy_def_down": 1,
        "speed": 1.30,
        "crit_half": 0.072,
        "good_half": 0.16,
        "ok_half": 0.29,
        "desc": "Strikes and lowers foe DEF.",
    },
    "siphon_ray": {
        "name": "Siphon Ray",
        "type": "SHADOW",
        "power": 52,
        "cost": 12,
        "lifesteal": 0.4,
        "speed": 1.26,
        "crit_half": 0.074,
        "good_half": 0.165,
        "ok_half": 0.30,
        "desc": "Drains 40% damage as HP.",
    },
    "supernova_veil": {
        "name": "Eclipse Flare",
        "type": "SHADOW",
        "power": 98,
        "cost": 24,
        "speed": 1.66,
        "crit_half": 0.055,
        "good_half": 0.125,
        "ok_half": 0.23,
        "desc": "High-power eclipse surge!",
    },
}

WEAPONS = {
    "starlight_wand": {
        "name": "Starlight Wand",
        "type": "STAR",
        "atk_bonus": 0,
        "sd_regen": 0,
        "moves": ["star_bolt", "guard_pulse"],
        "desc": "Balanced wand. Unlocks STAR strikes.",
    },
    "comet_blade": {
        "name": "Comet Blade",
        "type": "FLAME",
        "atk_bonus": 3,
        "sd_regen": 0,
        "moves": ["ember_cut", "comet_slash", "flare_guard", "meteor_cleave"],
        "desc": "+3 ATK blade. Unlocks FLAME strikes.",
    },
    "tide_harp": {
        "name": "Tide Harp",
        "type": "WATER",
        "atk_bonus": 1,
        "sd_regen": 2,
        "moves": ["ripple_note", "focus_wave", "star_hymn", "maelstrom"],
        "desc": "+1 ATK, +2 SD/turn. WATER & healing.",
    },
    "eclipse_staff": {
        "name": "Eclipse Staff",
        "type": "SHADOW",
        "atk_bonus": 2,
        "sd_regen": 0,
        "moves": ["dusk_flick", "void_pin", "siphon_ray", "supernova_veil"],
        "desc": "+2 ATK staff. Hex & HP drain.",
    },
    "shotgun": {
        "name": "Shotgun",
        "type": "STEEL",
        "atk_bonus": 5,
        "sd_regen": 0,
        "moves": ["buckshot", "steady_aim", "flashbang"],
        "desc": "Dropped by the Flaming Piano. +5 ATK.",
    },
}

OUTFITS = {
    "traveler": {"name": "Traveler", "desc": "A well-worn traveling set for wherever the road leads.", "sprite_dir": "traveller"},
    "midnight": {"name": "Midnight", "desc": "Dark, polished attire woven with the quiet shimmer of night.", "sprite_dir": "midnight"},
    "ember": {"name": "Ember", "desc": "A fiery outfit carrying the glow and grit of a long-burning flame.", "sprite_dir": "ember"},
    "forest": {"name": "Forest", "desc": "Woodland garments patterned to blend into moss, leaves, and shadow.", "sprite_dir": "forest"},
    "crescendo": {"name": "Crescendo", "desc": "A performance outfit charged by music, flame, and a roaring final chord.", "sprite_dir": "crescendo"},
}

ITEMS = {
    "star_berry": {
        "name": "Star Berry",
        "heal": 35,
        "desc": "Restores 35 HP.",
    },
    "moon_tea": {
        "name": "Moon Tea",
        "heal": 65,
        "desc": "Restores 65 HP.",
    },
    "stardust_vial": {
        "name": "Stardust Vial",
        "sd_restore": 25,
        "desc": "Restores 25 Stardust.",
    },
    "comet_elixir": {
        "name": "Comet Elixir",
        "heal": 40,
        "sd_restore": 20,
        "desc": "Restores 40 HP & 20 Stardust.",
    },
    "power_mint": {
        "name": "Power Mint",
        "atk_boost": 1,
        "desc": "Raises ATK by 1 stage (in battle).",
    },
}

ENEMIES = {
    "flaming_piano": {
        "name": "Flaming Piano",
        "image": "Images/enemies/piano_enemy.png",
        "type": "PIANO",
        "level": 5,
        "max_hp": 150,
        "atk": 18,
        "def": 10,
        "spd": 9,
        "xp": 90,
        "flavor": "The <red>Flaming Piano<clear> strikes a violent chord!",
        "acts": [
            {
                "name": "LISTEN",
                "mercy": 55,
                "atk_delta": 0,
                "msg": "You listen to the roaring melody.\nThe piano's tempo falters!",
            },
            {
                "name": "LOUDER",
                "mercy": 0,
                "atk_delta": -1,
                "msg": "You shout over the music.\nThe piano loses its rhythm!",
            },
        ],
        "moves": [
            {
                "name": "Crescendo",
                "type": "PIANO",
                "power": 46,
                "mode": "song_loudness",
                "hits": 4,
                "speed": 1.05,
                "spacing": 0.05,
                "song": "piano_song.mp3",
                "spike_rise": 0.010,
                "duration": 12.0,
            },
        ],
    },
    "slime": {
        "name": "Slime",
        "image": "Images/enemies/slime.png",
        "type": "SHADOW",
        "level": 1,
        "max_hp": 68,
        "atk": 11,
        "def": 7,
        "spd": 8,
        "xp": 32,
        "flavor": "A <green>Slime<clear> hops in your path!",
        "acts": [
            {
                "name": "COMPLIMENT",
                "mercy": 50,
                "atk_delta": 0,
                "msg": "You praise its cosmic sheen.\nIt chimes with bright ripples!",
            },
            {
                "name": "GLARE",
                "mercy": 0,
                "atk_delta": -1,
                "msg": "You focus a sharp stare.\nSlime's ATK fell!",
            },
        ],
        "moves": [
            {
                "name": "Jelly Slam",
                "type": "SHADOW",
                "power": 38,
                "mode": "skillcheck",
                "hits": 2,
                "speed": 1.0,
                "spacing": 0.85,
            },
            {
                "name": "Star Shower",
                "type": "STAR",
                "power": 34,
                "mode": "dodge",
                "pattern": "rain",
                "duration": 3.2,
            },
        ],
    },
    "dust_golem": {
        "name": "Steel Spider",
        "image": "Images/enemies/steel_spider.png",
        "type": "STEEL",
        "level": 2,
        "max_hp": 92,
        "atk": 14,
        "def": 11,
        "spd": 6,
        "xp": 48,
        "flavor": "<red>Steel Spider<clear> crawls toward you.",
        "acts": [
            {
                "name": "PET",
                "mercy": 55,
                "atk_delta": 0,
                "msg": "You pet the spider. It chirps happily!",
            },
            {
                "name": "TAUNT",
                "mercy": 0,
                "def_delta": -1,
                "msg": "It skittles recklessly ahead.\nSteel Spider's DEF fell!",
            },
        ],
        "moves": [
            {
                "name": "Lunge",
                "type": "STEEL",
                "power": 42,
                "mode": "skillcheck",
                "hits": 3,
                "speed": 1.15,
                "spacing": 0.78,
            },
            {
                "name": "Venom Pulse",
                "type": "SHADOW",
                "power": 38,
                "mode": "dodge",
                "pattern": "cross",
                "duration": 3.4,
            },
        ],
    },
    "ember_wisp": {
        "name": "Ember Wisp",
        "image": "Images/enemies/ember_wisp.png",
        "type": "FLAME",
        "level": 2,
        "max_hp": 74,
        "atk": 13,
        "def": 8,
        "spd": 13,
        "xp": 44,
        "flavor": "Ember Wisp crackles with warm sparks.",
        "acts": [
            {
                "name": "HUM",
                "mercy": 50,
                "atk_delta": 0,
                "msg": "Your melody steadies its flame.\nIt orbits peacefully nearby.",
            },
            {
                "name": "FAN",
                "mercy": 0,
                "atk_delta": -1,
                "msg": "A cool breeze dims its flare.\nEmber Wisp's ATK fell!",
            },
        ],
        "moves": [
            {
                "name": "Spark Lash",
                "type": "FLAME",
                "power": 40,
                "mode": "skillcheck",
                "hits": 2,
                "speed": 1.28,
                "spacing": 0.72,
            },
            {
                "name": "Cinder Ring",
                "type": "FLAME",
                "power": 36,
                "mode": "dodge",
                "pattern": "aim",
                "duration": 3.3,
            },
        ],
    },
}

_font_cache = {}
_title_font_cache = {}
_sprite_cache = {}
_bg_cache = {}
_button_raw_cache = {}
_button_sprite_cache = {}


def clear_cache():
    _font_cache.clear()
    _title_font_cache.clear()
    _sprite_cache.clear()
    _bg_cache.clear()
    _button_raw_cache.clear()
    _button_sprite_cache.clear()


def _get_font(size):
    key = max(8, int(size))
    if key not in _font_cache:
        if FONT_PATH.exists():
            _font_cache[key] = pygame.font.Font(str(FONT_PATH), key)
        else:
            _font_cache[key] = pygame.font.SysFont(None, key + 4)
    return _font_cache[key]


def _get_title_font(size):
    key = max(12, int(size))
    if key not in _title_font_cache:
        if FONT_PATH_TITLE.exists():
            _title_font_cache[key] = pygame.font.Font(str(FONT_PATH_TITLE), key)
        else:
            _title_font_cache[key] = _get_font(max(12, key - 6))
    return _title_font_cache[key]


def _get_backdrop(size):
    """Caches a solid black backdrop with a faint monochrome horizon arc."""
    if size in _bg_cache:
        return _bg_cache[size]
    w, h = size
    surf = pygame.Surface(size)
    surf.fill((0, 0, 0))

    arc_rect = pygame.Rect(-round(w * 0.18), round(h * 0.46), round(w * 1.36), round(h * 0.42))
    pygame.draw.arc(surf, (64, 64, 64), arc_rect, 0.2, math.pi - 0.2, 2)

    _bg_cache[size] = surf
    return surf


def make_default_player_stats():
    starter_weapon = "starlight_wand"
    return {
        "name": "Stella",
        "type": "STAR",
        "level": 1,
        "hp": 60,
        "max_hp": 60,
        "stardust": 40,
        "max_stardust": 40,
        "atk": 14,
        "def": 10,
        "spd": 12,
        "xp": 0,
        "next_xp": 40,
        "equipped_weapon": starter_weapon,
        "weapons": [starter_weapon],
        "outfits": ["traveler", "midnight", "ember", "forest"],
        "equipped_outfit": "traveler",
        "moves": [{"id": mid} for mid in WEAPONS[starter_weapon]["moves"]],
        "items": {
            "star_berry": 0,
            "moon_tea": 0,
            "stardust_vial": 0,
            "comet_elixir": 0,
            "power_mint": 0,
        },
    }


def normalize_player_stats(raw):
    """Safely merges saved player_stats with defaults for older save files."""
    base = make_default_player_stats()
    if not isinstance(raw, dict):
        return base
    for key in (
        "name", "type", "level", "hp", "max_hp",
        "stardust", "max_stardust", "atk", "def", "spd", "xp", "next_xp",
    ):
        if key in raw:
            base[key] = raw[key]

    base["max_hp"] = max(1, int(base["max_hp"]))
    base["hp"] = max(1, min(int(base["hp"]), base["max_hp"]))
    base["max_stardust"] = max(1, int(base["max_stardust"]))
    base["stardust"] = max(0, min(int(base["stardust"]), base["max_stardust"]))

    if isinstance(raw.get("weapons"), list):
        owned = []
        for wid in raw["weapons"]:
            if wid in WEAPONS and wid not in owned:
                owned.append(wid)
        if owned:
            base["weapons"] = owned

    if isinstance(raw.get("outfits"), list):
        owned_outfits = []
        for oid in raw["outfits"]:
            if oid in OUTFITS and oid not in owned_outfits:
                owned_outfits.append(oid)
        if owned_outfits:
            base["outfits"] = owned_outfits

    outfit = raw.get("equipped_outfit")
    if isinstance(outfit, str) and outfit in base["outfits"]:
        base["equipped_outfit"] = outfit
    else:
        base["equipped_outfit"] = base["outfits"][0]

    eq = raw.get("equipped_weapon")
    if isinstance(eq, str) and eq in base["weapons"]:
        base["equipped_weapon"] = eq
    else:
        base["equipped_weapon"] = base["weapons"][0]

    # Single source of truth: unlocked attacks always come from the equipped weapon.
    base["moves"] = [{"id": mid} for mid in WEAPONS[base["equipped_weapon"]]["moves"]]

    if isinstance(raw.get("items"), dict):
        base["items"] = {
            k: max(0, int(v)) for k, v in raw["items"].items() if k in ITEMS and int(v) > 0
        }
    return base


def _ensure_player_stats(data):
    if "player_stats" not in data or not isinstance(data["player_stats"], dict):
        data["player_stats"] = make_default_player_stats()
    else:
        data["player_stats"] = normalize_player_stats(data["player_stats"])
    return data["player_stats"]


def get_equipped_weapon(player_stats):
    wid = player_stats.get("equipped_weapon")
    if wid not in WEAPONS:
        owned = player_stats.get("weapons") or []
        wid = next((w for w in owned if w in WEAPONS), "starlight_wand")
    return wid, WEAPONS[wid]


def get_unlocked_moves(player_stats):
    _, weapon = get_equipped_weapon(player_stats)
    return [mid for mid in weapon["moves"] if mid in MOVES]


def add_item(data, item_id, qty=1):
    if item_id not in ITEMS or int(qty) <= 0:
        return False
    p = _ensure_player_stats(data)
    p["items"][item_id] = p["items"].get(item_id, 0) + int(qty)
    return True


def add_weapon(data, weapon_id, auto_equip=False):
    if weapon_id not in WEAPONS:
        return False, "Unknown weapon."
    p = _ensure_player_stats(data)
    added = False
    if weapon_id not in p["weapons"]:
        p["weapons"].append(weapon_id)
        added = True
    if auto_equip:
        equip_weapon(data, weapon_id)
    wname = WEAPONS[weapon_id]["name"]
    if added:
        return True, f"Obtained {wname}!"
    return False, f"Already own {wname}."


def equip_weapon(data, weapon_id):
    """Equips exactly one owned weapon and swaps unlocked attacks to match it."""
    # Prevent changing weapons while a battle is active.
    if data.get("battle") is not None or data.get("state") == "battle":
        return False, "You can only change weapons outside of battle."
    p = _ensure_player_stats(data)
    if weapon_id not in WEAPONS:
        return False, "Unknown weapon."
    if weapon_id not in p["weapons"]:
        return False, "You don't own that weapon."
    p["equipped_weapon"] = weapon_id
    p["moves"] = [{"id": mid} for mid in WEAPONS[weapon_id]["moves"]]
    w = WEAPONS[weapon_id]
    move_names = ", ".join(MOVES[mid]["name"] for mid in w["moves"] if mid in MOVES)
    return True, f"Equipped <gold>{w['name']}<clear>!\nUnlocked: {move_names}"


def equip_outfit(data, outfit_id):
    p = _ensure_player_stats(data)
    if outfit_id not in OUTFITS:
        return False, "Unknown outfit."
    if outfit_id not in p["outfits"]:
        return False, "You don't own that outfit."
    p["equipped_outfit"] = outfit_id
    return True, f"Equipped {OUTFITS[outfit_id]['name']}."


def restore_stardust(data, amount):
    p = _ensure_player_stats(data)
    gained = max(0, min(int(amount), p["max_stardust"] - p["stardust"]))
    p["stardust"] += gained
    return gained

def use_item(data, item_id):
    """Uses one consumable item outside battle. Returns (ok, message)."""
    if item_id not in ITEMS:
        return False, "Unknown item."
    p = _ensure_player_stats(data)
    qty = p["items"].get(item_id, 0)
    if qty <= 0:
        return False, "You don't have any left."

    item = ITEMS[item_id]
    heal_amt = int(item.get("heal", 0))
    sd_amt = int(item.get("sd_restore", 0))

    if item.get("atk_boost") and heal_amt <= 0 and sd_amt <= 0:
        return False, f"{item['name']} can only be used in battle."

    hp_room = p["max_hp"] - p["hp"]
    sd_room = p["max_stardust"] - p["stardust"]
    if (heal_amt > 0 and hp_room <= 0) and (sd_amt > 0 and sd_room <= 0):
        return False, "HP and Stardust are already full!"
    if heal_amt > 0 and sd_amt <= 0 and hp_room <= 0:
        return False, "HP is already full!"
    if sd_amt > 0 and heal_amt <= 0 and sd_room <= 0:
        return False, "Stardust is already full!"

    parts = []
    if heal_amt > 0 and hp_room > 0:
        gained_hp = min(heal_amt, hp_room)
        p["hp"] += gained_hp
        parts.append(f"+{gained_hp} HP")
    if sd_amt > 0 and sd_room > 0:
        gained_sd = min(sd_amt, sd_room)
        p["stardust"] += gained_sd
        parts.append(f"+{gained_sd} SD")

    remaining = qty - 1
    if remaining <= 0:
        p["items"].pop(item_id, None)
    else:
        p["items"][item_id] = remaining

    effect = " & ".join(parts) if parts else "Used"
    return True, f"Used {item['name']}! ({effect})"

def _stage_mult(stage):
    stage = max(-3, min(3, int(stage)))
    return (2.0 + stage) / 2.0 if stage >= 0 else 2.0 / (2.0 - stage)


def _type_effectiveness(atk_type, def_type):
    return TYPE_CHART.get(atk_type, {}).get(def_type, 1.0)


def _calc_damage(atk_lv, power, atk_stat, atk_stage, def_stat, def_stage, type_mult, skill_mult):
    eff_atk = atk_stat * _stage_mult(atk_stage)
    eff_def = max(1.0, def_stat * _stage_mult(def_stage))
    base = (((2.0 * atk_lv) / 5.0 + 2.0) * power * (eff_atk / eff_def)) / 18.0 + 2.0
    dmg = base * type_mult * skill_mult * random.uniform(0.92, 1.08)
    return max(1, round(dmg))


def _make_stars(count=46):
    palette = ((255, 255, 255), (210, 210, 210), (150, 150, 150), (100, 100, 100))
    return [
        {
            "x": random.random(),
            "y": random.random() * 0.78,
            "r": random.choice((1, 1, 2, 2, 3)),
            "speed": random.uniform(0.004, 0.014),
            "phase": random.uniform(0.0, math.tau),
            "color": random.choice(palette),
        }
        for _ in range(count)
    ]


def _spawn_burst(b, x_px, y_px, color, count=14, speed=140.0):
    for _ in range(count):
        ang = random.uniform(0.0, math.tau)
        spd = random.uniform(speed * 0.35, speed)
        b["particles"].append(
            {
                "x": float(x_px),
                "y": float(y_px),
                "vx": math.cos(ang) * spd,
                "vy": math.sin(ang) * spd,
                "r": random.uniform(2.0, 4.8),
                "color": color,
                "t": 0.0,
                "dur": random.uniform(0.32, 0.68),
            }
        )


def _draw_star_4(screen, cx, cy, outer_r, inner_r, angle=0.0, color=STAR_GOLD, outline=None):
    pts = []
    for i in range(8):
        r = outer_r if i % 2 == 0 else inner_r
        ang = angle + i * (math.pi / 4.0)
        pts.append((cx + math.cos(ang) * r, cy + math.sin(ang) * r))
    pygame.draw.polygon(screen, color, pts)
    if outline is not None:
        pygame.draw.polygon(screen, outline, pts, width=1)


def _draw_glass_panel(
    screen,
    rect,
    border_color=PANEL_BORDER,
    fill_rgba=PANEL_FILL,
    radius=0,
    accent=None,
    border_width=4,
):
    if len(fill_rgba) >= 4 and fill_rgba[3] < 255:
        surf = pygame.Surface(rect.size, pygame.SRCALPHA)
        local = pygame.Rect(0, 0, rect.width, rect.height)
        pygame.draw.rect(surf, fill_rgba, local, border_radius=radius)
        screen.blit(surf, rect.topleft)
    else:
        pygame.draw.rect(screen, fill_rgba[:3], rect, border_radius=radius)

    pygame.draw.rect(screen, border_color, rect, width=border_width, border_radius=radius)
    if accent is not None:
        pad = 9
        for px, py in (
            (rect.left + pad, rect.top + pad),
            (rect.right - pad, rect.top + pad),
            (rect.left + pad, rect.bottom - pad),
            (rect.right - pad, rect.bottom - pad),
        ):
            _draw_star_4(screen, px, py, 4.0, 1.5, angle=0.0, color=accent)


def _draw_segmented_bar(screen, rect, ratio, disp_ratio, fg_color, bg_color=(28, 28, 28), segments=0):
    ratio = max(0.0, min(1.0, float(ratio)))
    disp_ratio = max(ratio, min(1.0, float(disp_ratio)))
    pygame.draw.rect(screen, bg_color, rect, border_radius=0)
    if disp_ratio > ratio + 0.004:
        chip_w = round(rect.width * disp_ratio)
        pygame.draw.rect(screen, CHIP_CREAM, (rect.x, rect.y, chip_w, rect.height), border_radius=0)
    fill_w = round(rect.width * ratio)
    if fill_w > 0:
        pygame.draw.rect(screen, fg_color, (rect.x, rect.y, fill_w, rect.height), border_radius=0)
    if segments > 1 and rect.width >= segments * 10:
        for i in range(1, segments):
            sx = rect.x + round(rect.width * (i / segments))
            pygame.draw.line(screen, (0, 0, 0), (sx, rect.y + 1), (sx, rect.bottom - 2), 1)
    pygame.draw.rect(screen, WHITE, rect, width=2, border_radius=0)


def _draw_cmd_icon(screen, kind, cx, cy, size, color):
    r = max(5, int(size))
    if kind == "strike":
        pygame.draw.line(screen, color, (cx - r + 1, cy + r - 1), (cx + r - 1, cy - r + 1), 3)
        pygame.draw.line(screen, color, (cx - r + 2, cy + 1), (cx + 1, cy + r - 2), 2)
        _draw_star_4(screen, cx + r - 3, cy - r + 3, r * 0.45, r * 0.16, 0.2, color)
    elif kind == "tune":
        pygame.draw.circle(screen, color, (cx, cy), max(2, r // 3))
        arc_r1 = max(5, round(r * 0.68))
        arc_r2 = max(7, r)
        pygame.draw.arc(screen, color, (cx - arc_r1, cy - arc_r1, arc_r1 * 2, arc_r1 * 2), -0.9, 0.9, 2)
        pygame.draw.arc(screen, color, (cx - arc_r2, cy - arc_r2, arc_r2 * 2, arc_r2 * 2), math.pi - 0.9, math.pi + 0.9, 2)
    elif kind == "pack":
        body = pygame.Rect(cx - r + 2, cy - r // 3, (r - 2) * 2, round(r * 1.15))
        pygame.draw.rect(screen, color, body, width=2, border_radius=0)
        pygame.draw.rect(screen, color, (cx - r // 2 + 1, cy - r + 2, r - 2, r // 2), border_radius=0)
        _draw_star_4(screen, cx, body.centery + 1, max(3, r * 0.34), r * 0.14, 0.0, color)
    else:
        pts = [(cx - r + 2, cy - r + 3), (cx + r - 1, cy), (cx - r + 2, cy + r - 3), (cx - r // 3, cy)]
        pygame.draw.polygon(screen, color, pts)
        pygame.draw.line(screen, color, (cx - r - 2, cy - 3), (cx - r // 2, cy - 3), 2)
        pygame.draw.line(screen, color, (cx - r - 2, cy + 3), (cx - r // 2, cy + 3), 2)


def _make_placeholder_enemy(enemy_id):
    surf = pygame.Surface((112, 112), pygame.SRCALPHA)
    if enemy_id == "slime":
        pygame.draw.ellipse(surf, (0, 0, 0), (12, 34, 88, 70))
        pygame.draw.ellipse(surf, WHITE, (12, 34, 88, 70), width=3)
        pygame.draw.arc(surf, (190, 190, 190), (24, 42, 46, 26), 1.9, 3.1, 2)
        pygame.draw.rect(surf, WHITE, (34, 64, 10, 14))
        pygame.draw.rect(surf, WHITE, (68, 64, 10, 14))
        pygame.draw.rect(surf, (0, 0, 0), (37, 68, 5, 8))
        pygame.draw.rect(surf, (0, 0, 0), (71, 68, 5, 8))
        _draw_star_4(surf, 28, 28, 7, 2.5, 0.2, WHITE)
        _draw_star_4(surf, 86, 22, 8, 3, 0.0, WHITE)
    elif enemy_id == "dust_golem":
        for rect in (
            (8, 40, 20, 44),
            (84, 40, 20, 44),
            (30, 84, 20, 22),
            (62, 84, 20, 22),
            (24, 24, 64, 64),
            (30, 20, 48, 14),
        ):
            pygame.draw.rect(surf, (0, 0, 0), rect)
            pygame.draw.rect(surf, WHITE, rect, width=3)
        pygame.draw.circle(surf, WHITE, (44, 52), 7)
        pygame.draw.circle(surf, WHITE, (68, 52), 7)
        pygame.draw.circle(surf, (0, 0, 0), (44, 52), 3)
        pygame.draw.circle(surf, (0, 0, 0), (68, 52), 3)
    else:
        outer = [(56, 8), (90, 56), (78, 96), (56, 104), (34, 96), (22, 56)]
        mid = [(56, 22), (80, 58), (68, 90), (44, 90), (32, 58)]
        core = [(56, 42), (70, 66), (56, 86), (42, 66)]
        pygame.draw.polygon(surf, (0, 0, 0), outer)
        pygame.draw.polygon(surf, WHITE, outer, width=3)
        pygame.draw.polygon(surf, (190, 190, 190), mid, width=2)
        pygame.draw.polygon(surf, WHITE, core)
        pygame.draw.rect(surf, (0, 0, 0), (42, 60, 8, 12))
        pygame.draw.rect(surf, (0, 0, 0), (62, 60, 8, 12))
    return surf


def _get_enemy_sprite(enemy_id, image_rel, target_h):
    key = (enemy_id, image_rel, int(target_h))
    if key in _sprite_cache:
        return _sprite_cache[key]

    base = None
    if image_rel:
        path = BASE_DIR / image_rel
        if path.exists():
            try:
                raw = pygame.image.load(str(path))
                if pygame.display.get_surface() is not None:
                    raw = raw.convert_alpha()
                base = raw
            except (pygame.error, OSError) as err:
                print(f"[Warning] Could not load enemy sprite {path}: {err}")

    if base is None:
        base = _make_placeholder_enemy(enemy_id)

    rw, rh = max(1, base.get_width()), max(1, base.get_height())
    scale = target_h / rh
    scaled = pygame.transform.scale(base, (max(1, round(rw * scale)), max(1, round(rh * scale))))
    _sprite_cache[key] = scaled
    return scaled


def _load_button_raw(filename):
    if filename in _button_raw_cache:
        return _button_raw_cache[filename]
    path = BUTTON_SPRITE_DIR / filename
    surf = None
    if path.exists():
        try:
            raw = pygame.image.load(str(path))
            if pygame.display.get_surface() is not None:
                raw = raw.convert_alpha()
            surf = raw
        except (pygame.error, OSError) as err:
            print(f"[Warning] Could not load button sprite {path}: {err}")
    _button_raw_cache[filename] = surf
    return surf


def _get_button_sprite(kind, active, target_size):
    """Returns (surface, has_active_art) or (None, False) if missing."""
    tw, th = max(1, int(target_size[0])), max(1, int(target_size[1]))
    key = (kind, bool(active), tw, th)
    if key in _button_sprite_cache:
        return _button_sprite_cache[key]

    has_active_art = False
    raw = _load_button_raw(f"{kind}_active.png") if active else None
    if raw is not None:
        has_active_art = True
    else:
        raw = _load_button_raw(f"{kind}.png")

    if raw is None:
        result = (None, False)
    else:
        rw, rh = max(1, raw.get_width()), max(1, raw.get_height())
        scale = min(tw / rw, th / rh)
        new_size = (max(1, round(rw * scale)), max(1, round(rh * scale)))
        scaled = raw if raw.get_size() == new_size else pygame.transform.scale(raw, new_size)
        result = (scaled, has_active_art)

    _button_sprite_cache[key] = result
    return result


def _visible_msg_len(text):
    return sum(1 for ch, _ in parse_rich_text(str(text)) if ch != "\n")


def _fit_text(text, font, max_w):
    text = str(text)
    if max_w <= 0 or font.size(text)[0] <= max_w:
        return text
    out = text
    while out and font.size(out + "..")[0] > max_w:
        out = out[:-1]
    return (out + "..") if out else text[:1]


def _queue_message(b, text, next_phase, after_fn=None):
    b["msg"] = str(text)
    b["msg_revealed"] = 0.0
    b["next_phase"] = next_phase
    b["after_msg_fn"] = after_fn
    b["phase"] = "message"


def _add_float_text(b, text, x_rel, y_rel, color=WHITE, big=False):
    b["floats"].append(
        {
            "text": str(text),
            "x_rel": x_rel,
            "y_rel": y_rel,
            "color": color,
            "big": big,
            "t": 0.0,
            "dur": 1.05,
        }
    )


def _compute_layout(screen):
    sw, sh = screen.get_size()
    compact = sh < 620 or sw < 700
    pad_x = 14 if compact else 32
    max_w = min(980, sw - pad_x * 2)
    left_x = (sw - max_w) // 2

    if compact:
        deck_h = 92
        deck_rect = pygame.Rect(left_x, sh - deck_h - 12, max_w, deck_h)
        gap_x, gap_y = 8, 8
        cw = (max_w - gap_x) // 2
        ch = (deck_h - gap_y) // 2
        cmd_rects = [
            pygame.Rect(left_x + (i % 2) * (cw + gap_x), deck_rect.top + (i // 2) * (ch + gap_y), cw, ch)
            for i in range(4)
        ]

        hero_h = 46
        hero_rect = pygame.Rect(left_x, deck_rect.top - hero_h - 8, max_w, hero_h)

        main_h = max(124, min(168, round(sh * 0.30)))
        main_rect = pygame.Rect(left_x, hero_rect.top - main_h - 10, max_w, main_h)

        enemy_area_top = 12
        enemy_stage_bottom = main_rect.top - 10
        enemy_card_rect = pygame.Rect(left_x, enemy_area_top, min(260, max_w), 58)
        enemy_cx = sw // 2
        sprite_h = max(62, min(116, round((enemy_stage_bottom - enemy_card_rect.bottom - 10) * 0.78)))
    else:
        console_h = max(188, min(226, round(sh * 0.30)))
        console_y = sh - console_h - 24
        gap = 18
        hero_w = min(250, max(205, round(max_w * 0.27)))
        deck_w = min(312, max(258, round(max_w * 0.33)))
        hero_rect = pygame.Rect(left_x, console_y, hero_w, console_h)
        deck_rect = pygame.Rect(left_x + max_w - deck_w, console_y, deck_w, console_h)
        main_rect = pygame.Rect(hero_rect.right + gap, console_y, deck_rect.left - hero_rect.right - gap * 2, console_h)

        cg = 12
        cw = (deck_w - cg) // 2
        ch = (console_h - cg) // 2
        cmd_rects = [
            pygame.Rect(deck_rect.left + (i % 2) * (cw + cg), deck_rect.top + (i // 2) * (ch + cg), cw, ch)
            for i in range(4)
        ]

        enemy_area_top = 24
        enemy_stage_bottom = console_y - 24
        enemy_cx = sw // 2
        card_w = min(318, round(max_w * 0.36))
        enemy_card_rect = pygame.Rect(left_x + 12, enemy_area_top + 14, card_w, 82)
        sprite_h = max(92, min(168, round((enemy_stage_bottom - enemy_area_top) * 0.56)))

    pedestal_cy = enemy_stage_bottom - (18 if compact else 32)
    return {
        "compact": compact,
        "hero_rect": hero_rect,
        "main_rect": main_rect,
        "deck_rect": deck_rect,
        "cmd_rects": cmd_rects,
        "enemy_card_rect": enemy_card_rect,
        "enemy_cx": enemy_cx,
        "pedestal_cy": pedestal_cy,
        "sprite_h": sprite_h,
        "font_main": _get_font(11 if compact else 14),
        "font_small": _get_font(9 if compact else 11),
        "font_cmd": _get_font(11 if compact else 13),
        "font_stamp": _get_title_font(26 if compact else 36),
        "font_float": _get_title_font(22 if compact else 30),
    }


def _paginate_slice(items, idx, page_size):
    total = len(items)
    if total == 0:
        return 0, 1, 0, []
    idx = max(0, min(idx, total - 1))
    page_size = max(1, page_size)
    page = idx // page_size
    total_pages = (total + page_size - 1) // page_size
    start = page * page_size
    end = min(total, start + page_size)
    return page, total_pages, start, items[start:end]


def start_battle(data, enemy_id="slime", on_end=None, return_state=None):
    """Starts a Stardust battle against an enemy in ENEMIES."""
    if enemy_id not in ENEMIES:
        print(f"[Warning] Unknown enemy '{enemy_id}', using 'slime'.")
        enemy_id = "slime"

    p = _ensure_player_stats(data)
    template = ENEMIES[enemy_id]
    enemy = {
        "id": enemy_id,
        "name": template["name"],
        "image": template.get("image"),
        "type": template["type"],
        "level": int(template["level"]),
        "hp": int(template["max_hp"]),
        "hp_disp": float(template["max_hp"]),
        "max_hp": int(template["max_hp"]),
        "atk": int(template["atk"]),
        "def": int(template["def"]),
        "spd": int(template["spd"]),
        "xp": int(template["xp"]),
        "flavor": template["flavor"],
        "acts": copy.deepcopy(template["acts"]),
        "moves": copy.deepcopy(template["moves"]),
        "mercy": 0,
        "atk_stage": 0,
        "def_stage": 0,
    }

    if return_state is None:
        cur = data.get("state", "explore")
        return_state = "explore" if cur in ("battle", "fighting", "pause") else cur

    b = {
        "enemy": enemy,
        "player_hp_disp": float(p["hp"]),
        "player_sd_disp": float(p["stardust"]),
        "player_atk_stage": 0,
        "player_def_stage": 0,
        "phase": "message",
        "menu_idx": 0,
        "sub_idx": 0,
        "msg": "",
        "msg_revealed": 0.0,
        "next_phase": "menu",
        "after_msg_fn": None,
        "anim_time": 0.0,
        "enemy_flash": 0.0,
        "enemy_shake": 0.0,
        "player_shake": 0.0,
        "input_lock": 0.16,
        "stars": _make_stars(48),
        "particles": [],
        "shockwaves": [],
        "floats": [],
        "atk_sc": None,
        "def_sc": None,
        "dodge": None,
        "return_state": return_state,
        "on_end": on_end,
        "active_enemy_move": None,
    }
    _queue_message(b, f"A wild <yellow>{enemy['name']}<clear> enters the starlight!", "menu")
    data["battle"] = b
    data["state"] = "battle"
    return True


def _finish_battle(data, b, outcome):
    data["battle"] = None
    data["state"] = b.get("return_state", "explore")
    on_end = b.get("on_end")
    if callable(on_end):
        on_end(data, outcome)


def _begin_player_turn(data, b):
    """Returns control to the player command deck and triggers passive SD regen."""
    p = data["player_stats"]
    _, weapon = get_equipped_weapon(p)
    regen = int(weapon.get("sd_regen", 0))
    if regen > 0:
        gained = restore_stardust(data, regen)
        if gained > 0:
            _add_float_text(b, f"+{gained} SD", -0.22, 0.22, ASTRAL_CYAN)
    b["phase"] = "menu"


def _handle_victory(data, b, spared=False):
    p = data["player_stats"]
    e = b["enemy"]
    xp_gain = e["xp"] if not spared else max(12, round(e["xp"] * 0.75))
    p["xp"] += xp_gain

    lines = [
        f"<aqua>{e['name']}<clear> chimes peacefully and drifts away!" if spared else f"<gold>{e['name']}<clear> faded into stardust!",
        f"Earned {xp_gain} XP.",
    ]
    leveled = False
    while p["xp"] >= p["next_xp"]:
        p["xp"] -= p["next_xp"]
        p["level"] += 1
        p["next_xp"] = round(p["next_xp"] * 1.45)
        p["max_hp"] += 10
        p["hp"] = min(p["max_hp"], p["hp"] + 15)
        p["max_stardust"] += 8
        p["stardust"] = min(p["max_stardust"], p["stardust"] + 15)
        p["atk"] += 3
        p["def"] += 2
        p["spd"] += 2
        leveled = True
    if leveled:
        lines.append(f"<wave><gold>LEVEL UP!<clear> Now LV {p['level']}!")

    if e["id"] == "flaming_piano" and not spared:
        if "shotgun" not in p["weapons"]:
            p["weapons"].append("shotgun")
        if "crescendo" not in p["outfits"]:
            p["outfits"].append("crescendo")
        lines.append("<gold>The Flaming Piano dropped a Shotgun and the Crescendo outfit!<clear>")
        data["flaming_piano_defeated"] = True

    _queue_message(
        b,
        "\n".join(lines),
        "end",
        after_fn=lambda: _finish_battle(data, b, "spare" if spared else "win"),
    )


def _handle_defeat(data, b):
    p = data["player_stats"]

    def _restore_and_exit():
        p["hp"] = p["max_hp"]
        p["stardust"] = p["max_stardust"]
        _finish_battle(data, b, "lose")

    _queue_message(
        b,
        "Your starlight <shake><red>flickers out<clear>...\nTake a breather and try again.",
        "end",
        after_fn=_restore_and_exit,
    )


def _start_attack_skillcheck(data, b, move_id):
    p = data["player_stats"]
    move = MOVES[move_id]
    skillcheck_type = move.get("skillcheck", "line")
    if skillcheck_type not in ("line", "rapid", "hold", "sequence", "rhythm"):
        skillcheck_type = "line"
    cost = int(move.get("cost", 0))
    p["stardust"] = max(0, p["stardust"] - cost)
    b["atk_sc"] = {
        "move_id": move_id,
        "move": move,
        "progress": 0.0,
        "skillcheck_type": skillcheck_type,
        "rapid_hits": 0,
        "rapid_required": int(move.get("rapid_hits", 6)),
        "rapid_timer": 0.0,
        "hold_charge": 0.0,
        "hold_required": float(move.get("hold_required", 0.28)),
        "sequence_keys": move.get("sequence_keys", ["UP", "LEFT", "DOWN", "RIGHT"]),
        "sequence_index": 0,
        "sequence_timer": 0.0,
        "rhythm_hits": 0,
        "rhythm_required": int(move.get("rhythm_hits", 4)),
        "rhythm_timer": 0.0,
        "rhythm_interval": float(move.get("rhythm_interval", 0.58)),
        "speed": float(move["speed"]),
        "intro": 0.22,
        "stopped": False,
        "is_crit": False,
        "result_timer": 0.0,
        "grade": "",
        "mult": 1.0,
        "grade_color": WHITE,
    }
    b["phase"] = "attack_skillcheck"


def _resolve_attack_skillcheck(screen, data, b):
    p = data["player_stats"]
    e = b["enemy"]
    sc = b["atk_sc"]
    move = sc["move"]
    layout = _compute_layout(screen)
    _, weapon = get_equipped_weapon(p)
    attack_announcement = f"{p['name']} used {move['name']}!"

    # Utility / healing moves (power == 0)
    if move["power"] == 0:
        if move.get("heal_self"):
            amount = int(move["heal_self"]) + (10 if sc["is_crit"] else 0)
            healed = min(amount, p["max_hp"] - p["hp"])
            p["hp"] += healed
            _add_float_text(b, f"+{healed}", -0.22, 0.28, MINT_GREEN, big=True)
            _spawn_burst(b, layout["hero_rect"].centerx, layout["hero_rect"].centery, MINT_GREEN, 16)
            tag = "<gold>Nova " if sc["is_crit"] else ""
            end = "!<clear>" if sc["is_crit"] else ""
            msg = f"{tag}{move['name']}{end}\nRecovered <green>{healed} HP<clear>!"
        elif move.get("buff") == "atk":
            b["player_atk_stage"] = min(3, b["player_atk_stage"] + 1)
            if sc["is_crit"]:
                b["player_def_stage"] = min(3, b["player_def_stage"] + 1)
                _spawn_burst(b, layout["hero_rect"].centerx, layout["hero_rect"].centery, STAR_AMBER, 16)
                msg = f"<gold>Nova {move['name']}!<clear>\nBoth ATK and DEF rose!"
            else:
                msg = f"{move['name']} flares around you!\nYour ATK rose."
        else:
            b["player_def_stage"] = min(3, b["player_def_stage"] + 1)
            if sc["is_crit"]:
                heal = min(8, p["max_hp"] - p["hp"])
                p["hp"] += heal
                _add_float_text(b, f"+{heal}", -0.22, 0.28, MINT_GREEN, big=True)
                _spawn_burst(b, layout["hero_rect"].centerx, layout["hero_rect"].centery, MINT_GREEN, 16)
                msg = f"<gold>Nova {move['name']}!<clear>\nDEF rose and recovered <green>{heal} HP<clear>!"
            else:
                msg = f"{move['name']} radiates around you!\nYour DEF rose."
        _queue_message(b, f"{attack_announcement}\n{msg}", "enemy_turn_start")
        return

    # Offensive strikes (includes equipped weapon ATK bonus)
    eff_atk = p["atk"] + int(weapon.get("atk_bonus", 0))
    type_mult = _type_effectiveness(move["type"], e["type"])
    dmg = _calc_damage(
        p["level"],
        move["power"],
        eff_atk,
        b["player_atk_stage"],
        e["def"],
        e["def_stage"],
        type_mult,
        sc["mult"],
    )
    e["hp"] = max(0, e["hp"] - dmg)
    b["enemy_flash"] = 0.28
    b["enemy_shake"] = 0.36 if sc["is_crit"] else 0.22
    color = STAR_GOLD if sc["is_crit"] else WHITE
    _add_float_text(b, f"-{dmg}", 0.0, -0.02, color, big=sc["is_crit"])
    _spawn_burst(
        b,
        layout["enemy_cx"],
        layout["pedestal_cy"] - layout["sprite_h"] // 2,
        STAR_GOLD if sc["is_crit"] else _type_color(move["type"], b["anim_time"]),
        22 if sc["is_crit"] else 12,
        190.0 if sc["is_crit"] else 130.0,
    )

    parts = [f"{move['name']} - {sc['grade']} (-{dmg} HP)"]
    if type_mult > 1.05:
        parts.append("<aqua>Super effective<clear> against " + e["type"] + "!")
    elif type_mult < 0.95:
        parts.append("Partially resisted by " + e["type"] + ".")

    # Basic strikes restore Stardust (+3 bonus on NOVA!)
    base_sd = int(move.get("sd_gain", 0))
    if base_sd > 0:
        gain = min(base_sd + (3 if sc["is_crit"] else 0), p["max_stardust"] - p["stardust"])
        if gain > 0:
            p["stardust"] += gain
            _add_float_text(b, f"+{gain} SD", -0.22, 0.22, ASTRAL_CYAN)
            parts.append(f"Gathered <aqua>+{gain} Stardust<clear>.")

    if move.get("enemy_def_down") and e["hp"] > 0:
        e["def_stage"] = max(-3, e["def_stage"] - int(move["enemy_def_down"]))
        parts.append(f"{e['name']}'s DEF fell!")

    if move.get("lifesteal"):
        steal = min(max(1, round(dmg * float(move["lifesteal"]))), p["max_hp"] - p["hp"])
        if steal > 0:
            p["hp"] += steal
            _add_float_text(b, f"+{steal}", -0.22, 0.30, MINT_GREEN)
            parts.append(f"Drained <green>+{steal} HP<clear>!")

    if e["hp"] <= 0:
        _queue_message(b, f"{attack_announcement}\n" + "\n".join(parts), "victory", after_fn=lambda: _handle_victory(data, b, False))
    else:
        _queue_message(b, f"{attack_announcement}\n" + "\n".join(parts), "enemy_turn_start")


def _start_enemy_turn(data, b):
    e = b["enemy"]
    move = random.choice(e["moves"])
    b["active_enemy_move"] = move
    if move["mode"] == "song_loudness":
        hint = "Time deflections to the song's loudness!"
    else:
        hint = "Tap SPACE as shards hit the ring!" if move["mode"] == "skillcheck" else "Guide your star through the radar!"
    _queue_message(b, f"{e['name']} uses {move['name']}!\n{hint}", "enemy_action")


def _launch_enemy_action(b):
    move = b["active_enemy_move"]
    if move["mode"] == "dodge":
        b["dodge"] = {
            "move": move,
            "hx": 0.5,
            "hy": 0.5,
            "trail": [],
            "timer": 0.0,
            "duration": float(move.get("duration", 3.2)),
            "spawn_cd": 0.25,
            "invuln": 0.0,
            "bullets": [],
        }
        b["phase"] = "defense_dodge"
    else:
        if move.get("mode") == "song_loudness":
            shards = []
        else:
            hits = max(1, int(move.get("hits", 2)))
            spacing = float(move.get("spacing", 0.82))
            shards = []
            for i in range(hits):
                # Bias angles left/right diagonally so shards stay crisp inside wide panels
                if random.random() < 0.5:
                    ang = random.uniform(-0.62, 0.62)
                else:
                    ang = math.pi + random.uniform(-0.62, 0.62)
                shards.append({"angle": ang, "d": 2.25 + i * spacing, "resolved": False, "grade": ""})
        b["def_sc"] = {
            "move": move,
            "speed": float(move.get("speed", 1.0)),
            "skillcheck_type": move.get("skillcheck", "ring"),
            "shards": shards,
            "cooldown": 0.0,
            "done_timer": 0.0,
            "last_grade": "",
            "last_color": WHITE,
            "last_flash": 0.0,
            "song_elapsed": 0.0,
            "loudness": 0.0,
            "previous_loudness": _piano_loudness_at(0.0),
            "spike_cooldown": 0.0,
            "hold_charge": 0.0,
            "rapid_hits": 0,
            "rapid_required": int(move.get("rapid_hits", 3)),
            "sequence_index": 0,
            "sequence_required": int(move.get("sequence_hits", 3)),
        }
        b["phase"] = "defense_skillcheck"


def _apply_enemy_hit(screen, data, b, move, skill_mult):
    p = data["player_stats"]
    e = b["enemy"]
    type_mult = _type_effectiveness(move["type"], p["type"])
    dmg = _calc_damage(
        e["level"],
        move["power"],
        e["atk"],
        e["atk_stage"],
        p["def"],
        b["player_def_stage"],
        type_mult,
        skill_mult,
    )
    p["hp"] = max(0, p["hp"] - dmg)
    if skill_mult >= 0.85:
        b["player_shake"] = 0.28
    color = ASTRAL_CYAN if skill_mult <= 0.25 else (STAR_GOLD if skill_mult <= 0.6 else CORAL_RED)
    _add_float_text(b, f"-{dmg}", 0.0, 0.34, color, big=skill_mult >= 0.9)
    if skill_mult <= 0.25:
        mr = _compute_layout(screen)["main_rect"]
        _spawn_burst(b, mr.centerx, mr.centery, ASTRAL_CYAN, 14, 150.0)
    return dmg


def _build_act_options(enemy):
    opts = [{"name": "SCAN", "kind": "check", "color": ASTRAL_CYAN}]
    for act in enemy["acts"][:2]:
        opts.append({"name": act["name"], "kind": "act", "act": act, "color": WHITE})
    opts.append(
        {
            "name": "BEFRIEND",
            "kind": "spare",
            "color": STAR_GOLD if enemy["mercy"] >= 100 else DIM_GRAY,
        }
    )
    return opts


def _build_item_options(player_stats):
    opts = []
    for item_id, count in player_stats.get("items", {}).items():
        if count > 0 and item_id in ITEMS:
            opts.append({"id": item_id, "count": count, "info": ITEMS[item_id]})
    return opts


def _run_act_option(data, b, idx):
    e = b["enemy"]
    opts = _build_act_options(e)
    choice = opts[max(0, min(idx, len(opts) - 1))]
    if choice["kind"] == "check":
        msg = (
            f"{e['name']}  LV {e['level']}  [{e['type']}]\n"
            f"ATK {e['atk']}  DEF {e['def']}  SPD {e['spd']}\n"
            f"Resonance: {e['mercy']}%"
        )
        _queue_message(b, msg, "enemy_turn_start")
    elif choice["kind"] == "spare":
        if e["mercy"] >= 100:
            _handle_victory(data, b, spared=True)
        else:
            _queue_message(
                b,
                f"{e['name']} isn't in harmony yet.\nResonance: {e['mercy']}% / 100%",
                "enemy_turn_start",
            )
    else:
        act = choice["act"]
        e["mercy"] = min(100, e["mercy"] + int(act.get("mercy", 0)))
        if act.get("atk_delta"):
            e["atk_stage"] = max(-3, min(3, e["atk_stage"] + int(act["atk_delta"])))
        if act.get("def_delta"):
            e["def_stage"] = max(-3, min(3, e["def_stage"] + int(act["def_delta"])))
        msg = act["msg"]
        if e["mercy"] >= 100:
            msg += f"\n{e['name']} resonates fully! Select <gold>BEFRIEND<clear>!"
        _queue_message(b, msg, "enemy_turn_start")


def _use_item(screen, data, b, item_id):
    p = data["player_stats"]
    info = ITEMS[item_id]
    p["items"][item_id] = max(0, p["items"].get(item_id, 0) - 1)
    if p["items"][item_id] == 0:
        del p["items"][item_id]

    hr = _compute_layout(screen)["hero_rect"]
    lines = [f"Used <green>{info['name']}<clear>!"]
    effects = []

    if info.get("heal"):
        healed = min(int(info["heal"]), p["max_hp"] - p["hp"])
        p["hp"] += healed
        _spawn_burst(b, hr.centerx, hr.centery, MINT_GREEN, 14, 130.0)
        _add_float_text(b, f"+{healed}", -0.25, 0.34, MINT_GREEN, big=True)
        effects.append(f"+{healed} HP")

    if info.get("sd_restore"):
        gained = restore_stardust(data, int(info["sd_restore"]))
        _spawn_burst(b, hr.centerx, hr.centery, ASTRAL_CYAN, 14, 130.0)
        _add_float_text(b, f"+{gained} SD", -0.22, 0.22, ASTRAL_CYAN, big=not info.get("heal"))
        effects.append(f"+{gained} SD")

    if info.get("atk_boost"):
        old_stage = b["player_atk_stage"]
        b["player_atk_stage"] = min(3, old_stage + int(info["atk_boost"]))
        if b["player_atk_stage"] > old_stage:
            effects.append("ATK rose")
        else:
            effects.append("ATK is already maxed")

    if effects:
        lines.append("Recovered " + " & ".join(effects) + "!" if (info.get("heal") or info.get("sd_restore")) else f"{effects[0]}.")
    _queue_message(b, "\n".join(lines), "enemy_turn_start")


def _attempt_run(data, b):
    p = data["player_stats"]
    e = b["enemy"]
    chance = 0.65 if p["spd"] >= e["spd"] else 0.42
    if random.random() <= chance:
        _queue_message(b, "You <purple>warp away<clear> in a shower of sparks!", "end", after_fn=lambda: _finish_battle(data, b, "run"))
    else:
        _queue_message(b, "The warp fizzled - couldn't escape!", "enemy_turn_start")


def _select_main_command(data, b):
    idx = b["menu_idx"]
    if idx == 0:
        b["sub_idx"] = 0
        b["phase"] = "submenu_fight"
    elif idx == 1:
        b["sub_idx"] = 0
        b["phase"] = "submenu_act"
    elif idx == 2:
        # Weapons are locked during battle, so PACK only opens when items exist.
        if not _build_item_options(data["player_stats"]):
            _queue_message(b, "No usable items left!\nSwap weapons outside of battle.", "menu")
        else:
            b["sub_idx"] = 0
            b["phase"] = "submenu_item"
    else:
        _attempt_run(data, b)


def _nav_grid(idx, count, event):
    if count <= 0:
        return 0
    cols = 2
    if event.key in (pygame.K_RIGHT, pygame.K_d):
        return (idx + 1) % count
    if event.key in (pygame.K_LEFT, pygame.K_a):
        return (idx - 1) % count
    if event.key in (pygame.K_DOWN, pygame.K_s) and idx + cols < count:
        return idx + cols
    if event.key in (pygame.K_UP, pygame.K_w) and idx - cols >= 0:
        return idx - cols
    return idx


def _submenu_rects(box_rect, count, extra_top=0):
    compact = box_rect.height < 165
    pad_x = 14 if compact else 20
    pad_top = (30 if compact else 38) + extra_top
    footer_h = 24 if compact else 32
    avail_h = max(56, box_rect.height - pad_top - footer_h)
    rows = max(1, (count + 1) // 2)
    cell_gap_x = 10
    cell_gap_y = 6 if rows >= 3 else 8
    cell_w = (box_rect.width - pad_x * 2 - cell_gap_x) // 2
    cell_h = max(24, (avail_h - cell_gap_y * (rows - 1)) // rows)
    rects = []
    for i in range(count):
        c = i % 2
        r = i // 2
        rects.append(
            pygame.Rect(
                box_rect.left + pad_x + c * (cell_w + cell_gap_x),
                box_rect.top + pad_top + r * (cell_h + cell_gap_y),
                cell_w,
                cell_h,
            )
        )
    return rects


def _confirm_submenu(screen, data, b, phase):
    p = data["player_stats"]
    if phase == "submenu_fight":
        move_ids = get_unlocked_moves(p)
        if not move_ids:
            return
        move_id = move_ids[max(0, min(b["sub_idx"], len(move_ids) - 1))]
        mv = MOVES[move_id]
        cost = int(mv.get("cost", 0))
        if p["stardust"] < cost:
            _queue_message(
                b,
                f"Need {cost} SD for {mv['name']}!\nYou have {p['stardust']} SD.",
                "submenu_fight",
            )
        else:
            _start_attack_skillcheck(data, b, move_id)
    elif phase == "submenu_act":
        _run_act_option(data, b, b["sub_idx"])
    else:
        items = _build_item_options(p)
        if items:
            _use_item(screen, data, b, items[max(0, min(b["sub_idx"], len(items) - 1))]["id"])


def update_and_draw(screen, events, dt, data):
    """Updates and draws Stardust battle mode. Returns True if Esc was consumed."""
    b = data.get("battle")
    if b is None:
        data["state"] = "explore"
        return False

    tutorial = data.get("_battle_tutorial")
    if isinstance(tutorial, dict):
        draw_battle(screen, data)
        lines = list(tutorial.get("lines", []))
        index = max(0, min(int(tutorial.get("index", 0)), max(0, len(lines) - 1)))
        box = pygame.Rect(max(40, screen.get_width() // 2 - 390), screen.get_height() - 220, min(780, screen.get_width() - 80), 180)
        pygame.draw.rect(screen, (12, 15, 24), box, border_radius=10)
        pygame.draw.rect(screen, (255, 230, 100), box, width=2, border_radius=10)
        font = _get_font(12)
        hint_font = _get_font(10)
        max_text_width = box.width - 36

        def wrap_text(text):
            wrapped = []
            for source_line in str(text).split("\n"):
                words = source_line.split(" ")
                current = ""
                for word in words:
                    candidate = word if not current else f"{current} {word}"
                    if font.size(candidate)[0] <= max_text_width:
                        current = candidate
                    else:
                        if current:
                            wrapped.append(current)
                        current = word
                if current:
                    wrapped.append(current)
            return wrapped

        wrapped_lines = wrap_text(lines[index] if lines else "Battle tutorial")
        line_height = font.get_linesize() + 2
        available_height = box.height - 48
        if wrapped_lines and len(wrapped_lines) * line_height > available_height:
            font = _get_font(10)
            hint_font = _get_font(9)
            max_text_width = box.width - 36

            def wrap_text(text):
                wrapped = []
                for source_line in str(text).split("\n"):
                    words = source_line.split(" ")
                    current = ""
                    for word in words:
                        candidate = word if not current else f"{current} {word}"
                        if font.size(candidate)[0] <= max_text_width:
                            current = candidate
                        else:
                            if current:
                                wrapped.append(current)
                            current = word
                    if current:
                        wrapped.append(current)
                return wrapped

            wrapped_lines = wrap_text(lines[index] if lines else "Battle tutorial")
            line_height = font.get_linesize() + 2

        y = box.y + 16
        for line in wrapped_lines:
            if y + line_height > box.bottom - 30:
                break
            surf = font.render(line, True, (255, 255, 255))
            screen.blit(surf, (box.x + 18, y))
            y += line_height
        hint = hint_font.render("Z / Enter / Space: Next", True, (185, 196, 220))
        screen.blit(hint, (box.x + 18, box.bottom - 24))
        advance = any(
            (ev.type == pygame.KEYDOWN and ev.key in (pygame.K_z, pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE))
            or (ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1)
            for ev in events
        )
        if advance:
            if index + 1 < len(lines):
                tutorial["index"] = index + 1
            else:
                data.pop("_battle_tutorial", None)
        return False

    dt = min(max(dt, 0.0), 0.08)
    b["anim_time"] += dt
    b["enemy_flash"] = max(0.0, b["enemy_flash"] - dt)
    b["enemy_shake"] = max(0.0, b["enemy_shake"] - dt)
    b["player_shake"] = max(0.0, b["player_shake"] - dt)
    if b["input_lock"] > 0.0:
        b["input_lock"] = max(0.0, b["input_lock"] - dt)

    # Ease trailing chip-damage HP & SD bars
    e = b["enemy"]
    p = data["player_stats"]
    if "player_sd_disp" not in b:
        b["player_sd_disp"] = float(p["stardust"])
    e["hp_disp"] += (e["hp"] - e["hp_disp"]) * min(1.0, 5.5 * dt)
    b["player_hp_disp"] += (p["hp"] - b["player_hp_disp"]) * min(1.0, 5.5 * dt)
    b["player_sd_disp"] += (p["stardust"] - b["player_sd_disp"]) * min(1.0, 5.5 * dt)

    # Drift stars
    for st in b["stars"]:
        st["y"] -= st["speed"] * dt
        if st["y"] < -0.02:
            st["y"] = 0.78
            st["x"] = random.random()

    # Particles & shockwaves & floating text
    b["particles"] = [
        pt for pt in b["particles"]
        if (
            pt.__setitem__("t", pt["t"] + dt)
            or pt.__setitem__("x", pt["x"] + pt["vx"] * dt)
            or pt.__setitem__("y", pt["y"] + pt["vy"] * dt)
            or pt["t"] < pt["dur"]
        )
    ]
    b["shockwaves"] = [sw for sw in b["shockwaves"] if (sw.__setitem__("t", sw["t"] + dt) or sw["t"] < sw["dur"])]
    b["floats"] = [fl for fl in b["floats"] if (fl.__setitem__("t", fl["t"] + dt) or fl["t"] < fl["dur"])]

    layout = _compute_layout(screen)
    compact = layout["compact"]
    main_rect = layout["main_rect"]
    phase = b["phase"]
    esc_consumed = False
    can_input = b["input_lock"] <= 0.0

    # --- Phase Updates ---
    if phase == "message":
        full_len = _visible_msg_len(b["msg"])
        if b["msg_revealed"] < full_len:
            b["msg_revealed"] = min(float(full_len), b["msg_revealed"] + 50.0 * dt)

        if can_input:
            for ev in events:
                confirm = (ev.type == pygame.KEYDOWN and ev.key in CONFIRM_KEYS) or (
                    ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1
                )
                if not confirm:
                    continue
                if int(b["msg_revealed"]) < full_len:
                    b["msg_revealed"] = float(full_len)
                else:
                    fn = b.get("after_msg_fn")
                    b["after_msg_fn"] = None
                    if callable(fn):
                        fn()
                    else:
                        nxt = b.get("next_phase", "menu")
                        if nxt == "enemy_turn_start":
                            _start_enemy_turn(data, b)
                        elif nxt == "enemy_action":
                            _launch_enemy_action(b)
                        else:
                            b["phase"] = nxt
                break

    elif phase == "menu":
        if can_input:
            for ev in events:
                if ev.type == pygame.MOUSEMOTION:
                    for i, rect in enumerate(layout["cmd_rects"]):
                        if rect.collidepoint(ev.pos):
                            b["menu_idx"] = i
                elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                    for i, rect in enumerate(layout["cmd_rects"]):
                        if rect.collidepoint(ev.pos):
                            b["menu_idx"] = i
                            _select_main_command(data, b)
                            break
                elif ev.type == pygame.KEYDOWN:
                    if ev.key in CONFIRM_KEYS:
                        _select_main_command(data, b)
                        break
                    b["menu_idx"] = _nav_grid(b["menu_idx"], 4, ev)

    elif phase in ("submenu_fight", "submenu_act", "submenu_item"):
        page_start = 0

        if phase == "submenu_fight":
            full_opts = get_unlocked_moves(p)
            page_opts = full_opts
        elif phase == "submenu_act":
            full_opts = _build_act_options(e)
            page_opts = full_opts
        else:
            # Items-only PACK menu; weapon swapping is restricted to outside of battle.
            full_opts = _build_item_options(p)
            page_size = 4 if compact else 6
            _, _, page_start, page_opts = _paginate_slice(full_opts, b["sub_idx"], page_size)

        count = len(full_opts)
        b["sub_idx"] = max(0, min(b["sub_idx"], max(0, count - 1)))
        rects = _submenu_rects(main_rect, len(page_opts))

        if can_input:
            for ev in events:
                if ev.type == pygame.KEYDOWN and ev.key in BACK_KEYS:
                    b["phase"] = "menu"
                    esc_consumed = True
                    break
                if ev.type == pygame.MOUSEMOTION:
                    for i, r in enumerate(rects):
                        if r.collidepoint(ev.pos):
                            b["sub_idx"] = page_start + i
                elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                    clicked_card = False
                    for i, r in enumerate(rects):
                        if r.collidepoint(ev.pos):
                            b["sub_idx"] = page_start + i
                            clicked_card = True
                            break
                    if clicked_card:
                        _confirm_submenu(screen, data, b, phase)
                        break
                    # Allow clicking another main command button directly to switch tabs
                    for i, crect in enumerate(layout["cmd_rects"]):
                        if crect.collidepoint(ev.pos):
                            b["menu_idx"] = i
                            _select_main_command(data, b)
                            break
                elif ev.type == pygame.KEYDOWN:
                    if ev.key in CONFIRM_KEYS:
                        if count > 0:
                            _confirm_submenu(screen, data, b, phase)
                        break
                    b["sub_idx"] = _nav_grid(b["sub_idx"], count, ev)

    elif phase == "attack_skillcheck":
        sc = b["atk_sc"]
        if sc["intro"] > 0.0:
            sc["intro"] = max(0.0, sc["intro"] - dt)
        elif not sc["stopped"] and sc["skillcheck_type"] == "line":
            sc["progress"] += sc["speed"] * dt
            pressed = can_input and any(
                (ev.type == pygame.KEYDOWN and ev.key in CONFIRM_KEYS)
                or (ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1)
                for ev in events
            )
            if pressed or sc["progress"] >= 1.26:
                sc["stopped"] = True
                dist = abs(sc["progress"] - 1.0)
                mv = sc["move"]
                if not pressed:
                    sc["grade"], sc["mult"], sc["grade_color"] = "WEAK", 0.2, CORAL_RED
                elif dist <= mv["crit_half"]:
                    sc["grade"], sc["mult"], sc["grade_color"], sc["is_crit"] = "NOVA!", 1.55, STAR_GOLD, True
                    _spawn_burst(b, main_rect.centerx, main_rect.centery + 8, STAR_GOLD, 18, 175.0)
                    b["shockwaves"].append({"x": main_rect.centerx, "y": main_rect.centery + 8, "r": 76, "color": STAR_GOLD, "t": 0.0, "dur": 0.42})
                elif dist <= mv["good_half"]:
                    sc["grade"], sc["mult"], sc["grade_color"] = "BRIGHT!", 1.1, ASTRAL_CYAN
                    b["shockwaves"].append({"x": main_rect.centerx, "y": main_rect.centery + 8, "r": 54, "color": ASTRAL_CYAN, "t": 0.0, "dur": 0.34})
                elif dist <= mv["ok_half"]:
                    sc["grade"], sc["mult"], sc["grade_color"] = "GRAZE", 0.7, STAR_AMBER
                else:
                    sc["grade"], sc["mult"], sc["grade_color"] = "WEAK", 0.25, CORAL_RED
                sc["result_timer"] = 0.56
        elif not sc["stopped"] and sc["skillcheck_type"] == "rapid":
            sc["rapid_timer"] += dt
            pressed = can_input and any(
                    (ev.type == pygame.KEYDOWN and ev.key in CONFIRM_KEYS)
                    or (ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1)
                    for ev in events
            )
            if pressed:
                    sc["rapid_hits"] = min(sc["rapid_required"], sc["rapid_hits"] + 1)
            if sc["rapid_hits"] >= sc["rapid_required"] or sc["rapid_timer"] >= 2.4:
                    sc["stopped"] = True
                    ratio = sc["rapid_hits"] / max(1, sc["rapid_required"])
                    if ratio >= 1.0 and sc["rapid_timer"] <= 1.35:
                        sc["grade"], sc["mult"], sc["grade_color"], sc["is_crit"] = "NOVA!", 1.55, STAR_GOLD, True
                    elif ratio >= 1.0:
                        sc["grade"], sc["mult"], sc["grade_color"] = "BRIGHT!", 1.1, ASTRAL_CYAN
                    elif ratio >= 0.6:
                        sc["grade"], sc["mult"], sc["grade_color"] = "GRAZE", 0.7, STAR_AMBER
                    else:
                        sc["grade"], sc["mult"], sc["grade_color"] = "WEAK", 0.25, CORAL_RED
                    sc["result_timer"] = 0.56
        elif not sc["stopped"] and sc["skillcheck_type"] == "hold":
            sc["progress"] = min(1.26, sc["progress"] + sc["speed"] * dt)
            keys = pygame.key.get_pressed()
            mouse = pygame.mouse.get_pressed()
            held = can_input and (
                    any(keys[key] for key in CONFIRM_KEYS)
                    or bool(mouse[0])
            )
            if held and 0.72 <= sc["progress"] <= 1.12:
                    sc["hold_charge"] += dt
            elif not held:
                    sc["hold_charge"] = max(0.0, sc["hold_charge"] - dt * 0.45)
            if sc["hold_charge"] >= sc["hold_required"] or sc["progress"] >= 1.24:
                    sc["stopped"] = True
                    dist = abs(sc["progress"] - 1.0)
                    move = sc["move"]
                    if sc["hold_charge"] >= sc["hold_required"] and dist <= move["crit_half"]:
                        sc["grade"], sc["mult"], sc["grade_color"], sc["is_crit"] = "NOVA!", 1.55, STAR_GOLD, True
                    elif sc["hold_charge"] >= sc["hold_required"] and dist <= move["good_half"]:
                        sc["grade"], sc["mult"], sc["grade_color"] = "BRIGHT!", 1.1, ASTRAL_CYAN
                    elif sc["hold_charge"] >= sc["hold_required"]:
                        sc["grade"], sc["mult"], sc["grade_color"] = "GRAZE", 0.7, STAR_AMBER
                    else:
                        sc["grade"], sc["mult"], sc["grade_color"] = "WEAK", 0.25, CORAL_RED
                    sc["result_timer"] = 0.56
        elif not sc["stopped"] and sc["skillcheck_type"] == "sequence":
            sc["sequence_timer"] += dt
            direction_keys = {
                "UP": (pygame.K_UP, pygame.K_w),
                "DOWN": (pygame.K_DOWN, pygame.K_s),
                "LEFT": (pygame.K_LEFT, pygame.K_a),
                "RIGHT": (pygame.K_RIGHT, pygame.K_d),
            }
            pressed_direction = None
            for ev in events:
                if ev.type == pygame.KEYDOWN:
                    for name, keys in direction_keys.items():
                        if ev.key in keys:
                            pressed_direction = name
                            break
            if pressed_direction is not None:
                target = sc["sequence_keys"][sc["sequence_index"]]
                if pressed_direction == target:
                    sc["sequence_index"] += 1
                else:
                    sc["sequence_index"] = 0
            if sc["sequence_index"] >= len(sc["sequence_keys"]) or sc["sequence_timer"] >= 4.5:
                sc["stopped"] = True
                ratio = sc["sequence_index"] / max(1, len(sc["sequence_keys"]))
                if ratio >= 1.0:
                    sc["grade"], sc["mult"], sc["grade_color"], sc["is_crit"] = "NOVA!", 1.55, STAR_GOLD, True
                elif ratio >= 0.5:
                    sc["grade"], sc["mult"], sc["grade_color"] = "GRAZE", 0.7, STAR_AMBER
                else:
                    sc["grade"], sc["mult"], sc["grade_color"] = "WEAK", 0.25, CORAL_RED
                sc["result_timer"] = 0.56
        elif not sc["stopped"] and sc["skillcheck_type"] == "rhythm":
            sc["rhythm_timer"] += dt
            interval = sc["rhythm_interval"]
            pressed = can_input and any(
                (ev.type == pygame.KEYDOWN and ev.key in CONFIRM_KEYS)
                or (ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1)
                for ev in events
            )
            if pressed:
                phase_pos = sc["rhythm_timer"] % interval
                if abs(phase_pos - interval * 0.5) <= 0.16:
                    sc["rhythm_hits"] += 1
            if sc["rhythm_hits"] >= sc["rhythm_required"] or sc["rhythm_timer"] >= interval * (sc["rhythm_required"] + 2):
                sc["stopped"] = True
                ratio = sc["rhythm_hits"] / max(1, sc["rhythm_required"])
                if ratio >= 1.0:
                    sc["grade"], sc["mult"], sc["grade_color"], sc["is_crit"] = "NOVA!", 1.55, STAR_GOLD, True
                elif ratio >= 0.6:
                    sc["grade"], sc["mult"], sc["grade_color"] = "BRIGHT!", 1.1, ASTRAL_CYAN
                else:
                    sc["grade"], sc["mult"], sc["grade_color"] = "WEAK", 0.25, CORAL_RED
                sc["result_timer"] = 0.56
        else:
            if sc["stopped"]:
                    sc["result_timer"] -= dt
                    if sc["result_timer"] <= 0.0:
                        _resolve_attack_skillcheck(screen, data, b)

    elif phase == "defense_skillcheck":
        sc = b["def_sc"]
        sc["cooldown"] = max(0.0, sc["cooldown"] - dt)
        sc["last_flash"] = max(0.0, sc["last_flash"] - dt)
        sc["spike_cooldown"] = max(0.0, sc["spike_cooldown"] - dt)
        sc["song_elapsed"] += dt
        if sc["move"].get("mode") == "song_loudness":
            sc["loudness"] = _piano_loudness_at(sc["song_elapsed"])
            loudness_rise = sc["loudness"] - sc["previous_loudness"]
            spike_rise = float(sc["move"].get("spike_rise", 0.045))
            if loudness_rise >= spike_rise and sc["spike_cooldown"] <= 0.0:
                ang = random.uniform(-0.62, 0.62)
                if random.random() < 0.5:
                    ang = math.pi + random.uniform(-0.62, 0.62)
                sc["shards"].append({
                    "angle": ang,
                    "d": 2.25,
                    "resolved": False,
                    "grade": "",
                })
                sc["spike_cooldown"] = 0.12
            sc["previous_loudness"] = sc["loudness"]

        for shd in sc["shards"]:
            shd["d"] -= sc["speed"] * dt
            if not shd["resolved"] and shd["d"] < 0.72:
                shd["resolved"] = True
                shd["grade"] = "HIT"
                sc["last_grade"], sc["last_color"], sc["last_flash"] = "HIT!", CORAL_RED, 0.35
                _apply_enemy_hit(screen, data, b, sc["move"], 1.0)

        defense_type = sc["skillcheck_type"]
        if defense_type == "hold":
            keys = pygame.key.get_pressed()
            mouse = pygame.mouse.get_pressed()
            held = can_input and (any(keys[key] for key in CONFIRM_KEYS) or bool(mouse[0]))
            active = [shd for shd in sc["shards"] if not shd["resolved"]]
            nearest = min(active, key=lambda shd: abs(shd["d"] - 1.0)) if active else None
            if held and nearest is not None and abs(nearest["d"] - 1.0) <= 0.28:
                sc["hold_charge"] += dt
                if sc["hold_charge"] >= 0.22:
                    nearest["resolved"] = True
                    nearest["grade"] = "DEFLECT"
                    sc["hold_charge"] = 0.0
                    sc["last_grade"], sc["last_color"], sc["last_flash"] = "HOLD!", ASTRAL_CYAN, 0.42
                    _apply_enemy_hit(screen, data, b, sc["move"], 0.18)
            elif not held:
                sc["hold_charge"] = max(0.0, sc["hold_charge"] - dt * 0.6)
        elif defense_type == "rapid":
            pressed_confirm = can_input and sc["cooldown"] <= 0.0 and any(
                (ev.type == pygame.KEYDOWN and ev.key in CONFIRM_KEYS)
                or (ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1)
                for ev in events
            )
            if pressed_confirm:
                active = [shd for shd in sc["shards"] if not shd["resolved"]]
                if active:
                    nearest = min(active, key=lambda shd: abs(shd["d"] - 1.0))
                    if abs(nearest["d"] - 1.0) <= 0.28:
                        sc["rapid_hits"] += 1
                        sc["cooldown"] = 0.10
                        if sc["rapid_hits"] >= sc["rapid_required"]:
                            nearest["resolved"] = True
                            sc["last_grade"], sc["last_color"], sc["last_flash"] = "RAPID!", STAR_GOLD, 0.42
                            _apply_enemy_hit(screen, data, b, sc["move"], 0.18)
        elif defense_type == "sequence":
            direction_keys = {
                "UP": (pygame.K_UP, pygame.K_w),
                "DOWN": (pygame.K_DOWN, pygame.K_s),
                "LEFT": (pygame.K_LEFT, pygame.K_a),
                "RIGHT": (pygame.K_RIGHT, pygame.K_d),
            }
            target_sequence = ("UP", "RIGHT", "DOWN", "LEFT")
            pressed_direction = None
            for ev in events:
                if ev.type == pygame.KEYDOWN:
                    for name, keys in direction_keys.items():
                        if ev.key in keys:
                            pressed_direction = name
                            break
            if pressed_direction is not None:
                if pressed_direction == target_sequence[sc["sequence_index"] % len(target_sequence)]:
                    sc["sequence_index"] += 1
                    if sc["sequence_index"] >= sc["sequence_required"]:
                        active = [shd for shd in sc["shards"] if not shd["resolved"]]
                        if active:
                            active[0]["resolved"] = True
                            sc["sequence_index"] = 0
                            sc["last_grade"], sc["last_color"], sc["last_flash"] = "SEQUENCE!", ASTRAL_CYAN, 0.42
                            _apply_enemy_hit(screen, data, b, sc["move"], 0.18)
                else:
                    sc["sequence_index"] = 0

        pressed = defense_type == "ring" and can_input and sc["cooldown"] <= 0.0 and any(
            (ev.type == pygame.KEYDOWN and ev.key in CONFIRM_KEYS)
            or (ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1)
            for ev in events
        )
        if pressed:
            active = [shd for shd in sc["shards"] if not shd["resolved"]]
            if active:
                nearest = min(active, key=lambda shd: abs(shd["d"] - 1.0))
                dist = abs(nearest["d"] - 1.0)
                loudness_window = 0.0
                if sc["move"].get("mode") == "song_loudness":
                    loudness_window = sc.get("loudness", 0.0) * 0.10
                deflect_window = 0.14 + loudness_window
                guard_window = 0.28 + loudness_window
                if dist <= deflect_window:
                    nearest["resolved"] = True
                    nearest["grade"] = "DEFLECT"
                    sc["last_grade"], sc["last_color"], sc["last_flash"] = "DEFLECT!", ASTRAL_CYAN, 0.42
                    b["shockwaves"].append({"x": main_rect.centerx, "y": main_rect.centery + 8, "r": 72, "color": ASTRAL_CYAN, "t": 0.0, "dur": 0.38})
                    _apply_enemy_hit(screen, data, b, sc["move"], 0.18)
                    sc["cooldown"] = 0.11
                elif dist <= guard_window:
                    nearest["resolved"] = True
                    nearest["grade"] = "GUARD"
                    sc["last_grade"], sc["last_color"], sc["last_flash"] = "GUARD", STAR_GOLD, 0.36
                    b["shockwaves"].append({"x": main_rect.centerx, "y": main_rect.centery + 8, "r": 58, "color": STAR_GOLD, "t": 0.0, "dur": 0.30})
                    _apply_enemy_hit(screen, data, b, sc["move"], 0.50)
                    sc["cooldown"] = 0.11
                elif nearest["d"] <= 1.72:
                    nearest["resolved"] = True
                    nearest["grade"] = "EARLY"
                    sc["last_grade"], sc["last_color"], sc["last_flash"] = "EARLY!", CORAL_RED, 0.35
                    _apply_enemy_hit(screen, data, b, sc["move"], 1.0)
                    sc["cooldown"] = 0.14

        if p["hp"] <= 0:
            _handle_defeat(data, b)
        song_finished = (
            sc["move"].get("mode") == "song_loudness"
            and sc["song_elapsed"] >= float(sc["move"].get("duration", 12.0))
        )
        if song_finished or (
            sc["move"].get("mode") != "song_loudness"
            and all(shd["resolved"] for shd in sc["shards"])
        ):
            sc["done_timer"] += dt
            if sc["done_timer"] >= 0.55:
                _begin_player_turn(data, b)

    elif phase == "defense_dodge":
        dg = b["dodge"]
        dg["timer"] += dt
        dg["invuln"] = max(0.0, dg["invuln"] - dt)
        dg["spawn_cd"] -= dt

        keys = pygame.key.get_pressed()
        mx = (keys[pygame.K_RIGHT] or keys[pygame.K_d]) - (keys[pygame.K_LEFT] or keys[pygame.K_a])
        my = (keys[pygame.K_DOWN] or keys[pygame.K_s]) - (keys[pygame.K_UP] or keys[pygame.K_w])
        if mx and my:
            mx *= 0.7071
            my *= 0.7071
        dg["hx"] = max(0.07, min(0.93, dg["hx"] + mx * 0.78 * dt))
        dg["hy"] = max(0.11, min(0.89, dg["hy"] + my * 1.15 * dt))

        # Keep short stardust ribbon trail
        if not dg["trail"] or math.hypot(dg["hx"] - dg["trail"][-1][0], dg["hy"] - dg["trail"][-1][1]) > 0.015:
            dg["trail"].append([dg["hx"], dg["hy"], 1.0])
            if len(dg["trail"]) > 10:
                dg["trail"].pop(0)
        dg["trail"] = [tr for tr in dg["trail"] if (tr.__setitem__(2, tr[2] - dt * 3.8) or tr[2] > 0.05)]

        if dg["spawn_cd"] <= 0.0 and dg["timer"] < dg["duration"] - 0.35:
            pattern = dg["move"].get("pattern", "rain")
            if pattern == "rain":
                dg["spawn_cd"] = 0.28
                dg["bullets"].append(
                    {"x": random.uniform(0.07, 0.93), "y": -0.05, "vx": random.uniform(-0.08, 0.08), "vy": 0.78, "r": 7, "kind": "star"}
                )
            elif pattern == "cross":
                dg["spawn_cd"] = 0.38
                from_left = random.choice((True, False))
                dg["bullets"].append(
                    {"x": -0.04 if from_left else 1.04, "y": random.uniform(0.16, 0.86), "vx": 0.62 if from_left else -0.62, "vy": 0.0, "r": 8, "kind": "diamond"}
                )
            else:
                dg["spawn_cd"] = 0.42
                side = random.choice((0, 1, 2))
                sx = random.uniform(0.08, 0.92) if side == 0 else (0.0 if side == 1 else 1.0)
                sy = 0.0 if side == 0 else random.uniform(0.12, 0.72)
                ang = math.atan2(dg["hy"] - sy, dg["hx"] - sx)
                spd = 0.56
                dg["bullets"].append(
                    {"x": sx, "y": sy, "vx": math.cos(ang) * spd, "vy": math.sin(ang) * spd, "r": 8, "kind": "orb"}
                )

        hx_px = main_rect.left + dg["hx"] * main_rect.width
        hy_px = main_rect.top + dg["hy"] * main_rect.height
        keep = []
        for bl in dg["bullets"]:
            bl["x"] += bl["vx"] * dt
            bl["y"] += bl["vy"] * dt
            if -0.12 <= bl["x"] <= 1.12 and -0.12 <= bl["y"] <= 1.15:
                bx_px = main_rect.left + bl["x"] * main_rect.width
                by_px = main_rect.top + bl["y"] * main_rect.height
                if dg["invuln"] <= 0.0 and math.hypot(bx_px - hx_px, by_px - hy_px) <= bl["r"] + 6:
                    dg["invuln"] = 0.55
                    _apply_enemy_hit(screen, data, b, dg["move"], 0.65)
                else:
                    keep.append(bl)
        dg["bullets"] = keep

        if p["hp"] <= 0:
            _handle_defeat(data, b)
        elif dg["timer"] >= dg["duration"]:
            _begin_player_turn(data, b)

    if data.get("battle") is not None:
        draw_battle(screen, data)
    return esc_consumed


def draw_battle(screen, data):
    b = data.get("battle")
    if b is None:
        return
    p = data["player_stats"]
    e = b["enemy"]
    _, eq_weapon = get_equipped_weapon(p)
    layout = _compute_layout(screen)
    sw, sh = screen.get_size()
    t = b["anim_time"]
    compact = layout["compact"]
    f_main = layout["font_main"]
    f_small = layout["font_small"]

    # --- 1. Pitch-Black Backdrop & Twinkling Monochrome Stars ---
    screen.blit(_get_backdrop((sw, sh)), (0, 0))
    for st in b["stars"]:
        twinkle = max(0.0, min(1.0, 0.575 + 0.425 * math.sin(t * 2.8 + st["phase"])))
        col = tuple(max(0, min(255, round(c * twinkle))) for c in st["color"])
        pygame.draw.circle(screen, col, (round(st["x"] * sw), round(st["y"] * sh)), st["r"])

    # --- 2. Enemy Pedestal & Floating Sprite ---
    ecx = layout["enemy_cx"]
    ped_y = layout["pedestal_cy"]
    ped_w = max(140, round(layout["sprite_h"] * 1.48))
    ped_h = 34 if compact else 48
    ped_surf = pygame.Surface((ped_w + 24, ped_h + 24), pygame.SRCALPHA)
    pygame.draw.ellipse(ped_surf, (255, 255, 255, 110), (12, 12, ped_w, ped_h), width=2)
    pygame.draw.ellipse(ped_surf, (160, 160, 160, 80), (30, 20, ped_w - 36, ped_h - 16), width=1)
    screen.blit(ped_surf, (ecx - ped_surf.get_width() // 2, ped_y - ped_surf.get_height() // 2))

    bob_y = round(math.sin(t * 3.0) * 6)
    shake_x = round(math.sin(t * 72.0) * 9) if b["enemy_shake"] > 0.0 else 0
    sprite = _get_enemy_sprite(e["id"], e.get("image"), layout["sprite_h"])
    if b["enemy_flash"] > 0.0:
        sprite = sprite.copy()
        sprite.fill((255, 255, 255, 0), special_flags=pygame.BLEND_RGB_ADD)

    sprite_x = ecx - sprite.get_width() // 2 + shake_x
    sprite_y = ped_y - sprite.get_height() + (6 if compact else 10) + bob_y
    screen.blit(sprite, (sprite_x, max(12, sprite_y)))

    # --- 3. Enemy Nameplate Card ---
    ec = layout["enemy_card_rect"]
    _draw_glass_panel(screen, ec, border_color=WHITE, fill_rgba=PANEL_FILL, radius=0, accent=None, border_width=4)
    ep = 12 if compact else 16
    name_surf = f_main.render(_fit_text(e["name"], f_main, ec.width - 110), True, WHITE)
    screen.blit(name_surf, (ec.left + ep, ec.top + (9 if compact else 13)))

    type_color = _type_color(e["type"], t)
    type_text_color = _contrast_text_color(type_color)
    badge_txt = f_small.render(e["type"], True, type_text_color)
    badge_rect = pygame.Rect(
        ec.right - badge_txt.get_width() - ep - 10,
        ec.top + (8 if compact else 12),
        badge_txt.get_width() + 10,
        badge_txt.get_height() + 5,
    )
    if e["type"] == "ELEMENTAL":
        stripe_count = max(1, badge_rect.width // 8)
        for i in range(stripe_count):
            stripe = pygame.Rect(
                badge_rect.left + i * badge_rect.width // stripe_count,
                badge_rect.top,
                (i + 1) * badge_rect.width // stripe_count - i * badge_rect.width // stripe_count,
                badge_rect.height,
            )
            pygame.draw.rect(screen, _rainbow_color(t, i / max(1, stripe_count)), stripe)
    else:
        pygame.draw.rect(screen, type_color, badge_rect, border_radius=0)
    pygame.draw.rect(screen, WHITE, badge_rect, width=2, border_radius=0)
    screen.blit(badge_txt, (badge_rect.left + 5, badge_rect.top + 3))

    hp_rect = pygame.Rect(ec.left + ep, ec.top + (29 if compact else 40), ec.width - ep * 2, 10 if compact else 13)
    e_ratio = e["hp"] / max(1, e["max_hp"])
    e_disp = e["hp_disp"] / max(1, e["max_hp"])
    hp_col = HP_GREEN if e_ratio > 0.5 else (HP_YELLOW if e_ratio > 0.25 else HP_RED)
    _draw_segmented_bar(screen, hp_rect, e_ratio, e_disp, hp_col, segments=6)

    res_y = hp_rect.bottom + (5 if compact else 9)
    lv_surf = f_small.render(f"LV{e['level']}", True, SOFT_TEXT)
    screen.blit(lv_surf, (ec.left + ep, res_y))
    res_label = f_small.render(f"RES {e['mercy']}%", True, WHITE if e["mercy"] >= 100 else SOFT_TEXT)
    screen.blit(res_label, (ec.right - ep - res_label.get_width(), res_y))
    rbar_x = ec.left + ep + lv_surf.get_width() + 10
    rbar_w = max(36, ec.right - ep - res_label.get_width() - 10 - rbar_x)
    rbar = pygame.Rect(rbar_x, res_y + 2, rbar_w, max(6, res_label.get_height() - 4))
    pygame.draw.rect(screen, (28, 28, 28), rbar, border_radius=0)
    if e["mercy"] > 0:
        pygame.draw.rect(
            screen,
            WHITE,
            (rbar.x, rbar.y, round(rbar.width * e["mercy"] / 100.0), rbar.height),
            border_radius=0,
        )
    pygame.draw.rect(screen, WHITE, rbar, width=1, border_radius=0)

    # --- 4. Hero Status Card (HP + Stardust + XP) ---
    hr = layout["hero_rect"]
    p_ratio = p["hp"] / max(1, p["max_hp"])
    p_disp = b["player_hp_disp"] / max(1, p["max_hp"])
    sd_ratio = p["stardust"] / max(1, p["max_stardust"])
    sd_disp = b.get("player_sd_disp", float(p["stardust"])) / max(1, p["max_stardust"])
    _draw_glass_panel(screen, hr, border_color=WHITE, fill_rgba=PANEL_FILL, radius=0, accent=None, border_width=4)

    if compact:
        _draw_star_4(screen, hr.left + 18, hr.centery, 7, 2.8, t * 1.4, WHITE)
        p_lbl = f_small.render(f"{p['name']} LV{p['level']}", True, WHITE)
        screen.blit(p_lbl, (hr.left + 30, hr.centery - p_lbl.get_height() // 2))

        avail_x = hr.left + 30 + p_lbl.get_width() + 12
        avail_w = max(120, hr.right - 12 - avail_x)
        half_w = (avail_w - 14) // 2

        # Compact HP bar
        hp_tag = f_small.render("HP", True, SOFT_TEXT)
        hp_num = f_small.render(f"{p['hp']}/{p['max_hp']}", True, WHITE)
        screen.blit(hp_tag, (avail_x, hr.centery - hp_tag.get_height() // 2))
        screen.blit(hp_num, (avail_x + half_w - hp_num.get_width(), hr.centery - hp_num.get_height() // 2))
        hbx = avail_x + hp_tag.get_width() + 5
        hbw = max(28, avail_x + half_w - hp_num.get_width() - 5 - hbx)
        _draw_segmented_bar(
            screen,
            pygame.Rect(hbx, hr.centery - 5, hbw, 10),
            p_ratio,
            p_disp,
            WHITE if p_ratio > 0.35 else HP_RED,
            segments=4,
        )

        # Compact SD bar
        sd_x = avail_x + half_w + 14
        sd_tag = f_small.render("SD", True, SOFT_TEXT)
        sd_num = f_small.render(f"{p['stardust']}/{p['max_stardust']}", True, ASTRAL_CYAN)
        screen.blit(sd_tag, (sd_x, hr.centery - sd_tag.get_height() // 2))
        screen.blit(sd_num, (hr.right - 12 - sd_num.get_width(), hr.centery - sd_num.get_height() // 2))
        sbx = sd_x + sd_tag.get_width() + 5
        sbw = max(28, hr.right - 12 - sd_num.get_width() - 5 - sbx)
        _draw_segmented_bar(
            screen,
            pygame.Rect(sbx, hr.centery - 5, sbw, 10),
            sd_ratio,
            sd_disp,
            (205, 205, 205),
            segments=4,
        )
    else:
        _draw_star_4(screen, hr.left + 26, hr.top + 27, 10, 4.0, t * 1.2, WHITE)
        screen.blit(f_main.render(p["name"], True, WHITE), (hr.left + 44, hr.top + 14))
        w_short = _fit_text(f"LV{p['level']} {eq_weapon['name']}", f_small, hr.width - 58)
        screen.blit(f_small.render(w_short, True, SOFT_TEXT), (hr.left + 44, hr.top + 32))

        # HP Bar
        hp_lbl = f_small.render("HP", True, SOFT_TEXT)
        hp_val = f_small.render(f"{p['hp']}/{p['max_hp']}", True, WHITE)
        screen.blit(hp_lbl, (hr.left + 16, hr.top + 52))
        screen.blit(hp_val, (hr.right - 16 - hp_val.get_width(), hr.top + 52))
        _draw_segmented_bar(
            screen,
            pygame.Rect(hr.left + 16, hr.top + 66, hr.width - 32, 13),
            p_ratio,
            p_disp,
            WHITE if p_ratio > 0.35 else HP_RED,
            segments=6,
        )

        # SD (Stardust) Bar
        sd_lbl = f_small.render("SD", True, SOFT_TEXT)
        sd_val = f_small.render(f"{p['stardust']}/{p['max_stardust']}", True, ASTRAL_CYAN)
        screen.blit(sd_lbl, (hr.left + 16, hr.top + 86))
        screen.blit(sd_val, (hr.right - 16 - sd_val.get_width(), hr.top + 86))
        _draw_segmented_bar(
            screen,
            pygame.Rect(hr.left + 16, hr.top + 100, hr.width - 32, 12),
            sd_ratio,
            sd_disp,
            (205, 205, 205),
            segments=5,
        )

        # XP Bar
        xp_lbl = f_small.render(f"XP {p['xp']}/{p['next_xp']}", True, SOFT_TEXT)
        screen.blit(xp_lbl, (hr.left + 16, hr.top + 120))
        xp_bar = pygame.Rect(hr.left + 16, hr.top + 134, hr.width - 32, 6)
        pygame.draw.rect(screen, (28, 28, 28), xp_bar, border_radius=0)
        xp_fill = min(1.0, p["xp"] / max(1, p["next_xp"]))
        pygame.draw.rect(screen, WHITE, (xp_bar.x, xp_bar.y, round(xp_bar.width * xp_fill), xp_bar.height), border_radius=0)

        chips = []
        if b["player_atk_stage"] != 0:
            sign = "+" if b["player_atk_stage"] > 0 else ""
            chips.append((f"ATK{sign}{b['player_atk_stage']}", WHITE if b["player_atk_stage"] > 0 else CORAL_RED))
        if b["player_def_stage"] != 0:
            sign = "+" if b["player_def_stage"] > 0 else ""
            chips.append((f"DEF{sign}{b['player_def_stage']}", WHITE if b["player_def_stage"] > 0 else CORAL_RED))
        if not chips:
            chips.append((eq_weapon["type"], WHITE))
        cx = hr.left + 16
        for text, col in chips:
            csurf = f_small.render(text, True, col)
            crect = pygame.Rect(cx, hr.bottom - 30, csurf.get_width() + 14, 18)
            pygame.draw.rect(screen, (0, 0, 0), crect, border_radius=0)
            pygame.draw.rect(screen, col, crect, width=1, border_radius=0)
            screen.blit(csurf, (crect.left + 7, crect.top + 4))
            cx = crect.right + 8

    # --- 5. Main Interactive Combat Panel ---
    shake_px = round(math.sin(t * 82.0) * 6) if b["player_shake"] > 0.0 else 0
    mr = layout["main_rect"].move(shake_px, 0)
    phase = b["phase"]
    _draw_glass_panel(screen, mr, border_color=WHITE, fill_rgba=PANEL_FILL, radius=0, accent=None, border_width=4)

    if phase == "message":
        draw_rich_text(
            screen,
            f_main,
            b["msg"],
            (mr.left + 20, mr.top + (18 if compact else 28)),
            mr.width - 38,
            default_color=WHITE,
            shadow_color=(0, 0, 0),
            line_spacing=6 if compact else 10,
            time_sec=t,
            max_chars=int(b["msg_revealed"]),
        )
        if int(b["msg_revealed"]) >= _visible_msg_len(b["msg"]):
            bob = math.sin(t * 7.5) * 3.0
            _draw_star_4(screen, mr.right - 22, mr.bottom - 20 + bob, 6.5, 2.5, t * 2.5, WHITE)

    elif phase == "menu":
        flavor = (
            f"{e['name']} resonates brightly - choose TUNE > BEFRIEND!"
            if e["mercy"] >= 100
            else e["flavor"]
        )
        draw_rich_text(
            screen,
            f_main,
            flavor,
            (mr.left + 20, mr.top + (20 if compact else 32)),
            mr.width - 38,
            default_color=SOFT_TEXT,
            shadow_color=(0, 0, 0),
            line_spacing=6 if compact else 10,
            time_sec=t,
        )
        hint = f_small.render("Pick a command with Arrows / Mouse + Enter", True, DIM_GRAY)
        screen.blit(hint, (mr.left + 20, mr.bottom - hint.get_height() - 14))

    elif phase in ("submenu_fight", "submenu_act", "submenu_item"):
        if phase == "submenu_fight":
            move_ids = get_unlocked_moves(p)
            sub_idx = max(0, min(b["sub_idx"], max(0, len(move_ids) - 1)))
            back_lbl = f_small.render("ESC/X: Back", True, DIM_GRAY)
            hdr_str = _fit_text(f"MOVES - {eq_weapon['name']}", f_small, mr.width - back_lbl.get_width() - 48)
            screen.blit(f_small.render(hdr_str, True, WHITE), (mr.left + 18, mr.top + (11 if compact else 15)))
            screen.blit(back_lbl, (mr.right - back_lbl.get_width() - 18, mr.top + (11 if compact else 15)))

            rects = _submenu_rects(mr, len(move_ids))
            for i, mid in enumerate(move_ids):
                mv = MOVES[mid]
                cost = int(mv.get("cost", 0))
                sd_gain = int(mv.get("sd_gain", 0))
                cant_afford = p["stardust"] < cost
                r = rects[i]
                sel = i == sub_idx
                pygame.draw.rect(screen, WHITE if sel else (0, 0, 0), r, border_radius=0)
                pygame.draw.rect(screen, WHITE if sel else DIM_GRAY, r, width=2 if sel else 1, border_radius=0)
                if sel:
                    _draw_star_4(screen, r.left + 13, r.centery, 6, 2.2, t * 4.0, (0, 0, 0))
                    nm_col = (95, 95, 95) if cant_afford else (0, 0, 0)
                    cost_col = (115, 115, 115) if cant_afford else (55, 55, 55)
                else:
                    nm_col = DIM_GRAY if cant_afford else WHITE
                    cost_col = DIM_GRAY if cant_afford else (185, 185, 185)

                cost_text = f"{cost} SD" if cost > 0 else (f"+{sd_gain} SD" if sd_gain > 0 else "0 SD")
                text_x = r.left + (25 if sel else 12)
                if compact:
                    cost_surf = f_small.render(cost_text, True, cost_col)
                    nm = _fit_text(mv["name"], f_small, r.width - (text_x - r.left) - cost_surf.get_width() - 12)
                    screen.blit(f_small.render(nm, True, nm_col), (text_x, r.centery - f_small.get_height() // 2))
                    screen.blit(cost_surf, (r.right - cost_surf.get_width() - 7, r.centery - cost_surf.get_height() // 2))
                else:
                    nm = _fit_text(mv["name"], f_small, r.width - (text_x - r.left) - 8)
                    screen.blit(f_small.render(nm, True, nm_col), (text_x, r.top + 8))
                    cost_surf = f_small.render(f"{mv['type']}  |  {cost_text}", True, cost_col)
                    screen.blit(cost_surf, (text_x, r.bottom - cost_surf.get_height() - 6))

            if move_ids:
                sel_mv = MOVES[move_ids[sub_idx]]
                scost = int(sel_mv.get("cost", 0))
                foot = f"{sel_mv['type']} POW:{sel_mv['power'] or '--'} COST:{scost}SD | {sel_mv['desc']}"
                fsurf = f_small.render(_fit_text(foot, f_small, mr.width - 36), True, SOFT_TEXT)
                screen.blit(fsurf, (mr.left + 18, mr.bottom - fsurf.get_height() - 9))

        elif phase == "submenu_act":
            screen.blit(f_small.render("TUNE ACTION", True, WHITE), (mr.left + 18, mr.top + (11 if compact else 15)))
            back_lbl = f_small.render("ESC/X: Back", True, DIM_GRAY)
            screen.blit(back_lbl, (mr.right - back_lbl.get_width() - 18, mr.top + (11 if compact else 15)))

            opts = _build_act_options(e)
            sub_idx = max(0, min(b["sub_idx"], max(0, len(opts) - 1)))
            rects = _submenu_rects(mr, len(opts))
            for i, opt in enumerate(opts):
                r = rects[i]
                sel = i == sub_idx
                pygame.draw.rect(screen, WHITE if sel else (0, 0, 0), r, border_radius=0)
                pygame.draw.rect(screen, WHITE if sel else DIM_GRAY, r, width=2 if sel else 1, border_radius=0)
                if sel:
                    _draw_star_4(screen, r.left + 13, r.centery, 6, 2.2, t * 4.0, (0, 0, 0))
                    col = (85, 85, 85) if (opt["kind"] == "spare" and e["mercy"] < 100) else (0, 0, 0)
                else:
                    col = opt["color"]
                nm = _fit_text(opt["name"], f_small, r.width - 30)
                screen.blit(f_small.render(nm, True, col), (r.left + (25 if sel else 12), r.centery - f_small.get_height() // 2))
            foot = f"Resonance: {e['mercy']}%  -  Fill to 100% to BEFRIEND"
            screen.blit(f_small.render(_fit_text(foot, f_small, mr.width - 36), True, SOFT_TEXT), (mr.left + 18, mr.bottom - 22))

        else:
            # Items-only PACK header (replaces the old ITEMS / WEAPONS tab bar).
            hdr_y = mr.top + (11 if compact else 15)
            hdr_surf = f_small.render("PACK - ITEMS", True, WHITE)
            screen.blit(hdr_surf, (mr.left + 18, hdr_y))
            back_lbl = f_small.render("ESC/X: Back", True, DIM_GRAY)
            screen.blit(back_lbl, (mr.right - back_lbl.get_width() - 18, hdr_y))

            full_opts = _build_item_options(p)
            page_size = 4 if compact else 6
            page, total_pages, page_start, page_opts = _paginate_slice(full_opts, b["sub_idx"], page_size)

            if total_pages > 1:
                pg_lbl = f_small.render(f"{page + 1}/{total_pages}", True, SOFT_TEXT)
                pg_x = mr.left + 18 + hdr_surf.get_width() + 12
                if pg_x + pg_lbl.get_width() < mr.right - back_lbl.get_width() - 22:
                    screen.blit(pg_lbl, (pg_x, hdr_y))

            if not full_opts:
                empty_msg = "No items left. Change weapons outside of battle."
                esurf = f_small.render(_fit_text(empty_msg, f_small, mr.width - 36), True, DIM_GRAY)
                screen.blit(esurf, (mr.centerx - esurf.get_width() // 2, mr.centery - esurf.get_height() // 2 + 4))
            else:
                rects = _submenu_rects(mr, len(page_opts))
                for i, opt in enumerate(page_opts):
                    r = rects[i]
                    sel = (page_start + i) == b["sub_idx"]
                    pygame.draw.rect(screen, WHITE if sel else (0, 0, 0), r, border_radius=0)
                    pygame.draw.rect(screen, WHITE if sel else DIM_GRAY, r, width=2 if sel else 1, border_radius=0)
                    if sel:
                        _draw_star_4(screen, r.left + 13, r.centery, 6, 2.2, t * 4.0, (0, 0, 0))
                    fg = (0, 0, 0) if sel else WHITE
                    text_x = r.left + (25 if sel else 12)
                    nm = _fit_text(f"{opt['info']['name']} x{opt['count']}", f_small, r.width - (text_x - r.left) - 6)
                    screen.blit(f_small.render(nm, True, fg), (text_x, r.centery - f_small.get_height() // 2))

                sel_opt = full_opts[max(0, min(b["sub_idx"], len(full_opts) - 1))]
                foot = sel_opt["info"]["desc"] if compact else f"{sel_opt['info']['desc']}  |  Weapons: out of battle"
                screen.blit(f_small.render(_fit_text(foot, f_small, mr.width - 36), True, SOFT_TEXT), (mr.left + 18, mr.bottom - (18 if compact else 22)))

    elif phase == "attack_skillcheck":
        sc = b["atk_sc"]
        mv = sc["move"]
        skillcheck_type = sc["skillcheck_type"]
        if skillcheck_type == "sequence":
            keys = sc["sequence_keys"]
            y = mr.centery
            start_x = mr.centerx - (len(keys) * 30) // 2
            for i, key in enumerate(keys):
                col = STAR_GOLD if i < sc["sequence_index"] else (WHITE if i == sc["sequence_index"] else DIM_GRAY)
                pygame.draw.rect(screen, (0, 0, 0), (start_x + i * 30 - 12, y - 16, 24, 32))
                pygame.draw.rect(screen, col, (start_x + i * 30 - 12, y - 16, 24, 32), width=2)
                key_text = f_small.render(key[:1], True, col)
                screen.blit(key_text, key_text.get_rect(center=(start_x + i * 30, y)))
            lbl = f_small.render("ENTER THE DIRECTION SEQUENCE!", True, WHITE)
            screen.blit(lbl, (mr.centerx - lbl.get_width() // 2, mr.top + (18 if compact else 24)))
        elif skillcheck_type == "rhythm":
            interval = sc["rhythm_interval"]
            pulse = (sc["rhythm_timer"] % interval) / interval
            target_x = mr.left + round(mr.width * 0.5)
            pygame.draw.line(screen, DIM_GRAY, (mr.left + 25, mr.centery), (mr.right - 25, mr.centery), 3)
            pygame.draw.circle(screen, STAR_GOLD, (target_x, mr.centery), 10, width=2)
            cursor_x = mr.left + round(mr.width * abs(pulse * 2 - 1))
            pygame.draw.circle(screen, WHITE, (cursor_x, mr.centery), 6)
            lbl = f_small.render(f"HIT THE BEAT! {sc['rhythm_hits']}/{sc['rhythm_required']}", True, WHITE)
            screen.blit(lbl, (mr.centerx - lbl.get_width() // 2, mr.top + (18 if compact else 24)))
        elif skillcheck_type == "rapid":
            target = sc["rapid_required"]
            hits = sc["rapid_hits"]
            bar = pygame.Rect(mr.left + 28, mr.centery - 12, mr.width - 56, 24)
            pygame.draw.rect(screen, (0, 0, 0), bar)
            pygame.draw.rect(screen, WHITE, bar, width=2)
            fill_w = round(bar.width * hits / max(1, target))
            pygame.draw.rect(screen, STAR_GOLD if hits >= target else ASTRAL_CYAN, (bar.x, bar.y, fill_w, bar.height))
            for i in range(target):
                cx = bar.left + round((i + 1) * bar.width / (target + 1))
                pygame.draw.circle(screen, WHITE, (cx, bar.centery), 3)
            lbl = f_small.render(f"TAP CONFIRM! {hits}/{target}", True, WHITE)
            screen.blit(lbl, (mr.centerx - lbl.get_width() // 2, mr.top + (18 if compact else 24)))
        elif skillcheck_type == "hold":
            bar = pygame.Rect(mr.left + 28, mr.centery - 14, mr.width - 56, 28)
            pygame.draw.rect(screen, (0, 0, 0), bar)
            pygame.draw.rect(screen, WHITE, bar, width=2)
            zone_x = bar.x + round(bar.width * 0.72)
            zone_w = max(18, round(bar.width * 0.40))
            pygame.draw.rect(screen, (120, 120, 120), (zone_x, bar.y + 3, zone_w, bar.height - 6))
            charge_w = round(bar.width * min(1.0, sc["hold_charge"] / max(0.01, sc["hold_required"])))
            pygame.draw.rect(screen, STAR_GOLD if charge_w >= bar.width else ASTRAL_CYAN, (bar.x, bar.y + 5, charge_w, bar.height - 10))
            lbl = f_small.render("HOLD CONFIRM IN THE ZONE!", True, WHITE)
            screen.blit(lbl, (mr.centerx - lbl.get_width() // 2, mr.top + (18 if compact else 24)))
        else:
            track_w = mr.width - (44 if compact else 72)
            track_h = 26 if compact else 34
            track = pygame.Rect(mr.centerx - track_w // 2, mr.centery - track_h // 2 + 12, track_w, track_h)

            pygame.draw.rect(screen, (0, 0, 0), track, border_radius=0)
            for half, col in ((mv["ok_half"], (62, 62, 62)), (mv["good_half"], (132, 132, 132)), (mv["crit_half"], (225, 225, 225))):
                zw = max(8, round(track.width * half))
                pygame.draw.rect(screen, col, (track.centerx - zw // 2, track.y + 2, zw, track.height - 4), border_radius=0)
            pygame.draw.rect(screen, WHITE, track, width=2, border_radius=0)

            _draw_star_4(screen, track.centerx, track.centery, track_h * 0.72, track_h * 0.28, t * 2.0, WHITE, (0, 0, 0))

            half_span = track.width * 0.48
            offset = (1.0 - sc["progress"]) * half_span
            for side in (-1, 1):
                px = round(track.centerx + side * offset)
                col = sc["grade_color"] if sc["stopped"] else WHITE
                pygame.draw.line(screen, (185, 185, 185), (px, track.centery), (px + side * 22, track.centery), 3)
                _draw_star_4(screen, px, track.centery, 11, 4.2, t * 6.0 * side, col, (0, 0, 0))

        if sc["stopped"]:
            stamp = layout["font_stamp"].render(sc["grade"], True, sc["grade_color"])
            screen.blit(stamp, (mr.centerx - stamp.get_width() // 2, mr.top + (12 if compact else 18)))
        elif skillcheck_type == "line":
            lbl = f_small.render("ALIGN COMETS - SPACE / CLICK!", True, WHITE)
            screen.blit(lbl, (mr.centerx - lbl.get_width() // 2, mr.top + (18 if compact else 24)))

    elif phase == "defense_skillcheck":
        sc = b["def_sc"]
        old_clip = screen.get_clip()
        screen.set_clip(mr.inflate(-8, -8))

        cx, cy = mr.centerx, mr.centery + 8
        ring_r = min(mr.height // 2 - 22, 54)
        pygame.draw.circle(screen, (0, 0, 0), (cx, cy), ring_r)
        pygame.draw.circle(screen, WHITE, (cx, cy), ring_r, width=3)
        pygame.draw.circle(screen, (115, 115, 115), (cx, cy), round(ring_r * 1.14), width=1)
        _draw_star_4(screen, cx, cy, 13, 5, t * 2.2, WHITE, (0, 0, 0))

        for shd in sc["shards"]:
            if shd["resolved"] or shd["d"] > 2.8:
                continue
            ang = shd["angle"]
            lx = cx + math.cos(ang) * ring_r * max(0.0, shd["d"])
            ly = cy + math.sin(ang) * ring_r * max(0.0, shd["d"])
            rx = cx + math.cos(ang) * ring_r
            ry = cy + math.sin(ang) * ring_r
            if shd["d"] > 1.0:
                pygame.draw.line(screen, (110, 110, 110), (round(rx), round(ry)), (round(lx), round(ly)), 1)

            near = abs(shd["d"] - 1.0) <= 0.16
            col = WHITE if near else (190, 190, 190)
            if near:
                pygame.draw.circle(screen, WHITE, (round(rx), round(ry)), 7, width=2)
            sx, sy = round(lx), round(ly)
            pts = [
                (sx - math.cos(ang) * 11, sy - math.sin(ang) * 11),
                (sx - math.sin(ang) * 7, sy + math.cos(ang) * 7),
                (sx + math.cos(ang) * 9, sy + math.sin(ang) * 9),
                (sx + math.sin(ang) * 7, sy - math.cos(ang) * 7),
            ]
            pygame.draw.polygon(screen, col, pts)
            pygame.draw.polygon(screen, WHITE, pts, width=1)

        screen.set_clip(old_clip)
        if sc["last_flash"] > 0.0:
            stamp = layout["font_stamp"].render(sc["last_grade"], True, sc["last_color"])
            screen.blit(stamp, (mr.centerx - stamp.get_width() // 2, mr.top + 8))
        else:
            if sc["move"].get("mode") == "song_loudness":
                loudness = sc.get("loudness", 0.0)
                meter_w = 120
                meter_x = mr.centerx - meter_w // 2
                meter_y = mr.top + 10
                pygame.draw.rect(screen, (70, 70, 70), (meter_x, meter_y, meter_w, 7))
                pygame.draw.rect(screen, WHITE, (meter_x, meter_y, round(meter_w * loudness), 7))
                ts = f_small.render("SONG LOUDNESS", True, WHITE)
            else:
                defense_type = sc["skillcheck_type"]
                label = {
                    "hold": "HOLD CONFIRM ON THE RING!",
                    "rapid": "TAP CONFIRM ON THE RING!",
                    "sequence": "ENTER THE DIRECTION SEQUENCE!",
                }.get(defense_type, "DEFLECT ON THE RING - SPACE!")
                ts = f_small.render(label, True, WHITE)
            screen.blit(ts, (mr.centerx - ts.get_width() // 2, mr.top + 10))

    elif phase == "defense_dodge":
        dg = b["dodge"]
        old_clip = screen.get_clip()
        screen.set_clip(mr.inflate(-8, -8))

        step = 32
        for gx in range(mr.left + step, mr.right, step):
            pygame.draw.line(screen, (34, 34, 34), (gx, mr.top), (gx, mr.bottom), 1)
        for gy in range(mr.top + step, mr.bottom, step):
            pygame.draw.line(screen, (34, 34, 34), (mr.left, gy), (mr.right, gy), 1)
        pygame.draw.circle(screen, (58, 58, 58), mr.center, min(mr.width, mr.height) // 3, width=1)

        for tr in dg["trail"]:
            tx = round(mr.left + tr[0] * mr.width)
            ty = round(mr.top + tr[1] * mr.height)
            rr = max(2, round(5 * tr[2]))
            pygame.draw.circle(screen, (150, 150, 150), (tx, ty), rr)

        show_star = dg["invuln"] <= 0.0 or int(dg["invuln"] * 18) % 2 == 0
        if show_star:
            hx = round(mr.left + dg["hx"] * mr.width)
            hy = round(mr.top + dg["hy"] * mr.height)
            _draw_star_4(screen, hx, hy, 11, 4.5, t * 5.0, WHITE, (0, 0, 0))

        for bl in dg["bullets"]:
            bx = round(mr.left + bl["x"] * mr.width)
            by = round(mr.top + bl["y"] * mr.height)
            if bl.get("kind") == "star":
                _draw_star_4(screen, bx, by, bl["r"] + 2, 3.2, t * 6.0, WHITE, (0, 0, 0))
            elif bl.get("kind") == "diamond":
                r = bl["r"]
                pygame.draw.polygon(screen, (190, 190, 190), [(bx, by - r), (bx + r + 2, by), (bx, by + r), (bx - r - 2, by)])
                pygame.draw.polygon(screen, WHITE, [(bx, by - r), (bx + r + 2, by), (bx, by + r), (bx - r - 2, by)], width=1)
            else:
                pygame.draw.circle(screen, WHITE, (bx, by), bl["r"])
                pygame.draw.circle(screen, (40, 40, 40), (bx, by), max(2, bl["r"] - 3))

        screen.set_clip(old_clip)
        rem = max(0.0, dg["duration"] - dg["timer"])
        ts = f_small.render(f"EVADE {rem:.1f}s", True, WHITE)
        screen.blit(ts, (mr.right - ts.get_width() - 14, mr.top + 10))

    # --- 6. Undertale-Style Inverted 2x2 Command Grid ---
    in_cmd = phase in ("menu", "submenu_fight", "submenu_act", "submenu_item")
    for i, (label, icon_kind, _accent, active_fill) in enumerate(CMD_SPECS):
        rect = layout["cmd_rects"][i]
        active = in_cmd and i == b["menu_idx"]
        draw_rect = rect.move(0, -4) if (active and not compact) else rect

        btn_spr, has_active_art = _get_button_sprite(icon_kind, active, draw_rect.size)
        if btn_spr is not None:
            img_rect = btn_spr.get_rect(center=draw_rect.center)
            screen.blit(btn_spr, img_rect)
            if active and not has_active_art:
                pygame.draw.rect(screen, WHITE, img_rect.inflate(4, 4), width=2)
            continue

        fill = (*active_fill, 255) if active else PANEL_FILL
        b_col = WHITE if active else (175, 175, 175)
        fg_col = (0, 0, 0) if active else SOFT_TEXT
        _draw_glass_panel(screen, draw_rect, border_color=b_col, fill_rgba=fill, radius=0, accent=None, border_width=3)

        icon_sz = 9 if compact else 11
        lbl = layout["font_cmd"].render(label, True, fg_col)
        if compact:
            total_w = icon_sz * 2 + 8 + lbl.get_width()
            sx = draw_rect.centerx - total_w // 2
            _draw_cmd_icon(screen, icon_kind, sx + icon_sz, draw_rect.centery, icon_sz, fg_col)
            screen.blit(lbl, (sx + icon_sz * 2 + 8, draw_rect.centery - lbl.get_height() // 2))
        else:
            _draw_cmd_icon(screen, icon_kind, draw_rect.centerx, draw_rect.centery - 11, icon_sz + 2, fg_col)
            screen.blit(lbl, (draw_rect.centerx - lbl.get_width() // 2, draw_rect.centery + 12))

    # --- 7. Shockwaves, Particles & Outlined Floating Numbers ---
    for swv in b["shockwaves"]:
        prog = swv["t"] / swv["dur"]
        rad = max(6, round(swv["r"] * prog))
        alpha = max(0, round((1.0 - prog) * 230))
        ws = pygame.Surface((rad * 2 + 8, rad * 2 + 8), pygame.SRCALPHA)
        pygame.draw.circle(ws, (*swv["color"], alpha), (rad + 4, rad + 4), rad, width=max(1, round(5 * (1.0 - prog))))
        screen.blit(ws, (round(swv["x"]) - rad - 4, round(swv["y"]) - rad - 4))

    for pt in b["particles"]:
        prog = pt["t"] / pt["dur"]
        r = max(1, round(pt["r"] * (1.0 - prog)))
        pygame.draw.circle(screen, pt["color"], (round(pt["x"]), round(pt["y"])), r)

    for fl in b["floats"]:
        prog = fl["t"] / fl["dur"]
        fx = sw // 2 + round(fl["x_rel"] * sw)
        fy = round((ped_y - layout["sprite_h"] // 2 - 20) + fl["y_rel"] * sh - prog * 48)
        ff = layout["font_float"] if fl["big"] else f_main
        surf = ff.render(fl["text"], True, fl["color"])
        outline = ff.render(fl["text"], True, (0, 0, 0))
        tx = fx - surf.get_width() // 2
        for ox, oy in ((-2, 0), (2, 0), (0, -2), (0, 2)):
            screen.blit(outline, (tx + ox, fy + oy))
        screen.blit(surf, (tx, fy))