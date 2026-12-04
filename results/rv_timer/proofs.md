# Atlas formal results: rv_timer

Tool: SymbiYosys with the smtbmc engine. `prove` = k-induction (base case from reset plus induction step) at the depth shown;
`cover` = search for a trace that reaches the guard. A verdict is `proven` only when BOTH succeed.

| Gap | Rule | Module | Depth | Verdict | Attempts | Flags |
|---|---|---|---|---|---|---|
| G02 | R07 | timer_core | 16 | **proven** | 1 | none |
| G17 | R37 | timer_core | 16 | **proven** | 1 | none |
| G18 | R39 | timer_core | 16 | **proven** | 1 | none |
| G19 | R40 | timer_core | 16 | **proven** | 1 | none |
| G20 | R41 | timer_core | 16 | **proven** | 1 | none |
| G22 | R45 | rv_timer | 12 | **proven** | 1 | hand revised (not AI output) |
| G23 | R46 | rv_timer | 12 | **proven** | 1 | none |
| X01 | R21 | timer_core | 16 | **proven** | 1 | hand written (not AI output) |

Verdict counts: proven 8, refuted_with_counterexample 0, vacuous 0, gave_up 0

**No property needed the retry loop**: every one proved and covered on its first run. The loop is tested separately on seeded failures (see below).

## G02 (R07): proven

- guard: `mtime > (64'hFFFF_FFFF_FFFF_FFFF - {56'h0, step})`
- check: `(mtime_d < {56'h0, step}) && (mtime_d < mtime) && ((mtime_d - mtime) == {56'h0, step})`
- assumptions: none
- attempt 1: prove pass, cover reached (proven); logs and traces in `results/rv_timer/proofs/G02/attempt1`

## G17 (R37): proven

- guard: `active && (mtime[63] != mtimecmp0[63])`
- check: `intr0 == mtime[63]`
- assumptions: none
- attempt 1: prove pass, cover reached (proven); logs and traces in `results/rv_timer/proofs/G17/attempt1`

## G18 (R39): proven

- guard: `({56'd0, step} > ~mtime)`
- check: `(mtime_d == ({56'd0, step} - ~mtime - 64'd1)) && (mtime_d < {56'd0, step}) && (mtime_d < mtime)`
- assumptions: none
- attempt 1: prove pass, cover reached (proven); logs and traces in `results/rv_timer/proofs/G18/attempt1`

## G19 (R40): proven

- guard: `active && active_q && tick_q && (mtime_q < mtimecmp0_q) && (mtime_d_q < mtime_q) && (mtime == mtime_d_q) && (mtimecmp0 == mtimecmp0_q)`
- check: `!intr0_q && !intr0`
- assumptions: none
- attempt 1: prove pass, cover reached (proven); logs and traces in `results/rv_timer/proofs/G19/attempt1`

## G20 (R41): proven

- guard: `active && (mtimecmp0 < mtime)`
- check: `intr0 == 1'b1`
- assumptions: none
- attempt 1: prove pass, cover reached (proven); logs and traces in `results/rv_timer/proofs/G20/attempt1`

## G22 (R45): proven

- guard: `mtimecmp_update_q || cmp_lower_qe_q || cmp_upper_qe_q`
- check: `!intr_state_q && (mtimecmp_update_q == (cmp_lower_qe_q || cmp_upper_qe_q))`
- assumptions: none
- attempt 1: prove pass, cover reached (proven); logs and traces in `results/rv_timer/proofs/G22/attempt1`

## G23 (R46): proven

- guard: `cmp_lower_qe_q || cmp_upper_qe_q`
- check: `intr_state_q == 1'b0`
- assumptions: none
- attempt 1: prove pass, cover reached (proven); logs and traces in `results/rv_timer/proofs/G23/attempt1`

## X01 (R21): proven

- guard: `active && (mtime == mtimecmp0)`
- check: `intr0`
- assumptions: none
- attempt 1: prove pass, cover reached (proven); logs and traces in `results/rv_timer/proofs/X01/attempt1`

## Do the properties catch a broken design? (mutation check)

Each property was also run on hand-made bugs in a COPY of the RTL. `KILLED` = the property failed (it notices the bug).
A property is only expected to catch bugs it is about. `survived` on a related bug is a hole to know about.

- **G02**: signed_compare survived; low32_compare survived; strict_compare survived; compare_next_value survived; saturating_add KILLED; wrap_to_zero KILLED
- **G17**: signed_compare KILLED; low32_compare KILLED; strict_compare survived; compare_next_value KILLED; saturating_add survived; wrap_to_zero survived
- **G18**: signed_compare survived; low32_compare survived; strict_compare survived; compare_next_value survived; saturating_add KILLED; wrap_to_zero KILLED
- **G19**: signed_compare KILLED; low32_compare survived; strict_compare survived; compare_next_value survived; saturating_add survived (cover unreachable on this mutant); wrap_to_zero survived
- **G20**: signed_compare KILLED; low32_compare KILLED; strict_compare survived; compare_next_value KILLED; saturating_add survived; wrap_to_zero survived
- **G22**: update_lower_only KILLED; clear_value_dropped KILLED; clear_enable_dropped KILLED
- **G23**: update_lower_only KILLED; clear_value_dropped KILLED; clear_enable_dropped KILLED
- **X01**: signed_compare survived; low32_compare survived; strict_compare KILLED; compare_next_value KILLED; saturating_add survived; wrap_to_zero survived

Bugs tried: `signed_compare` = interrupt compare treats mtime and mtimecmp as signed numbers; `low32_compare` = interrupt compare looks at the low 32 bits only; `strict_compare` = interrupt needs mtime > mtimecmp instead of >=; `compare_next_value` = interrupt compares the NEXT counter value (mtime_d) instead of mtime; `saturating_add` = counter sticks at all-ones instead of wrapping; `wrap_to_zero` = counter wraps to exactly zero, losing the remainder; `update_lower_only` = only a write to COMPARE_LOWER0_0 counts as updating mtimecmp; `clear_value_dropped` = a compare write no longer forces the interrupt state to 0; `clear_enable_dropped` = a compare write no longer enables a hardware write to the interrupt state
