# Directed simulation of `timer_core.sv`

**This complements the formal proofs. It is not the OpenTitan UVM testbench** (that needs a commercial simulator and the full environment). It is a small self-checking testbench (`sim/rv_timer/tb_timer_core.sv`) around the unmodified `timer_core.sv`. It shows a few hand-picked cases as waveforms; a proof covers all cases, a simulation covers only the ones it runs. The only thing modeled outside `timer_core` is `rv_timer`'s register feedback: `mtime` loads `mtime_d` on a tick.

- **19 of 19 automatic checks pass** on the real RTL (Icarus Verilog). Verilator, run independently, gives the same result for every check.
- Waveform saved as `tb_timer_core.vcd` (open with GTKWave). Per-case pictures for slides: `waveforms/case1` to `case4` (`.svg`, and `.png` where Chrome was available).
- **Negative control:** the same testbench on the 6 planted `timer_core` bugs catches **5 of 6** (the formal proofs caught 6 of 6).

## Cases

| Case | Gaps | Checks passed | What it shows |
|---|---|---|---|
| 1. Counter wraps at the 64-bit top | G02, G18 | 7/7 | mtime = 0xFFFF_FFFF_FFFF_FFFF, step 1: the next value must wrap to 0, not stick or saturate; then a big step (255) from 0x...FE must wrap to 0xFD. |
| 2. Big step skips the target across the wrap | G19 | 4/4 | mtime = 0x...FE, compare = 0x...FF (top), step 3: mtime jumps over the target, wraps to 1, and no interrupt is ever raised. |
| 3. Compare value already below the count fires at once | G20 | 4/4 | Writing a compare value below mtime raises the interrupt in the same cycle (including top bit set vs small value, so the compare is unsigned); an inactive timer stays quiet. |
| 4. Equal values fire | X01 | 4/4 | mtime == compare raises the interrupt; one below does not; counting up, it rises exactly when mtime reaches the compare value and stays high. |

## Every check

| Case | Check | Result |
|---|---|---|
| 1 | `add_carries_out_of_64_bits` | PASS |
| 1 | `mtime_d_wraps_to_zero` | PASS |
| 1 | `mtime_d_below_old_mtime` | PASS |
| 1 | `mtime_register_is_zero_after_tick` | PASS |
| 1 | `counting_continues_after_wrap` | PASS |
| 1 | `big_step_wraps_mod_2_64` | PASS |
| 1 | `big_step_matches_independent_sum` | PASS |
| 2 | `before_tick_mtime_below_cmp` | PASS |
| 2 | `before_tick_no_interrupt` | PASS |
| 2 | `after_wrap_mtime_is_small` | PASS |
| 2 | `target_was_skipped_no_interrupt_in_any_cycle` | PASS |
| 3 | `cmp_above_mtime_no_interrupt` | PASS |
| 3 | `cmp_written_below_mtime_fires_same_cycle` | PASS |
| 3 | `top_bit_set_vs_small_cmp_fires_unsigned` | PASS |
| 3 | `inactive_timer_does_not_fire` | PASS |
| 4 | `equal_values_fire` | PASS |
| 4 | `one_below_target_does_not_fire` | PASS |
| 4 | `fires_exactly_when_mtime_reaches_cmp` | PASS |
| 4 | `stays_high_above_cmp` | PASS |

## Can these checks fail? Planted bugs

A check that can never fail proves nothing, so the same testbench runs on each planted `timer_core` bug (the same hand-made bugs as the mutation check).

| Planted bug | What it is | Simulation | Formal proofs | Checks that failed |
|---|---|---|---|---|
| signed_compare | interrupt compare treats mtime and mtimecmp as signed numbers | caught | caught | `target_was_skipped_no_interrupt_in_any_cycle`, `top_bit_set_vs_small_cmp_fires_unsigned` |
| low32_compare | interrupt compare looks at the low 32 bits only | **not caught** | caught | - |
| strict_compare | interrupt needs mtime > mtimecmp instead of >= | caught | caught | `equal_values_fire`, `fires_exactly_when_mtime_reaches_cmp` |
| compare_next_value | interrupt compares the NEXT counter value (mtime_d) instead of mtime | caught | caught | `one_below_target_does_not_fire` |
| saturating_add | counter sticks at all-ones instead of wrapping | caught | caught | `mtime_d_wraps_to_zero`, `mtime_d_below_old_mtime`, `mtime_register_is_zero_after_tick`, `counting_continues_after_wrap`, `big_step_wraps_mod_2_64`, `big_step_matches_independent_sum`, `after_wrap_mtime_is_small`, `target_was_skipped_no_interrupt_in_any_cycle` |
| wrap_to_zero | counter wraps to exactly zero, losing the remainder | caught | caught | `big_step_wraps_mod_2_64`, `big_step_matches_independent_sum` |

**Not caught by simulation:** low32_compare. These are exactly the cases where a handful of directed examples is weaker than a proof: the bug only shows for operand values the testbench did not try. That is the reason to have both.

## Waveform tables (one row per clock cycle)

Values sampled just before each rising clock edge. `mtime`, `mtimecmp0`, `mtime_d` are 64-bit hex. Rows where the testbench loads `mtime` (as software would), and leftover rows from the previous case, are left out. In case 1 the interrupt line is high only because the compare value is 7; it drops when `mtime` wraps below it.

### Case 1 (G02, G18): Counter wraps at the 64-bit top

| time_ns | active | step | mtime | mtimecmp0 | mtime_d | tick | intr |
|---|---|---|---|---|---|---|---|
| 50 | 1 | 1 | FFFFFFFFFFFFFFFF | 0000000000000007 | 0000000000000000 | 1 | 1 |
| 60 | 1 | 1 | 0000000000000000 | 0000000000000007 | 0000000000000001 | 1 | 0 |
| 70 | 1 | 1 | 0000000000000001 | 0000000000000007 | 0000000000000002 | 1 | 0 |
| 90 | 1 | 255 | FFFFFFFFFFFFFFFE | 0000000000000007 | 00000000000000FD | 1 | 1 |

### Case 2 (G19): Big step skips the target across the wrap

| time_ns | active | step | mtime | mtimecmp0 | mtime_d | tick | intr |
|---|---|---|---|---|---|---|---|
| 120 | 1 | 3 | FFFFFFFFFFFFFFFE | FFFFFFFFFFFFFFFF | 0000000000000001 | 1 | 0 |
| 130 | 1 | 3 | 0000000000000001 | FFFFFFFFFFFFFFFF | 0000000000000004 | 1 | 0 |
| 140 | 1 | 3 | 0000000000000004 | FFFFFFFFFFFFFFFF | 0000000000000007 | 1 | 0 |
| 150 | 1 | 3 | 0000000000000007 | FFFFFFFFFFFFFFFF | 000000000000000A | 1 | 0 |

### Case 3 (G20): Compare value already below the count fires at once

| time_ns | active | step | mtime | mtimecmp0 | mtime_d | tick | intr |
|---|---|---|---|---|---|---|---|
| 180 | 1 | 0 | 00000000000003E8 | 0000000000001388 | 00000000000003E8 | 1 | 0 |
| 190 | 1 | 0 | 00000000000003E8 | 00000000000001F4 | 00000000000003E8 | 1 | 1 |
| 210 | 1 | 0 | 8000000000000010 | 0000000000000010 | 8000000000000010 | 1 | 1 |
| 220 | 0 | 0 | 8000000000000010 | 0000000000000010 | 8000000000000010 | 0 | 0 |

### Case 4 (X01): Equal values fire

| time_ns | active | step | mtime | mtimecmp0 | mtime_d | tick | intr |
|---|---|---|---|---|---|---|---|
| 250 | 1 | 0 | 0000000000001234 | 0000000000001234 | 0000000000001234 | 1 | 1 |
| 270 | 1 | 1 | 0000000000001233 | 0000000000001234 | 0000000000001234 | 1 | 0 |
| 280 | 1 | 1 | 0000000000001234 | 0000000000001234 | 0000000000001235 | 1 | 1 |
| 290 | 1 | 1 | 0000000000001235 | 0000000000001234 | 0000000000001236 | 1 | 1 |
