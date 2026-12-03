# store-fault-fixtures

A test environment you can break on purpose, check from the outside, and put back. It matters
because a fix that is only asserted is not a fix: here a fault is planted, the check says it is
present, the fault is taken out, the check says it is gone, and the whole loop is run twice
before anything is believed.

Standard library only. No network, no database, no dependencies. The package is `faultkit`.

## How it works

- **A fault is one file**: `FAULT_ID`, `TITLE`, `OWNER`, `describe`, `seed`, `reset`, `present`,
  `absent`. Anything else in that directory is a helper and is ignored.
- **Commands**: `list`, `status`, `seed`, `check`, `reset`, `prove`. Exit codes are part of the
  interface: 0 is the thing you asked for, 1 is a problem found, 2 is an unknown fault, 3 is a
  planned fault that is not built, 4 is a conflict refused before anything was written.
- **One state file per fault**, recording what the fault changed so `reset` puts it back exactly
  as it found it.
- **The outside world is behind an interface** (`store`, `dns`) with file-backed doubles, so a
  test never touches a live system. `RealStoreAdapter` shows where a real client plugs in - this
  repo carries no client code on purpose.
- **A scope guard**: a client only works on the store or zone it was given. A fault that reaches
  outside its scope is refused before anything is written.
- **Credentials come from the environment only and are never printed.** `masked()` reports the
  shape - `TOKEN: 24 chars, value not printed`.

## The parts that are not obvious

- `present` and `absent` read what a visitor would get, not what was written. A cached answer is
  the usual reason a fix looks applied and is not what anyone sees.
- A failed seed **keeps its state on purpose**: whatever was already changed still has to be
  taken back, and the state file is the only thing that knows what was changed.
- Load problems are reported and do not stop the rest of the catalog: a module that cannot import,
  is missing a required name, or reuses an id is named. `status` exits 0 only when every fault is
  clean, so a half-broken catalog cannot report itself as fine.
- Idempotence is reported, not assumed: a second `seed` on something already planted does nothing
  and says so; same for `reset`.
- `CONFLICTS` are refused *before* anything is written, and the conflict releases when the other
  fault is taken back.
- A planned-but-not-built fault shows as NOT BUILT instead of being quietly left out.
- `prove` runs seed -> present -> reset -> absent twice, one line per step, and cleans up if a
  step fails, so a failed prove never leaves something planted.
- A check with no state file says so plainly instead of assuming one - it is reading the
  known-good default, not a record.

## Running it

```bash
python3 -m unittest discover -s tests
python3 -m faultkit list
python3 -m faultkit prove F1
python3 examples/demo.py
```

No install step. Python 3.10 or newer. Settings and the synthetic names live in `.env.example`.

## Example (real output of `python3 examples/demo.py`)

```
A fault, start to finish. Nothing here is real data, and nothing calls a network.

1. Plant it, check that it is there, take it out, check that it is gone.
F1 seeding: A listed product cannot be bought
F1 seed done: product is listed but cannot be bought
F1 present: YES  can_buy=False
F1 reset done: record put back as it was found
F1 absent: YES  can_buy=no record

2. Re-plant it, then ask again: a second seed changes nothing and says so.
F1 seeding: A listed product cannot be bought
F1 seed done: product is listed but cannot be bought
F1 already seeded (since now); nothing changed

3. A fault that cannot load is reported; the rest of the catalog still works.
F1   built     A listed product cannot be bought  [owner: unassigned]
F2   built     A page rule sends the blog to a host that does not answer  [owner: unassigned]
F95  NOT BUILT A cached page is served after its content changed  [owner: unassigned]
F96  NOT BUILT A redirect sends a visitor to a host that does not answer  [owner: unassigned]
LOAD PROBLEM: faultkit/faults/broken_example.py: cannot load: RuntimeError: this module cannot be imported

4. The scope guard: a fault may only touch the store or zone it was given.
   refused, and nothing was written: store another-store is not one this fault was given (test-store)
   refused: zone other-zone.test is not one this fault was given (example.test)

5. A credential is read from the environment, and only its shape is printed.
   FAULTKIT_TEST_TOKEN is not set; a secret comes from the environment only
   what a reader would see about the credential: FAULTKIT_TEST_TOKEN: not set

6. The prove loop, run twice, one line per step.
F2 seeding: A page rule sends the blog to a host that does not answer
F2 seed done: rule points at a host that does not answer
PROVE F2 run 1/2 step seed: OK exit=0
F2 present: YES  rule=origin.invalid
PROVE F2 run 1/2 step check present: OK exit=0
F2 reset done: rule put back as it was found
PROVE F2 run 1/2 step reset: OK exit=0
F2 absent: YES  rule=none
PROVE F2 run 1/2 step check absent: OK exit=0
F2 seeding: A page rule sends the blog to a host that does not answer
F2 seed done: rule points at a host that does not answer
PROVE F2 run 2/2 step seed: OK exit=0
F2 present: YES  rule=origin.invalid
PROVE F2 run 2/2 step check present: OK exit=0
F2 reset done: rule put back as it was found
PROVE F2 run 2/2 step reset: OK exit=0
F2 absent: YES  rule=none
PROVE F2 run 2/2 step check absent: OK exit=0
PROVE F2: PASS (seed -> present -> reset -> absent, 2 runs) exit=0
```

## Test results

Literal output of `python3 -m unittest discover -s tests` from a clean clone:

```
.........................
----------------------------------------------------------------------
Ran 25 tests in 0.631s

OK
```

Covered, each with a control that proves the guard can fail: a module that cannot import is a
load problem while the others still load; a duplicate id is named rather than quietly taken; a
module missing a required name is reported; a file with no `FAULT_ID` is treated as a helper; a
second seed and a second reset change nothing and say so; a conflicting fault is refused before
anything is written and releases after a reset; a failed seed keeps its state so reset can still
undo the half-done change; a lost state file is said plainly; the scope guard refuses a store or
zone it was not given and says plainly when none is configured; `prove` fails on the first bad
step, exits non-zero, and cleans up; no printed line contains a credential value; the demo itself
is tested so its story cannot drift back.

The tests run with warnings as errors (`-W error::ResourceWarning`) so an unclosed file is a
failure, not noise.

## Layout

```
faultkit/
  catalog.py     commands and exit codes
  framework.py   state file, world interfaces, scope guard, secrets
  slots.py       planned-but-not-built entries the catalog shows as NOT BUILT
  faults/        two example fault modules (synthetic names)
tests/           one file per area
examples/demo.py
```

MIT licensed.
