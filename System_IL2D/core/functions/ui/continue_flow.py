import os
import pygame

from ..support.utils import SAVE_DIR
from ..audio.audio_manager import AudioManager
from ..gameplay.save_ops import read_save


def get_save_slots():
    slots = []
    for i in range(1, 4):
        path = os.path.join(SAVE_DIR, f"slot_{i}.json")
        slots.append({"slot": i, "status": _save_status(path)})
    return slots


def _save_status(path):
    try:
        read_save(path)
    except FileNotFoundError:
        return "empty"
    except (OSError, ValueError):
        return "unreadable"
    return "exists"


def _load_selected(ctx):
    slot = ctx["continue_slots"][ctx["continue_selected"]]
    if slot["status"] != "exists":
        return
    game = ctx["game"]
    if not game.load_save(slot["slot"]):
        slot["status"] = _save_status(os.path.join(SAVE_DIR, f"slot_{slot['slot']}.json"))
        return
    if getattr(game, "audio", None) is None:
        game.audio = AudioManager()
    game.refresh_music()
    ctx["state"] = "game"


def handle_continue_menu_key(ctx, event):
    slots = ctx.get("continue_slots", [])
    if not slots:
        if event.key == pygame.K_ESCAPE:
            ctx["state"] = "main_menu"
        return
    if event.key in (pygame.K_UP, pygame.K_w):
        ctx["continue_selected"] = (ctx["continue_selected"] - 1) % len(slots)
    elif event.key in (pygame.K_DOWN, pygame.K_s):
        ctx["continue_selected"] = (ctx["continue_selected"] + 1) % len(slots)
    elif event.key == pygame.K_RETURN:
        _load_selected(ctx)
    elif event.key == pygame.K_ESCAPE:
        ctx["state"] = "main_menu"


def handle_mouse_continue_menu(ctx, pos, get_font_fn):
    mx, my = pos
    screen = ctx["screen"]
    slots = ctx.get("continue_slots", [])
    if not slots:
        return
    font = get_font_fn(22)
    start_y = 140
    item_h = font.get_height() + 12
    for i, _ in enumerate(slots):
        rect = pygame.Rect(
            screen.get_width() // 2 - 140,
            start_y + i * item_h - 4,
            280,
            font.get_height() + 8,
        )
        if rect.collidepoint(mx, my):
            ctx["continue_selected"] = i
            _load_selected(ctx)
            break
