"""The pieces every fault module depends on: a state file, the outside world behind an
interface, and the scope guard that says what may be touched.

Three rules this file exists to keep:
 - a client only works on the store or zone it was given, and refuses any other;
 - secrets come from the environment only, and are never printed - the shape is reported;
 - a fault's state file survives a failed seed, so the work already done can still be
   taken back.

Standard library only. The doubles here are file-backed; nothing in this repo makes a
network call.
"""
import json
import os

REQUIRED = ("FAULT_ID", "TITLE", "OWNER", "describe", "seed", "reset", "present", "absent")


class ScopeError(Exception):
    """The fault tried to touch a store or zone it was not given."""


class SecretError(Exception):
    """A secret is not set. Said plainly; never printed."""


def env(name, default=None):
    return os.environ.get(name, default)


def secret(name):
    v = os.environ.get(name)
    if not v:
        raise SecretError(f"{name} is not set; a secret comes from the environment only")
    return v


def masked(name):
    """What a reader is allowed to see about a credential: its shape, never its value."""
    v = os.environ.get(name)
    if not v:
        return f"{name}: not set"
    return f"{name}: {len(v)} chars, value not printed"


class WorldDouble:
    """A file-backed stand-in for a store or a DNS zone. Same shape as a real client."""

    def __init__(self, path, scope, kind):
        self.path, self.scope, self.kind = path, scope, kind

    def _load(self):
        if not os.path.exists(self.path):
            return {}
        try:
            with open(self.path, encoding="utf-8") as f:
                return json.load(f)
        except json.JSONDecodeError:
            return {}

    def put(self, key, value):
        world = self._load()
        world.setdefault(self.scope, {})[key] = value
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(world, f)
        return key

    def get(self, key):
        return self._load().get(self.scope, {}).get(key)


class RealStoreAdapter:
    """Where a real store client plugs in. No client code ships in this repo on purpose:
    implement get/put against your API and hand a fault module that instead of the double.
    """

    def get(self, key):
        raise NotImplementedError("real store client: read one record by key")

    def put(self, key, value):
        raise NotImplementedError("real store client: write one record by key")


def store(name=None):
    name = name or env("FAULTKIT_STORE")
    allowed = [s.strip() for s in (env("FAULTKIT_ALLOWED_STORES") or "").split(",") if s.strip()]
    if not name:
        raise ScopeError("no store is set: FAULTKIT_STORE is not set")
    if name not in allowed:
        raise ScopeError(f"store {name} is not one this fault was given ({', '.join(allowed) or 'none'})")
    return WorldDouble(env("FAULTKIT_WORLD", "/tmp/faultkit-world.json"), name, "store")


def dns(zone=None):
    zone = zone or env("FAULTKIT_ZONE")
    allowed = [z.strip() for z in (env("FAULTKIT_ALLOWED_ZONES") or "").split(",") if z.strip()]
    if not zone:
        raise ScopeError("no zone is set: FAULTKIT_ZONE is not set")
    if zone not in allowed:
        raise ScopeError(f"zone {zone} is not one this fault was given ({', '.join(allowed) or 'none'})")
    return WorldDouble(env("FAULTKIT_WORLD", "/tmp/faultkit-world.json"), zone, "zone")


class Ctx:
    """One state file per fault. It is the reason a half-planted fault can still be undone."""

    def __init__(self, fid):
        d = env("FAULTKIT_STATE_DIR", "/tmp/faultkit-state")
        os.makedirs(d, exist_ok=True)
        self.path = os.path.join(d, f"{fid}.json")
        self.lost = not os.path.exists(self.path)
        self.state = {}
        if not self.lost:
            with open(self.path, encoding="utf-8") as f:
                self.state = json.load(f)

    def save(self, **kv):
        self.state.update(kv)
        self._write()

    def replace(self, d):
        self.state = dict(d)
        self._write()

    def log(self, msg):
        self.state.setdefault("log", []).append(msg)
        self._write()

    def _write(self):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.state, f, sort_keys=True)
        self.lost = False
