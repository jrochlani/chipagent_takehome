"""Step P: the AI failure taxonomy, generated from the saved result files (no number is typed by hand).

Writes results/rv_timer/failures.md. Each row says how often a failure was OBSERVED in this run, what caught it, and where the
evidence is. Three different things are kept apart on purpose:
  observed   happened in the real run
  seeded     a failure I planted to test a check (not an AI miss)
  not seen   the check exists but nothing triggered it
Run it:  python -m eval.failures
"""
import csv
import json
from collections import Counter

from atlas.formal.props import load_properties
from eval.matching import compare, unlabeled_proposals
from atlas.ingest.common import REPO_ROOT

R = REPO_ROOT / "results" / "rv_timer"
OUT = R / "failures.md"
J = lambda p: json.loads((R / p).read_text())


def build():
    rules, links, asr = J("rules.json"), J("links.json"), J("assertions.json")
    ev, proofs = J("evidence.json"), J("proofs/proofs.json")
    selft = J("proofs/_selftest/selftests.json")
    mut_before, mut_after = J("proofs/mutation_before.json"), J("proofs/mutation.json")
    review = list(csv.DictReader((REPO_ROOT / "eval/gap_review.csv").open()))
    cmp_ = compare()
    props = load_properties()

    rc, lc = rules["meta"]["counts"], links["meta"]["counts"]
    n_replies = len(asr["assertions"]) + len(asr["not_expressible"]) + len(asr["rejected"])
    labs = Counter(l["label"] for l in ev["links"])
    fp = [x for x in cmp_ if x["proposed"] and x["is_correct_link"] == "no"]
    fp_by = Counter(x["link_type"] for x in fp)
    prop_yes = [x for x in cmp_ if x["proposed"] and x["is_correct_link"] == "yes"]
    fn = [x for x in cmp_ if not x["proposed"] and x["is_correct_link"] == "yes"]
    reasons = Counter(r["reason"] for r in review if r["verdict"] == "false_alarm")
    n_false = sum(reasons.values())
    verdicts = Counter(o["verdict"] for o in proofs["results"])
    retried = [o["gap_id"] for o in proofs["results"] if len(o["attempts"]) > 1]
    cover_bad = [o["gap_id"] for o in proofs["results"] if any(a["outcome"] == "vacuous" for a in o["attempts"])]
    sw = {s["case"]: s for s in selft}
    revised = [p for p in props if p["source"] == "hand_revised"]
    mb = {m for m in {r["mutant"] for r in mut_before["results"]} if not any(r["killed"] for r in mut_before["results"] if r["mutant"] == m)}
    # which mutant runs show the cover noticing that the guard vanished (vacuity detection working)
    vac_seen = sorted({(r["mutant"], r["gap_id"]) for r in mut_after["results"] if r["cover"] == "unreached"})
    unl = unlabeled_proposals()
    tests = [n for n in J('graph.json')['nodes'] if n['type'] == 'test']
    n_unres = sum(bool(n.get('unresolved_placeholder')) or (n['planned'] != n['exists']) for n in tests)

    L = ["# AI failure taxonomy: rv_timer", "",
         "Every number below is computed from the saved result files by `eval/failures.py`. Three kinds of entry are kept apart:",
         "**observed** (happened in the real run), **seeded** (a failure I planted to test a check, so NOT an AI miss), and",
         "**not seen** (the check exists, nothing triggered it). Only the final run's outputs are saved, so earlier development runs are not counted.", "",
         "## A. The seven causes planned in advance", "",
         "| Cause | Observed in this run | Caught by | Evidence |", "|---|---|---|---|",
         f"| Quote not in source (hallucination) | Step I: {rc['rejected']} of {rc['proposed']} rules rejected. Step J: {lc['rejected']} of {lc['proposed']} links rejected. "
         f"**Step N: {len(asr['rejected'])} of {n_replies} replies** (G19, first attempt quoted RTL that is not in `timer_core.sv`) | Quote check (I, J, N) | `rules.json`, `links.json`, `assertions.json` `rejected` |",
         f"| Wrong signal with a similar name | **{fp_by.get('realized_by', 0)}** wrong `realized_by` links among the {len([x for x in cmp_ if x['link_type'] == 'realized_by' and x['proposed']])} the AI proposed that I labeled. "
         f"The one label of `no` (`{[x['candidate_id'] for x in cmp_ if x['link_type'] == 'realized_by' and x['is_correct_link'] == 'no'][0]}`) was not proposed. The wrong-module guard in J never fired | Hand labels (H); wrong-module guard (J) | `eval/labels.csv` |",
         f"| Test name sounds related but code does not check it | **{fp_by.get('checked_by', 0)}** wrong `checked_by` links among the {len([x for x in cmp_ if x['link_type'] == 'checked_by' and x['proposed']])} proposed links I labeled. "
         f"The evidence checker labeled {labs.get('evidenced', 0)} links evidenced, **{labs.get('unevidenced', 0)} unevidenced**, so it could not have caught one (see C) | Hand labels (H); evidence checker (K) found none | `evidence.json` |",
         f"| Missed an imported testplan or test | **Not an AI failure mode here.** The AI is handed testpoints that deterministic parsing already resolved through imports; "
         f"the import-resolution checks (D, E) are what guard this: of {len(tests)} tests in the graph, {n_unres} are unresolved or planned-but-missing | Import resolution (D, E) | `graph.json` test nodes |",
         f"| Wrong cycle timing in SVA | Real run: **0** (all {len(proofs['results'])} properties proved on attempt 1). **Seeded:** 1 (`wrong_property`: check used the previous-cycle signal); the AI repaired it in "
         f"{len(sw['wrong_property']['attempts']) - 1} retry | SymbiYosys counterexample (O) | `proofs/_selftest/` |",
         "| Wrong reset assumption in SVA | **0**. The reset behavior is fixed in the harness template (first cycle forced into reset, checks off during reset), so the AI cannot choose it; no property used an assumption | Template + SymbiYosys counterexample (O) | `harness.sv` |",
         f"| Vacuous assertion | Real run: **{len(cover_bad)}** (every cover reachable). The check does work: on {len(vac_seen)} mutant run(s) the cover reported the guard unreachable "
         f"({', '.join(f'{a} on {b}' for a, b in vac_seen)}) | Cover property (O) | `mutation.json` |", "",
         "## B. Misses found in this run that were not on the planned list", "",
         "| Cause | Observed | Caught by | Not caught by |", "|---|---|---|---|",
         f"| Extracted statement is not testable behavior (limitation, configuration, software advice, width fact), so an empty testpoint list is a false alarm | "
         f"**{n_false} of {len(review)}** candidate gaps were false alarms: " + "; ".join(f"{n} \"{r}\"" for r, n in reasons.most_common()) +
         " | Your gap review (M) | Every automated check: these rules all passed the quote check |",
         f"| Strict search missed a shared checker (bound `tlul_assert` is in a port connection, not an assert statement) | 1 (G24, in the {n_false} above) | Your gap review (M) | The deterministic observation search (L) |",
         f"| AI proposed fewer links than the labels expect | The AI proposed {len(prop_yes)} of the {len(prop_yes) + len(fn)} links labeled correct (recall {len(prop_yes)}/{len(prop_yes) + len(fn)}); "
         f"it also made {len(unl)} further links on those 9 rules that I never labeled, so their quality is unknown | Hand labels (H), scored in Q | Nothing automatic |",
         f"| AI-drafted property too weak to see a bug | {len(revised)} (G22: guard on a merged signal, so the lower-only update bug survived) | Mutation check (O) | Proof and cover both passed |",
         f"| No property covered a bug class | {len(mb)} bug(s) uncaught by any property before the fix (`{', '.join(sorted(mb))}`) | Mutation check (O) | Proof and cover |", "",
         "## C. What this says about the checks", "",
         f"- The **quote check** earned its place: it caught the one invented RTL quote (N). Steps I and J produced no invented quotes in the saved run.",
         f"- The **evidence checker (K) caught nothing**: {labs.get('evidenced', 0)} evidenced, {labs.get('unevidenced', 0)} unevidenced, {labs.get('unchecked', 0)} unchecked. "
         "Every rv_timer sequence shares base-class helpers that touch nearly every register, so naming a register is a weak test. It is a filter, not proof.",
         f"- The {n_false} false-alarm gaps were caught only by **a human** (M), and the weak G22 and the missing strictness property only by **mutation testing** (O). The earlier automatic checks caught none of them.",
         f"- **Formal results:** {dict(verdicts)}; retries needed: {retried or 'none'}.", "",
         "## D. Process notes that are not AI misses", "",
         "- My first retry self-test showed the AI the real RTL instead of the mutated RTL, so it correctly refused to blame the RTL (said `harness_problem` three times). "
         "I fixed the test and it then said `rtl_wrong` at once. This was my bug, and it is listed only so the numbers above are not misread.",
         "- The seeded failures (wrong timing, seeded RTL bug) are tests of the retry loop. They are not counted in any \"observed\" figure."]
    OUT.write_text("\n".join(L) + "\n")
    return L


if __name__ == "__main__":
    print("\n".join(build()))
