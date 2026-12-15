# examples/minimal

Toy biological-source chart: 5 plant extracts x 2 doses (growth inhibition %).
One-shot self-check from the package root:

```bash
python3 -I ../../scripts/run_example.py
```

Proves: chart_gen really renders PNG(300dpi)/SVG(text-layered)/PDF and writes
mapping.json; assemble embeds the chart_audit and validates green; and the
four negatives are CAUGHT (legend-series mismatch, forged value_range, missing
export, stale mapping after a source-data edit). matplotlib is optional: when
absent the same chain must end in honest status=partial with
export_unavailable, never a fabricated figure. Examples only.
