# Change-impact tracer: self-test against the planted bugs

For each of the 9 planted bugs, the tracer is given the real diff and asked which proofs to re-run. The mutation check already ran the proofs on the changed RTL, so we know which ones really failed. **A safe tracer never leaves a failing proof off its list.**

**Result: every failing proof was on the re-run list in all 9 cases.**

| Planted bug | Edited file | Proofs that really failed | Tracer says re-run | Tracer missed | A cheaper rule (only proofs that cite the changed line) would miss |
|---|---|---|---|---|---|
| signed_compare | timer_core.sv | G17, G19, G20 | G02, G17, G18, G19, G20, G22, G23, X01 | none | G19 |
| low32_compare | timer_core.sv | G17, G20 | G02, G17, G18, G19, G20, G22, G23, X01 | none | none |
| strict_compare | timer_core.sv | X01 | G02, G17, G18, G19, G20, G22, G23, X01 | none | none |
| compare_next_value | timer_core.sv | G17, G20, X01 | G02, G17, G18, G19, G20, G22, G23, X01 | none | none |
| saturating_add | timer_core.sv | G02, G18 | G02, G17, G18, G19, G20, G22, G23, X01 | none | none |
| wrap_to_zero | timer_core.sv | G02, G18 | G02, G17, G18, G19, G20, G22, G23, X01 | none | none |
| update_lower_only | rv_timer.sv | G22, G23 | G22, G23 | none | G22, G23 |
| clear_value_dropped | rv_timer.sv | G22, G23 | G22, G23 | none | none |
| clear_enable_dropped | rv_timer.sv | G22, G23 | G22, G23 | none | none |

**Why the tracer uses file dependence, not changed lines:** the cheaper rule would have left 3 really-failing proofs off the list across the 9 bugs (a proof can depend on a line it does not quote: G19 quotes the adder on line 41 but fails when the compare on line 45 is changed; G22 and G23 quote line 82 but fail when the definition of `mtimecmp_update` on line 75 is changed). That is the reason for the longer list.

The re-run list is longer than the failing set on purpose: the tracer re-runs every proof that compiles the changed file, because it cannot know in advance which will fail. Edits to `rv_timer.sv` leave the `timer_core` proofs off the list, and edits to `timer_core.sv` do not skip anything that compiles it.

Not tested here: that a proof outside the list could never fail. It follows from how proofs are built (they read only the files in their harness), not from this test.
