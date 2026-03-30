import os
import tempfile
import unittest
from datetime import datetime

from crawler.checkpoint import get_mode_cursor, load_state, next_mode_state, save_state_atomic


class CheckpointTests(unittest.TestCase):
    def test_save_and_load_state(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "state", "naver_place_part0.json")
            save_state_atomic(path, {"seed_cursor": 10, "mode": "place"})
            state = load_state(path)

            self.assertEqual(state["seed_cursor"], 10)
            self.assertEqual(state["mode"], "place")
            self.assertIn("updated_at", state)
            datetime.fromisoformat(state["updated_at"])

            save_state_atomic(path, {"seed_cursor": 11, "mode": "review"})
            state2 = load_state(path)
            self.assertEqual(state2["seed_cursor"], 11)
            self.assertEqual(state2["mode"], "review")

    def test_mode_cursor_reads_legacy_state(self) -> None:
        state = {"seed_cursor": 25, "mode": "place"}
        self.assertEqual(get_mode_cursor(state, "place"), 25)
        self.assertEqual(get_mode_cursor(state, "review"), 0)

    def test_mode_cursor_reads_mode_map(self) -> None:
        state = {
            "seed_cursor": 99,
            "mode": "place",
            "mode_cursors": {"place": 50, "review": 30},
        }
        self.assertEqual(get_mode_cursor(state, "place"), 50)
        self.assertEqual(get_mode_cursor(state, "review"), 30)
        self.assertEqual(get_mode_cursor(state, "post"), 0)

    def test_next_mode_state_keeps_existing_modes(self) -> None:
        prev = {
            "seed_cursor": 20,
            "mode": "place",
            "mode_cursors": {"place": 20, "review": 7},
        }
        nxt = next_mode_state(prev, "review", 8)
        self.assertEqual(nxt["seed_cursor"], 8)
        self.assertEqual(nxt["mode"], "review")
        self.assertEqual(nxt["mode_cursors"]["place"], 20)
        self.assertEqual(nxt["mode_cursors"]["review"], 8)


if __name__ == "__main__":
    unittest.main()
