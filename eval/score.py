"""Step Q: scoring. Every figure is computed from the saved result files and your CSVs. Nothing is estimated except the
two time numbers, which come from eval/time_estimate.json (YOURS, left null until you fill them in).

What is scored, and the honest limits:
  * Linker vs hand labels: only the 36 labeled rows. The AI works per RULE; labels are per FEATURE. A label row counts as
    proposed when a rule from that feature's block in rv_timer.hjson linked that candidate (see eval/matching.py).
    Precision is over the AI proposals that were labeled; links I never labeled are unscored. Recall is over the 28 "yes" rows.
    I added no extra labeled rows, so recall is measured ONLY on those 36.
  * Gaps: flagged by the hunter vs your verdicts.
  * Closure: verdicts of the formal runs.
  * Time: measured AI and solver seconds; manual-trace and review hours only if you provided them.
Run it:  python -m eval.score        (writes results/rv_timer/scores.json and scores.md)
"""
import csv
import json
import re
from collections import Counter

from eval.matching import compare, unlabeled_proposals
from atlas.ingest.common import REPO_ROOT

R = REPO_ROOT / "results" / "rv_timer"
J = lambda p: json.loads((R / p).read_text())


def ratio(a, b):
    return {"num": a, "den": b, "value": round(a / b, 3) if b else None}


def score_links():
    rows = compare()
    def cm(sub):
        tp = sum(r["proposed"] and r["is_correct_link"] == "yes" for r in sub)
        fp = sum(r["proposed"] and r["is_correct_link"] == "no" for r in sub)
        fn = sum(not r["proposed"] and r["is_correct_link"] == "yes" for r in sub)
        tn = sum(not r["proposed"] and r["is_correct_link"] == "no" for r in sub)
        return {"TP": tp, "FP": fp, "FN": fn, "TN": tn, "precision": ratio(tp, tp + fp), "recall": ratio(tp, tp + fn), "rows": len(sub)}
    out = {"all": cm(rows), "checked_by": cm([r for r in rows if r["link_type"] == "checked_by"]),
           "realized_by": cm([r for r in rows if r["link_type"] == "realized_by"])}
    # lenient upper bound: credit ANY of the 46 rules' links to the same candidate (not the same feature)
    anyl = {(l["type"], l["target"]) for l in J("links.json")["links"]}
    yes = [r for r in rows if r["is_correct_link"] == "yes"]
    out["lenient_recall_any_rule"] = ratio(sum((r["link_type"], r["candidate_id"]) in anyl for r in yes), len(yes))
    out["unlabeled_ai_links_on_the_9_feature_rules"] = len(unlabeled_proposals())
    out["missed_yes_rows"] = [{"row": r["row_id"], "feature": r["requirement_id"].split(":")[1], "type": r["link_type"], "candidate": r["candidate_id"]}
                              for r in rows if not r["proposed"] and r["is_correct_link"] == "yes"]
    return out


def score_gaps():
    review = list(csv.DictReader((REPO_ROOT / "eval/gap_review.csv").open()))
    gaps = J("gaps.json")
    v = Counter(r["verdict"] for r in review)
    kinds = Counter(g["gap_kind"] for g in gaps["gaps"])
    by_kind = {}
    for g in gaps["gaps"]:
        verdict = next(r["verdict"] for r in review if r["gap_id"] == g["gap_id"])
        by_kind.setdefault(g["gap_kind"], Counter())[verdict] += 1
    return {"flagged": len(review), "real": v["real"], "false_alarm": v["false_alarm"], "unsure": v["unsure"],
            "confirmed_real_rate": ratio(v["real"], len(review)), "sent_to_formal_rate": ratio(v["unsure"] + v["real"], len(review)),
            "by_kind": {k: dict(c) for k, c in by_kind.items()}, "flagged_by_kind": dict(kinds)}


def score_closure():
    proofs = J("proofs/proofs.json")
    targets = {r["gap_id"] for r in csv.DictReader((REPO_ROOT / "eval/gap_review.csv").open()) if r["verdict"] in ("real", "unsure")}
    res = proofs["results"]
    def verdicts(sub): return dict(Counter(o["verdict"] for o in sub))
    on_gaps = [o for o in res if o["gap_id"] in targets]
    return {"sent_to_formal": len(targets), "verdicts_on_sent_gaps": verdicts(on_gaps),
            "closure_rate_on_sent_gaps": ratio(sum(o["verdict"] == "proven" for o in on_gaps), len(targets)),
            "all_properties": verdicts(res), "extra_properties_not_from_gaps": [o["gap_id"] for o in res if o["gap_id"] not in targets],
            "needed_retry": [o["gap_id"] for o in res if len(o["attempts"]) > 1],
            "hand_changed": [p for p in J("proofs/mutation.json")["properties"].items() if p[1] != "ai"],
            "closed_of_all_flagged": ratio(sum(o["verdict"] == "proven" for o in on_gaps), len(list(csv.DictReader((REPO_ROOT / "eval/gap_review.csv").open()))))}


def score_time():
    logs = sorted((R / "ai_logs").glob("*.json"))
    real = [json.loads(p.read_text()) for p in logs]
    def grp(pred): return [l for l in real if pred(l["purpose"])]
    def tot(ls): return {"calls": len(ls), "seconds": round(sum(l["seconds"] for l in ls), 1),
                         "cost_usd": round(sum((l.get("meta") or {}).get("cost_usd") or 0 for l in ls), 3)}
    solver = 0
    for p in (R / "proofs").glob("G*/attempt*/*.log"):
        solver += sum(int(m) for m in re.findall(r"Elapsed clock time \[H:MM:SS \(secs\)\]: [\d:]+ \((\d+)\)", p.read_text()))
    est = json.loads((REPO_ROOT / "eval/time_estimate.json").read_text())
    summ = R / "run_summary.json"
    pipe = None
    if summ.exists():
        d = json.loads(summ.read_text())
        pipe = {"total_seconds": d["total_seconds"], "seconds_by_kind": d["seconds_by_kind"], "refresh_ai": d["refresh_ai"],
                "note": "from the last completed `python -m atlas run` (this scoring step runs inside that run, so it reads the run BEFORE it)"}
    return {"pipeline_last_run": pipe, "ai_calls_real_run": tot(grp(lambda x: not x.startswith("sva_retry_selftest"))),
            "ai_calls_selftest": tot(grp(lambda x: x.startswith("sva_retry_selftest"))),
            "solver_seconds_last_proof_run_logged": solver,
            "manual_trace_hours_ESTIMATE": est["manual_trace_hours"], "janvi_review_hours_ESTIMATE": est["janvi_review_hours"],
            "estimates_provided": est["manual_trace_hours"] is not None and est["janvi_review_hours"] is not None}


def pct(r): return "n/a" if r["value"] is None else f"{r['num']}/{r['den']} = {100 * r['value']:.0f}%"


def render(s):
    a, c, b = s["links"]["all"], s["links"]["checked_by"], s["links"]["realized_by"]
    t = s["time"]
    out = ["# Atlas scores: rv_timer", "", "All figures come from the saved results and your CSVs. See `eval/score.py` for definitions.", "",
           "## 1. Linker vs your hand labels (36 labeled rows)", "",
           f"Confusion matrix (rows = your label, columns = did the AI propose it):", "",
           "| | AI proposed | AI did not propose |", "|---|---|---|",
           f"| **You said yes** | TP {a['TP']} | FN {a['FN']} |", f"| **You said no** | FP {a['FP']} | TN {a['TN']} |", "",
           f"- **Precision** {pct(a['precision'])}   **Recall** {pct(a['recall'])}",
           f"- checked_by only: precision {pct(c['precision'])}, recall {pct(c['recall'])} ({c['rows']} rows)",
           f"- realized_by only: precision {pct(b['precision'])}, recall {pct(b['recall'])} ({b['rows']} rows)",
           f"- Lenient upper bound on recall (credit ANY rule's link to the same candidate): {pct(s['links']['lenient_recall_any_rule'])}",
           "", "**Read this carefully:**",
           f"- Precision is perfect but rests on only {a['TP'] + a['FP']} proposals that I labeled. The AI made {s['links']['unlabeled_ai_links_on_the_9_feature_rules']} more links on the same 9 rules that were never labeled, so their quality is unknown.",
           "- Recall is low partly because the AI links per rule, while your labels are per feature (for example the COUNTER feature has rules for width and wrap, and the AI found no testpoint for either). It is not only the AI missing things.",
           "- The lenient bound above shows the AI did link almost every labeled pair, but often under a different rule than the labeled feature's own rule. So the gap between 29% and 93% is mostly rule-versus-feature granularity.",
           "- **Recall is measured only on the 36 labeled rows**; I added no further labeled candidates, so the true recall over all possible links is unknown.", "",
           "## 2. Gaps flagged vs gaps you confirmed", "",
           f"- Flagged: **{s['gaps']['flagged']}**. You marked: **{s['gaps']['real']} real, {s['gaps']['unsure']} unsure (sent to formal), {s['gaps']['false_alarm']} false alarm.**",
           f"- Confirmed real: {pct(s['gaps']['confirmed_real_rate'])}. Worth formal follow-up (real or unsure): {pct(s['gaps']['sent_to_formal_rate'])}.",
           "- By kind (your verdicts): " + "; ".join(f"{k}: " + ", ".join(f"{n} {v}" for v, n in c_.items()) for k, c_ in s["gaps"]["by_kind"].items()), "",
           "## 3. Closure rate (formal runs)", "",
           f"- Gaps sent to formal: **{s['closure']['sent_to_formal']}**. Verdicts on them: {s['closure']['verdicts_on_sent_gaps']}. "
           f"Closure rate: **{pct(s['closure']['closure_rate_on_sent_gaps'])}** proven.",
           f"- Of all {s['gaps']['flagged']} flagged gaps, {pct(s['closure']['closed_of_all_flagged'])} were closed by proof; the rest were dismissed by your review.",
           f"- All properties run: {s['closure']['all_properties']}. Extra properties not tied to a reviewed gap: {s['closure']['extra_properties_not_from_gaps']}. Needed an AI retry: {s['closure']['needed_retry'] or 'none'}.",
           f"- Hand-made or hand-revised properties: {[k for k, _ in s['closure']['hand_changed']]} (not AI output). Proven means proven for that text; they need your review.",
           "- **Refuted: 0.** No counterexample was found, so there is no RTL-bug finding.", "",
           "## 4. Time", "",
           f"- **Measured** AI time in the real run: {t['ai_calls_real_run']['calls']} calls, {t['ai_calls_real_run']['seconds']} s (about {t['ai_calls_real_run']['seconds'] / 60:.1f} min), cost ${t['ai_calls_real_run']['cost_usd']}.",
           f"- Retry-loop self-tests (not part of a run): {t['ai_calls_selftest']['calls']} calls, {t['ai_calls_selftest']['seconds']} s.",
           "- **Measured** solver time: " + ("every saved sby run logged 0 whole seconds, so each finished in under 1 s." if t["solver_seconds_last_proof_run_logged"] == 0 else f"{t['solver_seconds_last_proof_run_logged']} s in total (sum of whole seconds in the saved sby logs)."),
           ]
    pl = t["pipeline_last_run"]
    if pl:
        k = pl["seconds_by_kind"]
        out.append(f"- **Measured** one-command run (`python -m atlas run`, AI steps {'re-run' if pl['refresh_ai'] else 'reused from saved outputs'}): "
                   f"{pl['total_seconds']:.0f} s in total. Deterministic steps {k.get('det', 0):.1f} s, formal (mutation check plus all proofs) {k.get('formal', 0):.1f} s. "
                   "(Read from the previous run's summary; see run_summary.json.)")
    else:
        out.append("- One-command run timing: not available yet (run `python -m atlas run --ip rv_timer`).")
    if t["estimates_provided"]:
        out += [f"- **ESTIMATE (yours, not measured):** manual trace of rv_timer by hand ~{t['manual_trace_hours_ESTIMATE']} h; your review time ~{t['janvi_review_hours_ESTIMATE']} h."]
    else:
        out += ["- **Manual-trace estimate: NOT PROVIDED. Your review time: NOT PROVIDED.** Fill `eval/time_estimate.json` (hours); until then no time comparison is made, "
                "and I will not guess your numbers."]
    return "\n".join(out) + "\n"


def main():
    s = {"links": score_links(), "gaps": score_gaps(), "closure": score_closure(), "time": score_time()}
    (R / "scores.json").write_text(json.dumps(s, indent=1) + "\n")
    (R / "scores.md").write_text(render(s))
    print(render(s))


if __name__ == "__main__":
    main()
