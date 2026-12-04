# Hand labels (step H)

`labels.csv` is the answer key the AI linker is scored against (step Q). **You fill it in
yourself, before looking at any AI output.** No AI output exists yet, so this is easy to keep clean.

## What a row asks

One requirement (an `RV_TIMER.*` feature) and one candidate, and whether they really go together.

| `link_type` | Question | Fill `is_correct_link` with |
|---|---|---|
| `checked_by` | Is this **testpoint** meant to verify this requirement? | `yes` or `no` |
| `realized_by` | Is this **RTL signal** part of how the hardware implements this requirement? | `yes` or `no` |

The plan's wording is "one row per (requirement, testpoint, signal)". Rows here hold one candidate
each, because a testpoint can be right while a signal is wrong, and one yes/no could not say that.
Step J produces the two link types separately, so they are scored separately.

## How to decide

- Read the **requirement text**, then the candidate's **source** (the file and line are in the row).
- For a testpoint, judge by what its description says it verifies, not by how its name sounds.
  A useful test: *if this testpoint were deleted, would the requirement lose a check?*
- For a signal, read the RTL around it. A signal is `yes` if its value is a direct part of how the
  behavior is computed or controlled; not just a name that looks similar.
- Use `reason` for one line of why. Those lines become examples in the failure write-up (step P).
- Unsure? Leave `is_correct_link` blank. Blank rows are left out of the score.

## Important: the candidates are NOT the full list

Candidates were picked by simple word overlap (see `make_labels.py`), so some true links are
**missing** from the file and some listed ones are look-alikes on purpose. If you find a real link that
has no row, **add one**: copy any row, give it a new `row_id` (`X01`, `X02`, ...), and fill in
`requirement_id`, `link_type`, `candidate_id` and `candidate_text` (ids look like `testpoint:random`
or `signal:timer_core.active`; see `results/rv_timer/graph.json`). Without added rows, the AI's
*recall* cannot be measured fairly.

You may also add rows for statements you find in the docs (`README.md`, `doc/theory_of_operation.md`,
`doc/programmers_guide.md`). Use a requirement id like `doc:theory_of_operation.md:12` and put the
quote in `requirement_text`.

## Mechanics

- Edit in any editor. If you use Excel or Numbers, save as **CSV (UTF-8)**.
- Progress and mistakes: `python -m eval.make_labels --check`
- The generator will not overwrite your file. Only `--force` replaces it with a blank copy.
