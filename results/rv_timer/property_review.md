# Property review (human gate)

Your verdicts on the formal properties. Atlas did not fill these in: they come from `eval/property_review.csv`. A proof only says the property holds; this review says whether the property is the right one.

**7 approved, 1 partly, 0 rejected, out of 8.**

| Gap | Rule | Origin | Proof result | Your verdict |
|---|---|---|---|---|
| G02 | R07 | ai | proven | **approved** |
| G17 | R37 | ai | proven | **approved** |
| G18 | R39 | ai | proven | **partly** |
| G19 | R40 | ai | proven | **approved** |
| G20 | R41 | ai | proven | **approved** |
| G22 | R45 | hand-revised | proven | **approved** |
| G23 | R46 | ai | proven | **approved** |
| X01 | R21 | hand-written | proven | **approved** |

## G02: approved

- Rule R07: The timer counter wraps around when it overflows.
- Property on `timer_core`: guard `mtime > (64'hFFFF_FFFF_FFFF_FFFF - {56'h0, step})`; check `(mtime_d < {56'h0, step}) && (mtime_d < mtime) && ((mtime_d - mtime) == {56'h0, step})`
- Proof: proven

## G17: approved

- Rule R37: The comparison between mtime and mtimecmp is unsigned.
- Property on `timer_core`: guard `active && (mtime[63] != mtimecmp0[63])`; check `intr0 == mtime[63]`
- Proof: proven

## G18: partly

- Rule R39: On reaching the end of the 64-bit range, mtime wraps to zero and continues to increment.
- Property on `timer_core`: guard `({56'd0, step} > ~mtime)`; check `(mtime_d == ({56'd0, step} - ~mtime - 64'd1)) && (mtime_d < {56'd0, step}) && (mtime_d < mtime)`
- Proof: proven
- Your note: It proves the wrap, but the rule also says mtime keeps counting after the wrap; the property only checks the first step after the wrap, and does not check that rv_timer loads the value.
- Noted when drafted as not covered: It checks only the combinational next value in timer_core, not that the TIMER_V registers in rv_timer actually load the wrapped mtime_d on a tick (reg2hw/hw2reg plumbing, rv_timer.sv lines 69-73) and keep counting from it on later ticks; it also does not check the interrupt or compare behavior across the wrap.

## G19: approved

- Rule R40: With a step value above 1, a single tick can carry mtime from below mtimecmp past the end of the 64-bit range, skipping the comparison value so that no interrupt is raised.
- Property on `timer_core`: guard `active && active_q && tick_q && (mtime_q < mtimecmp0_q) && (mtime_d_q < mtime_q) && (mtime == mtime_d_q) && (mtimecmp0 == mtimecmp0_q)`; check `!intr0_q && !intr0`
- Proof: proven

## G20: approved

- Rule R41: If mtimecmp is set to a value smaller than the current mtime, an interrupt is signaled immediately.
- Property on `timer_core`: guard `active && (mtimecmp0 < mtime)`; check `intr0 == 1'b1`
- Proof: proven

## G22: approved

- Rule R45: Updating the memory-mapped mtimecmp registers clears the timer interrupt.
- Property on `rv_timer`: guard `mtimecmp_update_q || cmp_lower_qe_q || cmp_upper_qe_q`; check `!intr_state_q && (mtimecmp_update_q == (cmp_lower_qe_q || cmp_upper_qe_q))`
- Proof: proven
- Hand-revised by you after the AI draft was too weak (see `manual_properties.md`).

## G23: approved

- Rule R46: A write to either COMPARE_LOWER0_0 or COMPARE_UPPER0_0 can clear the timer interrupt source.
- Property on `rv_timer`: guard `cmp_lower_qe_q || cmp_upper_qe_q`; check `intr_state_q == 1'b0`
- Proof: proven

## X01: approved

- Rule R21: The timer raises an interrupt whenever mtime is greater than or equal to mtimecmp.
- Property on `timer_core`: guard `active && (mtime == mtimecmp0)`; check `intr0`
- Proof: proven

## What is still open

Properties not fully approved: G18. A proven property that is only partly right means the rule is only partly verified: the gap it was written for is **not fully closed**. No follow-up property has been written yet; that needs your decision.
