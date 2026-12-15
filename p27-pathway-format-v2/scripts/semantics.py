#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""semantics.py -- verb -> arrow-kind mapping for pathway diagrams (illustration-03).

The single semantic table shared by make_figure.py (drawing) and
pathway_check.py (auditing). The ledger stores the biological VERB from the
source text; the arrow kind is always DERIVED here, never hand-assigned, so
the figure cannot drift from what the source sentence says:

  促进/激活/磷酸化 ...      -> activ   (triangle head)
  抑制/阻断/降解/泛素化 ... -> inhib   (bar head)
  结合/募集/二聚化 ...      -> bind    (dot end)
  转运/易位/释放/分泌 ...   -> flow    (open head)

An unknown verb is an ERROR (refuse to guess): extend this table explicitly
with a comment if a case truly needs a new verb.
Pure stdlib, no network.
"""
from __future__ import annotations

KINDS = ("activ", "inhib", "bind", "flow")

SEMANTICS = {
    # activ: promotion, activation, covalent activation
    "促进": "activ", "激活": "activ", "磷酸化": "activ", "上调": "activ",
    "催化": "activ", "活化": "activ",
    "promotes": "activ", "promote": "activ", "activates": "activ",
    "activate": "activ", "phosphorylates": "activ", "phosphorylate": "activ",
    "upregulates": "activ", "catalyzes": "activ", "stimulates": "activ",
    # inhib: inhibition, blocking, degradation
    "抑制": "inhib", "阻断": "inhib", "降解": "inhib", "泛素化": "inhib",
    "下调": "inhib", "拮抗": "inhib",
    "inhibits": "inhib", "inhibit": "inhib", "blocks": "inhib",
    "degrades": "inhib", "ubiquitinates": "inhib", "represses": "inhib",
    "antagonizes": "inhib", "downregulates": "inhib",
    # bind: physical association, recruitment, complex formation
    "结合": "bind", "募集": "bind", "二聚化": "bind", "锚定": "bind",
    "binds": "bind", "bind": "bind", "recruits": "bind", "recruit": "bind",
    "dimerizes": "bind", "associates": "bind",
    # flow: translocation, transport, release
    "转运": "flow", "易位": "flow", "释放": "flow", "分泌": "flow", "进入": "flow",
    "translocates": "flow", "translocate": "flow", "transports": "flow",
    "releases": "flow", "secretes": "flow", "shuttles": "flow",
}


def kind_of(verb) -> str | None:
    """Arrow kind for a biological verb, or None when unknown (refuse to guess)."""
    v = str(verb or "").strip().lower()
    return SEMANTICS.get(v)
