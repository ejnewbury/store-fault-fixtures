"""F2: a rule sends a host to a place that does not answer.

The check reads what a visitor would get, not what was written, because a cached answer is
the usual reason a fix looks applied and is not what anyone sees.
"""
from faultkit.framework import dns

FAULT_ID = "F2"
TITLE = "A page rule sends the blog to a host that does not answer"
OWNER = "unassigned"
CONFLICTS = []
describe = {
    "complaint": "The blog says too many redirects, or shows an error page.",
    "systems": ["dns", "cache"],
    "problems": ["wrong-host"],
    "fix": "Point the rule at the host that answers, then clear the cached copy.",
}
KEY = "rule-blog"


def seed(ctx):
    d = dns()
    ctx.save(original=d.get(KEY))
    d.put(KEY, {"to": "origin.invalid"})
    return "rule points at a host that does not answer"


def reset(ctx):
    d = dns()
    if ctx.lost:
        return "no state file: the known-good default is that no rule exists"
    d.put(KEY, ctx.state.get("original"))
    return "rule put back as it was found"


def present(ctx):
    d = dns().get(KEY)
    return (d is not None and d.get("to") == "origin.invalid"), f"rule={"none" if d is None else d.get("to")}"


def absent(ctx):
    d = dns().get(KEY)
    return (d is None or d.get("to") != "origin.invalid"), f"rule={"none" if d is None else d.get("to")}"
