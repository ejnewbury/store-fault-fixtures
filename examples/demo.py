# A fault, start to finish. Nothing here is real data, and nothing calls a network.
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from faultkit import catalog
from faultkit.framework import ScopeError, SecretError, dns, store, masked, secret

os.environ.setdefault("FAULTKIT_STORE", "test-store")
os.environ.setdefault("FAULTKIT_ZONE", "example.test")
os.environ.setdefault("FAULTKIT_ALLOWED_STORES", "test-store")
os.environ.setdefault("FAULTKIT_ALLOWED_ZONES", "example.test")
run_dir = tempfile.mkdtemp(prefix="faultkit-demo-")
os.environ["FAULTKIT_STATE_DIR"] = os.path.join(run_dir, "state")
os.environ["FAULTKIT_WORLD"] = os.path.join(run_dir, "world.json")


print("A fault, start to finish. Nothing here is real data, and nothing calls a network.\n")

print("1. Plant it, check that it is there, take it out, check that it is gone.")
catalog.main(["seed", "F1"])
catalog.main(["check", "F1", "present"])
catalog.main(["reset", "F1"])
catalog.main(["check", "F1", "absent"])

print("\n2. Re-plant it, then ask again: a second seed changes nothing and says so.")
catalog.main(["seed", "F1"])
catalog.main(["seed", "F1"])

print("\n3. A fault that cannot load is reported; the rest of the catalog still works.")
path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "faultkit", "faults")
bad = os.path.join(path, "broken_example.py")
with open(bad, "w", encoding="utf-8") as f: f.write("FAULT_ID = 'F98'\nraise RuntimeError('this module cannot be imported')\n")
with open(os.path.join(path, "helper_not_a_fault.py"), "w", encoding="utf-8") as f: f.write("def help(x): return x\n")
catalog.main(["list"])
os.remove(bad); os.remove(os.path.join(path, "helper_not_a_fault.py"))

print("\n4. The scope guard: a fault may only touch the store or zone it was given.")
try:
    store("another-store").put("product-1", {"can_buy": False})
except ScopeError as e:
    print(f"   refused, and nothing was written: {e}")
try:
    dns("other-zone.test")
except ScopeError as e:
    print(f"   refused: {e}")

print("\n5. A credential is read from the environment, and only its shape is printed.")
try:
    secret("FAULTKIT_TEST_TOKEN")
except SecretError as e:
    print(f"   {e}")
print(f"   what a reader would see about the credential: {masked('FAULTKIT_TEST_TOKEN')}")

print("\n6. The prove loop, run twice, one line per step.")
catalog.main(["prove", "F2"])
