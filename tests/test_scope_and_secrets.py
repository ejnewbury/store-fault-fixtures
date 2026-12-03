import io, contextlib, os, tempfile, unittest

from faultkit import framework
from faultkit.framework import ScopeError, SecretError, store, dns, secret, masked


class ScopeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["FAULTKIT_WORLD"] = self.tmp.name + "/world.json"
        os.environ["FAULTKIT_ALLOWED_STORES"] = "test-store"
        os.environ["FAULTKIT_ALLOWED_ZONES"] = "example.test"
        os.environ["FAULTKIT_STORE"] = "test-store"
        os.environ["FAULTKIT_ZONE"] = "example.test"

    def tearDown(self):
        self.tmp.cleanup()
        for k in ("FAULTKIT_WORLD", "FAULTKIT_ALLOWED_STORES", "FAULTKIT_ALLOWED_ZONES", "FAULTKIT_STORE", "FAULTKIT_ZONE"):
            os.environ.pop(k, None)

    def test_a_store_client_refuses_a_store_it_was_not_given(self):
        s = store("test-store")
        s.put("page", {"broken": True})
        self.assertEqual(s.get("page"), {"broken": True})
        with self.assertRaises(ScopeError):
            store("another-store")

    def test_a_zone_client_refuses_a_zone_it_was_not_given(self):
        d = dns("example.test")
        d.put("shop", {"proxied": True})
        self.assertEqual(d.get("shop"), {"proxied": True})
        with self.assertRaises(ScopeError):
            dns("other-zone.test")

    def test_a_fault_that_reaches_outside_its_scope_writes_nothing(self):
        s = store("test-store")
        with self.assertRaises(ScopeError):
            store("another-store").put("page", {"broken": True})
        self.assertIsNone(s.get("page"))

    def test_the_stub_adapter_documents_where_a_real_client_plugs_in(self):
        # No real client code in this repo: the stub is where one would go.
        stub = framework.RealStoreAdapter()
        with self.assertRaises(NotImplementedError):
            stub.get("page")
        self.assertIn("real store client", type(stub).__doc__)


class SecretTests(unittest.TestCase):
    def setUp(self):
        os.environ["FAULTKIT_TEST_TOKEN"] = "a-value-that-must-never-be-printed"

    def tearDown(self):
        os.environ.pop("FAULTKIT_TEST_TOKEN", None)

    def test_a_secret_comes_from_the_environment_only(self):
        self.assertEqual(secret("FAULTKIT_TEST_TOKEN"), "a-value-that-must-never-be-printed")

    def test_a_missing_secret_is_said_plainly_and_does_not_crash(self):
        os.environ.pop("FAULTKIT_TEST_TOKEN")
        with self.assertRaises(SecretError) as e:
            secret("FAULTKIT_TEST_TOKEN")
        self.assertIn("not set", str(e.exception))

    def test_the_shape_is_reported_not_the_value(self):
        s = masked("FAULTKIT_TEST_TOKEN")
        self.assertNotIn("a-value-that-must-never-be-printed", s)
        self.assertIn("chars", s)

    def test_nothing_printed_by_a_command_contains_a_secret_value(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            print(f"token: {masked('FAULTKIT_TEST_TOKEN')}")
        self.assertNotIn("a-value-that-must-never-be-printed", out.getvalue())


    def test_a_scope_that_is_not_configured_is_said_plainly(self):
        os.environ.pop("FAULTKIT_STORE", None)
        with self.assertRaises(ScopeError) as e:
            store()
        self.assertIn("not set", str(e.exception))
