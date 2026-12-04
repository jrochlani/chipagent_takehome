# Change impact: testplan_text_change

**1 file(s) changed. Rules: 1 directly affected, 0 reached across a module port, 0 more in the same file only. 0 of 8 formal proofs need re-running.**

## Files changed

| File | Kind | Changed (old) lines | In graph | Diff matches disk |
|---|---|---|---|---|
| `.../data/rv_timer_testplan.hjson` | testplan | 64 | yes | yes |

## Rules directly affected

Direct = the rule's own source text changed, a quoted evidence line of one of its links changed, or a signal it is realized by is wired or declared on a changed line.

| Rule | Why | Gaps | Formal proofs for it | Rule text |
|---|---|---|---|---|
| R15 | checked by testpoint min_value (AI link, confidence 0.5) | - | - | Each timer generates an interrupt when its counter value is equal to or greater than the p |

## Testpoints, tests and sequences affected

- **Testpoints** (1): min_value
- **Tests** (1): rv_timer_min
- **Sequences** (0): none

## Formal proofs

| Proof | Rule | Module | Re-run? | Why |
|---|---|---|---|---|
| G02 | R07 | timer_core | no | none of its files changed |
| G17 | R37 | timer_core | no | none of its files changed |
| G18 | R39 | timer_core | no | none of its files changed |
| G19 | R40 | timer_core | no | none of its files changed |
| G20 | R41 | timer_core | no | none of its files changed |
| G22 | R45 | rv_timer | no | none of its files changed |
| G23 | R46 | rv_timer | no | none of its files changed |
| X01 | R21 | timer_core | no | none of its files changed |

## What to re-run

- graph, evidence, gaps: `python -m atlas run --ip rv_timer      (saved AI outputs are reused; steps H and M re-check your sheets)`

## Notes

- No formal proof needs re-running: a proof depends only on the RTL files its harness compiles and its own harness file, and none of those changed.

## Limits of this trace

- Rule links are partly AI-made (recall against hand labels is low), so the rule list can MISS rules; the proof list does not have this problem.
- Downstream data flow through assignments is not traced: the graph has no expression-level data flow. A changed signal affects its own rules and the signal on the other side of a module port, not everything computed from it.
- Entry extents in testplans, tests and sequences run from an entry's first line to the next entry's first line (the graph stores start lines only).
- A pure addition counts as touching the old lines just before and after it, so the report can over-report by a line; a removed or replaced line is always counted.
