import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "System_IL2D"))

from core.functions.support.utils import atomic_write_json
from core.functions.gameplay import save_ops
from core.functions.gameplay.game import Game
from core.functions.ui import continue_flow
from mods.farmer_mod.farmer_mod_main import register_mod
from mods.farmer_mod.functions import state


class SaveIntegrityTests(unittest.TestCase):
    def test_failed_write_keeps_previous_save_and_cleans_temp_file(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as directory:
            path = os.path.join(directory, "slot_1.json")
            atomic_write_json(path, {"money": 42})

            def fail_after_partial_write(_data, stream, **_kwargs):
                stream.write('{"money":')
                raise OSError("interrupted write")

            with patch("core.functions.support.utils.json.dump", side_effect=fail_after_partial_write):
                with self.assertRaisesRegex(OSError, "interrupted write"):
                    atomic_write_json(path, {"money": 99})

            with open(path, encoding="utf-8") as stream:
                self.assertEqual(json.load(stream), {"money": 42})
            self.assertEqual(os.listdir(directory), ["slot_1.json"])

    def test_reload_restores_farm_stock_and_money_from_same_save(self):
        game = Game()
        ctx = {"game": game}
        game.runtime_context = ctx
        register_mod(ctx)
        game.save_selected = 0
        farm = state.farm_runtime(ctx)["data"]
        farm["crops"]["rice"] = 10
        game.money = 80
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as directory:
            with patch.object(save_ops, "SAVE_DIR", directory), patch.object(state, "SAVE_DIR", directory):
                self.assertTrue(game.save_game())
                self.assertEqual(os.listdir(directory), ["slot_1.json"])
                farm["crops"]["rice"] = 30
                game.money = 40
                game.inventory["unsaved loot"] = 1
                self.assertTrue(game.load_save(1))
                self.assertEqual(game.money, 80)
                self.assertNotIn("unsaved loot", game.inventory)
                self.assertEqual(state.farm_runtime(ctx)["data"]["crops"]["rice"], 10)
        self.assertFalse(ctx.get("mod_errors"))

    def test_truncated_slot_is_marked_unreadable_and_cannot_load(self):
        game = Game()
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as directory:
            Path(directory, "slot_1.json").write_text('{"player":', encoding="utf-8")
            with patch.object(save_ops, "SAVE_DIR", directory), patch.object(continue_flow, "SAVE_DIR", directory):
                self.assertEqual(continue_flow.get_save_slots()[0]["status"], "unreadable")
                self.assertFalse(game.load_save(1))
        self.assertFalse(getattr(game, "_loading_save", False))

    def test_latest_save_skips_unreadable_slot_and_uses_timestamp(self):
        game = Game()
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as directory:
            saves = Path(directory)
            invalid = saves / "slot_2.json"
            atomic_write_json(saves / "slot_3.json", {"money": 30})
            atomic_write_json(saves / "slot_1.json", {"money": 70})
            atomic_write_json(invalid, {"level": "invalid"})
            for number, slot in enumerate((3, 1, 2), start=1):
                timestamp = 1_750_000_000 + number
                os.utime(saves / f"slot_{slot}.json", (timestamp, timestamp))
            with patch.object(save_ops, "SAVE_DIR", directory), patch.object(continue_flow, "SAVE_DIR", directory):
                self.assertEqual(continue_flow.get_save_slots()[1]["status"], "unreadable")
                self.assertTrue(game.load_latest_save())
                self.assertEqual(game.last_save_slot, 1)
                self.assertEqual(game.money, 70)


if __name__ == "__main__":
    unittest.main()
