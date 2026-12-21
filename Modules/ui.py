import math
import pygame
from pathlib import Path

VALID_MODES = ("none", "linear", "smooth", "elastic")

_font_cache = {}
_bg_cache = {}


def draw_background(screen, image_path, fallback_color=(25, 25, 25)):
    """Draws a background image scaled to fit the screen."""
    screen.fill(fallback_color)
    size = screen.get_size()
    path_str = str(image_path)
    key = (path_str, size)

    if key not in _bg_cache:
        if Path(image_path).is_file():
            if path_str not in _bg_cache:
                _bg_cache[path_str] = pygame.image.load(path_str).convert_alpha()
            _bg_cache[key] = _scale_surface(_bg_cache[path_str], size)
        else:
            print(f"[Warning] Background not found at {image_path}.")
            _bg_cache[key] = None

    if _bg_cache[key] is not None:
        screen.blit(_bg_cache[key], (0, 0))


def load_font(font_path=None, size=32):
    """Loads and caches a custom .ttf/.otf font (falls back if missing)."""
    key = (str(font_path) if font_path is not None else None, size)
    if key in _font_cache:
        return _font_cache[key]

    if font_path is not None and Path(font_path).is_file():
        loaded = pygame.font.Font(str(font_path), size)
    else:
        if font_path is not None:
            print(f"[Warning] Font not found at {font_path}. Using default font.")
        loaded = pygame.font.SysFont(None, size)

    _font_cache[key] = loaded
    return loaded


def draw_text(
    screen,
    text,
    x,
    y,
    font=None,
    font_path=None,
    size=32,
    color=(255, 255, 255),
    align="topleft",
    antialias=True,
    bg_color=None,
):
    """Draws text using a preloaded Font or a custom font file. Returns its Rect."""
    active_font = font if font is not None else load_font(font_path, size)
    text_surface = active_font.render(str(text), antialias, color, bg_color)
    text_rect = text_surface.get_rect(**{align: (x, y)})
    screen.blit(text_surface, text_rect)
    return text_rect

def _normalize_mode(mode, allow_none=False):
    if mode is None:
        return None if allow_none else "none"
    cleaned = str(mode).strip().lower()
    if cleaned not in VALID_MODES:
        raise ValueError(
            f"Unknown mode '{mode}'. Use 'None', 'Linear', 'Smooth', or 'Elastic'."
        )
    return cleaned


def _ease(t, mode):
    """Maps animation progress t (0.0 to 1.0) using the selected easing mode."""
    if mode == "none" or t >= 1.0:
        return 1.0
    if t <= 0.0:
        return 0.0
    if mode == "linear":
        return t
    if mode == "smooth":
        # Smoothstep ease-in-out
        return t * t * (3.0 - 2.0 * t)
    if mode == "elastic":
        c4 = (2.0 * math.pi) / 3.0
        return pow(2.0, -10.0 * t) * math.sin((t * 10.0 - 0.75) * c4) + 1.0
    return t


def _create_anim(start_value):
    return {
        "start": float(start_value),
        "current": float(start_value),
        "target": float(start_value),
        "elapsed": 0.0,
        "active": False,
    }


def _step_anim(anim, target, dt, duration, mode):
    target = float(target)

    # Instant jump for "None" mode or zero/negative duration
    if mode == "none" or duration <= 0.0:
        anim["start"] = target
        anim["current"] = target
        anim["target"] = target
        anim["elapsed"] = 0.0
        anim["active"] = False
        return target

    # Start a new transition from the current displayed value if target changed
    if target != anim["target"]:
        anim["start"] = anim["current"]
        anim["target"] = target
        anim["elapsed"] = 0.0
        anim["active"] = True

    if anim["active"]:
        anim["elapsed"] += max(0.0, dt)
        t = min(anim["elapsed"] / duration, 1.0)
        eased_t = _ease(t, mode)
        anim["current"] = anim["start"] + (anim["target"] - anim["start"]) * eased_t
        if t >= 1.0:
            anim["current"] = anim["target"]
            anim["active"] = False

    return anim["current"]


def _scale_surface(surface, size):
    """Uses smoothscale for 24/32-bit surfaces and falls back safely otherwise."""
    if surface.get_bitsize() in (24, 32):
        return pygame.transform.smoothscale(surface, size)
    return pygame.transform.scale(surface, size)


def get_mouse_xy():
    """Returns the current (mouse_x, mouse_y) position."""
    return pygame.mouse.get_pos()


def make_button(
    x,
    y,
    width,
    height,
    text="",
    hover_text=None,
    font=None,
    color=(70, 130, 180),
    hover_color=(100, 160, 210),
    text_color=(255, 255, 255),
    hover_text_color=None,
    border_color=None,
    hover_border_color=None,
    border_width=0,
    border_radius=0,
    image=None,
    hover_image=None,
    scale_image=True,
    hover_offset=(0, 0),
    hover_scale=1.0,
    move_time=0.2,
    scale_time=0.2,
    move_mode="None",
    scale_mode=None,
    text_padding=(12, 8),
    auto_fit_text=True,
):
    """Creates a customizable button with configurable hover animations."""
    return {
        "rect": pygame.Rect(x, y, width, height),
        "text": text,
        "hover_text": hover_text,
        "font": font,
        "color": color,
        "hover_color": hover_color,
        "text_color": text_color,
        "hover_text_color": hover_text_color,
        "border_color": border_color,
        "hover_border_color": hover_border_color,
        "border_width": border_width,
        "border_radius": border_radius,
        "image": image,
        "hover_image": hover_image,
        "scale_image": scale_image,
        "hover_offset": hover_offset,
        "hover_scale": hover_scale,
        "move_time": move_time,
        "scale_time": scale_time,
        "move_mode": _normalize_mode(move_mode, allow_none=False),
        "scale_mode": _normalize_mode(scale_mode, allow_none=True),
        "text_padding": text_padding,
        "auto_fit_text": auto_fit_text,
        "_anim": {
            "dx": _create_anim(0.0),
            "dy": _create_anim(0.0),
            "scale": _create_anim(1.0),
        },
    }

def is_button_hovered(button):
    """Returns True while the mouse cursor is over the button's hitbox."""
    mouse_x, mouse_y = get_mouse_xy()
    return button["rect"].collidepoint(mouse_x, mouse_y)


def is_button_clicked(button, events, mouse_button=1):
    """Returns True on the single frame the button is clicked (1 = left)."""
    for event in events:
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == mouse_button:
            if button["rect"].collidepoint(event.pos):
                return True
    return False


def set_button_pos(button, x, y, center=False):
    """Moves the button's actual position and hitbox."""
    if center:
        button["rect"].center = (x, y)
    else:
        button["rect"].topleft = (x, y)


def set_button_property(button, **kwargs):
    """Updates button properties by name (e.g., color, move_mode, move_time)."""
    for key, value in kwargs.items():
        if key not in button or key.startswith("_"):
            raise KeyError(f"Unknown button property: {key}")
        if key == "move_mode":
            value = _normalize_mode(value, allow_none=False)
        elif key == "scale_mode":
            value = _normalize_mode(value, allow_none=True)
        button[key] = value


def update_button(button, dt):
    """Advances hover movement and scale animations by dt seconds."""
    # Clamp large frame gaps (e.g., dragging the window) to prevent jumps
    dt = min(max(dt, 0.0), 0.1)
    hovered = is_button_hovered(button)

    target_dx, target_dy = button["hover_offset"] if hovered else (0.0, 0.0)
    target_scale = button["hover_scale"] if hovered else 1.0

    move_mode = button["move_mode"]
    scale_mode = move_mode if button["scale_mode"] is None else button["scale_mode"]

    anim = button["_anim"]
    _step_anim(anim["dx"], target_dx, dt, button["move_time"], move_mode)
    _step_anim(anim["dy"], target_dy, dt, button["move_time"], move_mode)
    _step_anim(anim["scale"], target_scale, dt, button["scale_time"], scale_mode)


def draw_button(screen, button, default_font=None, dt=None):
    """Draws the button. Pass dt (seconds) to advance animations automatically,
    or call update_button(button, dt) earlier in the frame."""
    if dt is not None:
        update_button(button, dt)

    hovered = is_button_hovered(button)
    anim = button["_anim"]

    dx = anim["dx"]["current"]
    dy = anim["dy"]["current"]
    current_scale = max(0.01, anim["scale"]["current"])

    # Scale around the button's center while keeping the hitbox fixed
    base_rect = button["rect"]
    draw_w = max(1, round(base_rect.width * current_scale))
    draw_h = max(1, round(base_rect.height * current_scale))
    draw_rect = pygame.Rect(0, 0, draw_w, draw_h)
    draw_rect.center = (round(base_rect.centerx + dx), round(base_rect.centery + dy))

    scaled_radius = max(0, round(button["border_radius"] * current_scale))

    # Sprite mode or solid color mode
    current_image = (
        button["hover_image"]
        if (hovered and button["hover_image"] is not None)
        else button["image"]
    )
    if current_image is not None:
        if button["scale_image"]:
            target_size = draw_rect.size
        else:
            target_size = (
                max(1, round(current_image.get_width() * current_scale)),
                max(1, round(current_image.get_height() * current_scale)),
            )
        img_to_draw = (
            _scale_surface(current_image, target_size)
            if current_image.get_size() != target_size
            else current_image
        )
        img_rect = img_to_draw.get_rect(center=draw_rect.center)
        screen.blit(img_to_draw, img_rect)
    else:
        current_color = (
            button["hover_color"]
            if (hovered and button["hover_color"] is not None)
            else button["color"]
        )
        if current_color is not None:
            pygame.draw.rect(
                screen,
                current_color,
                draw_rect,
                border_radius=scaled_radius,
            )

    # Optional border
    current_border = (
        button["hover_border_color"]
        if (hovered and button["hover_border_color"] is not None)
        else button["border_color"]
    )
    if button["border_width"] > 0 and current_border is not None:
        scaled_border = max(1, round(button["border_width"] * current_scale))
        pygame.draw.rect(
            screen,
            current_border,
            draw_rect,
            width=scaled_border,
            border_radius=scaled_radius,
        )

    # Optional text (safe during hot-reload and won't collapse to 1px)
    current_text = (
        button.get("hover_text")
        if (hovered and button.get("hover_text") is not None)
        else button.get("text", "")
    )
    font = button.get("font") or default_font
    if current_text and font is not None:
        current_text_color = (
            button.get("hover_text_color")
            if (hovered and button.get("hover_text_color") is not None)
            else button.get("text_color", (255, 255, 255))
        )
        text_surface = font.render(current_text, True, current_text_color)
        raw_w, raw_h = text_surface.get_size()

        if raw_w > 0 and raw_h > 0:
            target_w = raw_w * current_scale
            target_h = raw_h * current_scale

            if button.get("auto_fit_text", True):
                pad_x, pad_y = button.get("text_padding", (12, 8))
                max_w = draw_rect.width - pad_x * 2 * current_scale
                max_h = draw_rect.height - pad_y * 2 * current_scale
                if max_w > 0 and max_h > 0:
                    fit_ratio = min(max_w / target_w, max_h / target_h, 1.0)
                    target_w *= fit_ratio
                    target_h *= fit_ratio

            final_size = (max(1, round(target_w)), max(1, round(target_h)))
            if final_size != (raw_w, raw_h):
                text_surface = _scale_surface(text_surface, final_size)

            text_rect = text_surface.get_rect(center=draw_rect.center)
            screen.blit(text_surface, text_rect)