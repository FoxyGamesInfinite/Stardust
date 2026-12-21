import importlib
import os
import traceback
import pygame
from Modules import battle, dialogue, game, states, tilemap, ui

WATCHED_MODULES = [ui, states, game, battle, dialogue, tilemap]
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
                if mod in (game, battle, dialogue, tilemap) and hasattr(game, "on_reload"):
                    game.on_reload(screen, game_data)
            except Exception:
                print(f"[Reload Error in {mod.__name__}]")
                traceback.print_exc()


pygame.mixer.pre_init(frequency=44100, size=-16, channels=2, buffer=512)
pygame.init()
if not pygame.mixer.get_init():
    try:
        pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=512)
    except pygame.error as err:
        print(f"[Warning] Could not initialize audio mixer: {err}")
programIcon = pygame.image.load('icon.png')
pygame.display.set_icon(programIcon)
screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
clock = pygame.time.Clock()

game_data = game.setup(screen)
reload_timer = 0.0
running = True
FullScreen = True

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
    except Exception:
        traceback.print_exc()

    pygame.display.flip()

pygame.quit()