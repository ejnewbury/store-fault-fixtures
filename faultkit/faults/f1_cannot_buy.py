"""F1: a product the storefront still lists, but a visitor cannot buy.

The fault records what it changed, so reset puts the record back exactly as it found it.
It only ever touches the store it was given; anything else is refused before anything is
written.
"""
from faultkit.framework import store

FAULT_ID = "F1"
TITLE = "A listed product cannot be bought"
OWNER = "unassigned"
CONFLICTS = []
describe = {
    "complaint": "It shows on the shop but people say they cannot order it.",
    "systems": ["store"],
    "problems": ["cannot-buy"],
    "fix": "Restock it, or take it off the storefront.",
}
KEY = "product-1"


def seed(ctx):
    s = store()
    ctx.save(original=s.get(KEY))
    s.put(KEY, {"listed": True, "can_buy": False})
    return "product is listed but cannot be bought"


def reset(ctx):
    s = store()
    if ctx.lost:
        return "no state file: the known-good default is that nothing was changed"
    s.put(KEY, ctx.state.get("original"))
    return "record put back as it was found"


def present(ctx):
    d = store().get(KEY)
    return (d is not None and d.get("can_buy") is False), f"can_buy={'no record' if d is None else d.get('can_buy')}"


def absent(ctx):
    d = store().get(KEY)
    return (d is None or d.get("can_buy") is True), f"can_buy={'no record' if d is None else d.get('can_buy')}"
