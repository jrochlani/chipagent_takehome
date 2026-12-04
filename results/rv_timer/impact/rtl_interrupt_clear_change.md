# Change impact: rtl_interrupt_clear_change

**1 file(s) changed. Rules: 4 directly affected, 0 reached across a module port, 24 more in the same file only. 2 of 8 formal proofs need re-running.**

## Files changed

| File | Kind | Changed (old) lines | In graph | Diff matches disk |
|---|---|---|---|---|
| `.../rtl/rv_timer.sv` | rtl | 82 | yes | yes |

## Rules directly affected

Direct = the rule's own source text changed, a quoted evidence line of one of its links changed, or a signal it is realized by is wired or declared on a changed line.

| Rule | Why | Gaps | Formal proofs for it | Rule text |
|---|---|---|---|---|
| R36 | signal rv_timer.mtimecmp_update: drives wiring on changed line 82 | - | - | After software modifies mtime, it must write mtimecmp afterwards to clear any pending inte |
| R38 | the quote for its realized_by link to rv_timer.hw2reg.intr_state0.de (rv_timer.sv:82-82) changed; signal rv_timer.hw2reg.intr_state0.de: drives wiring on changed line 82 | - | - | When mtime passes the comparison value, the interrupt is raised and its source is indicate |
| R45 | signal rv_timer.mtimecmp_update: drives wiring on changed line 82 | - | G22 | Updating the memory-mapped mtimecmp registers clears the timer interrupt. |
| R46 | signal rv_timer.mtimecmp_update: drives wiring on changed line 82 | - | G23 | A write to either COMPARE_LOWER0_0 or COMPARE_UPPER0_0 can clear the timer interrupt sourc |

**Same file only** (realized by a signal in a changed file, but no changed line touches it; 24): R01, R02, R03, R04, R05, R06, R08, R09, R10, R11, R13, R15, R17, R18, R20, R21, R24, R25, R26, R27, R28, R33, R43, R44

## Testpoints, tests and sequences affected

- **Testpoints** (0): none
- **Tests** (0): none
- **Sequences** (0): none

Signals touched: `rv_timer.hw2reg.intr_state0.de`, `rv_timer.intr_timer_state_de`, `rv_timer.mtimecmp_update`

## AI links whose quoted evidence is on a changed line (re-check these)

| Rule | Link | Evidence | AI confidence |
|---|---|---|---|
| R38 | realized_by -> rv_timer.hw2reg.intr_state0.de | rv_timer.sv:82-82 | 0.6 |

## Formal proofs

| Proof | Rule | Module | Re-run? | Why |
|---|---|---|---|---|
| G02 | R07 | timer_core | no | none of its files changed |
| G17 | R37 | timer_core | no | none of its files changed |
| G18 | R39 | timer_core | no | none of its files changed |
| G19 | R40 | timer_core | no | none of its files changed |
| G20 | R41 | timer_core | no | none of its files changed |
| G22 | R45 | rv_timer | **YES** | cites a changed line, and compiles `rv_timer.sv` |
| G23 | R46 | rv_timer | **YES** | cites a changed line, and compiles `rv_timer.sv` |
| X01 | R21 | timer_core | no | none of its files changed |

## What to re-run

- formal proofs: `python -m atlas.formal.prove --only=G22,G23`
- lint: `python -m atlas.lint.run_lint`
- graph, evidence, gaps: `python -m atlas run --ip rv_timer      (saved AI outputs are reused; steps H and M re-check your sheets)`

## Check against reality

This edit is the same as the planted bug `clear_enable_dropped` from the mutation check, where the proofs were really run on the changed RTL. Proofs that actually FAILED on it: G22, G23. The tracer said to re-run: G22, G23. Every proof that failed was on the tracer's re-run list: **sound on this example.** The tracer's list is every proof that compiles the changed file, so it is longer than the set that fails; it cannot know in advance which will fail.

## Notes

- Some AI rules or links cite changed lines. Their quotes can no longer be trusted until re-checked. A fresh AI run does that (`python -m atlas run --ip rv_timer --refresh-ai`) but it renumbers rules and gaps, so you would have to redo your labels and gap review.

## Limits of this trace

- Rule links are partly AI-made (recall against hand labels is low), so the rule list can MISS rules; the proof list does not have this problem.
- Downstream data flow through assignments is not traced: the graph has no expression-level data flow. A changed signal affects its own rules and the signal on the other side of a module port, not everything computed from it.
- Entry extents in testplans, tests and sequences run from an entry's first line to the next entry's first line (the graph stores start lines only).
- A pure addition counts as touching the old lines just before and after it, so the report can over-report by a line; a removed or replaced line is always counted.
