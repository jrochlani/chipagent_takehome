"""Step M helper: build eval/gap_review.csv from gaps.json, and check it once you have filled it in.

You fill two columns for each gap:  verdict  = real | false_alarm | unsure     reason = one line.
Only `real` gaps go on to step N. The generator refuses to overwrite a file you have started (use --force).

  python -m eval.make_gap_review            create the sheet (blank verdicts)
  python -m eval.make_gap_review --check    validate your marks and show counts
"""
import csv
import json
import sys

from atlas.ingest.common import REPO_ROOT

GAPS = REPO_ROOT / "results" / "rv_timer" / "gaps.json"
OUT = REPO_ROOT / "eval" / "gap_review.csv"
COLS = ["gap_id", "gap_kind", "rule_id", "rule_text", "rule_quote", "rule_source", "what_is_missing", "evidence_searched",
        "verdict", "reason"]
VERDICTS = {"real", "false_alarm", "unsure"}


def searched_summary(g):
    s = g["searched"]
    if g["gap_kind"] == "no_testpoint":
        return (f"no testpoint linked; registers behind rule: {', '.join(s['registers_behind_rule']) or 'none'}; "
                f"scoreboard/coverage lines naming them: {s['checker_hits_for_those_registers']}")
    if g["gap_kind"] == "unevidenced":
        return "; ".join(f"{l['testpoint']}: {l['stimulus_hits']} hits" for l in s["links"])
    return (f"searched {len(s['files'])} checker files for registers [{', '.join(s['registers_behind_rule']) or 'none'}] "
            f"and signals [{', '.join(s['realized_by'])}]: 0 hits")


def create(force):
    if OUT.exists() and not force:
        sys.exit(f"{OUT.name} already exists (your marks may be in it). Use --force to overwrite.")
    gaps = json.loads(GAPS.read_text())["gaps"]
    with OUT.open("w", newline="") as f:
        w = csv.DictWriter(f, COLS)
        w.writeheader()
        for g in gaps:
            w.writerow({"gap_id": g["gap_id"], "gap_kind": g["gap_kind"], "rule_id": g["rule_id"], "rule_text": g["rule_text"],
                        "rule_quote": g["quote"], "rule_source": g["source"], "what_is_missing": g["missing"],
                        "evidence_searched": searched_summary(g), "verdict": "", "reason": ""})
    print(f"Wrote {len(gaps)} gaps to eval/{OUT.name}. Fill in `verdict` and `reason`.")


def check():
    rows = list(csv.DictReader(OUT.open()))
    gaps = json.loads(GAPS.read_text())["gaps"]
    problems = []
    if [r["gap_id"] for r in rows] != [g["gap_id"] for g in gaps]:
        problems.append("gap ids do not match gaps.json (was the sheet edited structurally, or gaps re-run?)")
    for r in rows:
        v = r["verdict"].strip()
        if v not in VERDICTS:
            problems.append(f"{r['gap_id']}: verdict {v!r} must be one of {sorted(VERDICTS)}")
        elif not r["reason"].strip():
            problems.append(f"{r['gap_id']}: add a one-line reason")
    counts = {v: sum(r["verdict"].strip() == v for r in rows) for v in sorted(VERDICTS)}
    print(f"{len(rows)} gaps: {counts}")
    if problems:
        print(f"{len(problems)} problems:"); [print("  " + p) for p in problems]; sys.exit(1)
    print(f"OK. {counts['real']} real gaps will go to step N.")


if __name__ == "__main__":
    check() if "--check" in sys.argv else create("--force" in sys.argv)
