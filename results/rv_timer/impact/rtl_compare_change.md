# Change impact: rtl_compare_change

**1 file(s) changed. Rules: 12 directly affected, 7 reached across a module port, 9 more in the same file only. 8 of 8 formal proofs need re-running.**

## Files changed

| File | Kind | Changed (old) lines | In graph | Diff matches disk |
|---|---|---|---|---|
| `.../rtl/timer_core.sv` | rtl | 45 | yes | yes |

## Rules directly affected

Direct = the rule's own source text changed, a quoted evidence line of one of its links changed, or a signal it is realized by is wired or declared on a changed line.

| Rule | Why | Gaps | Formal proofs for it | Rule text |
|---|---|---|---|---|
| R02 | signal timer_core.active: drives wiring on changed line 45 | - | - | Software can enable the timer by writing the CTRL CSR. |
| R03 | signal timer_core.active: drives wiring on changed line 45 | - | - | Software can disable the timer by writing the CTRL CSR. |
| R04 | the quote for its realized_by link to timer_core.intr (timer_core.sv:45-45) changed; signal timer_core.intr: drives wiring on changed line 45 | - | - | The timer raises an interrupt when the counter register value matches the compare register |
| R08 | signal timer_core.mtimecmp: drives wiring on changed line 45 | - | - | The timer compare register is 64 bits wide. |
| R15 | the quote for its realized_by link to timer_core.intr (timer_core.sv:45-45) changed; signal timer_core.intr: drives wiring on changed line 45 | - | - | Each timer generates an interrupt when its counter value is equal to or greater than the p |
| R20 | the quote for its realized_by link to timer_core.mtime (timer_core.sv:45-45) changed; the quote for its realized_by link to timer_core.mtimecmp (timer_core.sv:45-45) changed (+2 more) | - | - | The comparator compares the full 64-bit mtime value against the full 64-bit mtimecmp value |
| R21 | the quote for its realized_by link to timer_core.intr (timer_core.sv:45-45) changed; signal timer_core.intr: drives wiring on changed line 45 | - | X01 | The timer raises an interrupt whenever mtime is greater than or equal to mtimecmp. |
| R25 | the quote for its realized_by link to timer_core.intr (timer_core.sv:45-45) changed; signal timer_core.intr: drives wiring on changed line 45 | - | - | Each hart may have multiple sets of mtimecmp registers, comparator logic and expire interr |
| R37 | the quote for its realized_by link to timer_core.intr (timer_core.sv:45-45) changed; the quote for its realized_by link to timer_core.mtime (timer_core.sv:45-45) changed (+4 more) | - | G17 | The comparison between mtime and mtimecmp is unsigned. |
| R40 | the quote for its realized_by link to timer_core.intr (timer_core.sv:45-45) changed; signal timer_core.intr: drives wiring on changed line 45 | - | G19 | With a step value above 1, a single tick can carry mtime from below mtimecmp past the end  |
| R41 | the quote for its realized_by link to timer_core.intr (timer_core.sv:45-45) changed; signal timer_core.intr: drives wiring on changed line 45 | - | G20 | If mtimecmp is set to a value smaller than the current mtime, an interrupt is signaled imm |
| R43 | the quote for its realized_by link to timer_core.intr (timer_core.sv:45-45) changed; signal timer_core.intr: drives wiring on changed line 45 | - | - | The timer generates an interrupt whenever mtime is greater than or equal to mtimecmp. |

**Reached across a module port** (a signal they are realized by is on the same net as a changed signal; 7): R01, R06, R10, R13, R17, R33, R38

**Same file only** (realized by a signal in a changed file, but no changed line touches it; 9): R05, R07, R11, R12, R14, R18, R19, R29, R39

## Testpoints, tests and sequences affected

- **Testpoints** (0): none
- **Tests** (0): none
- **Sequences** (0): none

Signals touched: `rv_timer.active`, `rv_timer.intr_timer_set`, `rv_timer.mtime`, `rv_timer.mtimecmp`, `timer_core.active`, `timer_core.intr`, `timer_core.mtime`, `timer_core.mtimecmp`

## AI links whose quoted evidence is on a changed line (re-check these)

| Rule | Link | Evidence | AI confidence |
|---|---|---|---|
| R04 | realized_by -> timer_core.intr | timer_core.sv:45-45 | 0.95 |
| R15 | realized_by -> timer_core.intr | timer_core.sv:45-45 | 0.95 |
| R20 | realized_by -> timer_core.mtime | timer_core.sv:45-45 | 0.9 |
| R20 | realized_by -> timer_core.mtimecmp | timer_core.sv:45-45 | 0.9 |
| R21 | realized_by -> timer_core.intr | timer_core.sv:45-45 | 0.95 |
| R25 | realized_by -> timer_core.intr | timer_core.sv:45-45 | 0.6 |
| R37 | realized_by -> timer_core.intr | timer_core.sv:45-45 | 0.8 |
| R37 | realized_by -> timer_core.mtime | timer_core.sv:45-45 | 0.6 |
| R37 | realized_by -> timer_core.mtimecmp | timer_core.sv:45-45 | 0.6 |
| R40 | realized_by -> timer_core.intr | timer_core.sv:45-45 | 0.4 |
| R41 | realized_by -> timer_core.intr | timer_core.sv:45-45 | 0.7 |
| R43 | realized_by -> timer_core.intr | timer_core.sv:45-45 | 0.95 |

## Formal proofs

| Proof | Rule | Module | Re-run? | Why |
|---|---|---|---|---|
| G02 | R07 | timer_core | **YES** | compiles `timer_core.sv` |
| G17 | R37 | timer_core | **YES** | cites a changed line, and compiles `timer_core.sv` |
| G18 | R39 | timer_core | **YES** | compiles `timer_core.sv` |
| G19 | R40 | timer_core | **YES** | compiles `timer_core.sv` |
| G20 | R41 | timer_core | **YES** | cites a changed line, and compiles `timer_core.sv` |
| G22 | R45 | rv_timer | **YES** | compiles `timer_core.sv` |
| G23 | R46 | rv_timer | **YES** | compiles `timer_core.sv` |
| X01 | R21 | timer_core | **YES** | cites a changed line, and compiles `timer_core.sv` |

## What to re-run

- formal proofs: `python -m atlas.formal.prove --only=G02,G17,G18,G19,G20,G22,G23,X01`
- lint: `python -m atlas.lint.run_lint`
- directed simulation: `python -m atlas.sim.run_sim`
- graph, evidence, gaps: `python -m atlas run --ip rv_timer      (saved AI outputs are reused; steps H and M re-check your sheets)`

## Check against reality

This edit is the same as the planted bug `strict_compare` from the mutation check, where the proofs were really run on the changed RTL. Proofs that actually FAILED on it: X01. The tracer said to re-run: G02, G17, G18, G19, G20, G22, G23, X01. Every proof that failed was on the tracer's re-run list: **sound on this example.** The tracer's list is every proof that compiles the changed file, so it is longer than the set that fails; it cannot know in advance which will fail.

## Notes

- Some AI rules or links cite changed lines. Their quotes can no longer be trusted until re-checked. A fresh AI run does that (`python -m atlas run --ip rv_timer --refresh-ai`) but it renumbers rules and gaps, so you would have to redo your labels and gap review.

## Limits of this trace

- Rule links are partly AI-made (recall against hand labels is low), so the rule list can MISS rules; the proof list does not have this problem.
- Downstream data flow through assignments is not traced: the graph has no expression-level data flow. A changed signal affects its own rules and the signal on the other side of a module port, not everything computed from it.
- Entry extents in testplans, tests and sequences run from an entry's first line to the next entry's first line (the graph stores start lines only).
- A pure addition counts as touching the old lines just before and after it, so the report can over-report by a line; a removed or replaced line is always counted.
