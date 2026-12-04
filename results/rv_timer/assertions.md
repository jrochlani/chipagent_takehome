# Atlas drafted properties: rv_timer

AI-drafted, not yet trusted. Review every assumption: a proof holds only under the assumptions listed here.

- Target gaps: 7; properties drafted: 7; judged not expressible: 0; AI replies rejected by checks: 1

## G02 (rule R07), target `timer_core`, k-induction depth 16

- **Why this target:** The wrap behavior is decided by the 64-bit next-value adder in timer_core.sv (mtime_d = mtime + step truncated to 64 bits); rv_timer.sv only feeds mtime_d back into TIMER_V on a tick, and its free TL-UL bus could overwrite the register, so checking at rv_timer would mix in software writes.
- **RTL evidence** (opentitan/hw/ip/rv_timer/rtl/timer_core.sv:41): `assign mtime_d = mtime + 64'(step);`
- **Guard:** `mtime > (64'hFFFF_FFFF_FFFF_FFFF - {56'h0, step})`
- **Check:** `(mtime_d < {56'h0, step}) && (mtime_d < mtime) && ((mtime_d - mtime) == {56'h0, step})`
- **Cover also requires:** `(mtime_d != 64'h0) && (step == 8'hFF)`
- **Assumptions:** none
- **Establishes:** Whenever mtime + step exceeds 2^64-1, the next counter value wraps modulo 2^64 to the small value (mtime + step - 2^64): it is below both step and the old mtime and differs from mtime by exactly step mod 2^64. A saturating counter, a stuck-at-max counter or a dropped carry would all fail this.
- **Does not cover:** It checks only the combinational next-value output of timer_core. It does not check that rv_timer actually loads mtime_d into TIMER_V_UPPER0/LOWER0 on a tick, including the upper/lower register split across the 32-bit boundary. It also does not check the interaction with software writes to TIMER_V or with the interrupt compare after a wrap.
- Files: `formal/rv_timer/G02/harness.sv`, `harness.sby`

## G17 (rule R37), target `timer_core`, k-induction depth 16

- **Why this target:** The mtime/mtimecmp comparison is implemented entirely in timer_core.sv line 45. Making mtime and mtimecmp0 free inputs there lets the solver try every operand pair, including those where signed and unsigned comparison disagree.
- **RTL evidence** (opentitan/hw/ip/rv_timer/rtl/timer_core.sv:45): `assign intr[t] = active & (mtime >= mtimecmp[t]);`
- **Guard:** `active && (mtime[63] != mtimecmp0[63])`
- **Check:** `intr0 == mtime[63]`
- **Cover also requires:** `mtime[63] == 1'b1`
- **Assumptions:** none
- **Establishes:** Whenever the timer is active and the two 64-bit operands differ in bit 63 (the only case where signed and unsigned >= give opposite answers), intr0 must be set exactly when mtime has bit 63 set; this matches unsigned ordering and contradicts two's-complement ordering, so a $signed comparison would fail. The cover reaches the case where mtime would be 'negative' if signed and the interrupt must still fire.
- **Does not cover:** It does not check operand pairs with equal bit 63 (where signed and unsigned agree, so other comparison bugs such as > instead of >= or truncated widths go unchecked), the inactive gating, or the propagation of intr0 through prim_intr_hw to the rv_timer interrupt pin.
- Files: `formal/rv_timer/G17/harness.sv`, `harness.sby`

## G18 (rule R39), target `timer_core`, k-induction depth 16

- **Why this target:** The wrap comes from the 64-bit modular add that computes mtime_d in timer_core.sv. In rv_timer the next-cycle value of TIMER_V can be overridden by a software write to TIMER_V, and no write strobe for TIMER_V is in the allowed signal list, so the register-level check could not be stated soundly there.
- **RTL evidence** (opentitan/hw/ip/rv_timer/rtl/timer_core.sv:41): `assign mtime_d = mtime + 64'(step);`
- **Guard:** `({56'd0, step} > ~mtime)`
- **Check:** `(mtime_d == ({56'd0, step} - ~mtime - 64'd1)) && (mtime_d < {56'd0, step}) && (mtime_d < mtime)`
- **Cover also requires:** `(mtime == 64'hFFFF_FFFF_FFFF_FFFF) && (step == 8'd1) && (mtime_d == 64'd0)`
- **Assumptions:** none
- **Establishes:** Whenever mtime + step overflows 64 bits (the guard is written as step > ~mtime, with no addition), mtime_d equals the true wrapped value mtime + step - 2^64, computed without overflow as step - (~mtime) - 1. This value is strictly below both step and the old mtime, so a saturating, sticky or wrong-width adder fails, and the cover shows the exact all-ones-plus-1 to zero wrap is reachable.
- **Does not cover:** It checks only the combinational next value in timer_core, not that the TIMER_V registers in rv_timer actually load the wrapped mtime_d on a tick (reg2hw/hw2reg plumbing, rv_timer.sv lines 69-73) and keep counting from it on later ticks; it also does not check the interrupt or compare behavior across the wrap.
- Files: `formal/rv_timer/G18/harness.sv`, `harness.sby`

## G19 (rule R40), target `timer_core`, k-induction depth 16

- **Why this target:** The wrap-around comes from the 64-bit add in timer_core.sv line 41 (the carry is dropped). The missed interrupt comes from the plain unsigned compare on line 45. Both are in timer_core, so the free mtime/mtimecmp0 inputs can be tied together through the guard without any assumption.
- **RTL evidence** (opentitan/hw/ip/rv_timer/rtl/timer_core.sv:41): `assign mtime_d = mtime + 64'(step);`
- **Guard:** `active && active_q && tick_q && (mtime_q < mtimecmp0_q) && (mtime_d_q < mtime_q) && (mtime == mtime_d_q) && (mtimecmp0 == mtimecmp0_q)`
- **Check:** `!intr0_q && !intr0`
- **Cover also requires:** `(step_q > 8'd1) && (mtime_q > 64'hFFFF_FFFF_FFFF_FF00) && (mtimecmp0_q == 64'hFFFF_FFFF_FFFF_FFFF)`
- **Assumptions:** none
- **Establishes:** Takes a tick where mtime is below mtimecmp0 and mtime + step overflows the 64-bit range, and where the next mtime equals the previous mtime_d with mtimecmp0 unchanged. It checks that the interrupt is low both before and after that tick, so the comparison value is skipped and no interrupt is raised.
- **Does not cover:** mtime is a free input, so the property does not prove that rv_timer actually loads mtime_d into TIMER_V on a tick (only cases where that happened are checked), and it does not check the latched INTR_STATE0 or intr_o pin at the rv_timer level.
- Files: `formal/rv_timer/G19/harness.sv`, `harness.sby`

## G20 (rule R41), target `timer_core`, k-induction depth 16

- **Why this target:** Whether a compare value below the current mtime raises the interrupt is decided by the combinational compare in timer_core.sv. With mtime and mtimecmp0 as free inputs, every ordering of the two 64-bit operands is explored, including a compare value written below an already-large mtime.
- **RTL evidence** (opentitan/hw/ip/rv_timer/rtl/timer_core.sv:45): `assign intr[t] = active & (mtime >= mtimecmp[t]);`
- **Guard:** `active && (mtimecmp0 < mtime)`
- **Check:** `intr0 == 1'b1`
- **Cover also requires:** `(mtimecmp0 != mtimecmp0_q) && mtime[63] && !mtimecmp0[63]`
- **Assumptions:** none
- **Establishes:** Whenever the timer is active and the compare value is strictly smaller than mtime (unsigned 64-bit), timer_core asserts intr0 in the same cycle. The cover shows this is reachable right after mtimecmp changes, with mtime[63]=1 and mtimecmp0[63]=0, where a signed or truncated compare would wrongly give no interrupt.
- **Does not cover:** It does not check the rv_timer-level path: the compare write clearing INTR_STATE (rv_timer.sv lines 82-83), the cycle of latency through prim_intr_hw to intr_o, or intr_enable gating. It also does not check the equality case or that intr0 stays low when active is 0.
- Files: `formal/rv_timer/G20/harness.sv`, `harness.sby`

## G22 (rule R45), target `rv_timer`, k-induction depth 12

- **Why this target:** The clearing of the interrupt state on a write to a COMPARE register lives only in rv_timer.sv. Lines 75 and 82-83 there override the INTR_STATE0 hardware write; timer_core.sv has no notion of register writes.
- **RTL evidence** (opentitan/hw/ip/rv_timer/rtl/rv_timer.sv:82): `assign hw2reg.intr_state0[0].de = intr_timer_state_de | mtimecmp_update[0][0]; assign hw2reg.intr_state0[0].d = intr_timer_state_d & ~mtimecmp_update[0][0];`
- **Guard:** `mtimecmp_update_q`
- **Check:** `intr_state_q == 1'b0`
- **Cover also requires:** `intr_set_q && active_q`
- **Assumptions:** none
- **Establishes:** In the cycle after a software write strobe to COMPARE_LOWER0_0 or COMPARE_UPPER0_0, the INTR_STATE0 bit 0 register reads 0, even when timer_core's compare event (intr_set) was asserting in that same write cycle; the cover proves that case is reachable.
- **Does not cover:** It does not check intr_o, which lags intr_state through the flop in prim_intr_hw, and it does not check that the interrupt stays low afterwards (it re-asserts next cycle if mtime >= new mtimecmp, which is correct behavior). It also does not check that a write to only one 32-bit half clears correctly beyond the qe strobe, and it relies on reggen's qe being aligned with the register write (note: mtimecmp_update is defined at line 75, not line 81 as the harness notes state).
- Files: `formal/rv_timer/G22/harness.sv`, `harness.sby`

## G23 (rule R46), target `rv_timer`, k-induction depth 12

- **Why this target:** Clearing the interrupt on a COMPARE write is implemented in rv_timer.sv. There, the OR of the two COMPARE write strobes forces a hardware write of 0 into INTR_STATE0. timer_core has no notion of register writes or interrupt state.
- **RTL evidence** (opentitan/hw/ip/rv_timer/rtl/rv_timer.sv:82): `assign hw2reg.intr_state0[0].de = intr_timer_state_de | mtimecmp_update[0][0]; assign hw2reg.intr_state0[0].d = intr_timer_state_d & ~mtimecmp_update[0][0];`
- **Guard:** `cmp_lower_qe_q || cmp_upper_qe_q`
- **Check:** `intr_state_q == 1'b0`
- **Cover also requires:** `cmp_upper_qe_q && !cmp_lower_qe_q && intr_state_q_q`
- **Assumptions:** none
- **Establishes:** One cycle after any software write strobe to COMPARE_LOWER0_0 or COMPARE_UPPER0_0, INTR_STATE0 bit 0 reads 0. Because the bus is free, this includes an upper-only write, a lower-only write, a write in the same cycle as a raised timer event (intr_set) or an INTR_TEST write, and a write when the interrupt was already pending. It would therefore fail if only one of the two strobes fed the clear, or if set/test took priority over the clear. The cover shows a pending interrupt (intr_state_q_q=1) being cleared by a write to COMPARE_UPPER0_0 alone.
- **Does not cover:** It only checks the state register in the cycle right after the write. It does not check that the registered output pin intr_o drops one cycle later, and it does not check that the interrupt re-asserts afterwards if mtime is still >= the new compare value. The cover does not force the case where intr_set was high at the same time as the write; the assertion still checks that case, but the harness does not show it is reachable.
- Files: `formal/rv_timer/G23/harness.sv`, `harness.sby`

## Replies rejected by the checks

- G19 attempt 1: quote_not_found: rtl_quote does not appear word for word in timer_core.sv
