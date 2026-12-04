# AI failure taxonomy: rv_timer

Every number below is computed from the saved result files by `eval/failures.py`. Three kinds of entry are kept apart:
**observed** (happened in the real run), **seeded** (a failure I planted to test a check, so NOT an AI miss), and
**not seen** (the check exists, nothing triggered it). Only the final run's outputs are saved, so earlier development runs are not counted.

## A. The seven causes planned in advance

| Cause | Observed in this run | Caught by | Evidence |
|---|---|---|---|
| Quote not in source (hallucination) | Step I: 0 of 46 rules rejected. Step J: 0 of 138 links rejected. **Step N: 1 of 8 replies** (G19, first attempt quoted RTL that is not in `timer_core.sv`) | Quote check (I, J, N) | `rules.json`, `links.json`, `assertions.json` `rejected` |
| Wrong signal with a similar name | **0** wrong `realized_by` links among the 2 the AI proposed that I labeled. The one label of `no` (`signal:rv_timer.reg2hw.intr_enable0.q`) was not proposed. The wrong-module guard in J never fired | Hand labels (H); wrong-module guard (J) | `eval/labels.csv` |
| Test name sounds related but code does not check it | **0** wrong `checked_by` links among the 6 proposed links I labeled. The evidence checker labeled 30 links evidenced, **0 unevidenced**, so it could not have caught one (see C) | Hand labels (H); evidence checker (K) found none | `evidence.json` |
| Missed an imported testplan or test | **Not an AI failure mode here.** The AI is handed testpoints that deterministic parsing already resolved through imports; the import-resolution checks (D, E) are what guard this: of 19 tests in the graph, 0 are unresolved or planned-but-missing | Import resolution (D, E) | `graph.json` test nodes |
| Wrong cycle timing in SVA | Real run: **0** (all 8 properties proved on attempt 1). **Seeded:** 1 (`wrong_property`: check used the previous-cycle signal); the AI repaired it in 1 retry | SymbiYosys counterexample (O) | `proofs/_selftest/` |
| Wrong reset assumption in SVA | **0**. The reset behavior is fixed in the harness template (first cycle forced into reset, checks off during reset), so the AI cannot choose it; no property used an assumption | Template + SymbiYosys counterexample (O) | `harness.sv` |
| Vacuous assertion | Real run: **0** (every cover reachable). The check does work: on 3 mutant run(s) the cover reported the guard unreachable (saturating_add on G18, saturating_add on G19, wrap_to_zero on G02) | Cover property (O) | `mutation.json` |

## B. Misses found in this run that were not on the planned list

| Cause | Observed | Caught by | Not caught by |
|---|---|---|---|
| Extracted statement is not testable behavior (limitation, configuration, software advice, width fact), so an empty testpoint list is a false alarm | **18 of 25** candidate gaps were false alarms: 8 "limitation/configuration, not testable behavior"; 5 "software guidance, not hardware behavior"; 4 "width fact, exercised by CSR tests"; 1 "shared bus checker is bound, strict search missed it" | Your gap review (M) | Every automated check: these rules all passed the quote check |
| Strict search missed a shared checker (bound `tlul_assert` is in a port connection, not an assert statement) | 1 (G24, in the 18 above) | Your gap review (M) | The deterministic observation search (L) |
| AI proposed fewer links than the labels expect | The AI proposed 8 of the 28 links labeled correct (recall 8/28); it also made 21 further links on those 9 rules that I never labeled, so their quality is unknown | Hand labels (H), scored in Q | Nothing automatic |
| AI-drafted property too weak to see a bug | 1 (G22: guard on a merged signal, so the lower-only update bug survived) | Mutation check (O) | Proof and cover both passed |
| No property covered a bug class | 1 bug(s) uncaught by any property before the fix (`strict_compare`) | Mutation check (O) | Proof and cover |

## C. What this says about the checks

- The **quote check** earned its place: it caught the one invented RTL quote (N). Steps I and J produced no invented quotes in the saved run.
- The **evidence checker (K) caught nothing**: 30 evidenced, 0 unevidenced, 10 unchecked. Every rv_timer sequence shares base-class helpers that touch nearly every register, so naming a register is a weak test. It is a filter, not proof.
- The 18 false-alarm gaps were caught only by **a human** (M), and the weak G22 and the missing strictness property only by **mutation testing** (O). The earlier automatic checks caught none of them.
- **Formal results:** {'proven': 8}; retries needed: none.

## D. Process notes that are not AI misses

- My first retry self-test showed the AI the real RTL instead of the mutated RTL, so it correctly refused to blame the RTL (said `harness_problem` three times). I fixed the test and it then said `rtl_wrong` at once. This was my bug, and it is listed only so the numbers above are not misread.
- The seeded failures (wrong timing, seeded RTL bug) are tests of the retry loop. They are not counted in any "observed" figure.
