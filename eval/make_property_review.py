"""Your review of the 8 formal properties (the human gate after step N/O).

eval/property_review.csv holds YOUR verdict per property: approved | partly | rejected, with a reason for partly/rejected.
Atlas never fills a verdict. This script:
  python -m eval.make_property_review            create a blank template (refuses to overwrite) if the csv is missing
  python -m eval.make_property_review --check     validate every property has a verdict, then write results/rv_timer/property_review.md
"""
import csv
import json
import sys

from atlas.formal.props import load_properties
from atlas.ingest.common import REPO_ROOT

CSV = REPO_ROOT / "eval" / "property_review.csv"
OUT = REPO_ROOT / "results" / "rv_timer" / "property_review.md"
R = REPO_ROOT / "results" / "rv_timer"
VERDICTS = ("approved", "partly", "rejected")
FIELDS = ["gap_id", "rule_id", "source", "verdict", "reason"]


def template():
    if CSV.exists():
        raise SystemExit(f"{CSV.name} already exists; not overwriting your review.")
    with CSV.open("w", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        for p in load_properties():
            w.writerow({"gap_id": p["gap_id"], "rule_id": p["rule_id"], "source": p.get("source", "ai"), "verdict": "", "reason": ""})
    print(f"Created blank {CSV.name}: fill `verdict` (approved|partly|rejected) for each property; add a `reason` for partly/rejected.")


def load_review():
    return {r["gap_id"]: r for r in csv.DictReader(CSV.open())}


def problems(rows):
    props = {p["gap_id"]: p for p in load_properties()}
    out = [f"{g}: no row for this property" for g in props if g not in rows]
    out += [f"{g}: row for an unknown property" for g in rows if g not in props]
    for g, r in rows.items():
        v = r["verdict"].strip()
        if v not in VERDICTS:
            out.append(f"{g}: verdict {v!r} must be one of {list(VERDICTS)}")
        elif v != "approved" and not r["reason"].strip():
            out.append(f"{g}: a '{v}' verdict needs a reason")
    return out


def render(rows):
    props = load_properties()
    rules = {r["id"]: r for r in json.loads((R / "rules.json").read_text())["rules"]}
    proofs = {o["gap_id"]: o for o in json.loads((R / "proofs" / "proofs.json").read_text())["results"]}
    n = {v: sum(rows[p["gap_id"]]["verdict"] == v for p in props) for v in VERDICTS}
    out = ["# Property review (human gate)", "",
           "Your verdicts on the formal properties. Atlas did not fill these in: they come from `eval/property_review.csv`. "
           "A proof only says the property holds; this review says whether the property is the right one.", "",
           f"**{n['approved']} approved, {n['partly']} partly, {n['rejected']} rejected, out of {len(props)}.**", "",
           "| Gap | Rule | Origin | Proof result | Your verdict |", "|---|---|---|---|---|"]
    for p in props:
        r = rows[p["gap_id"]]
        out.append(f"| {p['gap_id']} | {p['rule_id']} | {p.get('source', 'ai').replace('_', '-')} | {proofs[p['gap_id']]['verdict']} | **{r['verdict']}** |")
    for p in props:
        r = rows[p["gap_id"]]
        out += ["", f"## {p['gap_id']}: {r['verdict']}", "", f"- Rule {p['rule_id']}: {rules[p['rule_id']]['text']}",
                f"- Property on `{p['target']}`: guard `{p['guard']}`; check `{p['check']}`",
                f"- Proof: {proofs[p['gap_id']]['verdict']}"]
        if r["reason"].strip():
            out.append(f"- Your note: {r['reason'].strip()}")
        if p.get("source") == "hand_revised":
            out.append("- Hand-revised by you after the AI draft was too weak (see `manual_properties.md`).")
        if p.get("does_not_cover") and r["verdict"] != "approved":
            out.append(f"- Noted when drafted as not covered: {p['does_not_cover']}")
    partly = [g for g, r in rows.items() if r["verdict"] != "approved"]
    if partly:
        out += ["", "## What is still open", "",
                f"Properties not fully approved: {', '.join(partly)}. A proven property that is only partly right means the rule is only partly verified: "
                "the gap it was written for is **not fully closed**. No follow-up property has been written yet; that needs your decision."]
    return "\n".join(out) + "\n"


def main(argv):
    if "--check" not in argv:
        return template()
    rows = load_review()
    bad = problems(rows)
    if bad:
        print(f"{len(bad)} problems:")
        print("\n".join("  " + b for b in bad))
        raise SystemExit(1)
    OUT.write_text(render(rows))
    n = {v: sum(r["verdict"] == v for r in rows.values()) for v in VERDICTS}
    print(f"OK. {len(rows)} properties reviewed: {n['approved']} approved, {n['partly']} partly, {n['rejected']} rejected.")


if __name__ == "__main__":
    main(sys.argv)
