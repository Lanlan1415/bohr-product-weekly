# Walkthrough (EXAMPLE ONLY)

```bash
python3 -I submission/scripts/run_example.py
```

Expected: render 2 figures -> audit clean -> assemble success -> validate ok;
negatives: off-token color CAUGHT, entity removal CAUGHT, asset over-use CAUGHT.

Real-case flow: inventory source entities -> write tokens/assets/figures JSON
-> render -> audit -> fix -> assemble -> validate. Add/replace a figure by
appending to figures.json with the SAME tokens/assets (never hand-edit SVG).
