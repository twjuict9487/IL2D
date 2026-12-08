import math
import os
import time

from core.mod_loader import invoke_hooks
from ..world.map import npc_data
from ..support.i18n import tr
from ..support.utils import SAVE_DIR, atomic_write_json, load_json, resolve_map_file
from . import missions as game_missions
from .story import normalize_story_state


def open_save(game):
    game.ui_mode = "save"
    game.save_selected = 0


def save_game(game):
    if hasattr(game, "_normalize_mission_state"):
        game._normalize_mission_state()
    slot = game.save_selected + 1
    save_path = os.path.join(SAVE_DIR, f"slot_{slot}.json")
    chase_controller = getattr(game, "chase_controller", None)
    chase_payload = chase_controller.serialize() if chase_controller else {}
    if (
        chase_controller
        and chase_controller.is_chase_map(game)
        and chase_controller.state.get("save_context")
    ):
        chase_payload["checkpoint_authorized"] = True
        chase_payload["checkpoint_slot"] = slot
    payload = {
        "map": game.map.name,
        "player": {
            "name": game.player_name,
            "x": game.player.x,
            "y": game.player.y,
            "hp": game.player.hp,
            "mp": game.player.mp,
            "attack": game.player.attack,
            "defence": game.player.defence,
            "max_hp": game.player.max_hp,
            "max_mp": game.player.max_mp,
        },
        "lang": game.lang,
        "money": game.money,
        "inventory": game.inventory,
        "equipment": game.equipment,
        "objectives": game.objectives,
        "relations": game.relations,
        "kaltsit_mission": game.kaltsit_mission,
        "active_missions": getattr(game, "active_missions", []),
        "tracked_mission": getattr(game, "tracked_mission", None),
        "objective_selected": int(getattr(game, "objective_selected", 0)),
        "mission_state": getattr(game, "mission_state", {}),
        "story_state": getattr(game, "story_state", {}),
        "opening_showcase_completed": bool(
            getattr(game, "opening_showcase_completed", False)
        ),
        "mission_complete_count": int(
            getattr(
                game, "mission_complete_count", getattr(game, "kaltsit_completed", 0)
            )
        ),
        "mission_key_items": getattr(game, "mission_key_items", {}),
        "mission_flags": getattr(game, "mission_flags", {}),
        "mission_board_giver": getattr(game, "mission_board_giver", None),
        "kaltsit_intro_done": game.kaltsit_intro_done,
        "ines_intro_done": game.ines_intro_done,
        "kaltsit_completed": game.kaltsit_completed,
        "kaltsit_reward_ready": game.kaltsit_reward_ready,
        "ines_reward_ready": game.ines_reward_ready,
        "monst3r_unlocked": game.monst3r_unlocked,
        "wisadel_unlocked": game.wisadel_unlocked,
        "team_members": game.team_members,
        "rogue_layer": getattr(game, "rogue_layer", 0),
        "level": game.player_level,
        "exp": game.player_exp,
        "skill_points": game.player_skill_points,
        "skill_tree": game.skill_tree,
        "item_hotbar_slots": game.item_hotbar_slots,
        "magic_hotbar_slots": game.magic_hotbar_slots,
        "active_hotbar": game.active_hotbar,
        "unlocked_magics": list(getattr(game, "unlocked_magics", [])),
        "team_equipment": getattr(game, "team_equipment", {}),
        "level_stat_pending": int(getattr(game, "level_stat_pending", 0)),
        "explored_maps": sorted(list(getattr(game, "explored_maps", set()))),
        "activated_campfires": sorted(
            list(getattr(game, "activated_campfires", set()))
        ),
        "chase_checkpoint": chase_payload,
    }
    try:
        ctx = getattr(game, "runtime_context", None)
        if ctx is not None:
            invoke_hooks(ctx, "on_save_payload", payload, raise_on_error=True)
        atomic_write_json(save_path, payload)
    except Exception as exc:
        print(f"[save] slot {slot} failed: {exc}")
        game.last_saved = False
        game.save_feedback = None
        if chase_controller:
            chase_controller.on_save_result(game, slot, False)
        game.push_message(tr(game.lang, "msg.save_failed", reason=str(exc)))
        return False
    game.last_saved = True
    game.last_save_slot = slot
    game.save_feedback = (slot, time.monotonic() + 1.2)
    game.push_message(tr(game.lang, "msg.saved_slot", slot=slot))
    game.tutorial_notify("game_saved", slot=slot)
    if chase_controller:
        chase_controller.on_save_result(game, slot, True)
    return True


def read_save(path):
    data = load_json(path)
    if not isinstance(data, dict) or not isinstance(data.get("player", {}), dict):
        raise ValueError("invalid save structure")
    map_name = data.get("map", "map_1.json")
    if not isinstance(map_name, str) or (
        map_name != "rogue" and not os.path.isfile(resolve_map_file(map_name))
    ):
        raise ValueError("save map is unavailable")
    player = data.get("player", {})
    for field in ("x", "y", "hp", "mp", "max_hp", "max_mp", "attack", "defence"):
        value = player.get(field, 0)
        if type(value) not in (int, float) or (
            isinstance(value, float) and not math.isfinite(value)
        ):
            raise ValueError(f"invalid player field: {field}")
    for field in (
        "objective_selected", "mission_complete_count", "level", "exp",
        "skill_points", "level_stat_pending",
    ):
        if field in data:
            try:
                int(data[field])
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError(f"invalid save field: {field}") from exc
    if type(data.get("money", 0)) is not int:
        raise ValueError("invalid save field: money")
    return data


def load_save(game, slot):
    save_path = os.path.join(SAVE_DIR, f"slot_{slot}.json")
    try:
        data = read_save(save_path)
    except FileNotFoundError:
        return False
    except (OSError, ValueError) as exc:
        print(f"[save] slot {slot} could not be read: {exc}")
        return False
    game._loading_save = True
    loaded_story_state = data.get("story_state", None)
    game.story_state = normalize_story_state(
        loaded_story_state if isinstance(loaded_story_state, dict) else {},
        getattr(game, "story_book", None),
    )
    map_name = data.get("map", "map_1.json")
    game.load_map(map_name)
    pdata = data.get("player", {})
    game.player.x = pdata.get("x", game.player.x)
    game.player.y = pdata.get("y", game.player.y)
    game.relocate_new_ritc_player()
    game.player_name = pdata.get("name", game.player_name)
    # Legacy saves predate the showcase and must never replay it on load.
    game.opening_showcase_completed = bool(
        data.get("opening_showcase_completed", True)
    )
    game.player.max_hp = pdata.get("max_hp", game.player.max_hp)
    game.player.hp = pdata.get("hp", game.player.hp)
    game.player.max_mp = pdata.get("max_mp", game.player.max_mp)
    game.player.mp = pdata.get("mp", game.player.mp)
    game.player.attack = pdata.get("attack", game.player.attack)
    game.player.defence = pdata.get("defence", game.player.defence)
    game.player.base_attack = game.player.attack
    game.player.base_defence = game.player.defence
    game.money = data.get("money", 0)
    saved_inv = data.get("inventory", {})
    if isinstance(saved_inv, dict):
        # legacy key migration
        if "barry" in saved_inv and "berry" not in saved_inv:
            saved_inv["berry"] = saved_inv.get("barry", 0)
        if (
            "rouge level skipper" in saved_inv
            and "rogue level skipper" not in saved_inv
        ):
            saved_inv["rogue level skipper"] = saved_inv.get("rouge level skipper", 0)
        game.inventory = {
            game.canonical_item_name(name): count
            for name, count in saved_inv.items()
            if isinstance(count, int)
        }
    eq = data.get("equipment", game.equipment)
    if isinstance(eq, dict):
        eq = {k: game.canonical_item_name(v) if v else None for k, v in eq.items()}
    game.equipment = game._merge_equipment_slots(eq)
    game.objectives = data.get("objectives", game.objectives)
    game.lang = data.get("lang", game.lang)
    game.relations = data.get(
        "relations",
        {
            k: v.get("relation_point", 0)
            for k, v in npc_data.items()
            if isinstance(v, dict)
        },
    )
    game.kaltsit_mission = data.get("kaltsit_mission", game.kaltsit_mission)
    loaded_active = data.get("active_missions", None)
    if isinstance(loaded_active, list):
        game.active_missions = [m for m in loaded_active if isinstance(m, dict)]
    game.tracked_mission = data.get(
        "tracked_mission", getattr(game, "tracked_mission", None)
    )
    game.objective_selected = int(
        data.get("objective_selected", getattr(game, "objective_selected", 0))
    )
    loaded_mission_state = data.get("mission_state", None)
    if isinstance(loaded_mission_state, dict):
        game.mission_state = game_missions.normalize_state(
            loaded_mission_state, getattr(game, "mission_book", None)
        )
    else:
        legacy_state = {
            "active": {
                str(m.get("id", f"legacy_{i}")): m
                for i, m in enumerate(getattr(game, "active_missions", []))
                if isinstance(m, dict)
            },
            "accepted": [
                str(m.get("id", f"legacy_{i}"))
                for i, m in enumerate(getattr(game, "active_missions", []))
                if isinstance(m, dict)
            ],
            "completed": [],
            "completed_data": {},
            "unlocked": [],
            "flags": {},
            "key_items": {},
            "tracked": getattr(game, "tracked_mission", None),
            "board_giver": data.get("mission_board_giver", None),
            "completed_count": int(
                data.get("mission_complete_count", data.get("kaltsit_completed", 0))
                or 0
            ),
        }
        game.mission_state = game_missions.normalize_state(
            legacy_state, getattr(game, "mission_book", None)
        )
    state_ref = (
        getattr(game, "mission_state", {})
        if isinstance(getattr(game, "mission_state", {}), dict)
        else {}
    )
    game.mission_key_items = data.get(
        "mission_key_items",
        state_ref.get("key_items", getattr(game, "mission_key_items", {})),
    )
    game.mission_flags = data.get(
        "mission_flags", state_ref.get("flags", getattr(game, "mission_flags", {}))
    )
    game.mission_board_giver = data.get(
        "mission_board_giver",
        state_ref.get("board_giver", getattr(game, "mission_board_giver", None)),
    )
    game.mission_complete_count = int(
        data.get(
            "mission_complete_count",
            state_ref.get(
                "completed_count",
                data.get(
                    "kaltsit_completed",
                    (
                        game.mission_complete_count
                        if hasattr(game, "mission_complete_count")
                        else 0
                    ),
                ),
            ),
        )
    )
    if isinstance(getattr(game, "mission_state", None), dict):
        game.mission_state["completed_count"] = int(game.mission_complete_count)
        if game.mission_board_giver is not None:
            game.mission_state["board_giver"] = game.mission_board_giver
    game.kaltsit_intro_done = data.get("kaltsit_intro_done", game.kaltsit_intro_done)
    game.ines_intro_done = data.get("ines_intro_done", game.ines_intro_done)
    game.kaltsit_completed = data.get("kaltsit_completed", game.kaltsit_completed)
    game.kaltsit_reward_ready = data.get(
        "kaltsit_reward_ready", game.kaltsit_reward_ready
    )
    game.ines_reward_ready = data.get("ines_reward_ready", game.ines_reward_ready)
    game.monst3r_unlocked = data.get("monst3r_unlocked", game.monst3r_unlocked)
    game.wisadel_unlocked = data.get("wisadel_unlocked", game.wisadel_unlocked)
    game.team_members = data.get("team_members", game.team_members)
    game._normalize_team_equipment(
        data.get("team_equipment", getattr(game, "team_equipment", {}))
    )
    game.rogue_layer = data.get("rogue_layer", game.rogue_layer)
    game.player_level = int(data.get("level", game.player_level))
    game.player_exp = int(data.get("exp", game.player_exp))
    game.player_skill_points = int(data.get("skill_points", game.player_skill_points))
    loaded_tree = data.get("skill_tree", {})
    if isinstance(loaded_tree, dict):
        game.skill_tree.update(loaded_tree)
    item_slots = data.get("item_hotbar_slots")
    if isinstance(item_slots, list):
        game.item_hotbar_slots = [
            (game.canonical_item_name(v) if v else None)
            for v in (item_slots + [None] * 10)[:10]
        ]
    magic_slots = data.get("magic_hotbar_slots")
    if isinstance(magic_slots, list):
        game.magic_hotbar_slots = [
            (game.canonical_spell_name(v) if v else None)
            for v in (magic_slots + [None] * 10)[:10]
        ]
    active = data.get("active_hotbar", "item")
    game.active_hotbar = "magic" if active == "magic" else "item"
    loaded_unlock = data.get("unlocked_magics", None)
    if isinstance(loaded_unlock, list):
        game.unlocked_magics = [
            game.canonical_spell_name(v) for v in loaded_unlock if isinstance(v, str)
        ]
    game.level_stat_pending = int(
        data.get("level_stat_pending", getattr(game, "level_stat_pending", 0))
    )
    loaded_explored = data.get("explored_maps", None)
    if isinstance(loaded_explored, list):
        game.explored_maps = set(
            [str(v) for v in loaded_explored if isinstance(v, str)]
        )
    loaded_campfires = data.get("activated_campfires", [])
    game.activated_campfires = set(
        str(value).strip()
        for value in loaded_campfires
        if isinstance(value, str) and str(value).strip()
    ) if isinstance(loaded_campfires, list) else set()
    if hasattr(game, "mark_map_explored"):
        game.mark_map_explored(game.map.name)
    game.level_stat_selected = 0
    if hasattr(game, "_normalize_mission_state"):
        game._normalize_mission_state()
    try:
        game_missions.reconcile_world_key_interactions(game)
    except Exception as exc:
        print(f"[mission restore] key interaction reconcile failed: {exc}")
    game.story_title_card = game.story_state.get("title_card")
    if isinstance(game.story_title_card, dict):
        game.story_title_card["started_at"] = time.time()
        game.story_state["title_card"] = game.story_title_card
    story_manager = getattr(game, "story_manager", None)
    if story_manager:
        story_manager.reconcile_runtime_completion(game)
    chase_controller = getattr(game, "chase_controller", None)
    if chase_controller:
        chase_controller.restore(game, data.get("chase_checkpoint", {}))
    # Loading an existing save should not auto-open startup NPC dialog.
    game.ui_mode = None
    game.dialog_data = None
    game.dialog_node = None
    game.active_npc = None
    game.teleport_team_to_player()
    game.ensure_monst3r_entity()
    game.ensure_wisadel_entity()
    try:
        from . import mission_handlers

        mission_handlers.ensure_active_mission_spawns(game, restore_missing=True)
    except Exception as exc:
        print(f"[mission spawns] save restore failed: {exc}")
    game.recalculate_stats()
    if isinstance(getattr(game, "story_title_card", None), dict):
        game.ui_mode = "story_title_card"
    if game.level_stat_pending > 0:
        game.ui_mode = "level_stat_choice"
    game.last_saved = True
    game.last_save_slot = slot
    game.save_feedback = None
    game._loading_save = False
    ctx = getattr(game, "runtime_context", None)
    if ctx is not None:
        invoke_hooks(ctx, "on_load_payload", data)
    return True


def load_latest_save(game):
    candidates = []
    for slot in range(1, 4):
        path = os.path.join(SAVE_DIR, f"slot_{slot}.json")
        try:
            candidates.append((os.stat(path).st_mtime_ns, slot))
        except OSError:
            continue
    for _, slot in sorted(candidates, reverse=True):
        if game.load_save(slot):
            return True
    return False


def open_leave_confirm(game):
    game.ui_mode = "leave_confirm"
    game.leave_selected = 0


def handle_leave_confirm(game):
    # 0: starter menu, 1: leave game, 2: go back
    if game.leave_selected == 0:
        game.request_main_menu = True
    elif game.leave_selected == 1:
        game.request_quit = True
    else:
        game.ui_mode = None
