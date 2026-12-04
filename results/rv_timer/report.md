# Atlas results: OpenTitan `rv_timer`

Atlas links hardware requirements to testplan items, tests and RTL, finds the places where nothing checks a requirement, and
tries to close them with formal proofs. This report covers one IP (`hw/ip/rv_timer`). Every figure is computed from the files in
`results/rv_timer/`; the human decisions (hand labels, gap verdicts) are yours.

## 1. Summary

- Read the docs and extracted **46 requirements** (0 rejected by the quote check), linked them to **40 testpoint links** and **98 RTL-signal links** (all quotes verified), in a graph of 200 nodes and 325 edges (187 parsed, 138 AI).
- The gap hunter flagged **25 candidate gaps**. You judged **0 real, 7 unsure (sent to formal), 18 false alarms**.
- **7 of 7 gaps sent to formal are proven** (k-induction plus a reachable cover), 0 refuted. **No RTL bug was found.**
- The strongest result is not a bug. It is that the repository's own formal placeholders are empty and Atlas filled part of that space with machine-checked properties, and then tested that those properties can actually fail (section 5).

## 2. Metrics

| Measure | Result | Read it this way |
|---|---|---|
| Rules extracted | 46 | all quotes verified in the source text |
| Link precision vs your labels | 8/8 (100%) | only 8 proposals were labeled; 21 more links are unscored |
| Link recall vs your labels | 8/28 (29%) | per-rule links vs per-feature labels; lenient bound (any rule) 26/28 (93%); measured only on the 36 labeled rows |
| Gaps flagged | 25 | no_testpoint 23, unobserved 2 |
| Gaps confirmed real | 0/25 (0%) | your verdicts |
| Gaps worth formal follow-up | 7/25 (28%) | real or unsure |
| Closure rate on gaps sent to formal | 7/7 (100%) | proven; 0 refuted, 0 vacuous, 0 gave up |
| Evidence checker | 30 evidenced, 0 unevidenced, 10 unchecked | a weak filter here (every sequence shares helpers that touch the registers) |
| One-command run (saved AI outputs reused) | 48 s | measured; of which formal 24 s |
| AI calls (real run) | 16 calls, 6.7 min, $1.95 | measured |

Estimate (yours): manual trace about 8 h; your review about 0.5 h.

## 3. Confirmed gap list

You confirmed **0** gaps as `real`. You marked **7** as `unsure`: real hardware behavior where the testplan does not show whether anything checks it, so they were sent to formal. All 7 are now proven:

| Gap | Rule (source quote) | Property proven | Cover reached |
|---|---|---|---|
| G02 | R07: "The timer has a 64-bit counter that wraps." (rv_timer.hjson:120) | timer_core: when `mtime > (64'hFFFF_FFFF_FFFF_FFFF - {56'h0, step})` then `(mtime_d < {56'h0, step}) && (mtime_d < mtime) && ((mtime_d - mtime) == {56'h0, step})` | yes |
| G17 | R37: "because an unsigned comparison is done between `mtime` and `mtimecmp`" (programmers_guide.md:73) | timer_core: when `active && (mtime[63] != mtimecmp0[63])` then `intr0 == mtime[63]` | yes |
| G18 | R39: "`mtime` value could wrap to zero (and continue to increment)" (programmers_guide.md:80) | timer_core: when `({56'd0, step} > ~mtime)` then `(mtime_d == ({56'd0, step} - ~mtime - 64'd1)) && (mtime_d < {56'd0, step}) && (mtime_d < mtime)` | yes |
| G19 | R40: "one tick can also carry `mtime` from below `mtimecmp` past the end of the range, so `mtime` skips the comparison value and the interrupt is not raised." (programmers_guide.md:82) | timer_core: when `active && active_q && tick_q && (mtime_q < mtimecmp0_q) && (mtime_d_q < mtime_q) && (mtime == mtime_d_q) && (mtimecmp0 == mtimecmp0_q)` then `!intr0_q && !intr0` | yes |
| G20 | R41: "it would make `mtime` greater than `mtimecmp` and immediately signal an interrupt." (programmers_guide.md:88) | timer_core: when `active && (mtimecmp0 < mtime)` then `intr0 == 1'b1` | yes |
| G22 | R45: "requires the interrupt to be cleared by updating `mtimecmp` memory-mapped CSRs." (programmers_guide.md:105) | rv_timer: when `mtimecmp_update_q || cmp_lower_qe_q || cmp_upper_qe_q` then `!intr_state_q && (mtimecmp_update_q == (cmp_lower_qe_q || cmp_upper_qe_q))` (hand-revised) | yes |
| G23 | R46: "In this case both [`COMPARE_LOWER0_0`](../../spi_device/data/spi_device.hjson#compare_lower0_0) and [`COMPARE_UPPER0_0`](../../spi_device/data/spi_device.hjson#compare_upper0_0) can clear the interrupt source." (programmers_guide.md:106) | rv_timer: when `cmp_lower_qe_q || cmp_upper_qe_q` then `intr_state_q == 1'b0` | yes |

The other **18** gaps were false alarms by your review (limitations, configuration facts, software guidance, width facts, and one shared bus checker that the strict search missed). They are listed in `eval/gap_review.csv`.

## 4. Best finding

**No counterexample was found, so there is no RTL-bug finding, and none is claimed.** What Atlas did find:

- The repository's own FPV files `fpv/vip/rv_timer_core_assert_fpv.sv` and `rv_timer_interrupts_assert_fpv.sv` contain only `// TODO: populate me with FPV`, and `dv/sva/` only binds the shared bus and CSR checkers. **No formal assertion observes any extracted rule.** All current checking is UVM scoreboard and coverage.
- Atlas drafted and proved **7 properties for behaviors the testplan does not clearly check**: counter wrap (G02, G18), unsigned compare (G17), an interrupt when `mtimecmp < mtime` (G20), a step above 1 skipping past the compare value (G19), and a write to `mtimecmp` clearing the interrupt (G22, G23). A further hand-written property (X01, equal values raise the interrupt) closes a hole the mutation check found.
- **Minor, incidental documentation error** (found while verifying a quote, not by a dedicated check): in `doc/programmers_guide.md` lines 104 and 106, the links for `INTR_STATE0`, `COMPARE_LOWER0_0` and `COMPARE_UPPER0_0` point to `spi_device.hjson` instead of `rv_timer.hjson`.
- Those properties can fail: see the mutation check below.

## 5. Do the properties catch a broken design?

Each property was run on hand-made bugs placed in a copy of the RTL (`opentitan/` untouched). Before and after the two fixes:

| Bug | Caught before | Caught after |
|---|---|---|
| `clear_enable_dropped`: a compare write no longer enables a hardware write to the interrupt state | G22, G23 | G22, G23 |
| `clear_value_dropped`: a compare write no longer forces the interrupt state to 0 | G22, G23 | G22, G23 |
| `compare_next_value`: interrupt compares the NEXT counter value (mtime_d) instead of mtime | G17, G20 | G17, G20, X01 |
| `low32_compare`: interrupt compare looks at the low 32 bits only | G17, G20 | G17, G20 |
| `saturating_add`: counter sticks at all-ones instead of wrapping | G02, G18 | G02, G18 |
| `signed_compare`: interrupt compare treats mtime and mtimecmp as signed numbers | G17, G19, G20 | G17, G19, G20 |
| `strict_compare`: interrupt needs mtime > mtimecmp instead of >= | **none** | X01 |
| `update_lower_only`: only a write to COMPARE_LOWER0_0 counts as updating mtimecmp | G23 | G22, G23 |
| `wrap_to_zero`: counter wraps to exactly zero, losing the remainder | G02, G18 | G02, G18 |

Bugs caught by at least one property: **8 of 9 before, 9 of 9 after.** These are bugs I chose, not every possible bug. Surviving property/bug pairs are explained in `results/rv_timer/mutation_compare.md`.

## 6. Failure taxonomy (summary)

Full table with evidence: `results/rv_timer/failures.md`.

- Invented quotes: 0 in rule extraction, 0 in linking, **1 of 8 in property drafting** (caught by the quote check).
- Wrong links among those I labeled: 0. Wrong SVA timing or reset in the real run: 0 (wrong timing was seen only as a seeded test).
- **Biggest miss:** 18 of 25 flagged gaps were false alarms, because limitations and advice were extracted as requirements. Only your review caught this.
- The evidence checker caught nothing. The mutation check found two real weaknesses (G22's guard, and no check of `>` versus `>=`).

## 7. Lint (Verilator)

A static check of the code, not of behavior. Run with `-Wall` and nothing suppressed (details: `results/rv_timer/lint/lint.md`).

- **`timer_core.sv`: 0 warnings, 0 errors.**
- The 8 generated harnesses: **170 warnings, 0 errors**. They are template warnings (start values for formal state, signals declared but unused by one property, a file-name style rule, and the reset being sampled both asynchronously and synchronously). None is a width or logic warning, so none points at an AI-written expression.
- 224 more warnings come from OpenTitan's shared library files that the real `rv_timer` harnesses (G22, G23) compile. They are not in the RTL we verify and were not investigated.

## 8. Directed simulation of `timer_core.sv`

**This complements the formal proofs; it is not the OpenTitan UVM testbench.** A small self-checking testbench runs four hand-picked cases from the gaps you sent to formal (details, every check and waveform tables: `results/rv_timer/sim/sim.md`).

| Case | Gaps | Checks |
|---|---|---|
| 1. Counter wraps at the 64-bit top | G02, G18 | 7/7 |
| 2. Big step skips the target across the wrap | G19 | 4/4 |
| 3. Compare value already below the count fires at once | G20 | 4/4 |
| 4. Equal values fire | X01 | 4/4 |

- **19 of 19 checks pass** on the real RTL with Icarus Verilog; Verilator (independent second simulator) gives the same result for every check.
- **Can the checks fail?** Run on the 6 planted `timer_core` bugs, the simulation catches 5 of 6 and misses **low32_compare**, which the formal proofs do catch: a few directed examples cannot cover every operand value, a proof can.
- Waveforms for slides: `results/rv_timer/sim/waveforms/case1` to `case4` (`.png` and `.svg`), and the raw `tb_timer_core.vcd` for GTKWave.

## 9. Property review (your gate)

You reviewed all 8 formal properties: **7 approved, 1 partly, 0 rejected** (`results/rv_timer/property_review.md`). A proof says the property holds; your review says it is the right property.

| Gap | Origin | Verdict | Your note |
|---|---|---|---|
| G02 | ai | **approved** | - |
| G17 | ai | **approved** | - |
| G18 | ai | **partly** | It proves the wrap, but the rule also says mtime keeps counting after the wrap; the property only checks the first step after the wrap, and does not check that rv_timer loads the value. |
| G19 | ai | **approved** | - |
| G20 | ai | **approved** | - |
| G22 | hand-revised | **approved** | - |
| G23 | ai | **approved** | - |
| X01 | hand-written | **approved** | - |

**Not fully approved: G18.** Proven, but the property is narrower than the rule, so that rule is only partly verified. No follow-up property has been written yet.

## 10. Change-impact tracer

Given a git diff, the graph says which rules, testpoints, tests and sequences it touches and which proofs to re-run (`python -m atlas.impact --diff change.diff`; details in `results/rv_timer/impact/`).

| Example change | Rules directly affected | Tests | Proofs to re-run |
|---|---|---|---|
| A one-character change in timer_core.sv: the interrupt compare `>=` becomes `>` | 12 | 0 | 8 of 8: G02, G17, G18, G19, G20, G22, G23, X01 |
| A one-line change in rv_timer.sv: a compare write no longer enables the interrupt-state write | 4 | 0 | 2 of 8: G22, G23 |
| A wording change inside one testpoint of the testplan (no RTL change at all) | 1 | 1 | 0 of 8 (none: no RTL changed) |

- **Checked against reality:** for each of the 9 planted bugs, the proofs that really failed were all on the tracer's re-run list (none missed). A cheaper rule, re-running only proofs that quote a changed line, would have missed 3.
- The proof list is exact (a proof reads only the files in its harness). The rule list rests on graph links, part of them AI-made, so it can miss rules; downstream data flow through assignments is not traced.

## 11. Known limitations

- **UVM tests were not run.** They need a commercial simulator. The evidence checker only searches the test code for the registers a rule is about; it never shows that a test checks the behavior.
- **Formal coverage is narrow.** Properties are on `timer_core.sv` (6 of 8; `mtime` and `mtimecmp` are free inputs there, so they do not show that `rv_timer` loads `mtime_d` into the register) and on the interrupt-clear path of the real `rv_timer.sv` (2 of 8: G22, G23, checking the register one cycle after a write, not the output pin).
- **Proof depth.** Each proof is k-induction at depth 16 (`timer_core`) or 12 (`rv_timer`): the base case checks that many cycles from reset, and the induction step passed, so the property holds for all time **for that harness** (free inputs, **no assumptions** in any property). It is not a proof about software or about other parts of the SoC. `top_pkg` and `top_racl_pkg` come from the `top_earlgrey` configuration.
- **The properties are AI-drafted (G22 and X01 hand-changed) and not yet reviewed by you.** A proof of the wrong sentence is still a proof of the wrong sentence.
- **Small, one-IP evaluation.** Link recall is measured on 36 labeled rows only. The AI is not exactly repeatable, and `rules.json`/`links.json` are overwritten on each run (the logs keep every reply).
- **Rule extraction over-reports.** Rules include limitations and advice, so most flagged gaps are false alarms.
- **Mutants are mine**, so 9 of 9 caught means "the bugs I thought of".
- **Time comparison:** not provided (see section 2).
