# examples/minimal

Toy biological pathway: EGF -> EGFR (membrane) -> GRB2/SOS/Ras/RAF/MEK/ERK
(cytosol) -> ELK1/c-Fos (nucleus), plus inhibitor U0126 blocking MEK.
One-shot self-check from the package root:

```bash
python3 -I ../../scripts/run_example.py
```

Proves: make_figure really renders a PNG preview (plus PDF and the layered
editable SVG with data-source provenance); assemble embeds the pathway_check
and validates green; and the negatives are CAUGHT (synonym drawn instead of
the canonical name, inhibiting verb drawn as an activating arrow, reversed
arrow direction by geometry, legend color mismatch, undrawn ledger relation,
receptor misplaced out of the membrane panel). matplotlib is optional: when
absent the same chain must end in honest status=partial with
export_unavailable, never a fabricated export. Examples only.
