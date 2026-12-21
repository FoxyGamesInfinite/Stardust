from datetime import datetime
import importlib
import json
import math
from pathlib import Path
import pygame
from Modules import battle, dialogue, save_system, states, tilemap, ui
from Modules.rich_text import draw_rich_text
from pathlib import Path


INVENTORY_OPEN_KEYS = (pygame.K_i, pygame.K_TAB)
INVENTORY_TAB_KEYS = (pygame.K_TAB, pygame.K_LEFT, pygame.K_RIGHT, pygame.K_a, pygame.K_d)
_INV_FONT_PATH = Path(__file__).resolve().parent.parent / "Fonts" / "PressStart2P.ttf"
_inv_font_cache = {}


def _get_inv_font(size):
    key = max(8, int(size))
    if key not in _inv_font_cache:
        if _INV_FONT_PATH.exists():
            _inv_font_cache[key] = pygame.font.Font(str(_INV_FONT_PATH), key)
        else:
            _inv_font_cache[key] = pygame.font.SysFont(None, key + 4)
    return _inv_font_cache[key]


def _inv_fit(text, font, max_w):
    text = str(text)
    if max_w <= 0 or font.size(text)[0] <= max_w:
        return text
    out = text
    while out and font.size(out + "..")[0] > max_w:
        out = out[:-1]
    return (out + "..") if out else text[:1]


def _draw_item_icon(screen, item_id, center, selected=False):
    cx, cy = center
    fg = (0, 0, 0) if selected else (255, 255, 255)
    bg = (255, 255, 255) if selected else (45, 45, 45)
    icon = pygame.Rect(cx - 10, cy - 10, 20, 20)
    pygame.draw.rect(screen, bg, icon)
    pygame.draw.rect(screen, fg, icon, width=1)
    if "berry" in item_id:
        pygame.draw.circle(screen, fg, (cx - 3, cy + 2), 5)
        pygame.draw.circle(screen, fg, (cx + 4, cy - 2), 5)
    elif "tea" in item_id:
        pygame.draw.rect(screen, fg, (cx - 5, cy - 3, 10, 11), width=2)
        pygame.draw.arc(screen, fg, (cx + 2, cy - 2, 7, 8), -1.57, 1.57, 2)
    elif "vial" in item_id:
        pygame.draw.polygon(screen, fg, [(cx, cy - 8), (cx - 6, cy + 7), (cx + 6, cy + 7)])
    elif "elixir" in item_id:
        pygame.draw.rect(screen, fg, (cx - 6, cy - 7, 12, 14))
        pygame.draw.rect(screen, bg, (cx - 3, cy - 4, 6, 8))
    else:
        pygame.draw.polygon(screen, fg, [(cx, cy - 8), (cx - 8, cy + 7), (cx + 8, cy + 7)])


_inventory_icon_cache = {}
_inventory_icon_paths = {
    "starlight_wand": "Star_Magic_Wand",
    "comet_blade": "Fire_Magic_Staff",
    "tide_harp": "Water_Spellbook",
    "eclipse_staff": "Dark_Magic_Staff",
    "shotgun": "shotgun",
}


def _load_inventory_icon(icon_name, max_size):
    key = (icon_name, max_size)
    if key in _inventory_icon_cache:
        return _inventory_icon_cache[key]

    icons_dir = BASE_DIR / "Images" / "inventory" / "Icons"
    candidates = list(icons_dir.glob(f"{icon_name}/**/*.png")) if icons_dir.is_dir() else []
    if not candidates:
        candidates = list(icons_dir.glob(f"{icon_name}*.png")) if icons_dir.is_dir() else []
    if not candidates:
        _inventory_icon_cache[key] = None
        return None

    try:
        image = pygame.image.load(str(candidates[0])).convert_alpha()
    except (pygame.error, OSError):
        _inventory_icon_cache[key] = None
        return None

    scale = min(max_size / max(1, image.get_width()), max_size / max(1, image.get_height()))
    size = (max(1, round(image.get_width() * scale)), max(1, round(image.get_height() * scale)))
    image = pygame.transform.smoothscale(image, size)
    _inventory_icon_cache[key] = image
    return image


def _inventory_entry_icon(entry_id, tab, max_size):
    if tab == "weapons":
        icon_name = _inventory_icon_paths.get(entry_id)
        if icon_name:
            return _load_inventory_icon(icon_name, max_size)
    return None


_inventory_outfit_anim_cache = {}


def _draw_south_idle_outfit(screen, outfit_id, center, size, elapsed):
    cache_key = (outfit_id, size)
    anims = _inventory_outfit_anim_cache.get(cache_key)
    if anims is None:
        anims = load_player_sprites(size, size, outfit_id)
        _inventory_outfit_anim_cache[cache_key] = anims
    anim = anims["idle"].get("s")
    if anim is None:
        return
    frame = tilemap.get_gif_frame(anim, elapsed)
    frame = pygame.transform.smoothscale(frame, (size, size))
    screen.blit(frame, frame.get_rect(center=center))


def open_inventory(data):
    """Opens the overworld inventory screen. Blocked during battle."""
    if data.get("battle") is not None or data.get("state") == "battle":
        return False
    data["player_stats"] = battle.normalize_player_stats(data.get("player_stats"))
    cur_state = data.get("state", "explore")
    return_state = "explore" if cur_state in ("inventory", "battle") else cur_state
    data["inventory"] = {
        "tab": "weapons",
        "cursor": 0,
        "msg": "Z/Enter: Equip or Use  |  Tab: Switch  |  I/Esc: Close",
        "return_state": return_state,
        "input_lock": 0.28,
        "open_time": 0.0,
        "anim_time": 0.0,
    }
    data["state"] = "inventory"
    return True


def _inventory_entries(player_stats, tab):
    if tab == "weapons":
        return [wid for wid in player_stats.get("weapons", []) if wid in battle.WEAPONS]
    if tab == "items":
        return [
            (iid, qty)
            for iid, qty in player_stats.get("items", {}).items()
            if iid in battle.ITEMS and qty > 0
        ]
    if tab == "outfits":
        return [oid for oid in player_stats.get("outfits", []) if oid in battle.OUTFITS]
    return []


def _sync_player_outfit(data):
    player = data.get("player")
    stats = data.get("player_stats")
    if player is not None and isinstance(stats, dict):
        outfit = stats.get("equipped_outfit", "traveler")
        if player.get("outfit") != outfit or not player.get("anim_sprites"):
            player["outfit"] = outfit
            player["anim_sprites"] = load_player_sprites(PLAYER_SPRITE_WIDTH, PLAYER_DRAW_HEIGHT, outfit)
            player["sprites"] = {
                d: player["anim_sprites"]["idle"][d]["frames"][0][0] for d in PLAYER_DIRECTIONS
            }
        player["image"] = get_player_frame(player)


def _close_inventory(data):
    inv = data.get("inventory") or {}
    data["inventory"] = None
    data["state"] = inv.get("return_state", "explore")


def update_and_draw_inventory(screen, events, dt, data):
    """Updates and draws the overworld inventory. Returns True if Esc was consumed."""
    inv = data.get("inventory")
    if inv is None:
        data["state"] = "explore"
        return False

    dt = min(max(dt, 0.0), 0.08)
    inv["anim_time"] = inv.get("anim_time", 0.0) + dt
    inv["open_time"] = inv.get("open_time", 0.0) + dt
    inv["input_lock"] = max(0.0, inv.get("input_lock", 0.0) - dt)

    p = battle.normalize_player_stats(data.get("player_stats"))
    data["player_stats"] = p

    esc_consumed = False
    entries = _inventory_entries(p, inv["tab"])
    inv["cursor"] = max(0, min(inv["cursor"], len(entries) - 1)) if entries else 0

    if inv["input_lock"] <= 0.0:
        for ev in events:
            if ev.type != pygame.KEYDOWN:
                continue
            if ev.key == pygame.K_i or ev.key in battle.BACK_KEYS:
                if ev.key == pygame.K_ESCAPE:
                    esc_consumed = True
                _close_inventory(data)
                return esc_consumed
            if ev.key in INVENTORY_TAB_KEYS:
                tabs = ("weapons", "items", "outfits")
                direction = -1 if ev.key in (pygame.K_LEFT, pygame.K_a) else 1
                inv["tab"] = tabs[(tabs.index(inv["tab"]) + direction) % len(tabs)]
                inv["cursor"] = 0
                entries = _inventory_entries(p, inv["tab"])
                inv["msg"] = {
                    "weapons": "Select a weapon to equip.",
                    "items": "Select an item to use.",
                    "outfits": "Select an outfit to wear.",
                }[inv["tab"]]
            elif ev.key in (pygame.K_UP, pygame.K_w) and entries:
                inv["cursor"] = (inv["cursor"] - 1) % len(entries)
            elif ev.key in (pygame.K_DOWN, pygame.K_s) and entries:
                inv["cursor"] = (inv["cursor"] + 1) % len(entries)
            elif ev.key in battle.CONFIRM_KEYS and entries:
                if inv["tab"] == "weapons":
                    wid = entries[inv["cursor"]]
                    _, msg = battle.equip_weapon(data, wid)
                    inv["msg"] = msg
                elif inv["tab"] == "items":
                    iid, _ = entries[inv["cursor"]]
                    _, msg = battle.use_item(data, iid)
                    inv["msg"] = msg
                    entries = _inventory_entries(data["player_stats"], "items")
                    inv["cursor"] = max(0, min(inv["cursor"], max(0, len(entries) - 1)))
                else:
                    oid = entries[inv["cursor"]]
                    _, msg = battle.equip_outfit(data, oid)
                    inv["msg"] = msg
                    _sync_player_outfit(data)

    # Refresh references after any equip/use action
    p = data["player_stats"]
    eq_wid, _ = battle.get_equipped_weapon(p)
    entries = _inventory_entries(p, inv["tab"])

    # Render the inventory off-screen so it can be animated as a single panel.
    base_screen = screen
    inventory_surface = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
    screen = inventory_surface

    # --- Draw (matches battle.py black & white panel style) ---
    sw, sh = screen.get_size()
    overlay = pygame.Surface((sw, sh), pygame.SRCALPHA)
    overlay.fill((0, 0, 0, 190))
    screen.blit(overlay, (0, 0))

    panel_w = sw
    panel_h = sh
    panel = pygame.Rect(0, 0, panel_w, panel_h)
    pygame.draw.rect(screen, (0, 0, 0), panel)
    pygame.draw.rect(screen, (255, 255, 255), panel, width=4)

    compact = panel_h < 620 or panel_w < 900
    f_main = _get_inv_font(14 if compact else 18)
    f_small = _get_inv_font(11 if compact else 14)
    pad = 24 if compact else 36

    # Header: Stats + Tabs
    hdr_y = panel.top + pad
    stats_str = _inv_fit(
        f"{p['name']} LV{p['level']}  HP {p['hp']}/{p['max_hp']}  SD {p['stardust']}/{p['max_stardust']}",
        f_small,
        panel.width - pad * 2,
    )
    screen.blit(f_small.render(stats_str, True, (210, 210, 210)), (panel.left + pad, hdr_y))

    tab_y = hdr_y + f_small.get_height() + 12
    tab_h = 28 if compact else 32
    tabs = (("weapons", "WEAPONS"), ("items", "ITEMS"), ("outfits", "OUTFITS"))
    tab_gap = 8
    tab_w = (panel.width - pad * 2 - tab_gap * (len(tabs) - 1)) // len(tabs)
    for i, (tab_id, label) in enumerate(tabs):
        tr = pygame.Rect(panel.left + pad + i * (tab_w + tab_gap), tab_y, tab_w, tab_h)
        active = inv["tab"] == tab_id
        pygame.draw.rect(screen, (255, 255, 255) if active else (0, 0, 0), tr)
        pygame.draw.rect(screen, (255, 255, 255), tr, width=2)
        fg = (0, 0, 0) if active else (180, 180, 180)
        ts = f_small.render(label, True, fg)
        screen.blit(ts, (tr.centerx - ts.get_width() // 2, tr.centery - ts.get_height() // 2))

    # List box + Message box
    msg_h = max(120, round(panel_h * 0.16))
    list_top = tab_y + tab_h + 12
    list_h = max(80, panel.bottom - pad - msg_h - 10 - list_top)
    list_rect = pygame.Rect(panel.left + pad, list_top, panel.width - pad * 2, list_h)
    pygame.draw.rect(screen, (255, 255, 255), list_rect, width=2)

    msg_rect = pygame.Rect(panel.left + pad, list_rect.bottom + 10, panel.width - pad * 2, msg_h)
    pygame.draw.rect(screen, (255, 255, 255), msg_rect, width=2)

    # Paginated rows
    row_h = max(56, round(panel_h * 0.09))
    max_rows = max(1, (list_rect.height - 16) // row_h)
    start = (inv["cursor"] // max_rows) * max_rows
    visible = entries[start : start + max_rows]

    if not entries:
        empty_s = f_main.render("(Empty)", True, (130, 130, 130))
        screen.blit(
            empty_s,
            (list_rect.centerx - empty_s.get_width() // 2, list_rect.centery - empty_s.get_height() // 2),
        )
    else:
        for i, entry in enumerate(visible):
            idx = start + i
            sel = idx == inv["cursor"]
            row = pygame.Rect(list_rect.left + 8, list_rect.top + 8 + i * row_h, list_rect.width - 16, row_h - 4)
            if sel:
                pygame.draw.rect(screen, (255, 255, 255), row)
            split_x = row.left + round(row.width * 0.38)
            pygame.draw.line(screen, (130, 130, 130) if not sel else (255, 255, 255), (split_x, row.top + 4), (split_x, row.bottom - 4), 1)
            fg = (0, 0, 0) if sel else (255, 255, 255)
            prefix = "> " if sel else "  "

            if inv["tab"] == "weapons":
                wid = entry
                w = battle.WEAPONS[wid]
                tag = " [EQUIPPED]" if wid == eq_wid else ""
                name = f"{prefix}{w['name']}{tag}"
                description = f"{w['type']} - {w['desc']}"
                icon = _inventory_entry_icon(wid, "weapons", max(20, row.height - 8))
            elif inv["tab"] == "items":
                iid, qty = entry
                info = battle.ITEMS[iid]
                name = f"{prefix}{info['name']} x{qty}"
                description = info["desc"]
                icon = _inventory_entry_icon(iid, "items", max(20, row.height - 8))
            else:
                oid = entry
                outfit = battle.OUTFITS[oid]
                tag = " [WORN]" if oid == p.get("equipped_outfit") else ""
                name = f"{prefix}{outfit['name']}{tag}"
                description = outfit["desc"]
                icon = None

            left_center = (row.left + round(row.width * 0.19), row.centery)
            if inv["tab"] == "outfits":
                preview_size = max(24, row.height - 4)
                _draw_south_idle_outfit(screen, oid, left_center, preview_size, inv["anim_time"])
            elif icon is not None:
                screen.blit(icon, icon.get_rect(center=left_center))
            elif inv["tab"] == "items":
                _draw_item_icon(screen, iid, (left_center[0], left_center[1]), sel)

            right_x = split_x + 10
            right_width = row.right - right_x - 8
            name_surf = f_small.render(_inv_fit(name, f_small, right_width), True, fg)
            screen.blit(name_surf, (right_x, row.top + 5))
            desc_surf = f_small.render(_inv_fit(description, f_small, right_width), True, fg)
            screen.blit(desc_surf, (right_x, row.bottom - desc_surf.get_height() - 5))

    # Selected description + action feedback message
    detail = ""
    if entries:
        if inv["tab"] == "weapons":
            detail = battle.WEAPONS[entries[inv["cursor"]]]["desc"]
        elif inv["tab"] == "items":
            iid, _ = entries[inv["cursor"]]
            detail = battle.ITEMS[iid]["desc"]
        else:
            oid = entries[inv["cursor"]]
            detail = battle.OUTFITS[oid]["desc"]

    old_clip = screen.get_clip()
    screen.set_clip(msg_rect.inflate(-4, -4))
    if detail:
        screen.blit(
            f_small.render(_inv_fit(detail, f_small, msg_rect.width - 24), True, (185, 185, 185)),
            (msg_rect.left + 12, msg_rect.top + 10),
        )
    draw_rich_text(
        screen,
        f_small,
        inv["msg"],
        (msg_rect.left + 12, msg_rect.top + (30 if compact else 34)),
        msg_rect.width - 24,
        default_color=(255, 255, 255),
        shadow_color=(0, 0, 0),
        line_spacing=5,
        time_sec=inv["anim_time"],
    )
    screen.set_clip(old_clip)
    open_progress = max(0.0, min(1.0, inv["open_time"] / INVENTORY_OPEN_TIME))
    ease = 1.0 - (1.0 - open_progress) ** 3
    if open_progress < 1.0:
        scaled_w = max(1, round(screen.get_width() * (0.82 + 0.18 * ease)))
        scaled_h = max(1, round(screen.get_height() * (0.82 + 0.18 * ease)))
        animated = pygame.transform.smoothscale(screen, (scaled_w, scaled_h))
        animated.set_alpha(round(255 * ease))
        base_screen.blit(animated, ((base_screen.get_width() - scaled_w) // 2, (base_screen.get_height() - scaled_h) // 2))
    else:
        base_screen.blit(screen, (0, 0))
    return esc_consumed

BASE_DIR = Path(__file__).resolve().parent.parent
FONT_PATH = BASE_DIR / "Fonts" / "PressStart2P.ttf"
FONT_PATH_TITLE = BASE_DIR / "Fonts" / "Starborn.ttf"

MAPS_DIR = BASE_DIR / "Maps"
DEFAULT_MAP_FILE = "start_room.txt"
CHUNK_SIZE = 16
SAVES_DIR = BASE_DIR / "Saves"
SAVE_SLOT_COUNT = 3
CREDITS_PATH = BASE_DIR / "credits.txt"

MENU_BG_PATH = BASE_DIR / "Images" / "bg.jpeg"
LOADING_GIF_PATH = BASE_DIR / "Images" / "loading.gif"
LOADING_ICON_SIZE = 96
LOADING_MARGIN = 32
LOADING_MIN_TIME = 0.65
LOADING_FADE_IN_TIME = 0.45
LOADING_FADE_OUT_TIME = 0.55
INVENTORY_OPEN_TIME = 0.28

PLAYER_IMAGE = BASE_DIR / "Images" / "player.png"
PLAYER_SPRITE_DIR = BASE_DIR / "Images"
PLAYER_DIRECTIONS = ("n", "e", "s", "w", "ne", "nw", "se", "sw")
DIAGONAL_DIRECTION_FALLBACKS = {
    "ne": "n",
    "nw": "n",
    "se": "s",
    "sw": "s",
}
# Configure overall player character animation playback speed.
# 1.0 = normal; 0.5 = half-speed; 2.0 = double-speed.
PLAYER_ANIMATION_SPEED = 1.0
IDLE_ANIMATION_SPEED = PLAYER_ANIMATION_SPEED
WALK_ANIMATION_SPEED = PLAYER_ANIMATION_SPEED
OUTSIDE_BATTLE_STARDUST_REGEN_PER_SECOND = 2
TILE_SIZE = 48
CHARACTER_SCALE = 2
# Sprite size is independent from collision size: the character is drawn large,
# but only its feet/body core should collide (roughly 5/6 x 2/3 of a tile).
PLAYER_SPRITE_WIDTH = round(36 * 1.5 * CHARACTER_SCALE)
PLAYER_DRAW_HEIGHT = round(52 * 2 * CHARACTER_SCALE)
PLAYER_WIDTH = round(TILE_SIZE * 5 / 6)
PLAYER_HITBOX_HEIGHT = round(TILE_SIZE * 2 / 3)
PLAYER_SPEED = 120
RUN_SPEED_MULTIPLIER = 2
CAMERA_SMOOTH = 10.0
ZOOM_DEFAULT = 1.75
ZOOM_MIN = 1
ZOOM_MAX = 1
ZOOM_STEP = 0.25
LOGICAL_VIEW_SIZE = (1280, 720)

RANDOM_ENCOUNTERS = True
BATTLE_FLASH_TIME = 0.34
BATTLE_WIPE_CLOSE_TIME = 0.32
BATTLE_WIPE_OPEN_TIME = 0.30
BATTLE_EXIT_CLOSE_TIME = 0.28
BATTLE_EXIT_OPEN_TIME = 0.30
BATTLE_WIPE_STRIPS = 8
TEST_ENEMIES = ("star_slime", "dust_golem", "ember_wisp")

BUTTON = (227, 227, 227)
BUTTON_HOVER = (248, 255, 118)
BUTTON_EMPTY_BG = (70, 74, 88)
BUTTON_EMPTY_HOVER = (92, 98, 116)
BUTTON_SAVE = (64, 152, 86)
BUTTON_SAVE_HOVER = (86, 186, 110)
BUTTON_DELETE = (165, 58, 58)
BUTTON_DELETE_HOVER = (225, 78, 78)
BUTTON_CONFIRM = (220, 120, 42)
BUTTON_CONFIRM_HOVER = (250, 155, 65)

# ---------------------------------------------------------------------------
# Audio settings & helpers
# ---------------------------------------------------------------------------

AUDIO_DIR = BASE_DIR / "Audio"

MUSIC_TRACKS = {
    "menu": AUDIO_DIR / "stardust_menu.wav",
    "explore": AUDIO_DIR / "stardust_explore.wav",
    "battle": AUDIO_DIR / "stardust_battle.wav",  # optional; falls back cleanly if missing
    "piano_battle": AUDIO_DIR / "piano_song.mp3",
}

MUSIC_VOLUME = {
    "menu": 0.55,
    "explore": 0.55,
    "battle": 0.60,
    "piano_battle": 0.65,
}

SFX_PATHS = {
    "click": AUDIO_DIR / "menu_click.wav",
}

SFX_VOLUME = {
    "click": 0.65,
}

MUSIC_TRACKS = {
    "menu": AUDIO_DIR / "stardust_menu.wav",      # replace with your filename
    "credits": AUDIO_DIR / "stardust_menu.wav",     # optional separate track
    "explore": AUDIO_DIR / "stardust_explore.wav",
    "battle": AUDIO_DIR / "stardust_battle.wav",
    "piano_battle": AUDIO_DIR / "piano_song.mp3",
}

STATE_MUSIC = {
    "menu": "menu",
    "save_slots": "menu",
    "credits": "menu",  # uses the separate track instead of "menu"
    "explore": "explore",
    "dialogue": "explore",
    "inventory": "explore",
    "battle": "battle",
    "fighting": "battle",
}

MUSIC_FADE_OUT_TIME = 0.45   # matches LOADING_FADE_IN_TIME
MUSIC_FADE_IN_TIME = 0.55    # matches LOADING_FADE_OUT_TIME
PAUSE_DUCK_FACTOR = 0.35     # lowers music volume while paused


def init_audio(data):
    """Initializes the mixer (safely) and loads SFX without restarting active music."""
    audio = data.get("_audio")
    if not isinstance(audio, dict):
        audio = {
            "ready": False,
            "current_track": None,
            "current_volume": 0.0,
            "sfx": {},
            "warned_missing": set(),
        }
        data["_audio"] = audio
    else:
        # Clear warnings on hot-reload so newly added files get picked up
        audio["warned_missing"] = set()

    if not pygame.mixer.get_init():
        try:
            pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=512)
        except pygame.error as err:
            print(f"[Warning] Could not initialize audio mixer: {err}")
            audio["ready"] = False
            return audio

    audio["ready"] = True
    audio["sfx"] = {}

    for name, path in SFX_PATHS.items():
        if not path.exists():
            print(f"[Warning] Missing SFX file: {path}")
            continue
        try:
            snd = pygame.mixer.Sound(str(path))
            snd.set_volume(SFX_VOLUME.get(name, 0.7))
            audio["sfx"][name] = snd
        except pygame.error as err:
            print(f"[Warning] Could not load SFX {path}: {err}")

    print("[Audio]", audio["ready"], "SFX:", list(audio["sfx"].keys()), "DIR:", AUDIO_DIR)
    return audio


def play_sfx(data, name):
    """Plays a loaded sound effect by key. Returns True if played."""
    audio = data.get("_audio")
    if not audio or not audio.get("ready"):
        return False
    snd = audio["sfx"].get(name)
    if snd is None:
        return False
    snd.play()
    return True


def _pick_existing_track(audio, key):
    """Returns key if its file exists, otherwise warns once and falls back."""
    if key is None:
        return None
    path = MUSIC_TRACKS.get(key)
    if path is not None and path.exists():
        return key

    if key not in audio["warned_missing"]:
        print(f"[Warning] Missing music track '{key}': {path}")
        audio["warned_missing"].add(key)

    # Keep the current track playing (or fall back to explore) until the track exists
    if key == "battle":
        cur = audio.get("current_track")
        if cur and MUSIC_TRACKS.get(cur, Path()).exists():
            return cur
        if MUSIC_TRACKS["explore"].exists():
            return "explore"
    return None


def _resolve_desired_music(data, audio):
    """Returns (track_key_or_None, is_ducked) for the active game state."""
    state = data.get("state", "menu")
    ducked = False

    if state == "pause":
        ducked = True
        state = data.get("pause_return_state", "explore")
    elif state == "loading":
        job = data.get("loading_job") or {}
        state = job.get("target", "explore")

    desired_key = STATE_MUSIC.get(state)
    if state == "battle" and data.get("battle") and data["battle"].get("enemy", {}).get("id") == "flaming_piano":
        desired_key = "piano_battle"
    return _pick_existing_track(audio, desired_key), ducked


def update_music(data, dt):
    """Non-blocking per-frame music crossfader and pause volume ducker."""
    audio = data.get("_audio")
    if not audio or not audio.get("ready"):
        return

    clamped_dt = min(max(dt, 0.0), 0.1)
    desired_key, ducked = _resolve_desired_music(data, audio)
    base_vol = MUSIC_VOLUME.get(desired_key, 0.55) if desired_key else 0.0
    target_vol = base_vol * (PAUSE_DUCK_FACTOR if ducked else 1.0)

    cur_key = audio["current_track"]
    cur_vol = audio["current_volume"]

    # Switch tracks smoothly: fade out old -> load & start new -> fade in
    if desired_key != cur_key:
        if cur_key is not None and cur_vol > 0.01:
            step = max(MUSIC_VOLUME.get(cur_key, 0.55), 0.1) * (clamped_dt / max(0.01, MUSIC_FADE_OUT_TIME))
            cur_vol = max(0.0, cur_vol - step)
            pygame.mixer.music.set_volume(cur_vol)
            audio["current_volume"] = cur_vol
            return

        if desired_key is None:
            pygame.mixer.music.stop()
            audio["current_track"] = None
            audio["current_volume"] = 0.0
            return

        path = MUSIC_TRACKS[desired_key]
        try:
            pygame.mixer.music.load(str(path))
            pygame.mixer.music.set_volume(0.0)
            pygame.mixer.music.play(-1)
            audio["current_track"] = desired_key
            audio["current_volume"] = 0.0
            cur_vol = 0.0
        except pygame.error as err:
            print(f"[Warning] Could not play music {path}: {err}")
            audio["warned_missing"].add(desired_key)
            audio["current_track"] = None
            audio["current_volume"] = 0.0
            return

    # Ramp toward target volume (handles fade-in and pause duck/unduck)
    if abs(cur_vol - target_vol) > 0.002:
        fade_time = MUSIC_FADE_IN_TIME if target_vol > cur_vol else MUSIC_FADE_OUT_TIME
        rate = max(base_vol, 0.35) / max(0.01, fade_time)
        if cur_vol < target_vol:
            cur_vol = min(target_vol, cur_vol + rate * clamped_dt)
        else:
            cur_vol = max(target_vol, cur_vol - rate * clamped_dt)
        pygame.mixer.music.set_volume(cur_vol)
        audio["current_volume"] = cur_vol

    # pygame.mixer.music can stop without updating game state (for example
    # after a decode/device issue). Keep the active track running.
    if desired_key is not None and pygame.mixer.music.get_busy() is False:
        path = MUSIC_TRACKS.get(desired_key)
        if path is not None and path.exists():
            try:
                pygame.mixer.music.load(str(path))
                pygame.mixer.music.set_volume(audio["current_volume"])
                pygame.mixer.music.play(-1)
            except pygame.error as err:
                print(f"[Warning] Could not restart music {path}: {err}")


# ---------------------------------------------------------------------------
# Public helpers you can call from anywhere (NPCs, triggers, states.py, etc.)
# ---------------------------------------------------------------------------

_CUTSCENE_TRIGGERS = {}


def register_cutscene_trigger(name, callback):
    """Registers a named callback that an editor cutscene trigger step can call."""
    if not callable(callback):
        raise TypeError("cutscene trigger callback must be callable")
    _CUTSCENE_TRIGGERS[str(name).strip()] = callback


def _load_cutscene_entries(cutscene_id, chunk_id=None):
    path = MAPS_DIR / "cutscenes.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, json.JSONDecodeError):
        return None
    chunks = raw.get("chunks", raw) if isinstance(raw, dict) else None
    if not isinstance(chunks, dict):
        return None
    chunk_ids = [str(chunk_id)] if chunk_id is not None else list(chunks.keys())
    for cid in chunk_ids:
        entries = chunks.get(cid, [])
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if isinstance(entry, dict) and str(entry.get("id", "")) == str(cutscene_id):
                steps = entry.get("steps", [])
                return [dict(step) for step in steps if isinstance(step, dict)] if isinstance(steps, list) else []
    return None


def trigger_cutscene(data, cutscene_id, chunk_id=None):
    """Starts a cutscene by ID. Call this from NPC/object code or your own trigger."""
    # Loading transitions own the state and will overwrite any state change made
    # during perform_loading_job. Queue cutscenes requested there until loading
    # has fully completed.
    if data.get("state") == "loading" or data.get("loading_job") is not None:
        data["_pending_cutscene"] = str(cutscene_id)
        data["_pending_cutscene_chunk"] = chunk_id
        data["dialogue"] = None
        return True
    steps = _load_cutscene_entries(cutscene_id, chunk_id)
    if steps is None:
        set_status(data, f"Cutscene '{cutscene_id}' not found.")
        return False
    if data.get("cutscene") is not None:
        return False
    data["dialogue"] = None
    data["_cutscene_return_state"] = data.get("state", "explore")
    data["cutscene"] = {
        "id": str(cutscene_id),
        "steps": steps,
        "index": 0,
        "timer": 0.0,
        "phase": "start",
    }
    set_player_idle(data.get("player"))
    data["state"] = "cutscene"
    return True


def _run_cutscene_code(data, code):
    name = str(code or "").strip()
    if not name:
        return
    if name == "tutorial_battle":
        data["_battle_tutorial"] = {
            "index": 0,
            "lines": [
                "BATTLE BASICS 1/3\nChoose FIGHT to attack, or ACT to try another action.",
                "BATTLE BASICS 2/3\nTime the prompt carefully when attacking to deal stronger damage.",
                "BATTLE BASICS 3/3\nDuring enemy attacks, move to avoid incoming projectiles. Your goal is to survive.",
            ],
        }
        start_battle(data, "star_slime", return_state="cutscene")
        return
    callback = data.get("cutscene_triggers", {}).get(name) if isinstance(data.get("cutscene_triggers"), dict) else None
    if callback is None:
        callback = _CUTSCENE_TRIGGERS.get(name)
    if callable(callback):
        callback(data)
    else:
        set_status(data, f"Cutscene trigger '{name}' is not registered.")


def _cutscene_character(data, character):
    name = str(character or "").strip().lower()
    if name in ("", "player"):
        return data.get("player")
    world = data.get("world")
    if world is None:
        return None
    try:
        chunks = tilemap.get_surrounding_chunks(world, data.get("active_chunk"))
    except (AttributeError, KeyError, TypeError):
        return None
    for cid in chunks.values():
        if not cid:
            continue
        chunk = world.get("built_cache", {}).get(cid)
        if not isinstance(chunk, dict):
            continue
        for obj in chunk.get("object_items", ()):
            if str(obj.get("type", "")).lower() == name:
                return obj
    return None


def _cutscene_advance(data):
    cutscene = data.get("cutscene")
    if not isinstance(cutscene, dict):
        return
    cutscene["index"] = int(cutscene.get("index", 0)) + 1
    cutscene["timer"] = 0.0
    cutscene["phase"] = "start"
    cutscene.pop("_move", None)
    if cutscene["index"] >= len(cutscene.get("steps", [])):
        data["cutscene"] = None
        data["state"] = data.pop("_cutscene_return_state", "explore")

def start_dialogue(data, lines, speaker=None, on_done=None, return_state=None, cps=None, portrait=None):
    """Starts a dialogue box sequence using Images/dialouge_box.png."""
    set_player_idle(data.get("player"))
    return dialogue.start_dialogue(
        data,
        lines,
        speaker=speaker,
        on_done=on_done,
        return_state=return_state,
        cps=cps,
        portrait=portrait,
    )


def start_battle(data, enemy_id="star_slime", on_end=None, return_state=None):
    """Starts a Pokemon-meets-Undertale battle."""
    set_player_idle(data.get("player"))
    if data.get("world") is not None and data.get("active_chunk"):
        enc_cfg = tilemap.get_chunk_encounters(data["world"], data["active_chunk"])
        data["encounter"] = tilemap.reset_encounter_state(
            data.get("encounter"),
            cooldown=enc_cfg["cooldown"],
        )

    if return_state is None:
        source_state = data.get("state", "explore")
        return_state = source_state if source_state in ("explore", "dialogue") else "explore"
    display_surf = pygame.display.get_surface()
    from_surface = display_surf.copy() if display_surf is not None else None
    data["battle_transition"] = {
        "direction": "in",
        "phase": "flash",
        "phase_time": 0.0,
        "from_surface": from_surface,
        "target_state": "battle",
        "enemy_id": enemy_id,
        "on_end": on_end,
        "return_state": return_state,
    }
    data["state"] = "battle_transition"
    return True


def _smoothstep(t):
    t = max(0.0, min(1.0, float(t)))
    return t * t * (3.0 - 2.0 * t)


def _draw_surface_alpha(screen, surf, pos, alpha):
    alpha = max(0, min(255, int(alpha)))
    if alpha <= 0:
        return
    if alpha >= 255:
        screen.blit(surf, pos)
        return
    faded = surf.copy()
    faded.fill((255, 255, 255, alpha), special_flags=pygame.BLEND_RGBA_MULT)
    screen.blit(faded, pos)


def _draw_black_overlay(screen, data, alpha):
    alpha = max(0, min(255, int(alpha)))
    if alpha <= 0:
        return
    size = screen.get_size()
    overlay = data.get("_fade_overlay")
    if overlay is None or overlay.get_size() != size:
        overlay = pygame.Surface(size)
        overlay.fill((0, 0, 0))
        data["_fade_overlay"] = overlay
    overlay.set_alpha(alpha)
    screen.blit(overlay, (0, 0))

def _draw_white_flash(screen, data, alpha):
    alpha = max(0, min(255, int(alpha)))
    if alpha <= 0:
        return
    size = screen.get_size()
    overlay = data.get("_flash_overlay")
    if overlay is None or overlay.get_size() != size:
        overlay = pygame.Surface(size)
        overlay.fill((255, 255, 255))
        data["_flash_overlay"] = overlay
    overlay.set_alpha(alpha)
    screen.blit(overlay, (0, 0))


def _draw_shutter_wipe(screen, progress, color=(0, 0, 0), strips=BATTLE_WIPE_STRIPS):
    sw, sh = screen.get_size()
    p = _smoothstep(progress)
    if p <= 0.0:
        return
    if p >= 1.0:
        screen.fill(color)
        return
    strip_h = math.ceil(sh / strips)
    bar_w = math.ceil(sw * p)
    for i in range(strips):
        y = i * strip_h
        h = min(strip_h, sh - y)
        if h <= 0:
            break
        x = 0 if i % 2 == 0 else sw - bar_w
        pygame.draw.rect(screen, color, (x, y, bar_w, h))


def _blit_scaled_snapshot(screen, surf):
    if surf is None:
        screen.fill((0, 0, 0))
        return
    if surf.get_size() != screen.get_size():
        surf = pygame.transform.smoothscale(surf, screen.get_size())
    screen.blit(surf, (0, 0))


def _start_battle_exit_transition(data, battle_surf, target_state):
    data["battle_transition"] = {
        "direction": "out",
        "phase": "close",
        "phase_time": 0.0,
        "from_surface": battle_surf,
        "target_state": target_state,
        "enemy_id": None,
        "on_end": None,
        "return_state": target_state,
    }
    data["state"] = "battle_transition"


def update_and_draw_battle_transition(screen, dt, data):
    tr = data.get("battle_transition")
    if tr is None:
        data["state"] = "explore"
        return

    dt = min(max(dt, 0.0), 0.08)
    tr["phase_time"] += dt
    phase = tr["phase"]

    if tr["direction"] == "in":
        if phase == "flash":
            t = min(tr["phase_time"] / BATTLE_FLASH_TIME, 1.0)
            _blit_scaled_snapshot(screen, tr["from_surface"])
            pulse = abs(math.sin(t * math.pi * 2.0))
            _draw_white_flash(screen, data, round(pulse * 220))
            if t >= 1.0:
                tr["phase"] = "close"
                tr["phase_time"] = 0.0

        elif phase == "close":
            t = min(tr["phase_time"] / BATTLE_WIPE_CLOSE_TIME, 1.0)
            _blit_scaled_snapshot(screen, tr["from_surface"])
            _draw_shutter_wipe(screen, t)
            if t >= 1.0:
                battle.start_battle(
                    data,
                    enemy_id=tr["enemy_id"],
                    on_end=tr["on_end"],
                    return_state=tr["return_state"],
                )
                # Keep control inside battle_transition until the reveal finishes
                data["state"] = "battle_transition"
                tr["phase"] = "open"
                tr["phase_time"] = 0.0

        elif phase == "open":
            t = min(tr["phase_time"] / BATTLE_WIPE_OPEN_TIME, 1.0)
            b = data.get("battle")
            if b is not None:
                b["anim_time"] += dt
                battle.draw_battle(screen, data)
            else:
                screen.fill((0, 0, 0))
            _draw_shutter_wipe(screen, 1.0 - t)
            if t >= 1.0:
                data["battle_transition"] = None
                data["state"] = "battle"

    else:  # direction == "out"
        if phase == "close":
            t = min(tr["phase_time"] / BATTLE_EXIT_CLOSE_TIME, 1.0)
            _blit_scaled_snapshot(screen, tr["from_surface"])
            _draw_shutter_wipe(screen, t)
            if t >= 1.0:
                tr["phase"] = "open"
                tr["phase_time"] = 0.0

        elif phase == "open":
            t = min(tr["phase_time"] / BATTLE_EXIT_OPEN_TIME, 1.0)
            target = tr.get("target_state", "explore")
            world = data.get("world")
            player = data.get("player")
            if target == "explore" and world is not None:
                tilemap.update_world(world, dt, player=player, active_chunk=data["active_chunk"])
                draw_explore_scene(screen, data)
            elif target == "dialogue" and world is not None:
                tilemap.update_world(world, dt, player=data.get("player"), active_chunk=data["active_chunk"])
                draw_explore_scene(screen, data, show_hud=False)
                dialogue.draw_dialogue(screen, data)
            else:
                screen.fill((0, 0, 0))
            _draw_shutter_wipe(screen, 1.0 - t)
            if t >= 1.0:
                data["battle_transition"] = None
                data["state"] = target


def _draw_wrapped_text(screen, text, font, color, center_x, center_y, max_width, line_gap=10):
    words = text.split()
    lines = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if not current or font.size(candidate)[0] <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    if not lines:
        return

    line_h = font.get_linesize()
    total_h = len(lines) * line_h + (len(lines) - 1) * line_gap
    y = center_y - total_h // 2 + line_h // 2
    for line in lines:
        ui.draw_text(
            screen,
            line,
            x=center_x,
            y=y,
            font=font,
            color=color,
            align="center",
        )
        y += line_h + line_gap


def load_fonts():
    if FONT_PATH.exists() and FONT_PATH_TITLE.exists():
        return {
            "default": pygame.font.Font(str(FONT_PATH), 32),
            "small": pygame.font.Font(str(FONT_PATH), 18),
            "title": pygame.font.Font(str(FONT_PATH_TITLE), 64),
        }
    print(f"[Warning] Font not found in {BASE_DIR / 'Fonts'}. Using default system font.")
    return {
        "default": pygame.font.SysFont(None, 32),
        "small": pygame.font.SysFont(None, 20),
        "title": pygame.font.SysFont(None, 64),
    }


def load_credits():
    try:
        return CREDITS_PATH.read_text(encoding="utf-8").splitlines()
    except OSError:
        return [f"Missing {CREDITS_PATH.name}"]


def load_world():
    return tilemap.create_world(
        MAPS_DIR,
        BASE_DIR,
        tile_size=TILE_SIZE,
        chunk_size=CHUNK_SIZE,
    )


def load_loading_icon():
    return tilemap.load_gif_frames(
        LOADING_GIF_PATH,
        max_size=LOADING_ICON_SIZE,
        warn_missing=True,
        smooth=True,
    )


def _fit_player_size(orig_size, sprite_width, draw_height):
    rw, rh = max(1, orig_size[0]), max(1, orig_size[1])
    max_w = max(1, round(sprite_width))
    max_h = max(1, round(draw_height))
    scale = max_w / rw
    new_h = max(1, round(rh * scale))
    if new_h > max_h:
        scale = max_h / rh
        new_w = max(1, round(rw * scale))
        return (new_w, max_h)
    return (max_w, new_h)


def _static_to_anim(surf):
    return {"frames": [(surf, 1.0)], "total": 1.0}


def _scale_player_surface(path, sprite_width, draw_height):
    if not path.exists():
        return None
    try:
        raw = pygame.image.load(str(path))
        if pygame.display.get_surface() is not None:
            raw = raw.convert_alpha()
        target_size = _fit_player_size(raw.get_size(), sprite_width, draw_height)
        if raw.get_size() == target_size:
            return raw
        return pygame.transform.scale(raw, target_size)
    except (pygame.error, OSError) as err:
        print(f"[Warning] Could not load player image {path}: {err}")
        return None


def _load_player_gif_anim(path, sprite_width, draw_height):
    if not path.exists():
        return None
    anim = tilemap.load_gif_frames(path, size=None, warn_missing=False, smooth=False)
    if anim is None or not anim.get("frames"):
        return None
    first_frame = anim["frames"][0]
    if isinstance(first_frame, tuple):
        first_frame = first_frame[0]
    target_size = _fit_player_size(first_frame.get_size(), sprite_width, draw_height)
    frames = []
    raw_frames = anim["frames"]
    if isinstance(raw_frames[0], tuple):
        frame_items = raw_frames
    else:
        durations = anim.get("durations", [1.0] * len(raw_frames))
        frame_items = list(zip(raw_frames, durations))
    for surf, duration in frame_items:
        if surf.get_size() != target_size:
            surf = pygame.transform.scale(surf, target_size)
        frames.append((surf, duration))
    return {"frames": frames, "total": sum(d for _s, d in frames), "_v2": True}


def _make_placeholder_player(sprite_width, draw_height):
    w = max(1, round(sprite_width))
    h = max(1, round(draw_height))
    surf = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.ellipse(surf, (0, 0, 0, 110), (2, h - 12, max(1, w - 4), 12))
    pygame.draw.rect(surf, (215, 175, 55), (4, 20, max(1, w - 8), max(1, h - 26)), border_radius=4)
    pygame.draw.rect(surf, (255, 230, 100), (4, 4, max(1, w - 8), min(20, max(1, h - 4))), border_radius=6)
    pygame.draw.rect(surf, (25, 25, 25), (10, 14, 4, 5))
    pygame.draw.rect(surf, (25, 25, 25), (max(0, w - 14), 14, 4, 5))
    return surf


def load_player_image(sprite_width, draw_height):
    surf = _scale_player_surface(PLAYER_IMAGE, sprite_width, draw_height)
    if surf is not None:
        return surf
    return _make_placeholder_player(sprite_width, draw_height)


def load_player_sprites(sprite_width, draw_height, outfit="traveler"):
    """Loads directional walk GIFs (char_<d>.gif) and idle GIFs (idle_<d>.gif).

    Fallbacks per direction:
      - walk: char_<d>.gif -> char_<d>.png -> idle_<d>.gif -> idle_<d>.png -> player.png -> placeholder
      - idle: idle_<d>.gif -> idle_<d>.png -> char_<d>.png -> first frame of char_<d>.gif -> player.png -> placeholder
    """
    walk_anims = {}
    idle_anims = {}
    run_anims = {}
    fallback_anim = None

    def get_fallback():
        nonlocal fallback_anim
        if fallback_anim is None:
            fallback_anim = _static_to_anim(load_player_image(sprite_width, draw_height))
        return fallback_anim

    outfit_id = str(battle.OUTFITS.get(outfit, battle.OUTFITS["traveler"]).get("sprite_dir", "traveler"))
    outfit_dir = PLAYER_SPRITE_DIR / "outfits" / outfit_id
    if outfit_id == "traveler" or not outfit_dir.is_dir():
        outfit_dir = PLAYER_SPRITE_DIR

    def outfit_or_default(filename):
        outfit_path = outfit_dir / filename
        if outfit_path.exists():
            return outfit_path
        return PLAYER_SPRITE_DIR / filename

    for d in PLAYER_DIRECTIONS:
        char_gif = _load_player_gif_anim(outfit_or_default(f"char_{d}.gif"), sprite_width, draw_height)
        char_png_surf = _scale_player_surface(outfit_or_default(f"char_{d}.png"), sprite_width, draw_height)
        char_png = _static_to_anim(char_png_surf) if char_png_surf is not None else None

        idle_gif = _load_player_gif_anim(outfit_or_default(f"idle_{d}.gif"), sprite_width, draw_height)
        idle_png_surf = _scale_player_surface(outfit_or_default(f"idle_{d}.png"), sprite_width, draw_height)
        idle_png = _static_to_anim(idle_png_surf) if idle_png_surf is not None else None

        run_gif = _load_player_gif_anim(outfit_or_default(f"run_{d}.gif"), sprite_width, draw_height)
        run_png_surf = _scale_player_surface(outfit_or_default(f"run_{d}.png"), sprite_width, draw_height)
        run_png = _static_to_anim(run_png_surf) if run_png_surf is not None else None

        diagonal_fallback = DIAGONAL_DIRECTION_FALLBACKS.get(d)
        fallback_walk_anim = walk_anims.get(diagonal_fallback) if diagonal_fallback else None
        fallback_idle_anim = idle_anims.get(diagonal_fallback) if diagonal_fallback else None
        fallback_run_anim = run_anims.get(diagonal_fallback) if diagonal_fallback else None
        walk_anim = char_gif or char_png or idle_gif or idle_png or fallback_walk_anim or get_fallback()
        run_anim = run_gif or run_png or walk_anim or fallback_run_anim or get_fallback()

        if idle_gif is not None:
            idle_anim = idle_gif
        elif idle_png is not None:
            idle_anim = idle_png
        elif char_png is not None:
            idle_anim = char_png
        elif char_gif is not None:
            idle_anim = _static_to_anim(char_gif["frames"][0][0])
        elif fallback_idle_anim is not None:
            idle_anim = fallback_idle_anim
        else:
            idle_anim = get_fallback()

        walk_anims[d] = walk_anim
        idle_anims[d] = idle_anim
        run_anims[d] = run_anim

    return {"idle": idle_anims, "walk": walk_anims, "run": run_anims}


def get_player_frame(player):
    facing = player.get("facing", "s")
    anim_sets = player.get("anim_sprites")
    if not anim_sets:
        return player.get("image")
    mode = "run" if player.get("running") else ("walk" if player.get("moving") else "idle")
    group = anim_sets.get(mode) or anim_sets.get("idle") or {}
    anim = group.get(facing) or group.get("s")
    if anim is None:
        return player.get("image")
    elapsed_time = player.get("anim_time", 0.0)
    elapsed_time *= PLAYER_ANIMATION_SPEED
    return tilemap.get_gif_frame(anim, elapsed_time)


def set_player_idle(player):
    if not player:
        return
    if player.get("moving"):
        player["moving"] = False
        player["anim_time"] = 0.0
    player["image"] = get_player_frame(player)


def clamp_player_to_chunk(player, tm):
    max_x = max(0, tm["width"] - player["rect"].width)
    max_y = max(0, tm["height"] - player["rect"].height)
    player["x"] = max(0.0, min(player["x"], float(max_x)))
    player["y"] = max(0.0, min(player["y"], float(max_y)))
    player["rect"].topleft = (round(player["x"]), round(player["y"]))


def make_player(tm, pos=None, facing="s", outfit="traveler"):
    if pos is None:
        spawn_x, spawn_y = tm["spawn"]
        pad_x = (tm["tile_size"] - PLAYER_WIDTH) // 2
        pad_y = (tm["tile_size"] - PLAYER_HITBOX_HEIGHT) // 2
        start_x, start_y = spawn_x + pad_x, spawn_y + pad_y
    else:
        start_x, start_y = pos

    anim_sprites = load_player_sprites(PLAYER_SPRITE_WIDTH, PLAYER_DRAW_HEIGHT, outfit)
    facing = str(facing).lower() if facing else "s"
    if facing not in PLAYER_DIRECTIONS:
        facing = "s"

    rect = pygame.Rect(round(start_x), round(start_y), PLAYER_WIDTH, PLAYER_HITBOX_HEIGHT)
    player = {
        "x": float(rect.x),
        "y": float(rect.y),
        "rect": rect,
        "speed": PLAYER_SPEED,
        "facing": facing,
        "moving": False,
        "running": False,
        "_previous_running": False,
        "anim_time": 0.0,
        "anim_sprites": anim_sprites,
        "sprites": {d: anim_sprites["idle"][d]["frames"][0][0] for d in PLAYER_DIRECTIONS},
        "image": None,
        "outfit": outfit,
    }
    player["image"] = get_player_frame(player)
    clamp_player_to_chunk(player, tm)
    return player


def _zoom_viewport_size(screen, data):
    del screen
    zoom = max(ZOOM_MIN, min(ZOOM_MAX, float(data.get("zoom", ZOOM_DEFAULT))))
    sw, sh = LOGICAL_VIEW_SIZE
    return (max(1, round(sw / zoom)), max(1, round(sh / zoom)))


def _compute_camera_target(screen, world, center_id, player, viewport_size=None):
    sw, sh = viewport_size if viewport_size is not None else screen.get_size()
    chunk_px = world["chunk_px"]
    surrounding = tilemap.get_surrounding_chunks(world, center_id)
    center_tm = world["built_cache"].get(center_id)
    top_pad = center_tm.get("top_pad", 0) if center_tm else 0

    min_x = -chunk_px if surrounding[(-1, 0)] else 0
    max_x = 2 * chunk_px if surrounding[(1, 0)] else chunk_px
    min_y = -chunk_px if surrounding[(0, -1)] else -top_pad
    max_y = 2 * chunk_px if surrounding[(0, 1)] else chunk_px

    span_x = max_x - min_x
    if span_x <= sw:
        tx = (min_x + max_x - sw) / 2.0
    else:
        tx = max(float(min_x), min(player["rect"].centerx - sw / 2.0, float(max_x - sw)))

    span_y = max_y - min_y
    if span_y <= sh:
        ty = (min_y + max_y - sh) / 2.0
    else:
        ty = max(float(min_y), min(player["rect"].centery - sh / 2.0, float(max_y - sh)))

    return tx, ty


def snap_camera(screen, data):
    if data.get("world") is None or data.get("player") is None:
        return
    tx, ty = _compute_camera_target(
        screen,
        data["world"],
        data["active_chunk"],
        data["player"],
        _zoom_viewport_size(screen, data),
    )
    data["cam_x"] = tx
    data["cam_y"] = ty


def update_camera(screen, data, dt):
    tx, ty = _compute_camera_target(
        screen,
        data["world"],
        data["active_chunk"],
        data["player"],
        _zoom_viewport_size(screen, data),
    )
    factor = 1.0 - math.exp(-CAMERA_SMOOTH * min(max(dt, 0.0), 0.1))
    data["cam_x"] += (tx - data["cam_x"]) * factor
    data["cam_y"] += (ty - data["cam_y"]) * factor


def transition_chunk_if_needed(data):
    world = data["world"]
    player = data["player"]
    chunk_px = world["chunk_px"]
    rect = player["rect"]
    switched = False

    for _ in range(4):
        center_id = data["active_chunk"]
        next_id = None
        dx = dy = 0

        if rect.centerx >= chunk_px:
            cand = tilemap.get_neighbor_id(world, center_id, "east")
            if cand:
                next_id, dx = cand, -chunk_px
        elif rect.centerx < 0:
            cand = tilemap.get_neighbor_id(world, center_id, "west")
            if cand:
                next_id, dx = cand, chunk_px

        if next_id is None:
            if rect.centery >= chunk_px:
                cand = tilemap.get_neighbor_id(world, center_id, "south")
                if cand:
                    next_id, dy = cand, -chunk_px
            elif rect.centery < 0:
                cand = tilemap.get_neighbor_id(world, center_id, "north")
                if cand:
                    next_id, dy = cand, chunk_px

        if next_id is None:
            break

        data["active_chunk"] = next_id
        data["map_file"] = next_id
        player["x"] += dx
        player["y"] += dy
        rect.topleft = (round(player["x"]), round(player["y"]))
        data["cam_x"] += dx
        data["cam_y"] += dy
        switched = True

    if switched:
        tilemap.load_active_area(world, data["active_chunk"])


def update_player(player, world, center_id, dt, data):
    keys = pygame.key.get_pressed()
    ctrl_held = pygame.key.get_mods() & pygame.KMOD_CTRL
    shift_held = bool(keys[pygame.K_LSHIFT] or keys[pygame.K_RSHIFT])

    move_x = (keys[pygame.K_d] or keys[pygame.K_RIGHT]) - (keys[pygame.K_a] or keys[pygame.K_LEFT])
    move_y = (
        (0 if ctrl_held else keys[pygame.K_s]) or keys[pygame.K_DOWN]
    ) - (keys[pygame.K_w] or keys[pygame.K_UP])

    prev_x, prev_y = player["x"], player["y"]
    prev_facing = player.get("facing", "s")
    was_moving = bool(player.get("moving", False))

    new_facing = prev_facing
    if move_x or move_y:
        if move_x > 0 and move_y < 0:
            new_facing = "ne"
        elif move_x < 0 and move_y < 0:
            new_facing = "nw"
        elif move_x > 0 and move_y > 0:
            new_facing = "se"
        elif move_x < 0 and move_y > 0:
            new_facing = "sw"
        elif move_x > 0:
            new_facing = "e"
        elif move_x < 0:
            new_facing = "w"
        elif move_y > 0:
            new_facing = "s"
        elif move_y < 0:
            new_facing = "n"

    if move_x and move_y:
        inv = 0.70710678
        move_x *= inv
        move_y *= inv

    dt = min(max(dt, 0.0), 0.05)
    rect = player["rect"]
    speed = player["speed"] * (RUN_SPEED_MULTIPLIER if shift_held else 1.0)
    player["running"] = bool((move_x or move_y) and shift_held)
    solid_rects = tilemap.get_world_solid_rects(world, center_id)

    # Revert the axis when it would enter a solid instead of snapping to the
    # obstacle's edge. Snapping could fling the player across an object (most
    # noticeably a moving NPC) when they were already overlapping it.
    player["x"] += move_x * speed * dt
    rect.x = round(player["x"])
    if any(rect.colliderect(solid) for solid in solid_rects):
        player["x"] = prev_x
        rect.x = round(prev_x)

    player["y"] += move_y * speed * dt
    rect.y = round(player["y"])
    if any(rect.colliderect(solid) for solid in solid_rects):
        player["y"] = prev_y
        rect.y = round(prev_y)

    moved_px = math.hypot(player["x"] - prev_x, player["y"] - prev_y)
    is_moving = moved_px > 0.001

    player["facing"] = new_facing
    player["moving"] = is_moving
    if (
        is_moving != was_moving
        or new_facing != prev_facing
        or bool(player.get("running")) != bool(player.get("_previous_running", False))
    ):
        player["anim_time"] = 0.0
    else:
        player["anim_time"] = player.get("anim_time", 0.0) + dt
    player["_previous_running"] = bool(player.get("running"))
    player["image"] = get_player_frame(player)

    transition_chunk_if_needed(data)
    return moved_px


def set_status(data, text, duration=2.2):
    data["status_msg"] = text
    data["status_timer"] = duration


def refresh_slots(data):
    data["slot_cache"] = save_system.list_slots(SAVES_DIR, SAVE_SLOT_COUNT)
    refresh_slot_buttons(data)


def refresh_slot_buttons(data):
    buttons = data.get("buttons", {})
    mode = data.get("slot_mode", "load")
    confirm_slot = data.get("confirm_slot")
    confirm_delete = data.get("confirm_delete")

    for entry in data.get("slot_cache", ()):
        slot = entry["slot"]
        slot_btn = buttons.get(f"slot_{slot}")
        del_btn = buttons.get(f"delete_{slot}")
        if slot_btn is None:
            continue

        if entry["exists"]:
            saved = entry["data"]
            raw_map = saved.get("chunk_file") or saved.get("map_file") or DEFAULT_MAP_FILE
            map_label = Path(str(raw_map)).stem
            time_label = save_system.format_playtime(saved.get("play_time", 0))
            if mode == "new" and confirm_slot == slot:
                ui.set_button_property(
                    slot_btn,
                    text=f"Overwrite Slot {slot}?",
                    color=BUTTON_CONFIRM,
                    hover_color=BUTTON_CONFIRM_HOVER,
                    text_color=(255, 255, 255),
                )
            else:
                ui.set_button_property(
                    slot_btn,
                    text=f"Slot {slot}: {map_label}  ({time_label})",
                    color=BUTTON,
                    hover_color=BUTTON_HOVER,
                    text_color=(25, 25, 25),
                )
        else:
            if mode == "load":
                ui.set_button_property(
                    slot_btn,
                    text=f"Slot {slot}: Empty",
                    color=BUTTON_EMPTY_BG,
                    hover_color=BUTTON_EMPTY_HOVER,
                    text_color=(190, 195, 210),
                )
            else:
                ui.set_button_property(
                    slot_btn,
                    text=f"Slot {slot}: Empty  (New)",
                    color=BUTTON,
                    hover_color=BUTTON_HOVER,
                    text_color=(25, 25, 25),
                )

        if del_btn is not None:
            if confirm_delete == slot:
                ui.set_button_property(
                    del_btn,
                    text="Sure?",
                    color=BUTTON_CONFIRM,
                    hover_color=BUTTON_CONFIRM_HOVER,
                    text_color=(255, 255, 255),
                )
            else:
                ui.set_button_property(
                    del_btn,
                    text="Del",
                    color=BUTTON_DELETE,
                    hover_color=BUTTON_DELETE_HOVER,
                    text_color=(255, 255, 255),
                )


def sync_layout(screen, data):
    size = screen.get_size()
    if data.get("_layout_size") == size:
        return
    data["_layout_size"] = size

    sw, sh = size
    compact = sh < 620

    # --- Save slots layout ---
    slot_h = 62 if compact else 90
    gap = 78 if compact else 112
    del_w = 78 if compact else 108
    space_x = 12 if compact else 16
    slot_w = max(220, min(640, sw - del_w - space_x - 80))
    total_w = slot_w + space_x + del_w
    start_x = (sw - total_w) // 2
    start_y = max(115 if compact else 190, (sh - (SAVE_SLOT_COUNT * gap)) // 2)

    for i in range(1, SAVE_SLOT_COUNT + 1):
        y = start_y + (i - 1) * gap
        slot_btn = data["buttons"].get(f"slot_{i}")
        del_btn = data["buttons"].get(f"delete_{i}")
        if slot_btn is not None:
            slot_btn["rect"].size = (slot_w, slot_h)
            ui.set_button_pos(slot_btn, start_x, y)
        if del_btn is not None:
            del_btn["rect"].size = (del_w, slot_h)
            ui.set_button_pos(del_btn, start_x + slot_w + space_x, y)

    slots_back = data["buttons"].get("slots_back")
    if slots_back is not None:
        bw = 180 if compact else 260
        bh = 56 if compact else 80
        slots_back["rect"].size = (bw, bh)
        ui.set_button_pos(
            slots_back,
            (sw - bw) // 2,
            min(sh - bh - 24, start_y + SAVE_SLOT_COUNT * gap + 12),
        )

    # --- Pause menu layout ---
    p_panel_w = min(420, sw - 40) if compact else min(500, sw - 60)
    p_btn_w = p_panel_w - (48 if compact else 64)
    p_btn_h = 48 if compact else 64
    p_btn_gap = 12 if compact else 16
    p_header_h = 68 if compact else 92
    p_pad_bottom = 22 if compact else 28
    p_panel_h = p_header_h + 4 * p_btn_h + 3 * p_btn_gap + p_pad_bottom
    p_panel_rect = pygame.Rect((sw - p_panel_w) // 2, (sh - p_panel_h) // 2, p_panel_w, p_panel_h)

    pause_keys = ("pause_resume", "pause_save", "pause_menu", "pause_exit")
    for idx, key in enumerate(pause_keys):
        btn = data["buttons"].get(key)
        if btn is not None:
            btn["rect"].size = (p_btn_w, p_btn_h)
            ui.set_button_pos(
                btn,
                p_panel_rect.centerx - p_btn_w // 2,
                p_panel_rect.top + p_header_h + idx * (p_btn_h + p_btn_gap),
            )

    data["_pause_layout"] = {
        "panel_rect": p_panel_rect,
        "title_y": p_panel_rect.top + (38 if compact else 50),
        "title_size": 36 if compact else 52,
    }

    # --- Save confirmation popup layout ---
    if sw >= 720:
        c_panel_w = min(720, sw - 48)
        c_pad_x = 28
        c_btn_gap = 16
        c_btn_w = (c_panel_w - c_pad_x * 2 - c_btn_gap * 2) // 3
        c_btn_h = 62
        c_text_area_h = 128
        c_pad_bottom = 28
        c_panel_h = c_text_area_h + c_btn_h + c_pad_bottom
        c_panel_rect = pygame.Rect((sw - c_panel_w) // 2, (sh - c_panel_h) // 2, c_panel_w, c_panel_h)

        btn_y = c_panel_rect.bottom - c_pad_bottom - c_btn_h
        for idx, key in enumerate(("confirm_save", "confirm_dont_save", "confirm_cancel")):
            btn = data["buttons"].get(key)
            if btn is not None:
                btn["rect"].size = (c_btn_w, c_btn_h)
                ui.set_button_pos(
                    btn,
                    c_panel_rect.left + c_pad_x + idx * (c_btn_w + c_btn_gap),
                    btn_y,
                )
    else:
        c_panel_w = min(440, sw - 36)
        c_pad_x = 28
        c_btn_gap = 10
        c_btn_w = c_panel_w - c_pad_x * 2
        c_btn_h = 48
        c_text_area_h = 112
        c_pad_bottom = 22
        c_panel_h = c_text_area_h + 3 * c_btn_h + 2 * c_btn_gap + c_pad_bottom
        c_panel_rect = pygame.Rect((sw - c_panel_w) // 2, (sh - c_panel_h) // 2, c_panel_w, c_panel_h)

        for idx, key in enumerate(("confirm_save", "confirm_dont_save", "confirm_cancel")):
            btn = data["buttons"].get(key)
            if btn is not None:
                btn["rect"].size = (c_btn_w, c_btn_h)
                ui.set_button_pos(
                    btn,
                    c_panel_rect.centerx - c_btn_w // 2,
                    c_panel_rect.top + c_text_area_h + idx * (c_btn_h + c_btn_gap),
                )

    data["_confirm_layout"] = {
        "panel_rect": c_panel_rect,
        "text_center": (c_panel_rect.centerx, c_panel_rect.top + c_text_area_h // 2 + 4),
        "text_max_w": c_panel_w - 48,
    }

    snap_camera(screen, data)


def save_current_game(data, silent=False):
    slot = int(data.get("active_slot", 1))
    player = data["player"]
    active_chunk = data["active_chunk"]
    player_stats = battle.normalize_player_stats(data.get("player_stats"))
    payload = {
        "slot": slot,
        "chunk_file": active_chunk,
        "map_file": active_chunk,
        "player_x": round(player["x"], 2),
        "player_y": round(player["y"], 2),
        "player_facing": player.get("facing", "s"),
        "play_time": round(data.get("play_time", 0.0), 1),
        "player_stats": player_stats,
        "equipped_outfit": player_stats.get("equipped_outfit", "traveler"),
        "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    path = save_system.get_slot_path(SAVES_DIR, slot)
    if save_system.save_game(path, payload):
        refresh_slots(data)
        if not silent:
            set_status(data, f"Saved Slot {slot}!")
        return True
    if not silent:
        set_status(data, "Save failed!")
    return False


def open_pause_menu(screen, data):
    if data.get("state") in ("battle", "fighting"):
        return
    data["pause_return_state"] = data["state"]
    data["pause_bg_surface"] = screen.copy()
    data["pause_confirm"] = None
    data["state"] = "pause"


def handle_ingame_hotkeys(screen, events, data, allow_save=True, allow_esc=True):
    for event in events:
        if event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_EQUALS, pygame.K_PLUS, pygame.K_KP_PLUS):
                data["zoom"] = min(ZOOM_MAX, round(float(data.get("zoom", ZOOM_DEFAULT)) + ZOOM_STEP, 2))
            elif event.key in (pygame.K_MINUS, pygame.K_UNDERSCORE, pygame.K_KP_MINUS):
                data["zoom"] = max(ZOOM_MIN, round(float(data.get("zoom", ZOOM_DEFAULT)) - ZOOM_STEP, 2))
            elif allow_save and (
                event.key == pygame.K_F6 or (event.key == pygame.K_s and (event.mod & pygame.KMOD_CTRL))
            ):
                save_current_game(data)
            elif allow_esc and event.key == pygame.K_ESCAPE:
                open_pause_menu(screen, data)
                return
            elif data["state"] == "explore" and event.key == pygame.K_e:
                world = data.get("world")
                player = data.get("player")
                active_chunk = data.get("active_chunk")
                if world is not None and player is not None and active_chunk:
                    chunk_tm = tilemap.load_active_area(world, active_chunk)
                    foot = pygame.Vector2(player["rect"].centerx, player["rect"].bottom)
                    nearby = []
                    for obj in chunk_tm.get("interactables", []):
                        interaction_rect = obj["rect"].inflate(96, 96)
                        closest_x = max(interaction_rect.left, min(round(foot.x), interaction_rect.right))
                        closest_y = max(interaction_rect.top, min(round(foot.y), interaction_rect.bottom))
                        distance = math.hypot(round(foot.x) - closest_x, round(foot.y) - closest_y)
                        if distance <= 48:
                            nearby.append((distance, obj))
                    if nearby:
                        _, obj = min(nearby, key=lambda item: item[0])
                        if obj.get("battle_trigger") and obj.get("battle_enemy"):
                            if not data.get("flaming_piano_defeated"):
                                start_battle(data, obj["battle_enemy"])
                                return
                        speaker = obj.get("speaker")
                        lines = obj.get("lines") or ["..."]
                        dialogue_lines = obj.get("dialogue")
                        if dialogue_lines:
                            start_dialogue(data, dialogue_lines)
                            return
                        start_dialogue(
                            data,
                            [{
                                "speaker": speaker or "Traveler",
                                "character": obj.get("character"),
                                "expression": obj.get("expression"),
                                "text": line,
                            } for line in lines],
                        )
                        return
                return
            elif data["state"] == "explore" and event.key == pygame.K_b:
                # Cycles through the 3 sample enemies on each press
                idx = data.get("_test_enemy_idx", 0) % len(TEST_ENEMIES)
                data["_test_enemy_idx"] = idx + 1
                start_battle(data, TEST_ENEMIES[idx])
                return


def start_loading(screen, data, action, slot=None, save_first=False):
    data["confirm_slot"] = None
    data["confirm_delete"] = None
    data["loading_anim_time"] = 0.0
    data["status_msg"] = ""
    data["status_timer"] = 0.0
    data["loading_job"] = {
        "action": action,
        "slot": int(slot) if slot is not None else int(data.get("active_slot", 1)),
        "save_first": bool(save_first),
        "phase": "fade_in",
        "phase_time": 0.0,
        "frames": 0,
        "min_time": LOADING_MIN_TIME,
        "fade_in_time": LOADING_FADE_IN_TIME,
        "fade_out_time": LOADING_FADE_OUT_TIME,
        "from_surface": screen.copy(),
        "target": "menu" if action == "menu" else "explore",
    }
    data["state"] = "loading"


def perform_loading_job(screen, data, job):
    action = job["action"]
    slot = job["slot"]

    if action == "menu":
        if job.get("save_first"):
            saved_ok = save_current_game(data, silent=True)
            set_status(data, f"Saved Slot {slot}!" if saved_ok else "Save failed!")
        else:
            refresh_slots(data)
        data["dialogue"] = None
        data["battle"] = None
        data["encounter"] = tilemap.make_encounter_state()
        data["pause_confirm"] = None
        data["pause_bg_surface"] = None
        job["target"] = "menu"
        return

    if action == "new":
        data["world"] = load_world()
        start_chunk = data["world"]["start_chunk"]
        data["active_slot"] = slot
        data["active_chunk"] = start_chunk
        data["map_file"] = start_chunk
        data["play_time"] = 0.0
        data["player_stats"] = battle.make_default_player_stats()
        data["dialogue"] = None
        data["battle"] = None
        center_tm = tilemap.load_active_area(data["world"], start_chunk)
        enc_cfg = tilemap.get_chunk_encounters(data["world"], start_chunk)
        data["encounter"] = tilemap.reset_encounter_state(
            data.get("encounter"),
            cooldown=enc_cfg["cooldown"],
        )
        data["player"] = make_player(center_tm)
        snap_camera(screen, data)

        #right here
        
        

        save_current_game(data, silent=True)
        set_status(data, f"Started Slot {slot}!")
        job["target"] = "explore"
        #cutscene point
        trigger_cutscene(data, "tutorial")
        return
    

    path = save_system.get_slot_path(SAVES_DIR, slot)
    saved = save_system.load_game(path)
    if saved is None:
        refresh_slots(data)
        set_status(data, f"Slot {slot} is empty!")
        job["target"] = "save_slots"
        return

    data["world"] = load_world()
    chunk_id = str(saved.get("chunk_file") or saved.get("map_file") or data["world"]["start_chunk"])
    if not tilemap.has_chunk(data["world"], chunk_id):
        print(f"[Warning] Saved chunk '{chunk_id}' not found. Returning to start chunk.")
        chunk_id = data["world"]["start_chunk"]

    data["active_slot"] = slot
    data["active_chunk"] = chunk_id
    data["map_file"] = chunk_id
    saved_stats = dict(saved.get("player_stats") or {})
    if "equipped_outfit" not in saved_stats and saved.get("equipped_outfit"):
        saved_stats["equipped_outfit"] = saved["equipped_outfit"]
    data["player_stats"] = battle.normalize_player_stats(saved_stats)
    data["dialogue"] = None
    data["battle"] = None
    try:
        data["play_time"] = max(0.0, float(saved.get("play_time", 0.0)))
    except (TypeError, ValueError):
        data["play_time"] = 0.0

    center_tm = tilemap.load_active_area(data["world"], chunk_id)
    enc_cfg = tilemap.get_chunk_encounters(data["world"], chunk_id)
    data["encounter"] = tilemap.reset_encounter_state(
        data.get("encounter"),
        cooldown=enc_cfg["cooldown"],
    )
    try:
        pos = (float(saved["player_x"]), float(saved["player_y"]))
    except (KeyError, TypeError, ValueError):
        pos = None

    outfit = data["player_stats"].get("equipped_outfit", "traveler")
    data["player"] = make_player(
        center_tm,
        pos=pos,
        facing=saved.get("player_facing", "s"),
        outfit=outfit,
    )
    _sync_player_outfit(data)
    snap_camera(screen, data)
    set_status(data, f"Loaded Slot {slot}!")
    job["target"] = "explore"

    


def draw_loading_icon(screen, data, alpha=255):
    alpha = max(0, min(255, int(alpha)))
    if alpha <= 0:
        return

    sw, sh = screen.get_size()
    anim = data.get("loading_anim")

    if anim is not None:
        frame = tilemap.get_gif_frame(anim, data.get("loading_anim_time", 0.0))
        x = sw - frame.get_width() - LOADING_MARGIN
        y = sh - frame.get_height() - LOADING_MARGIN
        _draw_surface_alpha(screen, frame, (x, y), alpha)
        return

    radius = 22
    box_size = (radius + 10) * 2
    spinner = pygame.Surface((box_size, box_size), pygame.SRCALPHA)
    cx = cy = box_size // 2
    t = data.get("loading_anim_time", 0.0)
    dot_count = 8
    for i in range(dot_count):
        angle = (i / dot_count) * math.tau + t * 5.0
        px = cx + math.cos(angle) * radius
        py = cy + math.sin(angle) * radius
        brightness = int(70 + (i / (dot_count - 1)) * 185)
        dot_r = 3 if i < dot_count - 2 else 5
        pygame.draw.circle(
            spinner,
            (brightness, brightness, brightness, 255),
            (round(px), round(py)),
            dot_r,
        )

    x = sw - LOADING_MARGIN - box_size
    y = sh - LOADING_MARGIN - box_size
    _draw_surface_alpha(screen, spinner, (x, y), alpha)


def draw_menu_scene(screen, data, dt=0.0):
    ui.draw_text(
        screen,
        "Stardust",
        x=425,
        y=120,
        font_path=FONT_PATH_TITLE,
        size=120,
        color=(255, 230, 100),
        align="center",
    )
    for name in ("new_game", "load_game", "credits", "quit"):
        ui.draw_button(screen, data["buttons"][name], data["font"], dt=dt)


def draw_save_slots_scene(screen, data, dt=0.0):
    sw, sh = screen.get_size()
    mode = data["slot_mode"]
    heading = "New Game" if mode == "new" else "Load Game"
    heading_size = 46 if sh < 620 else 76

    ui.draw_text(
        screen,
        heading,
        x=sw // 2,
        y=46 if sh < 620 else 86,
        font_path=FONT_PATH_TITLE,
        size=heading_size,
        color=(255, 230, 100),
        align="center",
    )

    for entry in data["slot_cache"]:
        slot = entry["slot"]
        slot_btn = data["buttons"][f"slot_{slot}"]
        ui.draw_button(screen, slot_btn, data["fonts"]["small"], dt=dt)

        if entry["exists"]:
            del_btn = data["buttons"][f"delete_{slot}"]
            ui.draw_button(screen, del_btn, data["fonts"]["small"], dt=dt)
            saved_at = entry["data"].get("saved_at")
            if saved_at and sh >= 620:
                ui.draw_text(
                    screen,
                    f"Saved {saved_at}",
                    x=slot_btn["rect"].centerx,
                    y=slot_btn["rect"].bottom - 10,
                    font=data["fonts"]["small"],
                    color=(75, 80, 95),
                    align="midbottom",
                )

    ui.draw_button(screen, data["buttons"]["slots_back"], data["font"], dt=dt)


def draw_explore_scene(screen, data, show_hud=True):
    world = data["world"]
    center_id = data["active_chunk"]
    player = data["player"]
    camera = (data["cam_x"], data["cam_y"])
    viewport_size = _zoom_viewport_size(screen, data)
    world_screen = pygame.Surface(viewport_size).convert()

    tilemap.draw_world_floor(world_screen, world, center_id, camera=camera)
    p_img = player["image"]
    player_item = (
        player["rect"].bottom,
        player["rect"].centerx - p_img.get_width() // 2,
        player["rect"].bottom - p_img.get_height(),
        p_img,
    )
    tilemap.draw_world_depth_sorted(world_screen, world, center_id, entities=[player_item], camera=camera)

    logical_scene = world_screen
    if world_screen.get_size() != LOGICAL_VIEW_SIZE:
        logical_scene = pygame.transform.scale(world_screen, LOGICAL_VIEW_SIZE)

    screen_w, screen_h = screen.get_size()
    scale = min(screen_w / LOGICAL_VIEW_SIZE[0], screen_h / LOGICAL_VIEW_SIZE[1])
    scaled_size = (
        max(1, round(LOGICAL_VIEW_SIZE[0] * scale)),
        max(1, round(LOGICAL_VIEW_SIZE[1] * scale)),
    )
    if scaled_size != (screen_w, screen_h):
        screen.fill((0, 0, 0))
    if scaled_size != LOGICAL_VIEW_SIZE:
        logical_scene = pygame.transform.scale(logical_scene, scaled_size)
    screen.blit(logical_scene, ((screen_w - scaled_size[0]) // 2, (screen_h - scaled_size[1]) // 2))

    if show_hud:
        chunk_label = Path(center_id).stem
        if screen.get_width() < 760:
            hint_text = f"S{data['active_slot']} | E:Talk B:Fight | Esc:Menu"
        else:
            hint_text = f"Slot {data['active_slot']} | {chunk_label} | WASD:Move | E:Talk | B:Fight | F6:Save | Esc:Menu"
        hint = data["fonts"]["small"].render(hint_text, True, (200, 200, 200))
        screen.blit(hint, (16, 16))


def draw_pause_scene(screen, data, dt=0.0):
    screen.fill((0, 0, 0))
    ret = data.get("pause_return_state")
    if ret == "explore" and data.get("world") is not None:
        draw_explore_scene(screen, data)
    elif ret == "dialogue" and data.get("world") is not None:
        draw_explore_scene(screen, data, show_hud=False)
        dialogue.draw_dialogue(screen, data)
    elif ret in ("battle", "fighting") and data.get("battle") is not None:
        battle.draw_battle(screen, data)
    elif data.get("pause_bg_surface") is not None:
        bg_surf = data["pause_bg_surface"]
        if bg_surf.get_size() != screen.get_size():
            bg_surf = pygame.transform.smoothscale(bg_surf, screen.get_size())
        screen.blit(bg_surf, (0, 0))

    _draw_black_overlay(screen, data, 155)

    confirm = data.get("pause_confirm")
    p_layout = data["_pause_layout"]
    p_rect = p_layout["panel_rect"]

    pygame.draw.rect(screen, (30, 34, 48), p_rect, border_radius=14)
    pygame.draw.rect(screen, (125, 135, 165), p_rect, width=3, border_radius=14)

    ui.draw_text(
        screen,
        "Paused",
        x=p_rect.centerx,
        y=p_layout["title_y"],
        font_path=FONT_PATH_TITLE,
        size=p_layout["title_size"],
        color=(255, 230, 100),
        align="center",
    )

    bg_dt = None if confirm is not None else dt
    for key in ("pause_resume", "pause_save", "pause_menu", "pause_exit"):
        ui.draw_button(screen, data["buttons"][key], data["fonts"]["small"], dt=bg_dt)

    if confirm is not None:
        _draw_black_overlay(screen, data, 125)
        c_layout = data["_confirm_layout"]
        c_rect = c_layout["panel_rect"]

        pygame.draw.rect(screen, (36, 40, 56), c_rect, border_radius=14)
        pygame.draw.rect(screen, (255, 230, 100), c_rect, width=3, border_radius=14)

        _draw_wrapped_text(
            screen,
            "Would you like to save your game?",
            font=data["fonts"]["small"],
            color=(255, 255, 255),
            center_x=c_layout["text_center"][0],
            center_y=c_layout["text_center"][1],
            max_width=c_layout["text_max_w"],
        )

        for key in ("confirm_save", "confirm_dont_save", "confirm_cancel"):
            ui.draw_button(screen, data["buttons"][key], data["fonts"]["small"], dt=dt)


def open_save_slots(data, mode):
    data["slot_mode"] = mode
    data["confirm_slot"] = None
    data["confirm_delete"] = None
    refresh_slots(data)
    data["state"] = "save_slots"


def setup(screen):
    data = {
        "state": "menu",
        "font": None,
        "fonts": {},
        "buttons": {},
        "credit_lines": [],
        "active_slot": 1,
        "slot_mode": "load",
        "slot_cache": [],
        "confirm_slot": None,
        "confirm_delete": None,
        "pause_return_state": "explore",
        "pause_confirm": None,
        "pause_bg_surface": None,
        "play_time": 0.0,
        "active_chunk": DEFAULT_MAP_FILE,
        "map_file": DEFAULT_MAP_FILE,
        "world": None,
        "player": None,
        "player_stats": battle.make_default_player_stats(),
        "dialogue": None,
        "cutscene": None,
        "cutscene_triggers": {},
        "battle": None,
        "random_encounters": RANDOM_ENCOUNTERS,
        "encounter": tilemap.make_encounter_state(),
        "_last_state": "menu",
        "cam_x": 0.0,
        "cam_y": 0.0,
        "zoom": ZOOM_DEFAULT,
        "loading_anim": None,
        "loading_anim_time": 0.0,
        "loading_job": None,
        "status_msg": "",
        "status_timer": 0.0,
        "_test_enemy_idx": 0,
        "_layout_size": None,
        "_pause_layout": None,
        "_confirm_layout": None,
        "_fade_overlay": None,
    }
    on_reload(screen, data)
    return data


def on_reload(screen, data):
    importlib.reload(tilemap)
    importlib.reload(save_system)
    importlib.reload(dialogue)
    importlib.reload(battle)
    dialogue.clear_cache()
    battle.clear_cache()

    if data.get("world") is not None:
        data["world"] = load_world()
        active_chunk = data.get("active_chunk") or data.get("map_file")
        if active_chunk:
            data["active_chunk"] = active_chunk
            data["map_file"] = active_chunk

    data.setdefault("_audio", None)
    init_audio(data)

    data.setdefault("active_slot", 1)
    data.setdefault("slot_mode", "load")
    data.setdefault("confirm_slot", None)
    data.setdefault("confirm_delete", None)
    data.setdefault("pause_return_state", "explore")
    data.setdefault("pause_confirm", None)
    data.setdefault("pause_bg_surface", None)
    data.setdefault("play_time", 0.0)
    data.setdefault("active_chunk", data.get("map_file", DEFAULT_MAP_FILE))
    data.setdefault("map_file", data["active_chunk"])
    data["player_stats"] = battle.normalize_player_stats(data.get("player_stats"))
    data.setdefault("dialogue", None)
    data.setdefault("battle", None)
    data.setdefault("random_encounters", RANDOM_ENCOUNTERS)
    data.setdefault("encounter", tilemap.make_encounter_state())
    data.setdefault("_last_state", data.get("state", "menu"))
    data.setdefault("cam_x", 0.0)
    data.setdefault("cam_y", 0.0)
    data.setdefault("zoom", ZOOM_DEFAULT)
    data["zoom"] = max(ZOOM_MIN, min(ZOOM_MAX, float(data["zoom"])))
    data.setdefault("loading_anim_time", 0.0)
    data.setdefault("loading_job", None)
    data.setdefault("status_msg", "")
    data.setdefault("status_timer", 0.0)
    data.setdefault("_test_enemy_idx", 0)
    data["_layout_size"] = None
    data["_fade_overlay"] = None

    data["fonts"] = load_fonts()
    data["font"] = data["fonts"]["default"]
    data["credit_lines"] = load_credits()
    data["loading_anim"] = load_loading_icon()

    # Main menu buttons
    data["buttons"]["new_game"] = ui.make_button(
        x=45, y=285, width=550, height=95, text="New GAme",
        font=data["fonts"]["title"], color=BUTTON, hover_color=BUTTON_HOVER,
        border_radius=10, hover_offset=(0, -8), hover_scale=1.1,
        move_mode="Elastic", move_time=1, scale_time=0.25,
    )
    data["buttons"]["load_game"] = ui.make_button(
        x=45, y=400, width=550, height=95, text="LOAd GAme",
        font=data["fonts"]["title"], color=BUTTON, hover_color=BUTTON_HOVER,
        border_radius=10, hover_offset=(0, -8), hover_scale=1.1,
        move_mode="Elastic", move_time=1, scale_time=0.25,
    )
    data["buttons"]["credits"] = ui.make_button(
        x=45, y=515, width=550, height=95, text="CrEdits",
        font=data["fonts"]["title"], color=BUTTON, hover_color=BUTTON_HOVER,
        border_radius=10, hover_offset=(0, -8), hover_scale=1.1,
        move_mode="Elastic", move_time=1, scale_time=0.25,
    )
    data["buttons"]["quit"] = ui.make_button(
        x=45, y=630, width=550, height=95, text="Quit",
        font=data["fonts"]["title"], color=BUTTON, hover_color=BUTTON_HOVER,
        border_radius=10, hover_offset=(0, -8), hover_scale=1.1,
        move_mode="Elastic", move_time=1, scale_time=0.25,
    )

    data["buttons"]["back"] = ui.make_button(
        x=45, y=580, width=260, height=80, text="Back",
        font=data["fonts"]["title"], color=BUTTON, hover_color=BUTTON_HOVER,
        border_radius=10, hover_offset=(0, -8), hover_scale=1.1,
        move_mode="Elastic", move_time=1, scale_time=0.25,
    )

    for slot in range(1, SAVE_SLOT_COUNT + 1):
        data["buttons"][f"slot_{slot}"] = ui.make_button(
            x=100, y=200 + (slot - 1) * 112, width=600, height=90,
            text=f"Slot {slot}: Empty", font=data["fonts"]["small"],
            color=BUTTON, hover_color=BUTTON_HOVER, text_color=(25, 25, 25),
            border_radius=10, hover_offset=(0, -6), hover_scale=1.04,
            move_mode="Smooth", move_time=0.18, scale_time=0.18,
        )
        data["buttons"][f"delete_{slot}"] = ui.make_button(
            x=720, y=200 + (slot - 1) * 112, width=108, height=90,
            text="Del", font=data["fonts"]["small"],
            color=BUTTON_DELETE, hover_color=BUTTON_DELETE_HOVER,
            text_color=(255, 255, 255), border_radius=10,
            hover_offset=(0, -4), hover_scale=1.06,
            move_mode="Smooth", move_time=0.15, scale_time=0.15,
        )

    data["buttons"]["slots_back"] = ui.make_button(
        x=100, y=580, width=260, height=80, text="Back",
        font=data["fonts"]["title"], color=BUTTON, hover_color=BUTTON_HOVER,
        border_radius=10, hover_offset=(0, -8), hover_scale=1.1,
        move_mode="Elastic", move_time=1, scale_time=0.25,
    )

    pause_specs = (
        ("pause_resume", "Return to Game", BUTTON, BUTTON_HOVER, (25, 25, 25)),
        ("pause_save", "Save", BUTTON_SAVE, BUTTON_SAVE_HOVER, (255, 255, 255)),
        ("pause_menu", "Return to Main Menu", BUTTON, BUTTON_HOVER, (25, 25, 25)),
        ("pause_exit", "Exit Game", BUTTON_DELETE, BUTTON_DELETE_HOVER, (255, 255, 255)),
    )
    for key, label, col, h_col, t_col in pause_specs:
        data["buttons"][key] = ui.make_button(
            x=100, y=100, width=400, height=64, text=label,
            font=data["fonts"]["small"], color=col, hover_color=h_col,
            text_color=t_col, border_radius=10,
            hover_offset=(0, -4), hover_scale=1.04,
            move_mode="Smooth", move_time=0.15, scale_time=0.15,
        )

    confirm_specs = (
        ("confirm_save", "Save", BUTTON_SAVE, BUTTON_SAVE_HOVER, (255, 255, 255)),
        ("confirm_dont_save", "Don't Save", BUTTON_DELETE, BUTTON_DELETE_HOVER, (255, 255, 255)),
        ("confirm_cancel", "Cancel", BUTTON, BUTTON_HOVER, (25, 25, 25)),
    )
    for key, label, col, h_col, t_col in confirm_specs:
        data["buttons"][key] = ui.make_button(
            x=100, y=100, width=180, height=58, text=label,
            font=data["fonts"]["small"], color=col, hover_color=h_col,
            text_color=t_col, border_radius=10,
            hover_offset=(0, -4), hover_scale=1.05,
            move_mode="Smooth", move_time=0.14, scale_time=0.14,
        )

    data["world"] = load_world()
    if not tilemap.has_chunk(data["world"], data["active_chunk"]):
        data["active_chunk"] = data["world"]["start_chunk"]
        data["map_file"] = data["active_chunk"]

    center_tm = tilemap.load_active_area(data["world"], data["active_chunk"])

    if data.get("player") is None:
        data["player"] = make_player(center_tm)
    else:
        outfit = battle.normalize_player_stats(data.get("player_stats")).get("equipped_outfit", "traveler")
        anim_sprites = load_player_sprites(PLAYER_SPRITE_WIDTH, PLAYER_DRAW_HEIGHT, outfit)
        facing = str(data["player"].get("facing", "s") or "s").lower()
        if facing not in PLAYER_DIRECTIONS:
            facing = "s"
        data["player"]["anim_sprites"] = anim_sprites
        data["player"]["sprites"] = {
            d: anim_sprites["idle"][d]["frames"][0][0] for d in PLAYER_DIRECTIONS
        }
        data["player"]["facing"] = facing
        data["player"]["moving"] = False
        data["player"]["anim_time"] = 0.0
        data["player"]["image"] = get_player_frame(data["player"])
        data["player"]["speed"] = PLAYER_SPEED
        data["player"]["rect"].size = (PLAYER_WIDTH, PLAYER_HITBOX_HEIGHT)
        clamp_player_to_chunk(data["player"], center_tm)
    _sync_player_outfit(data)

    refresh_slots(data)
    sync_layout(screen, data)


def draw_status(screen, data):
    if data["status_timer"] > 0 and data["status_msg"]:
        ui.draw_text(
            screen,
            data["status_msg"],
            x=screen.get_width() // 2,
            y=screen.get_height() - 40,
            font=data["fonts"]["small"],
            color=(255, 230, 100),
            align="center",
        )


def update_cutscene(screen, events, dt, data):
    world = data.get("world")
    if world is not None:
        tilemap.update_world(world, dt, player=data.get("player"), active_chunk=data.get("active_chunk"))
        draw_explore_scene(screen, data, show_hud=False)

    cutscene = data.get("cutscene")
    if not isinstance(cutscene, dict):
        data["state"] = data.pop("_cutscene_return_state", "explore")
        return

    if data.get("dialogue") is not None:
        dialogue.update_and_draw(screen, events, dt, data)
        if data.get("dialogue") is None:
            data["state"] = "cutscene"
            _cutscene_advance(data)
        return

    steps = cutscene.get("steps", [])
    index = int(cutscene.get("index", 0))
    if not 0 <= index < len(steps):
        data["cutscene"] = None
        data["state"] = data.pop("_cutscene_return_state", "explore")
        return

    step = steps[index]
    kind = str(step.get("kind", "text")).strip().lower()
    phase = cutscene.get("phase", "start")

    if phase == "start":
        if kind == "dialogue":
            line = {
                "text": str(step.get("text") or ""),
                "speaker": str(step.get("speaker") or ""),
                "character": str(step.get("character") or ""),
                "expression": str(step.get("expression") or ""),
            }
            dialogue.start_dialogue(
                data,
                [line],
                speaker=line["speaker"] or None,
                return_state="cutscene",
                portrait=None,
            )
            data["state"] = "cutscene"
            cutscene["phase"] = "dialogue"
            return
        if kind == "wait":
            try:
                cutscene["_duration"] = max(0.1, float(step.get("seconds", 1.0)))
            except (TypeError, ValueError):
                cutscene["_duration"] = 1.0
            cutscene["timer"] = 0.0
            cutscene["phase"] = "wait"
        elif kind == "trigger":
            code = str(step.get("code") or "").strip()
            _run_cutscene_code(data, code)
            if code == "tutorial_battle":
                cutscene["phase"] = "trigger_wait"
            else:
                _cutscene_advance(data)
            return
        elif kind == "move":
            character = _cutscene_character(data, step.get("character", "player"))
            if character is None:
                _cutscene_advance(data)
                return
            try:
                target_x = float(step.get("x", 0))
                target_y = float(step.get("y", 0))
                duration = max(0.1, float(step.get("duration", 1.0)))
            except (TypeError, ValueError):
                target_x, target_y, duration = 0.0, 0.0, 1.0
            tile_size = int(getattr(tilemap, "TILE_SIZE", 48))
            if character is data.get("player"):
                rect = character.get("rect")
                start = (float(character.get("x", 0)), float(character.get("y", 0)))
                target = ((target_x + 0.5) * tile_size, (target_y + 1.0) * tile_size - (rect.h if rect is not None else 0))
            else:
                start = (float(character.get("ax", character.get("base_ax", 0))), float(character.get("ay", character.get("base_ay", 0))))
                target = ((target_x + 0.5) * tile_size, (target_y + 1.0) * tile_size)
            cutscene["_move"] = {
                "character": step.get("character", "player"),
                "start": start,
                "target": target,
                "duration": duration,
                "elapsed": 0.0,
            }
            cutscene["phase"] = "move"
        else:
            cutscene["phase"] = "text"

    if cutscene.get("phase") == "trigger_wait":
        if data.get("state") == "cutscene":
            cutscene["phase"] = "start"
            _cutscene_advance(data)
        return

    if cutscene.get("phase") == "wait":
        cutscene["timer"] = float(cutscene.get("timer", 0.0)) + max(0.0, dt)
        if cutscene["timer"] >= float(cutscene.get("_duration", 1.0)):
            cutscene.pop("_duration", None)
            _cutscene_advance(data)
        return

    if cutscene.get("phase") == "move":
        move = cutscene.get("_move")
        if not isinstance(move, dict):
            _cutscene_advance(data)
            return
        move["elapsed"] = float(move.get("elapsed", 0.0)) + max(0.0, dt)
        progress = min(1.0, float(move["elapsed"]) / max(0.1, float(move["duration"])))
        sx, sy = move["start"]
        tx, ty = move["target"]
        x = sx + (tx - sx) * progress
        y = sy + (ty - sy) * progress
        character = _cutscene_character(data, move.get("character", "player"))
        if character is data.get("player"):
            character["x"] = x
            character["y"] = y
            character["rect"].topleft = (round(x), round(y))
        elif character is not None:
            character["ax"] = x
            character["ay"] = y
            character["draw_x"] = round(x - float(character.get("w", 0)) / 2.0)
            character["draw_y"] = round(y - float(character.get("h", 0)) + float(character.get("foot_offset", 0)))
            dx, dy = tx - sx, ty - sy
            if abs(dx) >= abs(dy):
                character["direction"] = "e" if dx >= 0 else "w"
            else:
                character["direction"] = "s" if dy >= 0 else "n"
            character["moving"] = progress < 1.0
        if progress >= 1.0:
            if character is not None and character is not data.get("player"):
                character["moving"] = False
            _cutscene_advance(data)
        return

    if cutscene.get("phase") == "text":
        text = str(step.get("text") or "")
        box = pygame.Rect(max(40, screen.get_width() // 2 - 420), screen.get_height() - 190, min(840, screen.get_width() - 80), 150)
        pygame.draw.rect(screen, (18, 22, 34), box, border_radius=10)
        pygame.draw.rect(screen, (255, 230, 100), box, width=2, border_radius=10)
        font = data.get("fonts", {}).get("small")
        if font is not None:
            ui.draw_text(screen, text, x=box.x + 18, y=box.y + 18, font=font, color=(255, 255, 255), align="left")
        if any(ev.type == pygame.KEYDOWN and ev.key in (pygame.K_RETURN, pygame.K_SPACE, pygame.K_z) for ev in events):
            _cutscene_advance(data)


def update_and_draw(screen, events, dt, data):
    if data.get("_pending_cutscene") and data.get("loading_job") is None and data.get("state") not in ("loading",):
        pending_cutscene = data.pop("_pending_cutscene")
        pending_chunk = data.pop("_pending_cutscene_chunk", None)
        trigger_cutscene(data, pending_cutscene, pending_chunk)
    sync_layout(screen, data)
    state = data["state"]

    # Passive Stardust recovery applies outside combat. Use an accumulator so
    # fractional frame timing still produces stable, integer regeneration.
    if state in ("explore", "dialogue", "inventory") and data.get("battle") is None:
        p = battle._ensure_player_stats(data)
        if p["stardust"] < p["max_stardust"]:
            accum = float(data.get("_outside_stardust_regen", 0.0))
            accum += max(0.0, dt) * OUTSIDE_BATTLE_STARDUST_REGEN_PER_SECOND
            gained = int(accum)
            if gained > 0:
                battle.restore_stardust(data, gained)
                accum -= gained
            data["_outside_stardust_regen"] = accum
        else:
            data["_outside_stardust_regen"] = 0.0

    last_state = data.get("_last_state")
    if state == "explore" and last_state in ("battle", "fighting") and data.get("world") is not None:
        enc_cfg = tilemap.get_chunk_encounters(data["world"], data["active_chunk"])
        data["encounter"] = tilemap.reset_encounter_state(
            data.get("encounter"),
            cooldown=enc_cfg["cooldown"],
        )
    data["_last_state"] = state
    update_music(data, dt)

    if state in ("menu", "credits", "save_slots"):
        ui.draw_background(screen, MENU_BG_PATH, fallback_color=(25, 25, 25))
    elif state not in ("loading", "pause"):
        screen.fill((0, 0, 0))

    if state != "loading" and data["status_timer"] > 0:
        data["status_timer"] = max(0.0, data["status_timer"] - dt)

    if state == "battle_transition":
        update_and_draw_battle_transition(screen, dt, data)
        return None

    if state == "menu":
        draw_menu_scene(screen, data, dt=dt)
        if ui.is_button_clicked(data["buttons"]["new_game"], events):
            play_sfx(data, "click")
            open_save_slots(data, "new")
        elif ui.is_button_clicked(data["buttons"]["load_game"], events):
            play_sfx(data, "click")
            open_save_slots(data, "load")
        elif ui.is_button_clicked(data["buttons"]["credits"], events):
            play_sfx(data, "click")
            data["state"] = "credits"
        elif ui.is_button_clicked(data["buttons"]["quit"], events):
            if play_sfx(data, "click"):
                pygame.time.wait(120)
            return False

    elif state == "save_slots":
        draw_save_slots_scene(screen, data, dt=dt)
        if ui.is_button_clicked(data["buttons"]["slots_back"], events):
            play_sfx(data, "click")
            data["confirm_slot"] = None
            data["confirm_delete"] = None
            data["state"] = "menu"
        else:
            mode = data["slot_mode"]
            handled = False
            for entry in data["slot_cache"]:
                slot = entry["slot"]
                if entry["exists"] and ui.is_button_clicked(data["buttons"][f"delete_{slot}"], events):
                    play_sfx(data, "click")
                    if data["confirm_delete"] == slot:
                        save_system.delete_save(entry["path"])
                        data["confirm_delete"] = None
                        data["confirm_slot"] = None
                        refresh_slots(data)
                        set_status(data, f"Deleted Slot {slot}.")
                    else:
                        data["confirm_delete"] = slot
                        data["confirm_slot"] = None
                        refresh_slot_buttons(data)
                        set_status(data, f"Click Sure? to delete Slot {slot}.")
                    handled = True
                    break

                if ui.is_button_clicked(data["buttons"][f"slot_{slot}"], events):
                    play_sfx(data, "click")
                    data["confirm_delete"] = None
                    if mode == "new":
                        if entry["exists"] and data["confirm_slot"] != slot:
                            data["confirm_slot"] = slot
                            refresh_slot_buttons(data)
                            set_status(data, f"Click again to overwrite Slot {slot}.")
                        else:
                            start_loading(screen, data, action="new", slot=slot)
                    else:
                        if entry["exists"]:
                            start_loading(screen, data, action="load", slot=slot)
                        else:
                            set_status(data, f"Slot {slot} is empty!")
                    handled = True
                    break

            if not handled:
                for event in events:
                    if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                        play_sfx(data, "click")
                        data["confirm_slot"] = None
                        data["confirm_delete"] = None
                        data["state"] = "menu"
                        break

    elif state == "pause":
        draw_pause_scene(screen, data, dt=dt)
        confirm = data.get("pause_confirm")
        esc_pressed = any(
            event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE for event in events
        )

        if confirm is not None:
            if esc_pressed or ui.is_button_clicked(data["buttons"]["confirm_cancel"], events):
                play_sfx(data, "click")
                data["pause_confirm"] = None
            elif ui.is_button_clicked(data["buttons"]["confirm_save"], events):
                clicked = play_sfx(data, "click")
                if confirm == "menu":
                    start_loading(screen, data, action="menu", save_first=True)
                elif confirm == "quit":
                    save_current_game(data, silent=True)
                    if clicked:
                        pygame.time.wait(120)
                    return False
            elif ui.is_button_clicked(data["buttons"]["confirm_dont_save"], events):
                clicked = play_sfx(data, "click")
                if confirm == "menu":
                    start_loading(screen, data, action="menu", save_first=False)
                elif confirm == "quit":
                    if clicked:
                        pygame.time.wait(120)
                    return False
        else:
            if esc_pressed or ui.is_button_clicked(data["buttons"]["pause_resume"], events):
                play_sfx(data, "click")
                data["pause_bg_surface"] = None
                data["state"] = data.get("pause_return_state", "explore")
            elif ui.is_button_clicked(data["buttons"]["pause_save"], events):
                play_sfx(data, "click")
                save_current_game(data)
            elif ui.is_button_clicked(data["buttons"]["pause_menu"], events):
                play_sfx(data, "click")
                data["pause_confirm"] = "menu"
            elif ui.is_button_clicked(data["buttons"]["pause_exit"], events):
                play_sfx(data, "click")
                data["pause_confirm"] = "quit"

    elif state == "loading":
        clamped_dt = min(max(dt, 0.0), 0.1)
        data["loading_anim_time"] += clamped_dt

        job = data.get("loading_job")
        if job is None:
            data["state"] = "explore"
        else:
            phase = job.get("phase", "fade_in")

            if phase == "fade_in":
                job["phase_time"] = job.get("phase_time", 0.0) + clamped_dt
                fade_in_dur = max(0.01, float(job.get("fade_in_time", LOADING_FADE_IN_TIME)))
                t = min(job["phase_time"] / fade_in_dur, 1.0)
                bg_alpha = round(_smoothstep(t) * 255)
                icon_t = max(0.0, (t - 0.25) / 0.75)
                icon_alpha = round(_smoothstep(icon_t) * 255)

                from_surf = job.get("from_surface")
                if from_surf is not None:
                    if from_surf.get_size() != screen.get_size():
                        from_surf = pygame.transform.smoothscale(from_surf, screen.get_size())
                    screen.blit(from_surf, (0, 0))
                else:
                    screen.fill((0, 0, 0))

                _draw_black_overlay(screen, data, bg_alpha)
                draw_loading_icon(screen, data, alpha=icon_alpha)

                if t >= 1.0:
                    job["phase"] = "paint"
                    job["phase_time"] = 0.0
                    job["frames"] = 0

            elif phase == "paint":
                screen.fill((0, 0, 0))
                draw_loading_icon(screen, data, alpha=255)
                job["frames"] = job.get("frames", 0) + 1
                if job["frames"] >= 1:
                    job["phase"] = "work"

            elif phase == "work":
                screen.fill((0, 0, 0))
                draw_loading_icon(screen, data, alpha=255)
                perform_loading_job(screen, data, job)
                job["phase"] = "hold"
                job["phase_time"] = 0.0

            elif phase == "hold":
                screen.fill((0, 0, 0))
                draw_loading_icon(screen, data, alpha=255)
                job["phase_time"] = job.get("phase_time", 0.0) + clamped_dt
                if job["phase_time"] >= job.get("min_time", LOADING_MIN_TIME):
                    job["phase"] = "fade_out"
                    job["phase_time"] = 0.0

            elif phase == "fade_out":
                job["phase_time"] = job.get("phase_time", 0.0) + clamped_dt
                fade_out_dur = max(0.01, float(job.get("fade_out_time", LOADING_FADE_OUT_TIME)))
                t = min(job["phase_time"] / fade_out_dur, 1.0)
                bg_alpha = round((1.0 - _smoothstep(t)) * 255)
                icon_t = min(t / 0.65, 1.0)
                icon_alpha = round((1.0 - _smoothstep(icon_t)) * 255)

                target = job.get("target", "explore")
                if target == "explore":
                    screen.fill((0, 0, 0))
                    if data.get("world") is not None:
                        tilemap.update_world(data["world"], dt, player=data.get("player"), active_chunk=data["active_chunk"])
                    draw_explore_scene(screen, data)
                elif target == "menu":
                    ui.draw_background(screen, MENU_BG_PATH, fallback_color=(25, 25, 25))
                    draw_menu_scene(screen, data, dt=0.0)
                else:
                    ui.draw_background(screen, MENU_BG_PATH, fallback_color=(25, 25, 25))
                    draw_save_slots_scene(screen, data, dt=0.0)

                draw_status(screen, data)
                _draw_black_overlay(screen, data, bg_alpha)
                draw_loading_icon(screen, data, alpha=icon_alpha)

                if t >= 1.0:
                    data["loading_job"] = None
                    data["state"] = target

    elif state == "credits":
        center_x = screen.get_width() // 2
        ui.draw_text(
            screen, "Credits", x=center_x, y=120,
            font_path=FONT_PATH_TITLE, size=80, color=(255, 230, 100), align="center",
        )
        for i, line in enumerate(data.get("credit_lines", [])):
            text = line.strip()
            if text:
                ui.draw_text(
                    screen, text, x=center_x, y=260 + i * 55,
                    font=data["fonts"]["small"], color=(255, 255, 255), align="center",
                )
        ui.draw_button(screen, data["buttons"]["back"], data["font"], dt=dt)
        if ui.is_button_clicked(data["buttons"]["back"], events):
            play_sfx(data, "click")
            data["state"] = "menu"

    elif state == "cutscene":
        update_cutscene(screen, events, dt, data)
    elif state == "explore":
        data["play_time"] += min(max(dt, 0.0), 0.1)
        world = data["world"]
        player = data["player"]

        moved_px = update_player(player, world, data["active_chunk"], dt, data)
        tilemap.update_encounter_cooldown(data["encounter"], dt)
        update_camera(screen, data, dt)
        tilemap.update_world(world, dt, player=player, active_chunk=data["active_chunk"])
        draw_explore_scene(screen, data)

        next_state = states.run_explore(screen, events)
        if next_state != "explore":
            data["state"] = next_state
        handle_ingame_hotkeys(screen, events, data)

        if data["state"] == "explore":
            foot_pos = (player["rect"].centerx, player["rect"].bottom - 4)
            triggered_enemy = tilemap.check_random_encounter(
                world,
                data["active_chunk"],
                data["encounter"],
                moved_px,
                foot_pos,
                global_enabled=data.get("random_encounters", RANDOM_ENCOUNTERS),
            )
            if triggered_enemy:
                start_battle(data, triggered_enemy)

        if data["state"] == "explore" and any(
            ev.type == pygame.KEYDOWN and ev.key in INVENTORY_OPEN_KEYS for ev in events
        ):
            open_inventory(data)

    elif state == "dialogue":
        data["play_time"] += min(max(dt, 0.0), 0.1)
        world = data.get("world")
        if world is not None:
            tilemap.update_world(world, dt, player=data.get("player"), active_chunk=data["active_chunk"])
            draw_explore_scene(screen, data, show_hud=False)
        dialogue.update_and_draw(screen, events, dt, data)
        handle_ingame_hotkeys(screen, events, data)

    elif state in ("battle", "fighting"):
        data["play_time"] += min(max(dt, 0.0), 0.1)
        if data.get("battle") is None:
            start_battle(data, "star_slime")
        esc_consumed = battle.update_and_draw(screen, events, dt, data)
        handle_ingame_hotkeys(screen, events, data, allow_save=False, allow_esc=not esc_consumed)

    elif state == "inventory":
        update_and_draw_inventory(screen, events, dt, data)

    if state != "loading":
        draw_status(screen, data)
    return True