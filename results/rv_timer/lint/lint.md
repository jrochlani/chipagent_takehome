# Lint: Verilator `--lint-only -Wall`

Lint is a static check. It says nothing about behavior; it finds suspicious code. Nothing was suppressed.

- **`timer_core.sv` (the RTL most proofs target): 0 warnings, 0 errors.**
- Generated harnesses: 8 files, **170 warnings in total, 0 errors**, all from the fixed template (below).
- The two harnesses on the real `rv_timer` also compile OpenTitan's shared library files: 224 warnings in code I did not write and do not verify (2 runs lint the same 78 files, so these are counted twice).

| Target | Files | Warnings | Errors | Generated harness | OpenTitan |
|---|---|---|---|---|---|
| timer_core | 1 | 0 | 0 | 0 | 0 |
| harness_G02 | 2 | 20 | 0 | 20 | 0 |
| harness_G17 | 2 | 20 | 0 | 20 | 0 |
| harness_G18 | 2 | 20 | 0 | 20 | 0 |
| harness_G19 | 2 | 13 | 0 | 13 | 0 |
| harness_G20 | 2 | 19 | 0 | 19 | 0 |
| harness_G22 | 79 | 140 | 0 | 28 | 112 |
| harness_G23 | 79 | 142 | 0 | 30 | 112 |
| harness_X01 | 2 | 20 | 0 | 20 | 0 |

## What each warning means here

| Code | Where | Count | Verdict | Meaning |
|---|---|---|---|---|
| UNUSEDPARAM | OpenTitan | 138 | library, not ours | unused parameters in OpenTitan's shared prim/tlul packages, pulled in by the real `rv_timer` build |
| PINCONNECTEMPTY | OpenTitan | 74 | library, not ours | OpenTitan instances leave some output pins open on purpose |
| UNUSEDSIGNAL | OpenTitan | 10 | library, not ours | unused inputs or signals inside OpenTitan's shared library modules |
| WIDTHEXPAND | OpenTitan | 2 | library, not ours | a width mismatch inside OpenTitan's `prim_diff_decode.sv`; not in `timer_core.sv` or `rv_timer.sv`; reported, not investigated |
| PROCASSINIT | generated harness | 90 | by design | the harness gives its state variables start values (`first = 1`, `x_q = 0`) so the formal tool starts in a known state; it is never synthesized |
| UNUSEDSIGNAL | generated harness | 64 | by design | the template declares the whole signal vocabulary and its previous-cycle copies; one property uses only a few |
| DECLFILENAME | generated harness | 8 | style | the file is `harness.sv` but the module is `atlas_harness` |
| SYNCASYNCNET | generated harness | 8 | worth knowing | `rst_ni` is an asynchronous reset inside `timer_core` but the harness samples it synchronously for its history registers; harmless in the formal model (the tool converts async resets), but it would be a clock-domain smell in real hardware |

The harness files produce only these warning kinds: ['DECLFILENAME', 'PROCASSINIT', 'SYNCASYNCNET', 'UNUSEDSIGNAL']. None is a width, type or logic warning, so none points at a problem in an AI-written expression; they come from the fixed template. Nothing here points at a bug in `timer_core.sv` or `rv_timer.sv`. Per-target logs: `results/rv_timer/lint/<target>.log`.
