import colorsys
import math
import re
import pygame

COLORS = {
    "black": (0, 0, 0),
    "dark_blue": (0, 0, 170),
    "dark_green": (0, 150, 0),
    "dark_aqua": (0, 145, 145),
    "dark_red": (170, 0, 0),
    "dark_purple": (145, 0, 145),
    "gold": (215, 130, 0),
    "gray": (115, 115, 115),
    "dark_gray": (75, 75, 75),
    "blue": (55, 85, 235),
    "green": (40, 185, 65),
    "aqua": (0, 175, 195),
    "red": (225, 45, 45),
    "light_purple": (210, 65, 210),
    "yellow": (225, 185, 0),
    "white": (245, 245, 250),
    # Friendly aliases
    "pink": (255, 105, 180),
    "cyan": (0, 195, 215),
    "orange": (240, 125, 25),
    "purple": (145, 70, 220),
}

EFFECT_ALIASES = {
    "bold": "bold",
    "b": "bold",
    "italic": "italic",
    "i": "italic",
    "underline": "underline",
    "u": "underline",
    "strikethrough": "strike",
    "strike": "strike",
    "s": "strike",
    "shake": "shake",
    "wave": "wave",
    "rainbow": "rainbow",
    "glitch": "glitch",
    "obfuscated": "glitch",
    "k": "glitch",
}

_GLITCH_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789#@$%&*"
_TAG_SPLIT_RE = re.compile(r"(<[^<>]+>)")


def _fresh_state(default_color):
    return {
        "color": default_color,
        "bold": False,
        "italic": False,
        "underline": False,
        "strike": False,
        "shake": False,
        "wave": False,
        "rainbow": False,
        "glitch": False,
    }


def _parse_hex_color(tag):
    if not tag.startswith("#"):
        return None
    h = tag[1:]
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        return None
    try:
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    except ValueError:
        return None


def parse_rich_text(text, default_color=(20, 22, 35)):
    """Return a list of (char, state_dict) tuples with inline tags applied."""
    state = _fresh_state(default_color)
    out = []

    for chunk in _TAG_SPLIT_RE.split(text):
        if not chunk:
            continue

        if chunk.startswith("<") and chunk.endswith(">"):
            tag = chunk[1:-1].strip().lower()

            if tag in ("clear", "reset"):
                state = _fresh_state(default_color)
                continue

            if tag.startswith("/"):
                inner = tag[1:].strip()
                if inner == "color" or inner in COLORS or _parse_hex_color(inner) is not None:
                    state["color"] = default_color
                    continue
                if inner in EFFECT_ALIASES:
                    state[EFFECT_ALIASES[inner]] = False
                    continue

            if tag in COLORS:
                state["color"] = COLORS[tag]
                continue

            hex_col = _parse_hex_color(tag)
            if hex_col is not None:
                state["color"] = hex_col
                continue

            if tag in EFFECT_ALIASES:
                state[EFFECT_ALIASES[tag]] = True
                continue

        # Normal text or unrecognized angle-bracket text (kept literally)
        for ch in chunk:
            out.append((ch, state.copy()))

    return out


def _wrap_rich_lines(font, chars, max_width):
    paragraphs = [[]]
    for ch, st in chars:
        if ch == "\n":
            paragraphs.append([])
        else:
            paragraphs[-1].append((ch, st))

    def char_w(ch, st):
        font.set_bold(st["bold"])
        font.set_italic(st["italic"])
        return font.size(ch)[0]

    lines = []
    for para in paragraphs:
        if not para:
            lines.append([])
            continue

        runs = []
        cur_run = []
        cur_is_space = para[0][0].isspace()
        for item in para:
            is_space = item[0].isspace()
            if is_space != cur_is_space:
                runs.append((cur_is_space, cur_run))
                cur_run = [item]
                cur_is_space = is_space
            else:
                cur_run.append(item)
        if cur_run:
            runs.append((cur_is_space, cur_run))

        cur_line = []
        cur_w = 0
        for is_space, run in runs:
            run_w = sum(char_w(ch, st) for ch, st in run)
            if not cur_line and is_space:
                continue
            if max_width <= 0 or cur_w + run_w <= max_width:
                cur_line.extend(run)
                cur_w += run_w
            elif is_space:
                lines.append(cur_line)
                cur_line = []
                cur_w = 0
            else:
                if cur_line:
                    lines.append(cur_line)
                    cur_line = []
                    cur_w = 0
                for ch, st in run:
                    cw = char_w(ch, st)
                    if cur_line and cur_w + cw > max_width:
                        lines.append(cur_line)
                        cur_line = [(ch, st)]
                        cur_w = cw
                    else:
                        cur_line.append((ch, st))
                        cur_w += cw

        if cur_line:
            lines.append(cur_line)

    return lines


def draw_rich_text(
    surface,
    font,
    text,
    pos,
    max_width,
    default_color=(20, 22, 35),
    shadow_color=None,
    line_spacing=4,
    time_sec=None,
    max_chars=None,
    shake_amp=1.0,
):
    """Draw word-wrapped, tag-formatted text and return the bottom y position."""
    if not text:
        return pos[1]

    if time_sec is None:
        time_sec = pygame.time.get_ticks() / 1000.0

    orig_bold = font.get_bold()
    orig_italic = font.get_italic()
    line_h = font.get_linesize() + line_spacing
    char_h = font.get_height()
    deco_thick = max(1, char_h // 14)

    try:
        chars = parse_rich_text(text, default_color=default_color)
        lines = _wrap_rich_lines(font, chars, max_width)
        cur_bold = font.get_bold()
        cur_italic = font.get_italic()

        x0, y = pos
        idx = 0
        drawn = 0

        for line in lines:
            x = x0
            for ch, st in line:
                if max_chars is not None and drawn >= max_chars:
                    return y

                if cur_bold != st["bold"]:
                    font.set_bold(st["bold"])
                    cur_bold = st["bold"]
                if cur_italic != st["italic"]:
                    font.set_italic(st["italic"])
                    cur_italic = st["italic"]

                base_w = font.size(ch)[0]

                if st["rainbow"]:
                    hue = (time_sec * 0.65 - idx * 0.04) % 1.0
                    r, g, b = colorsys.hsv_to_rgb(hue, 0.85, 1.0)
                    color = (
                        max(0, min(255, round(r * 255))),
                        max(0, min(255, round(g * 255))),
                        max(0, min(255, round(b * 255))),
                    )
                else:
                    color = st["color"]

                draw_ch = ch
                if st["glitch"] and not ch.isspace():
                    g_step = int(time_sec * 18)
                    pick = abs(int(math.sin(g_step * 17.1 + idx * 53.7) * 10000)) % len(_GLITCH_CHARS)
                    draw_ch = _GLITCH_CHARS[pick]

                ox = 0.0
                oy = 0.0
                if st["shake"]:
                    step = int(time_sec * 28)
                    ox += math.sin(step * 12.9898 + idx * 78.233) * shake_amp
                    oy += math.cos(step * 93.9898 + idx * 41.213) * shake_amp
                if st["wave"]:
                    oy += math.sin(time_sec * 6.0 + idx * 0.65) * 3.0

                dx = round(x + ox)
                dy = round(y + oy)

                if not ch.isspace():
                    if shadow_color is not None:
                        s_surf = font.render(draw_ch, True, shadow_color)
                        surface.blit(s_surf, (dx + 1, dy + 1))
                    surf = font.render(draw_ch, True, color)
                    surface.blit(surf, (dx, dy))

                if st["underline"]:
                    uy = dy + char_h - 2
                    pygame.draw.line(surface, color, (dx, uy), (dx + base_w, uy), deco_thick)
                if st["strike"]:
                    sy = dy + char_h // 2
                    pygame.draw.line(surface, color, (dx, sy), (dx + base_w, sy), deco_thick)

                x += base_w
                idx += 1
                drawn += 1

            y += line_h
            idx += 1

        return y
    finally:
        font.set_bold(orig_bold)
        font.set_italic(orig_italic)