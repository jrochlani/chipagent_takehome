# Mutation check: before and after

Each bug was put into a copy of the RTL. A property CATCHES a bug when its proof fails on it (a counterexample from reset).

## Per bug: which properties catch it

| Bug | Before | After |
|---|---|---|
| `signed_compare`: interrupt compare treats mtime and mtimecmp as signed numbers | G17, G19, G20 | G17, G19, G20 |
| `low32_compare`: interrupt compare looks at the low 32 bits only | G17, G20 | G17, G20 |
| `strict_compare`: interrupt needs mtime > mtimecmp instead of >= | none **(was missed)** | X01 |
| `compare_next_value`: interrupt compares the NEXT counter value (mtime_d) instead of mtime | G17, G20 | G17, G20, X01 |
| `saturating_add`: counter sticks at all-ones instead of wrapping | G02, G18 | G02, G18 |
| `wrap_to_zero`: counter wraps to exactly zero, losing the remainder | G02, G18 | G02, G18 |
| `update_lower_only`: only a write to COMPARE_LOWER0_0 counts as updating mtimecmp | G23 | G22, G23 |
| `clear_value_dropped`: a compare write no longer forces the interrupt state to 0 | G22, G23 | G22, G23 |
| `clear_enable_dropped`: a compare write no longer enables a hardware write to the interrupt state | G22, G23 | G22, G23 |

Bugs caught by at least one property: before 8 of 9, after 9 of 9.
Property/bug runs that failed (caught): before 16 of 36, after 19 of 42.

## Every property/bug pair that changed

| Bug | Property | Before | After |
|---|---|---|---|
| `compare_next_value` | X01 | no run | caught |
| `low32_compare` | X01 | no run | survived |
| `saturating_add` | X01 | no run | survived |
| `signed_compare` | X01 | no run | survived |
| `strict_compare` | X01 | no run | caught |
| `update_lower_only` | G22 | survived | caught |
| `wrap_to_zero` | X01 | no run | survived |

7 pairs changed; every other pair has the same result as before.

## Pairs still surviving

A property is only meant to catch bugs it is about, so most survivors are unrelated pairs. For each, the cover result on the mutant shows
whether the property's own situation (its guard) can still happen there.

| Bug | Property | Cover on the bug |
|---|---|---|
| `compare_next_value` | G02 | guard still reachable |
| `compare_next_value` | G18 | guard still reachable |
| `compare_next_value` | G19 | guard still reachable |
| `low32_compare` | G02 | guard still reachable |
| `low32_compare` | G18 | guard still reachable |
| `low32_compare` | G19 | guard still reachable |
| `low32_compare` | X01 | guard still reachable |
| `saturating_add` | G17 | guard still reachable |
| `saturating_add` | G19 | guard unreachable (the bug removes the situation) |
| `saturating_add` | G20 | guard still reachable |
| `saturating_add` | X01 | guard still reachable |
| `signed_compare` | G02 | guard still reachable |
| `signed_compare` | G18 | guard still reachable |
| `signed_compare` | X01 | guard still reachable |
| `strict_compare` | G02 | guard still reachable |
| `strict_compare` | G17 | guard still reachable |
| `strict_compare` | G18 | guard still reachable |
| `strict_compare` | G19 | guard still reachable |
| `strict_compare` | G20 | guard still reachable |
| `wrap_to_zero` | G17 | guard still reachable |
| `wrap_to_zero` | G19 | guard still reachable |
| `wrap_to_zero` | G20 | guard still reachable |
| `wrap_to_zero` | X01 | guard still reachable |
