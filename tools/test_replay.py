# SPDX-License-Identifier: MIT
"""No retail files are needed for these checks."""
from copy import deepcopy
import sys
import unittest

sys.dont_write_bytecode = True
from replay import (CI, HERO, INITIAL, PROFILE, ROUTE, STEPS, combat, construction,
                    movement, parse_summary, same_run, scenario)


def crossing():
    def row(t, tile, path, selected=1, offset=0):
        unit = {"id": HERO, "tile": tile, "offset": [offset, 0], "goal": ROUTE[-1],
                "hp": 10, "selected": selected, "on_grid": 1, "path": path}
        return {"ms": t, "units": [unit], "selection_count": selected}
    rows = [row(0, INITIAL, [], 0), row(1, INITIAL, []), row(2, INITIAL, ROUTE, offset=2)]
    rows.extend(row(i+3, tile, ROUTE[i+1:]) for i, tile in enumerate(ROUTE))
    return rows, {"scene": rows[0], "selected": rows[1], "moved": rows[-1]}


class ReplayTest(unittest.TestCase):
    def test_plan(self):
        plan, shots = scenario()
        self.assertEqual(shots[:len(STEPS)], STEPS)
        self.assertEqual(len(shots), 16 if CI else 11)
        self.assertEqual(plan.count(b"handoff\n"), 1)
        self.assertTrue(plan.endswith(b"end\n"))
        if CI:
            retry, extra = scenario(True)
            self.assertIn("retry", extra)
            self.assertIn(b"wait 800\nshot retry\nclick ", retry)

    def test_signature(self):
        lines = ["[bind] test, 0 unresolved", f"[start] {PROFILE['id']} translated C",
                 "[lift] entered WinMain",
                 "[replay] ms=10 polls=3 ui=1 sim=1 audio=1 samples=2 records=1 seed=17"]
        self.assertEqual(parse_summary(lines, "play", "a")["seed"], 17)
        for bad in [lines[:-1], lines[:2] + lines[3:], lines[:2] + ["[fault]"] + lines[2:]]:
            with self.assertRaises(ValueError):
                parse_summary(bad, "play", "a")
        with self.assertRaises(ValueError):
            parse_summary(lines, "retail", "a")

    def test_first_difference_and_truncation(self):
        rows, _ = crossing()
        other = deepcopy(rows)
        other[2]["units"][0]["hp"] -= 1
        other[-1]["ms"] += 1
        with self.assertRaisesRegex(ValueError, r"record 3 at 2 ms\.units\[0\]\.hp"):
            same_run(rows, other, "play")
        with self.assertRaisesRegex(ValueError, "records"):
            same_run(rows, rows[:-1], "play")

    def test_no_movement(self):
        rows, shots = crossing()
        movement(rows, shots)
        shots["moved"]["units"][0]["tile"] = INITIAL
        with self.assertRaisesRegex(ValueError, "moved"):
            movement(rows, shots)

    def test_different_plan_same_destination(self):
        rows, shots = crossing()
        rows[2]["units"][0]["path"] = ROUTE[1:]
        with self.assertRaisesRegex(ValueError, "remaining path"):
            movement(rows, shots)

    def test_grid_check(self):
        rows, shots = crossing()
        rows[2]["units"][0]["on_grid"] = 0
        with self.assertRaisesRegex(ValueError, "Lost control"):
            movement(rows, shots)

    def test_construction_sequence(self):
        def unit(kind, maximum, hp):
            return {"type": kind, "max_hp": maximum, "hp": hp, "id": kind}
        phases = [(23, 0, 0, []), (3, 0, 0, [unit(19, 200, 10)]), (3, 1, 0, [unit(19, 200, 200)]),
                  (0, 1, 0, [unit(22, 30, 10)]), (0, 1, 1, [unit(22, 30, 30)])]
        rows = [{"ms": i, "mission": {"supplies": a, "base_camp": b, "tents": c}, "units": d}
                for i, (a, b, c, d) in enumerate(phases)]
        construction(rows, {})
        with self.assertRaisesRegex(ValueError, "occupied"):
            construction(rows, {"camp_site": rows[0], "retry": rows[0]})
        with self.assertRaisesRegex(ValueError, "supplies"):
            construction(rows[:1] + rows[2:], {})
        rows[1]["units"][0]["hp"] = 200
        with self.assertRaisesRegex(ValueError, "construction"):
            construction(rows, {})

    def test_overkill_and_team_loss(self):
        for lethal in [0, -1, -3]:
            rows = [{"ms": i, "units": [{"id": HERO, "hp": hp, "tile": [5, 17]}],
                     "mission": {"team": 3}} for i, hp in enumerate([20, 15, 1, lethal])]
            rows.append({"ms": 4, "mission": {"team": 2}, "units": []})
            combat(rows)
            with self.assertRaisesRegex(ValueError, "lethal"):
                combat(rows[:3] + rows[4:])
            rows[-1]["mission"]["team"] = 3
            with self.assertRaisesRegex(ValueError, "team"):
                combat(rows)


if __name__ == "__main__":
    unittest.main()
