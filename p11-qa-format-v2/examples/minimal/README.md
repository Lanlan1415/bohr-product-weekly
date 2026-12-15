# examples/minimal

Six-paragraph toy paper (`case.json`), three Chinese questions, and a clean
answers draft (`answers.json`). One-shot self-check from the package root:

```bash
python3 -I ../../scripts/run_example.py
```

This proves: assemble → audit → validate all green on the clean draft, and an
invented quote is CAUGHT by the audit (negative test). These files are
examples only — not an official case result.
