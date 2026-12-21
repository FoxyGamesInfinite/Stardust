import importlib
import os
import traceback
import pygame
from Modules import ui, states, game_dev as game

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE_DIR)
WATCHED_MODULES = [ui, states, game]
module_mtimes = {mod: os.path.getmtime(mod.__file__) for mod in WATCHED_MODULES}


def reload_changed_modules(game_data, screen, force=False):
    for mod in WATCHED_MODULES:
        try:
            current_mtime = os.path.getmtime(mod.__file__)
        except OSError:
            continue

        if force or current_mtime != module_mtimes[mod]:
            module_mtimes[mod] = current_mtime
            try:
                importlib.reload(mod)
                print(f"[Reloaded] {mod.__name__}")
                if mod is game and hasattr(game, "on_reload"):
                    game.on_reload(screen, game_data)
            except Exception:
                print(f"[Reload Error in {mod.__name__}]")
                traceback.print_exc()


pygame.init()
programIcon = pygame.image.load(os.path.join(BASE_DIR, "icon.png"))
pygame.display.set_icon(programIcon)
screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
clock = pygame.time.Clock()

game_data = game.setup(screen)
# The developer build starts with hitboxes visible; toggle with H or F3.
game.set_hitbox_overlay(game_data, True)
reload_timer = 0.0
running = True
FullScreen = True
runtime_error_count = 0

while running:
    dt = clock.tick(60) / 1000.0

    reload_timer += dt
    if reload_timer >= 0.3:
        reload_timer = 0.0
        reload_changed_modules(game_data, screen)

    events = pygame.event.get()
    for event in events:
        if event.type == pygame.QUIT:
            running = False
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_F5:
                reload_changed_modules(game_data, screen, force=True)
            elif event.key == pygame.K_F3:
                game.toggle_hitbox_overlay(game_data)
            elif event.key == pygame.K_f:
                if FullScreen:
                    screen = pygame.display.set_mode((500, 500))
                    FullScreen = False
                else:
                    screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
                    FullScreen = True

    try:
        if game.update_and_draw(screen, events, dt, game_data) is False:
            running = False
        runtime_error_count = 0
    except Exception as exc:
        runtime_error_count += 1
        print(f"[Runtime Error #{runtime_error_count}] {type(exc).__name__}: {exc}")
        traceback.print_exc()
        if runtime_error_count >= 10:
            print("[Runtime Error] Too many consecutive update failures; stopping dev loop.")
            running = False

    pygame.display.flip()

pygame.quit()