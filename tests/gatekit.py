"""A gateway over the shared test world, with one user per role."""

import time

from authz.audit import Audit
from authz.store import Store
from gateway.service import Gateway
from lakehouse.warehouse import connect


def make(world, root, **kw):
    store = Store(root / "auth.db")
    con = connect(world["wh"])
    people = [r[0] for r in con.execute(
        "SELECT entity_id FROM gold.dim_student WHERE n_crm = 1 ORDER BY 1").fetchall()]
    con.close()
    scopes = {"teacher": ["AAA"], "advisor": people[:8]}
    tokens = {}
    for role in ("admin", "analyst", "teacher", "advisor", "auditor", "steward", "privacy"):
        store.add_user(f"u-{role}", role, scopes.get(role, []))
        tokens[role] = store.issue(f"u-{role}", time.time())
    gw = Gateway(world["lake"], store, Audit(root / "audit.db"), b"test-pepper", **kw)
    return gw, tokens, people
