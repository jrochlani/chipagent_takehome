# Change-impact tracer: demo

Three small example changes, each a real `git diff` made in a throwaway repo from the OpenTitan source (`opentitan/` itself is never edited). Diffs are in `demo/impact/`.

| Example | Rules: direct / across a port / same file only | Tests | Proofs to re-run |
|---|---|---|---|
| [rtl_compare_change](rtl_compare_change.md): A one-character change in timer_core.sv: the interrupt compare `>=` becomes `>` | 12 / 7 / 9 | 0 | 8 of 8: G02, G17, G18, G19, G20, G22, G23, X01 |
| [rtl_interrupt_clear_change](rtl_interrupt_clear_change.md): A one-line change in rv_timer.sv: a compare write no longer enables the interrupt-state write | 4 / 0 / 24 | 0 | 2 of 8: G22, G23 |
| [testplan_text_change](testplan_text_change.md): A wording change inside one testpoint of the testplan (no RTL change at all) | 1 / 0 / 0 | 1 | 0 of 8: none |
