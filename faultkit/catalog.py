"""The command layer: plant a fault, check it is there, take it out, check it is gone.

  python3 -m faultkit list
  python3 -m faultkit status
  python3 -m faultkit seed <id>
  python3 -m faultkit check <id> [present|absent]
  python3 -m faultkit reset <id>
  python3 -m faultkit prove <id>          # seed, present, reset, absent - twice

Exit codes are part of the interface: 0 = the thing you asked for is true, 1 = a problem
was found, 4 = a conflict refused before anything was written.
"""
import importlib.util
import os
import sys

from .framework import Ctx, REQUIRED, env
from .slots import SLOTS

DOC = __doc__


def rel(p):
    """Report a path the way the reader would see it, not the absolute path of whoever ran it."""
    try:
        return os.path.relpath(p)
    except ValueError:
        return p


def fault_dirs():
    here = os.path.dirname(os.path.abspath(__file__))
    extra = [d for d in (env("FAULTKIT_FAULT_DIRS") or "").split(":") if d]
    return [os.path.join(here, "faults")] + extra


def load_all():
    """Every .py that declares FAULT_ID is a fault module. Anything else in the directory is
    a helper and is ignored. A module that cannot import, is missing a required name, or
    reuses an id is reported as a load problem - it does not stop the others loading."""
    faults, problems = {}, []
    for d in fault_dirs():
        if not os.path.isdir(d):
            problems.append(f"fault dir {rel(d)} does not exist")
            continue
        for fn in sorted(os.listdir(d)):
            if not fn.endswith(".py") or fn.startswith("_"):
                continue
            path = os.path.join(d, fn)
            try:
                with open(path, encoding="utf-8") as f:
                    source = f.read()
            except OSError as e:
                problems.append(f"{rel(path)}: cannot read: {e}")
                continue
            if "FAULT_ID" not in source:
                continue
            try:
                spec = importlib.util.spec_from_file_location("fh_fault_" + fn[:-3], path)
                m = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(m)
            except BaseException as e:
                problems.append(f"{rel(path)}: cannot load: {type(e).__name__}: {e}")
                continue
            missing = [n for n in REQUIRED if not hasattr(m, n)]
            if missing:
                problems.append(f"{rel(path)}: missing {', '.join(missing)}")
                continue
            if m.FAULT_ID in faults:
                problems.append(f"{rel(path)}: duplicate id {m.FAULT_ID} (already from {rel(faults[m.FAULT_ID].__file__)})")
                continue
            faults[m.FAULT_ID] = m
    return faults, problems


def get(fid):
    faults, _ = load_all()
    fid = fid.upper()
    if fid in faults:
        return faults[fid]
    for sid, title, owner in SLOTS:
        if sid == fid:
            print(f"{fid} is NOT BUILT: {title} (owner: {owner})")
            sys.exit(3)
    print(f"unknown fault {fid}; `list` shows the catalog")
    sys.exit(2)


def _idkey(i):
    return (len(i), i)


def cmd_list():
    faults, problems = load_all()
    rows = [(i, "built", m.OWNER, m.TITLE) for i, m in faults.items()]
    rows += [(i, "NOT BUILT", o, t) for i, t, o in SLOTS if i not in faults]
    for i, st, o, t in sorted(rows, key=lambda r: _idkey(r[0])):
        print(f"{i:<4} {st:<9} {t}  [owner: {o}]")
    for p in problems:
        print("LOAD PROBLEM:", p)
    return 1 if problems else 0


def _state_status(fid):
    c = Ctx(fid)
    return "no state file" if c.lost else c.state.get("status", "?")


def cmd_status():
    faults, problems = load_all()
    worst = 0
    for i, m in sorted(faults.items(), key=lambda kv: _idkey(kv[0])):
        try:
            ok, detail = m.absent(Ctx(i))
            verdict = "clean" if ok else "NOT CLEAN"
        except Exception as e:
            ok, verdict, detail = False, "UNKNOWN", f"{type(e).__name__}: {e}"
        worst |= 0 if ok else 1
        print(f"{i:<4} {verdict:<9} state={_state_status(i):<12} {detail}")
    for i, t, o in sorted(SLOTS, key=lambda r: _idkey(r[0])):
        if i not in faults:
            print(f"{i:<4} NOT BUILT (owner: {o})")
    for p in problems:
        print("LOAD PROBLEM:", p)
        worst = 1
    print("status:", "all clean" if worst == 0 else "NOT all clean")
    return worst


def do_seed(m):
    ctx = Ctx(m.FAULT_ID)
    if ctx.state.get("status") == "seeded":
        print(f"{m.FAULT_ID} already seeded (since {ctx.state.get('seeded_at')}); nothing changed")
        return 0
    faults, _ = load_all()
    for other in getattr(m, "CONFLICTS", []):
        if other in faults and Ctx(other).state.get("status") == "seeded":
            print(f"{m.FAULT_ID} conflicts with {other}, which is seeded: reset {other} first")
            return 4
    print(f"{m.FAULT_ID} seeding: {m.TITLE}")
    ctx.save(status="seeding", started_at=ctx.state.get("started_at") or "now")
    try:
        msg = m.seed(ctx)
    except Exception as e:
        # The state is kept on purpose: whatever this fault already changed still has to be
        # taken back, and reset is the only thing that knows what it changed.
        print(f"{m.FAULT_ID} seed FAILED ({type(e).__name__}: {e}); state kept so reset can undo what was done")
        return 1
    ctx.save(status="seeded", seeded_at="now")
    print(f"{m.FAULT_ID} seed done: {msg}")
    return 0


def do_reset(m):
    ctx = Ctx(m.FAULT_ID)
    if ctx.state.get("status") == "clean":
        print(f"{m.FAULT_ID} already clean (reset {ctx.state.get('reset_at')}); nothing changed")
        return 0
    if ctx.lost:
        print(f"{m.FAULT_ID} NO STATE FILE ({ctx.path}): falling back to the known-good default")
    try:
        msg = m.reset(ctx)
    except Exception as e:
        print(f"{m.FAULT_ID} reset FAILED ({type(e).__name__}: {e}); state kept, run reset again")
        return 1
    ctx.replace({"status": "clean", "reset_at": "now"})
    print(f"{m.FAULT_ID} reset done: {msg}")
    return 0


def do_check(m, mode):
    out = {}
    for name in ("present", "absent"):
        if mode in (None, name):
            ctx = Ctx(m.FAULT_ID)
            if ctx.lost:
                # Said plainly: a check here is reading the known-good default, not a record.
                print(f"{m.FAULT_ID} {name}: NO STATE FILE ({ctx.path}), using the known-good default")
            try:
                ok, detail = getattr(m, name)(ctx)
            except Exception as e:
                ok, detail = False, f"{type(e).__name__}: {e}"
            out[name] = ok
            print(f"{m.FAULT_ID} {name}: {'YES' if ok else 'NO'}  {detail}")
    if mode:
        return 0 if out[mode] else 1
    return 0 if out["present"] != out["absent"] else 2


def cmd_prove(m, runs=2):
    fid = m.FAULT_ID
    bad = 0
    for n in range(1, runs + 1):
        steps = [("seed", lambda: do_seed(m)), ("check present", lambda: do_check(m, "present")),
                 ("reset", lambda: do_reset(m)), ("check absent", lambda: do_check(m, "absent"))]
        for name, fn in steps:
            rc = fn()
            print(f"PROVE {fid} run {n}/{runs} step {name}: {'OK' if rc == 0 else 'FAIL'} exit={rc}")
            if rc != 0:
                bad += 1
                if name != "reset":
                    print(f"PROVE {fid}: a step failed; resetting so nothing is left planted")
                    do_reset(m)
                break
        if bad:
            break
    print(f"PROVE {fid}: {'PASS' if not bad else 'FAIL'} (seed -> present -> reset -> absent, {runs} runs) exit={1 if bad else 0}")
    return 1 if bad else 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(DOC)
        return 0
    cmd = argv[0]
    if cmd == "list":
        return cmd_list()
    if cmd == "status":
        return cmd_status()
    if cmd in ("seed", "reset", "check", "prove") and len(argv) >= 2:
        try:
            m = get(argv[1])
        except SystemExit as e:
            return e.code
        if cmd == "seed":
            return do_seed(m)
        if cmd == "reset":
            return do_reset(m)
        if cmd == "check":
            return do_check(m, argv[2] if len(argv) > 2 else None)
        return cmd_prove(m)
    print(DOC)
    return 2
