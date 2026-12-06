from core.mod_loader import register_hook

from .functions.hooks import on_game_key, on_render, on_update
from .functions.logic import open_shop
from .functions.constants import MOD_KEY
from .functions.state import farm_runtime, load_state


def on_new_game(ctx):
    game = ctx["game"]
    ctx.pop(MOD_KEY, None)
    game.farm_open_shop = lambda: open_shop(game)


def on_save_payload(ctx, payload):
    payload[MOD_KEY] = farm_runtime(ctx)["data"]


def on_load_payload(ctx, payload):
    load_state(ctx["game"], ctx, payload)


# 模組主入口；只負責初始化與掛接 hooks，不放業務邏輯。
def register_mod(ctx):
    on_new_game(ctx)
    register_hook(ctx, "on_new_game", on_new_game)
    register_hook(ctx, "on_save_payload", on_save_payload)
    register_hook(ctx, "on_load_payload", on_load_payload)
    register_hook(ctx, "on_game_key", on_game_key)
    register_hook(ctx, "on_update", on_update)
    register_hook(ctx, "on_render", on_render)
