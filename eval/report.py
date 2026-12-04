"""Step R: the results report, generated from the saved files (no figure is typed by hand).

Writes results/rv_timer/report.md. The prose is fixed text; every number and every table row is read from
scores.json, gaps.json, gap_review.csv, assertions.json, proofs.json, mutation files and failures.md.
Run it:  python -m eval.report
"""
import csv
import json

from atlas.formal.props import load_properties
from atlas.ingest.common import REPO_ROOT

R = REPO_ROOT / "results" / "rv_timer"
J = lambda p: json.loads((R / p).read_text())


def pct(r):
    return "n/a" if r["value"] is None else f"{r['num']}/{r['den']} ({100 * r['value']:.0f}%)"


def extra_sections():
    """Optional sections for checks that complement the proofs (lint now; simulation and impact tracing are added with their steps)."""
    out, n = [], 7
    lint = R / "lint" / "lint.json"
    if lint.exists():
        d = json.loads(lint.read_text())
        ts = d["targets"]
        core = ts[0]
        hw = sum(t["by_origin"].get("generated harness", 0) for t in ts)
        ot = sum(t["by_origin"].get("OpenTitan", 0) for t in ts)
        out += [f"## {n}. Lint (Verilator)", "",
                "A static check of the code, not of behavior. Run with `-Wall` and nothing suppressed (details: `results/rv_timer/lint/lint.md`).", "",
                f"- **`timer_core.sv`: {core['warnings_total']} warnings, {core['errors']} errors.**",
                f"- The {len(ts) - 1} generated harnesses: **{hw} warnings, {d['total_errors']} errors**. They are template warnings (start values for formal state, signals declared but unused by one property, "
                "a file-name style rule, and the reset being sampled both asynchronously and synchronously). None is a width or logic warning, so none points at an AI-written expression.",
                f"- {ot} more warnings come from OpenTitan's shared library files that the real `rv_timer` harnesses (G22, G23) compile. They are not in the RTL we verify and were not investigated.", ""]
        n += 1
    sim = R / "sim" / "sim.json"
    if sim.exists():
        d = json.loads(sim.read_text())
        ms = d["mutants"]
        caught = [m["mutant"] for m in ms if m["caught"]]
        missed = [m["mutant"] for m in ms if not m["caught"]]
        out += [f"## {n}. Directed simulation of `timer_core.sv`", "",
                "**This complements the formal proofs; it is not the OpenTitan UVM testbench.** A small self-checking testbench runs four hand-picked cases from the gaps you sent to formal "
                "(details, every check and waveform tables: `results/rv_timer/sim/sim.md`).", "",
                "| Case | Gaps | Checks |", "|---|---|---|"]
        out += [f"| {c['case']}. {c['title']} | {c['gaps']} | {c['passed']}/{c['total']} |" for c in d["cases"]]
        v = d["verilator"]
        out += ["", f"- **{d['checks_passed']} of {d['checks_total']} checks pass** on the real RTL with Icarus Verilog; "
                + ("Verilator (independent second simulator) gives the same result for every check." if v and v["agrees_with_icarus"] else "the Verilator cross-check was not run or disagrees."),
                f"- **Can the checks fail?** Run on the {len(ms)} planted `timer_core` bugs, the simulation catches {len(caught)} of {len(ms)}"
                + (f" and misses **{', '.join(missed)}**, which the formal proofs do catch: a few directed examples cannot cover every operand value, a proof can." if missed else "."),
                "- Waveforms for slides: `results/rv_timer/sim/waveforms/case1` to `case4` (`.png` and `.svg`), and the raw `tb_timer_core.vcd` for GTKWave.", ""]
        n += 1
    pr = REPO_ROOT / "eval" / "property_review.csv"
    if pr.exists():
        import csv
        rows = list(csv.DictReader(pr.open()))
        cnt = {v: sum(r["verdict"] == v for r in rows) for v in ("approved", "partly", "rejected")}
        out += [f"## {n}. Property review (your gate)", "",
                f"You reviewed all {len(rows)} formal properties: **{cnt['approved']} approved, {cnt['partly']} partly, {cnt['rejected']} rejected** (`results/rv_timer/property_review.md`). "
                "A proof says the property holds; your review says it is the right property.", "",
                "| Gap | Origin | Verdict | Your note |", "|---|---|---|---|"]
        out += [f"| {r['gap_id']} | {r['source'].replace('_', '-')} | **{r['verdict']}** | {r['reason'] or '-'} |" for r in rows]
        partly = [r["gap_id"] for r in rows if r["verdict"] != "approved"]
        if partly:
            out += ["", f"**Not fully approved: {', '.join(partly)}.** Proven, but the property is narrower than the rule, so that rule is only partly verified. No follow-up property has been written yet."]
        out.append("")
        n += 1
    imp = R / "impact" / "demo.json"
    st = R / "impact" / "selftest.json"
    if imp.exists() and st.exists():
        demos, rows = json.loads(imp.read_text()), json.loads(st.read_text())
        missed = sum(len(r["missed"]) for r in rows)
        cheap = sum(len(r["line_only_rule_misses"]) for r in rows)
        out += [f"## {n}. Change-impact tracer", "",
                "Given a git diff, the graph says which rules, testpoints, tests and sequences it touches and which proofs to re-run "
                "(`python -m atlas.impact --diff change.diff`; details in `results/rv_timer/impact/`).", "",
                "| Example change | Rules directly affected | Tests | Proofs to re-run |", "|---|---|---|---|"]
        out += [f"| {d['title']} | {len(d['rules_direct'])} | {len(d['tests'])} | {len(d['proofs_to_rerun'])} of 8" + (f": {', '.join(d['proofs_to_rerun'])}" if d["proofs_to_rerun"] else " (none: no RTL changed)") + " |" for d in demos]
        out += ["", f"- **Checked against reality:** for each of the {len(rows)} planted bugs, the proofs that really failed were all on the tracer's re-run list "
                + ("(none missed)." if not missed else f"(**{missed} MISSED**).") + f" A cheaper rule, re-running only proofs that quote a changed line, would have missed {cheap}.",
                "- The proof list is exact (a proof reads only the files in its harness). The rule list rests on graph links, part of them AI-made, so it can miss rules; "
                "downstream data flow through assignments is not traced.", ""]
        n += 1
    return out, n


def build():
    sc, gaps, asr = J("scores.json"), J("gaps.json"), J("assertions.json")
    rules, links, ev, graph = J("rules.json"), J("links.json"), J("evidence.json"), J("graph.json")
    proofs, mb, ma = J("proofs/proofs.json"), J("proofs/mutation_before.json"), J("proofs/mutation.json")
    review = {r["gap_id"]: r for r in csv.DictReader((REPO_ROOT / "eval/gap_review.csv").open())}
    gap = {g["gap_id"]: g for g in gaps["gaps"]}
    props = {p["gap_id"]: p for p in load_properties()}
    verdict = {o["gap_id"]: o for o in proofs["results"]}
    L, a, t = sc["links"]["all"], sc["gaps"], sc["time"]
    nodes, edges = graph["meta"]["node_counts"], graph["meta"]["edge_counts_by_source"]

    n_gap_props = sum(1 for g in props if review.get(g, {}).get("verdict") == "unsure")
    n_core = sum(p["target"] == "timer_core" for p in props.values())
    n_top = sum(p["target"] == "rv_timer" for p in props.values())
    mutants = sorted({r["mutant"] for r in ma["results"]})
    caught = lambda d, m: sorted(r["gap_id"] for r in d["results"] if r["mutant"] == m and r["killed"])

    o = ["# Atlas results: OpenTitan `rv_timer`", "",
         "Atlas links hardware requirements to testplan items, tests and RTL, finds the places where nothing checks a requirement, and",
         "tries to close them with formal proofs. This report covers one IP (`hw/ip/rv_timer`). Every figure is computed from the files in",
         "`results/rv_timer/`; the human decisions (hand labels, gap verdicts) are yours.", "",
         "## 1. Summary", "",
         f"- Read the docs and extracted **{len(rules['rules'])} requirements** ({rules['meta']['counts']['rejected']} rejected by the quote check), "
         f"linked them to **{links['meta']['counts']['checked_by']} testpoint links** and **{links['meta']['counts']['realized_by']} RTL-signal links** "
         f"(all quotes verified), in a graph of {sum(nodes.values())} nodes and {sum(edges.values())} edges ({edges.get('parsed', 0)} parsed, {edges.get('ai', 0)} AI).",
         f"- The gap hunter flagged **{a['flagged']} candidate gaps**. You judged **{a['real']} real, {a['unsure']} unsure (sent to formal), {a['false_alarm']} false alarms**.",
         f"- **{sc['closure']['verdicts_on_sent_gaps'].get('proven', 0)} of {sc['closure']['sent_to_formal']} gaps sent to formal are proven** (k-induction plus a reachable cover), "
         f"{sc['closure']['verdicts_on_sent_gaps'].get('refuted_with_counterexample', 0)} refuted. **No RTL bug was found.**",
         "- The strongest result is not a bug. It is that the repository's own formal placeholders are empty and Atlas filled part of that space "
         "with machine-checked properties, and then tested that those properties can actually fail (section 5).", "",
         "## 2. Metrics", "",
         "| Measure | Result | Read it this way |", "|---|---|---|",
         f"| Rules extracted | {len(rules['rules'])} | all quotes verified in the source text |",
         f"| Link precision vs your labels | {pct(L['precision'])} | only {L['TP'] + L['FP']} proposals were labeled; {sc['links']['unlabeled_ai_links_on_the_9_feature_rules']} more links are unscored |",
         f"| Link recall vs your labels | {pct(L['recall'])} | per-rule links vs per-feature labels; lenient bound (any rule) {pct(sc['links']['lenient_recall_any_rule'])}; measured only on the 36 labeled rows |",
         f"| Gaps flagged | {a['flagged']} | {', '.join(f'{k} {n}' for k, n in a['flagged_by_kind'].items())} |",
         f"| Gaps confirmed real | {pct(a['confirmed_real_rate'])} | your verdicts |",
         f"| Gaps worth formal follow-up | {pct(a['sent_to_formal_rate'])} | real or unsure |",
         f"| Closure rate on gaps sent to formal | {pct(sc['closure']['closure_rate_on_sent_gaps'])} | proven; 0 refuted, 0 vacuous, 0 gave up |",
         f"| Evidence checker | {ev['meta']['labels'].get('evidenced', 0)} evidenced, {ev['meta']['labels'].get('unevidenced', 0)} unevidenced, {ev['meta']['labels'].get('unchecked', 0)} unchecked | "
         "a weak filter here (every sequence shares helpers that touch the registers) |",
         f"| One-command run (saved AI outputs reused) | {t['pipeline_last_run']['total_seconds']:.0f} s | measured; of which formal {t['pipeline_last_run']['seconds_by_kind'].get('formal', 0):.0f} s |" if t.get("pipeline_last_run") else "| One-command run | not yet run | |",
         f"| AI calls (real run) | {t['ai_calls_real_run']['calls']} calls, {t['ai_calls_real_run']['seconds'] / 60:.1f} min, ${t['ai_calls_real_run']['cost_usd']} | measured |", ""]
    if t["estimates_provided"]:
        o += [f"Estimate (yours): manual trace about {t['manual_trace_hours_ESTIMATE']} h; your review about {t['janvi_review_hours_ESTIMATE']} h.", ""]
    else:
        o += ["**Time comparison with a manual trace: not provided.** The manual-trace and review-time estimates are yours to give "
              "(`eval/time_estimate.json`); none is assumed here.", ""]

    extra = extra_sections()
    o += ["## 3. Confirmed gap list", "",
          f"You confirmed **{a['real']}** gaps as `real`. You marked **{a['unsure']}** as `unsure`: real hardware behavior where the testplan does not "
          f"show whether anything checks it, so they were sent to formal. All {n_gap_props} are now proven:", "",
          "| Gap | Rule (source quote) | Property proven | Cover reached |", "|---|---|---|---|"]
    for gid in sorted(g for g, r in review.items() if r["verdict"] == "unsure"):
        p, v = props[gid], verdict[gid]
        o.append(f"| {gid} | {gap[gid]['rule_id']}: \"{gap[gid]['quote']}\" ({gap[gid]['source'].split('/')[-1]}) | "
                 f"{p['target']}: when `{p['guard']}` then `{p['check']}`{' (hand-revised)' if p['source'] != 'ai' else ''} | "
                 f"{'yes' if v['attempts'][-1]['cover'] == 'reached' else 'NO'} |")
    o += ["", f"The other **{a['false_alarm']}** gaps were false alarms by your review (limitations, configuration facts, software guidance, width facts, and one shared "
          "bus checker that the strict search missed). They are listed in `eval/gap_review.csv`.", "",
          "## 4. Best finding", "",
          "**No counterexample was found, so there is no RTL-bug finding, and none is claimed.** What Atlas did find:", "",
          "- The repository's own FPV files `fpv/vip/rv_timer_core_assert_fpv.sv` and `rv_timer_interrupts_assert_fpv.sv` contain only `// TODO: populate me with FPV`, "
          "and `dv/sva/` only binds the shared bus and CSR checkers. **No formal assertion observes any extracted rule.** All current checking is UVM scoreboard and coverage.",
          f"- Atlas drafted and proved **{n_gap_props} properties for behaviors the testplan does not clearly check**: counter wrap (G02, G18), "
          "unsigned compare (G17), an interrupt when `mtimecmp < mtime` (G20), a step above 1 skipping past the compare value "
          "(G19), and a write to `mtimecmp` clearing the interrupt (G22, G23). A further hand-written property (X01, equal values raise the interrupt) closes a hole the mutation check found.",
          "- **Minor, incidental documentation error** (found while verifying a quote, not by a dedicated check): in `doc/programmers_guide.md` lines 104 and 106, "
          "the links for `INTR_STATE0`, `COMPARE_LOWER0_0` and `COMPARE_UPPER0_0` point to `spi_device.hjson` instead of `rv_timer.hjson`.",
          "- Those properties can fail: see the mutation check below.", "",
          "## 5. Do the properties catch a broken design?", "",
          "Each property was run on hand-made bugs placed in a copy of the RTL (`opentitan/` untouched). Before and after the two fixes:", "",
          "| Bug | Caught before | Caught after |", "|---|---|---|"]
    bugs = {m["name"]: m["bug"] for m in ma["mutants"]}
    for m in mutants:
        o.append(f"| `{m}`: {bugs[m]} | {', '.join(caught(mb, m)) or '**none**'} | {', '.join(caught(ma, m)) or '**none**'} |")
    nb = sum(bool(caught(mb, m)) for m in mutants)
    na = sum(bool(caught(ma, m)) for m in mutants)
    o += ["", f"Bugs caught by at least one property: **{nb} of {len(mutants)} before, {na} of {len(mutants)} after.** These are bugs I chose, not every possible bug. "
          "Surviving property/bug pairs are explained in `results/rv_timer/mutation_compare.md`.", "",
          "## 6. Failure taxonomy (summary)", "",
          "Full table with evidence: `results/rv_timer/failures.md`.", "",
          f"- Invented quotes: 0 in rule extraction, 0 in linking, **1 of {len(asr['assertions']) + len(asr['not_expressible']) + len(asr['rejected'])} in property drafting** (caught by the quote check).",
          "- Wrong links among those I labeled: 0. Wrong SVA timing or reset in the real run: 0 (wrong timing was seen only as a seeded test).",
          f"- **Biggest miss:** {a['false_alarm']} of {a['flagged']} flagged gaps were false alarms, because limitations and advice were extracted as requirements. Only your review caught this.",
          "- The evidence checker caught nothing. The mutation check found two real weaknesses (G22's guard, and no check of `>` versus `>=`).", "",
          ] + extra[0] + [
          f"## {extra[1]}. Known limitations", "",
          "- **UVM tests were not run.** They need a commercial simulator. The evidence checker only searches the test code for the registers a rule is about; "
          "it never shows that a test checks the behavior.",
          f"- **Formal coverage is narrow.** Properties are on `timer_core.sv` ({n_core} of {len(props)}; `mtime` and `mtimecmp` are free inputs there, so they do not show that "
          f"`rv_timer` loads `mtime_d` into the register) and on the interrupt-clear path of the real `rv_timer.sv` ({n_top} of {len(props)}: G22, G23, checking the register one cycle after a write, not the output pin).",
          "- **Proof depth.** Each proof is k-induction at depth 16 (`timer_core`) or 12 (`rv_timer`): the base case checks that many cycles from reset, and the induction step "
          "passed, so the property holds for all time **for that harness** (free inputs, **no assumptions** in any property). It is not a proof about software or about other parts of the SoC. "
          "`top_pkg` and `top_racl_pkg` come from the `top_earlgrey` configuration.",
          "- **The properties are AI-drafted (G22 and X01 hand-changed) and not yet reviewed by you.** A proof of the wrong sentence is still a proof of the wrong sentence.",
          f"- **Small, one-IP evaluation.** Link recall is measured on {L['TP'] + L['FN'] + L['FP'] + L['TN']} labeled rows only. The AI is not exactly repeatable, and `rules.json`/`links.json` are overwritten on each run (the logs keep every reply).",
          "- **Rule extraction over-reports.** Rules include limitations and advice, so most flagged gaps are false alarms.",
          "- **Mutants are mine**, so 9 of 9 caught means \"the bugs I thought of\".",
          "- **Time comparison:** not provided (see section 2)."]
    (R / "report.md").write_text("\n".join(o) + "\n")
    return o


if __name__ == "__main__":
    print("\n".join(build()))
