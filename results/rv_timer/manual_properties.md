# Hand-written changes to the formal properties

Added at Janvi's request to close holes found by the mutation check. These are NOT AI output.

## G22 (R45), hand revised, target `rv_timer`

- **Why changed:** The AI's guard used the merged signal mtimecmp_update, so a bug in how that signal is built (only COMPARE_LOWER0_0 counted) was invisible. The guard now also fires on the raw write strobes, and the check also requires the merged signal to equal 'either half was written'.
- **Before (AI):** guard `mtimecmp_update_q`; check `intr_state_q == 1'b0`
- **After:** guard `mtimecmp_update_q || cmp_lower_qe_q || cmp_upper_qe_q`; check `!intr_state_q && (mtimecmp_update_q == (cmp_lower_qe_q || cmp_upper_qe_q))`
- **Assumptions:** none

## X01 (R21), hand written, target `timer_core`

- **RTL evidence** (opentitan/hw/ip/rv_timer/rtl/timer_core.sv:45): `assign intr[t] = active & (mtime >= mtimecmp[t]);`
- **Guard:** `active && (mtime == mtimecmp0)`
- **Check:** `intr0`
- **Cover also requires:** `mtime != 64'h0`
- **Establishes:** When the timer is active and mtime equals mtimecmp exactly, the interrupt is high: the comparison is >=, not >.
- **Does not cover:** Only the equality case; the greater-than case is G20 and the unsigned ordering is G17. Inactive gating is not checked.
- **Assumptions:** none
