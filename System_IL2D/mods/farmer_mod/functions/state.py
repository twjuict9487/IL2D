import json
import os
import time

from core.functions.support.utils import SAVE_DIR, load_json

from .constants import MOD_KEY
from .business import close_business, normalize


# 回傳 farmer_mod 資料夾絕對路徑。
def mod_dir():
    return os.path.dirname(os.path.dirname(__file__))


# 回傳農場地圖檔路徑。
def farm_map_path():
    return os.path.join(mod_dir(), "maps", "farm_01.json")


# 讀取農場設定檔（種子價格、土地座標等）。
def load_farm_cfg():
    path = os.path.join(mod_dir(), "farm_data.json")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


# 取得目前遊戲存檔槽位，用於分槽保存 mod 狀態。
def slot_key(game):
    return int(getattr(game, "last_save_slot", 0) or 0)


# 根據槽位組出 mod 存檔路徑。
def save_path(game):
    return os.path.join(SAVE_DIR, f"mod_farm_slot_{slot_key(game)}.json")


# 建立 farmer mod 的預設資料狀態。
def default_state(_cfg):
    return {
        "owned_land": 4,
        "seeds": {"rice": 0, "wheat": 0},
        "crops": {"rice": 0, "wheat": 0},
        "planted": {},
        "si_currency": 100,
        "panel_index": 0,
        "prev_map_name": None,
        "prev_pos": None,
    }


# 從 ctx 讀取（或初始化）mod 共享狀態容器。
def get_state(ctx):
    return ctx.setdefault(MOD_KEY, {})


# 取得 runtime 狀態，並確保 cfg/data 已初始化。
def farm_runtime(ctx):
    state = get_state(ctx)
    if "cfg" not in state:
        state["cfg"] = load_farm_cfg()
    if "data" not in state:
        state["data"] = default_state(state["cfg"])
    normalize(state["data"], state["cfg"])
    return state


def load_state(game, ctx, payload):
    cfg = farm_runtime(ctx)["cfg"]
    data = default_state(cfg)
    try:
        saved = payload[MOD_KEY] if MOD_KEY in payload else load_json(save_path(game))
        if not isinstance(saved, dict):
            raise ValueError("invalid farm save structure")
        data.update(saved)
        normalize(data, cfg)
        for entry in data["planted"].values():
            if "elapsed" not in entry and "planted_at" in entry:
                entry["elapsed"] = max(0.0, time.time() - float(entry["planted_at"]))
        if data["restaurant"]["business_active"]:
            close_business(data, cfg)
    except FileNotFoundError:
        pass
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        print(f"[farm save] slot {slot_key(game)} could not be read: {exc}")
        game.push_message("農場存檔無法讀取，已載入農場初始進度")
        data = default_state(cfg)
    ctx[MOD_KEY] = {"cfg": cfg, "data": data}
    farm_runtime(ctx)
