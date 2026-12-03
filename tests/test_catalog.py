import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from faultkit import catalog

DUMMY = textwrap.dedent("""
    from faultkit.framework import store

    FAULT_ID = 'F90'
    TITLE = 'A listed product that cannot be bought'
    OWNER = 'unassigned'
    describe = {'complaint': 'it shows but the buyer cannot buy it', 'systems': ['store'], 'problems': ['cannot-buy'], 'fix': 'restock or unpublish'}

    def seed(ctx):
        s = store('test-store')
        s.put('product-1', {'can_buy': False})
        s.put('plants', (s.get('plants') or 0) + 1)   # counts real plantings only
        ctx.save(original={'can_buy': True})
        return 'planted'

    def reset(ctx):
        s = store('test-store')
        if ctx.lost:
            return 'no state file: the known-good default is that nothing is planted'
        s.put('product-1', ctx.state['original'])
        return 'restored'

    def present(ctx):
        d = store('test-store').get('product-1')
        return (d is not None and d['can_buy'] is False), 'no record' if d is None else 'can_buy=' + str(d['can_buy'])

    def absent(ctx):
        d = store('test-store').get('product-1')
        return (d is None or d['can_buy'] is True), 'no record' if d is None else 'can_buy=' + str(d['can_buy'])
""")

BROKEN = "FAULT_ID = 'F91'\nraise RuntimeError('this module cannot be imported')\n"
INCOMPLETE = "FAULT_ID = 'F92'\n"


def module(fid, title, body):
    """A fault module for a test: the standard shape, then whatever this test needs to change.
    The overrides come last so they are what actually runs."""
    return (
        "from faultkit.framework import store\n"
        f"FAULT_ID = '{fid}'\nTITLE = '{title}'\nOWNER = 'unassigned'\ndescribe = {{}}\nCONFLICTS = []\n"
        f"def seed(ctx):\n    s = store('test-store')\n    ctx.save(original=s.get('{fid}'))\n"
        f"    s.put('{fid}', 'planted')\n    return 'planted'\n"
        "def reset(ctx):\n    if ctx.lost: return 'no state file, nothing to take back'\n"
        f"    store('test-store').put('{fid}', ctx.state['original'])\n    return 'restored'\n"
        f"def present(ctx):\n    return store('test-store').get('{fid}') == 'planted', '{fid}'\n"
        f"def absent(ctx):\n    return store('test-store').get('{fid}') is None, '{fid}'\n" + body
    )


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.environ["FAULTKIT_FAULT_DIRS"] = os.path.join(self.tmp, "faults")
        os.environ["FAULTKIT_STATE_DIR"] = os.path.join(self.tmp, "state")
        os.environ["FAULTKIT_WORLD"] = os.path.join(self.tmp, "world.json")
        os.environ["FAULTKIT_ALLOWED_STORES"] = "test-store"
        os.environ["FAULTKIT_ALLOWED_ZONES"] = "example.test"
        os.environ["FAULTKIT_STORE"] = "test-store"
        os.environ["FAULTKIT_ZONE"] = "example.test"
        self.put("faults/dummy_fault.py", DUMMY)
        self.put("not_a_fault.py", "X = 1\n")  # a helper, not a fault

    def tearDown(self):
        for k in ("FAULTKIT_FAULT_DIRS", "FAULTKIT_STATE_DIR", "FAULTKIT_WORLD",
                  "FAULTKIT_ALLOWED_STORES", "FAULTKIT_ALLOWED_ZONES", "FAULTKIT_STORE", "FAULTKIT_ZONE"):
            os.environ.pop(k, None)

    def put(self, name, text):
        full = os.path.join(self.tmp, name)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as f:
            f.write(text)

    def cli(self, *args):
        p = subprocess.run([sys.executable, "-m", "faultkit", *args],
                           cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           capture_output=True, text=True, timeout=60)
        return p.returncode, p.stdout

    def state(self, fid="F90"):
        p = os.path.join(os.environ["FAULTKIT_STATE_DIR"], f"{fid}.json")
        if not os.path.exists(p):
            return None
        with open(p, encoding="utf-8") as f:
            return json.load(f)

    def world(self):
        if not os.path.exists(os.environ["FAULTKIT_WORLD"]):
            return {}
        with open(os.environ["FAULTKIT_WORLD"], encoding="utf-8") as f:
            return json.load(f)


class CatalogTests(Base):
    def test_list_shows_built_faults_and_planned_slots_and_ignores_helpers(self):
        self.put("faults/broken.py", BROKEN)
        rc, out = self.cli("list")
        self.assertEqual(rc, 1, out)
        self.assertIn("F90  built", out)
        self.assertIn("F95  NOT BUILT", out)
        self.assertIn("cannot be imported", out)
        self.assertNotIn("not_a_fault", out, "a file with no FAULT_ID is a helper, not a fault")

    def test_a_duplicate_id_is_named_not_silently_taken(self):
        self.put("faults/dup.py", module("F90", "same id again", "CONFLICTS = []\n"))
        rc, out = self.cli("list")
        self.assertEqual(rc, 1)
        self.assertRegex(out, r"duplicate id F90")

    def test_a_module_missing_a_required_name_is_reported(self):
        self.put("faults/incomplete.py", INCOMPLETE)
        rc, out = self.cli("list")
        self.assertEqual(rc, 1)
        self.assertIn("missing", out)

    def test_seed_then_check_then_reset_then_check(self):
        self.assertEqual(self.cli("seed", "F90")[0], 0)
        self.assertIn("YES", self.cli("check", "F90", "present")[1])
        self.assertEqual(self.cli("reset", "F90")[0], 0)
        self.assertIn("YES", self.cli("check", "F90", "absent")[1])

    def test_a_second_seed_changes_nothing_and_says_so(self):
        self.cli("seed", "F90")
        rc, out = self.cli("seed", "F90")
        self.assertIn("nothing changed", out)
        self.assertEqual(self.state()["status"], "seeded")
        self.assertEqual(self.world()["test-store"]["plants"], 1, "a second seed must not plant it again")

    def test_a_second_reset_changes_nothing_and_says_so(self):
        self.cli("seed", "F90")
        self.cli("reset", "F90")
        rc, out = self.cli("reset", "F90")
        self.assertIn("nothing changed", out)
        self.assertEqual(self.world()["test-store"].get("product-1"), {"can_buy": True}, "reset puts the record back as it found it")

    def test_status_exit_0_only_when_every_fault_is_clean(self):
        rc, out = self.cli("status")
        self.assertEqual(rc, 0, out)
        self.put("faults/broken.py", BROKEN)
        rc, out = self.cli("status")
        self.assertEqual(rc, 1)
        self.assertIn("cannot be imported", out)

    def test_prove_runs_the_loop_twice_and_passes(self):
        rc, out = self.cli("prove", "F90")
        self.assertEqual(rc, 0, out)
        self.assertIn("run 2/2", out)
        self.assertIn("PASS", out)
        self.assertEqual(self.world()["test-store"].get("product-1"), {"can_buy": True}, "prove must clean up")

    def test_a_lost_state_file_is_said_plainly_and_assumes_the_known_good_default(self):
        rc, out = self.cli("check", "F90", "absent")
        self.assertEqual(rc, 0, out)
        self.assertIn("NO STATE FILE", out)
        self.assertIsNone(self.state())


class FailureTests(Base):
    def setUp(self):
        super().setUp()
        self.put("faults/f96.py", module("F96", "a fault that fails on seed",
                                         "def seed(ctx):\n    s = store('test-store')\n    ctx.save(original=s.get('F96'))\n    s.put('F96', {'broken': True})\n    ctx.save(status='seeding')\n    raise RuntimeError('half way through')\n"))

    def test_a_failed_seed_keeps_state_so_reset_can_still_undo(self):
        rc, out = self.cli("seed", "F96")
        self.assertEqual(rc, 1)
        self.assertIn("state kept", out)
        self.assertEqual(self.state("F96")["status"], "seeding")
        self.assertTrue(self.world()["test-store"]["F96"]["broken"], "the half-done change is still there")
        rc, out = self.cli("reset", "F96")
        self.assertEqual(rc, 0, out)
        self.assertIsNone(self.world()["test-store"].get("F96"), "reset took the half-done change back")

    def test_prove_reports_the_first_failing_step_and_cleans_up(self):
        self.put("faults/f97.py", module("F97", "a fault that proves false",
                                         "CONFLICTS = []\ndef seed(ctx):\n    store('test-store').put('thing', 'planted')\n    return 'planted'\n"
                                         "def present(ctx):\n    return False, 'never present'\n"))
        rc, out = self.cli("prove", "F97")
        self.assertEqual(rc, 1, out)
        self.assertIn("FAIL", out)
        self.assertIn("check present", out)
        self.assertIsNone(self.world()["test-store"].get("F97"), "a failed prove must not leave something planted")


class ConflictRunTests(Base):
    def test_a_conflicting_fault_is_refused_before_anything_is_written(self):
        self.put("faults/f93.py", module("F93", "cache says white", 'CONFLICTS = ["F90"]\n'))
        self.put("faults/f94.py", module("F94", "redirect loop", 'CONFLICTS = ["F93"]\n'))
        self.cli("seed", "F93")
        rc, out = self.cli("seed", "F94")
        self.assertEqual(rc, 4, out)
        self.assertIn("conflicts with F93", out)
        self.assertIsNone(self.world()["test-store"].get("F94"), "a refused conflict must not write anything")

    def test_the_conflict_releases_when_the_other_fault_is_taken_back(self):
        self.put("faults/f93.py", module("F93", "cache says white", 'CONFLICTS = ["F90"]\n'))
        self.put("faults/f94.py", module("F94", "redirect loop", 'CONFLICTS = ["F93"]\n'))
        self.cli("seed", "F93")
        self.cli("reset", "F93")
        rc, out = self.cli("seed", "F94")
        self.assertEqual(rc, 0, out)

    def test_a_fault_can_conflict_with_itself_only_if_it_is_already_planted(self):
        self.put("faults/f95.py", module("F95", "self", 'CONFLICTS = ["F95"]\n'))
        rc, out = self.cli("seed", "F95")
        self.assertEqual(rc, 0, out)
        rc, out = self.cli("seed", "F95")
        self.assertIn("nothing changed", out)


if __name__ == "__main__":
    unittest.main()
