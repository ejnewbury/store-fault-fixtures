import os, subprocess, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class DemoTests(unittest.TestCase):
    def test_the_demo_runs_and_shows_the_refusals_not_only_the_happy_path(self):
        out = subprocess.run([os.sys.executable, "examples/demo.py"], cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("A fault, start to finish", out.stdout)
        self.assertIn("nothing was written", out.stdout)
        self.assertIn("cannot be imported", out.stdout)
        self.assertIn("nothing changed", out.stdout)
        self.assertIn("PROVE F2: PASS", out.stdout)
        self.assertNotIn("value of the token", out.stdout)

    def test_no_secret_value_is_printed_by_the_demo(self):
        os.environ["FAULTKIT_TEST_TOKEN"] = "a-value-that-must-never-be-printed"
        out = subprocess.run([os.sys.executable, "examples/demo.py"], cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertNotIn("a-value-that-must-never-be-printed", out.stdout)
        os.environ.pop("FAULTKIT_TEST_TOKEN", None)
