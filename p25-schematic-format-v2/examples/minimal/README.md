# examples/minimal

Toy entity-relation schematic: ligand A -> receptor B -> adaptor C -> kinase
D -> transcription factor E -> gene F, plus drug X inhibiting kinase D.
One-shot self-check from the package root:

```bash
python3 -I ../../scripts/run_example.py
```

Proves: make_figure really renders a PNG preview (plus PDF and the layered
editable SVG with data-source provenance); assemble embeds the svg_audit and
validates green; and the negatives are CAUGHT (ghost entity, semantic arrow
kind flip, reversed arrow direction geometry, legend color mismatch, undrawn
ledger relation). matplotlib is optional: when absent the same chain must end
in honest status=partial with export_unavailable, never a fabricated export.
Examples only.
