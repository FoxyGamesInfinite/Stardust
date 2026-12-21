import inspect
import math
from pathlib import Path
import pygame
from Modules.rich_text import draw_rich_text, parse_rich_text

BASE_DIR = Path(__file__).resolve().parent.parent
BOX_IMAGE_PATH = BASE_DIR / "Images" / "dialogue_box.png"
FONT_PATH = BASE_DIR / "Fonts" / "PressStart2P.ttf"

CONFIRM_KEYS = (pygame.K_z, pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE)
DEFAULT_CPS = 45.0

BLACK = (0, 0, 0)
WHITE = (255, 255, 255)
SOFT_WHITE = (225, 225, 225)

_box_cache = {}
_portrait_cache = {}


def clear_cache():
    """Clears cached dialogue box and portrait surfaces (called on hot reload)."""
    _box_cache.clear()
    _portrait_cache.clear()


def _visible_len(text):
    return sum(1 for ch, _ in parse_rich_text(str(text)) if ch != "\n")


def _load_box_image(size):
    if size in _box_cache:
        return _box_cache[size]
    surf = None
    if BOX_IMAGE_PATH.exists():
        try:
            raw = pygame.image.load(str(BOX_IMAGE_PATH))
            if pygame.display.get_surface() is not None:
                raw = raw.convert_alpha()
            surf = pygame.transform.scale(raw, size)
        except (pygame.error, OSError) as err:
            print(f"[Warning] Could not load dialogue box image {BOX_IMAGE_PATH}: {err}")
    _box_cache[size] = surf
    return surf


def _resolve_portrait_path(portrait):
    p = Path(portrait)
    if p.is_absolute() and p.exists():
        return p
    cand = BASE_DIR / p
    if cand.exists():
        return cand
    cand_img = BASE_DIR / "Images" / p
    if cand_img.exists():
        return cand_img
    return None


def _resolve_expression(character, expression):
    if not character or not expression:
        return None
    expression = str(expression).strip()
    if not expression:
        return None
    if expression.lower() in ("surprised", "surprise"):
        expression_candidates = ("suprised", "surprised", "surprise")
    else:
        expression_candidates = (expression,)

    for candidate in expression_candidates:
        path = BASE_DIR / "Images" / "characters" / str(character) / "Expressions" / f"{candidate}.png"
        if path.exists():
            return path
    return None


def _load_portrait(portrait, max_size):
    if portrait is None:
        return None
    if isinstance(portrait, pygame.Surface):
        rw, rh = max(1, portrait.get_width()), max(1, portrait.get_height())
        scale = min(max_size / rw, max_size / rh)
        return pygame.transform.scale(portrait, (max(1, round(rw * scale)), max(1, round(rh * scale))))

    key = (str(portrait), int(max_size))
    if key in _portrait_cache:
        return _portrait_cache[key]

    surf = None
    path = _resolve_portrait_path(portrait)
    if path is not None:
        try:
            raw = pygame.image.load(str(path))
            if pygame.display.get_surface() is not None:
                raw = raw.convert_alpha()
            rw, rh = max(1, raw.get_width()), max(1, raw.get_height())
            scale = min(max_size / rw, max_size / rh)
            surf = pygame.transform.scale(raw, (max(1, round(rw * scale)), max(1, round(rh * scale))))
        except (pygame.error, OSError) as err:
            print(f"[Warning] Could not load portrait {path}: {err}")
    _portrait_cache[key] = surf
    return surf


def _normalize_line(entry, default_speaker, default_portrait, default_cps):
    if isinstance(entry, dict):
        text = str(entry.get("text", ""))
        speaker = entry.get("speaker", default_speaker)
        portrait = entry.get("portrait", default_portrait)
        character = entry.get("character")
        expression = entry.get("expression")
        node_id = entry.get("id")
        choices = entry.get("choices", [])
        trigger = entry.get("trigger")
        trigger_on = str(entry.get("trigger_on", "enter")).lower()
        next_node = entry.get("next")
        if character is None and speaker:
            known_character = str(speaker).strip()
            if known_character.lower() in ("traveler", "stella"):
                known_character = "Stella"
            if (BASE_DIR / "Images" / "characters" / known_character).is_dir():
                character = known_character
        if character is None and expression:
            character = "Stella"
        if expression:
            expression_portrait = _resolve_expression(character, expression)
            if expression_portrait is not None:
                portrait = expression_portrait
        cps = float(entry.get("cps", default_cps))
    else:
        text = str(entry)
        speaker = default_speaker
        portrait = default_portrait
        cps = float(default_cps)
        node_id = None
        choices = []
        trigger = None
        trigger_on = "enter"
        next_node = None
    return {
        "text": text,
        "speaker": speaker,
        "portrait": portrait,
        "character": character if isinstance(entry, dict) else None,
        "expression": expression if isinstance(entry, dict) else None,
        "id": node_id,
        "choices": choices if isinstance(choices, list) else [],
        "trigger": trigger,
        "trigger_on": trigger_on,
        "next": next_node,
        "cps": max(1.0, cps),
    }


def _invoke_on_done(on_done, data):
    if not callable(on_done):
        return
    try:
        sig = inspect.signature(on_done)
        accepts_arg = any(
            p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.VAR_POSITIONAL)
            for p in sig.parameters.values()
        )
    except (ValueError, TypeError):
        accepts_arg = False
    if accepts_arg:
        on_done(data)
    else:
        on_done()


def _execute_trigger(trigger, data):
    if trigger is None:
        return
    triggers = trigger if isinstance(trigger, list) else [trigger]
    for action in triggers:
        if isinstance(action, str):
            action = {"action": action}
        if not isinstance(action, dict):
            continue

        kind = str(action.get("action", action.get("type", ""))).lower()
        if kind in ("give_weapon", "add_weapon"):
            weapon_id = action.get("weapon") or action.get("id")
            stats = data.get("player_stats")
            if weapon_id and isinstance(stats, dict):
                owned = stats.setdefault("weapons", [])
                if weapon_id not in owned:
                    owned.append(str(weapon_id))
        elif kind in ("give_outfit", "add_outfit"):
            outfit_id = action.get("outfit") or action.get("id")
            stats = data.get("player_stats")
            if outfit_id and isinstance(stats, dict):
                owned = stats.setdefault("outfits", [])
                if outfit_id not in owned:
                    owned.append(str(outfit_id))
        elif kind in ("give_item", "add_item"):
            item_id = action.get("item") or action.get("id")
            stats = data.get("player_stats")
            if item_id and isinstance(stats, dict):
                items = stats.setdefault("items", {})
                items[item_id] = int(items.get(item_id, 0)) + int(action.get("qty", action.get("quantity", 1)))
        elif kind in ("set_flag", "set"):
            key = action.get("key") or action.get("flag")
            if key:
                data[str(key)] = action.get("value", True)
        elif kind == "clear_flag":
            key = action.get("key") or action.get("flag")
            if key:
                data.pop(str(key), None)


def _compute_box_rect(screen):
    sw, sh = screen.get_size()
    margin_x = max(12, min(32, round(sw * 0.025)))
    box_w = sw - margin_x * 2
    box_h = max(160, min(300, round(sh * 0.34)))
    box_x = (sw - box_w) // 2
    box_y = sh - box_h - max(12, round(sh * 0.025))
    return pygame.Rect(box_x, box_y, box_w, box_h)


def start_dialogue(data, lines, speaker=None, on_done=None, return_state=None, cps=None, portrait=None):
    """Starts a rich-text dialogue sequence using Images/dialouge_box.png or an Undertale B&W fallback."""
    if isinstance(lines, (str, dict)):
        raw_lines = [lines]
    else:
        raw_lines = list(lines or [])
    if not raw_lines:
        return False

    use_cps = DEFAULT_CPS if cps is None else float(cps)
    norm_lines = [_normalize_line(item, speaker, portrait, use_cps) for item in raw_lines]

    if return_state is None:
        current = data.get("state", "explore")
        return_state = "explore" if current == "dialogue" else current

    data["dialogue"] = {
        "lines": norm_lines,
        "index": 0,
        "revealed": 0.0,
        "time": 0.0,
        "return_state": return_state,
        "on_done": on_done,
        "choice_index": 0,
        "_triggered": set(),
    }
    if norm_lines:
        initial = norm_lines[0]
        if initial["trigger"] is not None and initial["trigger_on"] == "enter":
            _execute_trigger(initial["trigger"], data)
            data["dialogue"]["_triggered"].add(0)
    data["state"] = "dialogue"
    return True


def draw_dialogue(screen, data):
    """Draws the active dialogue box (also called directly by game.py while paused)."""
    dlg = data.get("dialogue")
    if dlg is None or not dlg.get("lines"):
        return

    idx = max(0, min(dlg["index"], len(dlg["lines"]) - 1))
    entry = dlg["lines"][idx]
    rect = _compute_box_rect(screen)

    box_img = _load_box_image(rect.size)
    if box_img is not None:
        screen.blit(box_img, rect.topleft)
    else:
        pygame.draw.rect(screen, BLACK, rect, border_radius=0)
        pygame.draw.rect(screen, WHITE, rect, width=4, border_radius=0)

    pad_x = max(36, round(rect.width * 0.065))
    pad_y = max(24, round(rect.height * 0.20))
    text_x = rect.left + pad_x
    text_y = rect.top + pad_y
    text_right = rect.right - pad_x

    avatar_size = max(96, min(180, round(rect.height * 0.72)))
    avatar_center = (
        rect.left + round(avatar_size * 0.34),
        rect.top - round(avatar_size * 0.18),
    )
    avatar_rect = pygame.Rect(0, 0, avatar_size, avatar_size)
    avatar_rect.center = avatar_center
    if entry["portrait"] is not None:
        p_surf = _load_portrait(entry["portrait"], avatar_size - 18)
        if p_surf is not None:
            pygame.draw.circle(screen, (20, 20, 20), avatar_rect.center, avatar_size // 2)
            pygame.draw.circle(screen, WHITE, avatar_rect.center, avatar_size // 2, 3)
            screen.blit(p_surf, p_surf.get_rect(center=avatar_rect.center))
    elif entry["portrait"] is None:
        pygame.draw.circle(screen, (20, 20, 20), avatar_rect.center, avatar_size // 2)
        pygame.draw.circle(screen, WHITE, avatar_rect.center, avatar_size // 2, 3)

    max_w = max(80, text_right - text_x)
    if FONT_PATH.exists():
        body_font = pygame.font.Font(str(FONT_PATH), 14)
    else:
        body_font = pygame.font.SysFont(None, 16)

    if entry["speaker"]:
        draw_rich_text(
            screen,
            body_font,
            str(entry["speaker"]),
            (text_x, text_y),
            max_w,
            default_color=WHITE,
            shadow_color=BLACK,
            line_spacing=3,
            time_sec=dlg["time"],
        )
        text_y += body_font.get_linesize() + 10

    draw_rich_text(
        screen,
        body_font,
        entry["text"],
        (text_x, text_y),
        max_w,
        default_color=SOFT_WHITE,
        shadow_color=BLACK,
        line_spacing=5,
        time_sec=dlg["time"],
        max_chars=int(dlg["revealed"]),
    )

    choices = entry["choices"]
    if choices and int(dlg["revealed"]) >= _visible_len(entry["text"]):
        choice_y = min(rect.bottom - pad_y - len(choices) * (body_font.get_linesize() + 6), text_y + body_font.get_linesize() * 3)
        for i, choice in enumerate(choices):
            label = (" > " if i == dlg["choice_index"] else "   ") + str(choice.get("text", ""))
            draw_rich_text(
                screen,
                body_font,
                label,
                (text_x, choice_y + i * (body_font.get_linesize() + 6)),
                text_right - text_x,
                default_color=WHITE if i == dlg["choice_index"] else SOFT_WHITE,
                shadow_color=BLACK,
                line_spacing=3,
                time_sec=dlg["time"],
            )

    if int(dlg["revealed"]) >= _visible_len(entry["text"]):
        bob = round(math.sin(dlg["time"] * 7.5) * 3.0)
        cx = rect.right - pad_x - 6
        cy = rect.bottom - pad_y - 4 + bob
        pygame.draw.polygon(screen, WHITE, [(cx - 7, cy - 6), (cx + 7, cy - 6), (cx, cy + 5)])


def update_and_draw(screen, events, dt, data):
    """Advances typewriter reveal, handles confirm/advance input, and renders the box."""
    dlg = data.get("dialogue")
    if dlg is None or not dlg.get("lines"):
        return

    dt = min(max(float(dt), 0.0), 0.1)
    dlg["time"] += dt

    entry = dlg["lines"][dlg["index"]]
    full_len = _visible_len(entry["text"])
    if dlg["revealed"] < full_len:
        dlg["revealed"] = min(float(full_len), dlg["revealed"] + entry["cps"] * dt)

    advance = any(
        (ev.type == pygame.KEYDOWN and ev.key in CONFIRM_KEYS)
        or (ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1)
        for ev in events
    )
    choice_up = any(ev.type == pygame.KEYDOWN and ev.key in (pygame.K_UP, pygame.K_w) for ev in events)
    choice_down = any(ev.type == pygame.KEYDOWN and ev.key in (pygame.K_DOWN, pygame.K_s) for ev in events)
    choices = entry["choices"]
    if choices and int(dlg["revealed"]) >= full_len:
        dlg["choice_index"] = (dlg["choice_index"] + (1 if choice_down else -1 if choice_up else 0)) % len(choices)

    if advance:
        if int(dlg["revealed"]) < full_len:
            dlg["revealed"] = float(full_len)
        elif choices:
            choice = choices[max(0, min(dlg["choice_index"], len(choices) - 1))]
            _execute_trigger(choice.get("trigger"), data)
            next_node = choice.get("next")
            if next_node in (None, "", "end"):
                ret = dlg["return_state"]
                on_done = dlg["on_done"]
                data["dialogue"] = None
                data["state"] = ret
                _invoke_on_done(on_done, data)
                return

            target = None
            for i, line in enumerate(dlg["lines"]):
                if line["id"] == next_node:
                    target = i
                    break
            if target is None and isinstance(next_node, int) and 0 <= next_node < len(dlg["lines"]):
                target = next_node
            if target is None:
                target = dlg["index"] + 1 if dlg["index"] + 1 < len(dlg["lines"]) else len(dlg["lines"])
            if target >= len(dlg["lines"]):
                ret = dlg["return_state"]
                on_done = dlg["on_done"]
                data["dialogue"] = None
                data["state"] = ret
                _invoke_on_done(on_done, data)
                return
            dlg["index"] = target
            dlg["revealed"] = 0.0
            dlg["choice_index"] = 0
            entered = dlg["lines"][target]
            if entered["trigger"] is not None and entered["trigger_on"] == "enter" and target not in dlg["_triggered"]:
                _execute_trigger(entered["trigger"], data)
                dlg["_triggered"].add(target)
        else:
            if entry["trigger"] is not None and entry["trigger_on"] == "complete" and dlg["index"] not in dlg["_triggered"]:
                _execute_trigger(entry["trigger"], data)
                dlg["_triggered"].add(dlg["index"])
            next_node = entry["next"]
            if next_node in (None, ""):
                next_node = dlg["index"] + 1
            if next_node in ("end",):
                ret = dlg["return_state"]
                on_done = dlg["on_done"]
                data["dialogue"] = None
                data["state"] = ret
                _invoke_on_done(on_done, data)
                return
            target = None
            for i, line in enumerate(dlg["lines"]):
                if line["id"] == next_node:
                    target = i
                    break
            if target is None and isinstance(next_node, int) and 0 <= next_node < len(dlg["lines"]):
                target = next_node
            if target is None or target >= len(dlg["lines"]):
                ret = dlg["return_state"]
                on_done = dlg["on_done"]
                data["dialogue"] = None
                data["state"] = ret
                _invoke_on_done(on_done, data)
                return
            dlg["index"] = target
            dlg["revealed"] = 0.0
            entered = dlg["lines"][target]
            if entered["trigger"] is not None and entered["trigger_on"] == "enter" and target not in dlg["_triggered"]:
                _execute_trigger(entered["trigger"], data)
                dlg["_triggered"].add(target)

    draw_dialogue(screen, data)