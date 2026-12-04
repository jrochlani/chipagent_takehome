"""Step L: the gap hunter. Deterministic, no AI.

Reads the rules (step I), the AI links (J) and the evidence labels (K) and lists three kinds of hole:

  1. no_testpoint    a rule that no testpoint was linked to.
  2. unevidenced     a rule whose linked testpoints are ALL `unevidenced` (the test's code never touches what the
                     rule is about). A rule with at least one evidenced link is not listed here. Links that
                     step K could not decide (`unchecked`) are shown on the gap, never counted as proof either way.
  3. unobserved      a rule that has an RTL signal (`realized_by`) but whose registers/signals are named by no
                     scoreboard line, covergroup line or assertion. A rule with no `realized_by` is not judged
                     (we do not know what to look for), and says so.

A gap is a CANDIDATE: step M is where you decide whether it is real. One rule can appear under several kinds.

Outputs: results/rv_timer/gaps.md (to read) and results/rv_timer/gaps.json (for step M).
Run it:  python -m atlas.gaps.hunter
"""
import json
import re
import sys
from collections import defaultdict

import networkx as nx

from atlas.evidence import sv_scan as sv
from atlas.evidence.checker import OUT as EVIDENCE_FILE
from atlas.evidence.checker import OBSERVE_FILES, ASSERT_FILES, checker_hits, load, rule_terms
from atlas.graph.store import build_graph
from atlas.ingest.common import REPO_ROOT, rel

RULES_FILE = REPO_ROOT / "results" / "rv_timer" / "rules.json"
OUT_MD = REPO_ROOT / "results" / "rv_timer" / "gaps.md"
OUT_JSON = REPO_ROOT / "results" / "rv_timer" / "gaps.json"
KINDS = {"no_testpoint": "Rule with no testpoint",
         "unevidenced": "Rule whose testpoints never touch it in code",
         "unobserved": "Rule whose RTL signal no scoreboard, covergroup or assertion observes"}


def signal_hits(signals):
    """Hits of the bare RTL signal names (e.g. `tick`, `mtime`) in assertions and in non-declaration checker lines.

    Struct-leaf signals (reg2hw.cfg0.prescale.q) are covered by the register search, so only plain names are used.
    """
    names = {s.split(":", 1)[1].split(".")[-1] for s in signals if "." not in s.split(":", 1)[1]}
    hits = []
    for files, only_assert in ((OBSERVE_FILES, False), (ASSERT_FILES, True)):
        for path in files:
            orig, clean = load(rel(path))
            ok = sv.assertion_lines(clean) if only_assert else None
            for i, text in enumerate(clean, 1):
                if (only_assert and i not in ok) or (not only_assert and sv.is_declaration(text)):
                    continue
                for n in names:
                    if sv.word_pattern(n).search(text):
                        hits.append({"file": rel(path), "line": i, "term": n, "snippet": " ".join(orig[i - 1].split())[:110],
                                     "kind": "assertion" if only_assert else "scoreboard_or_coverage"})
    return hits


def find_gaps():
    rules = json.loads(RULES_FILE.read_text())["rules"]
    evidence = json.loads(EVIDENCE_FILE.read_text())
    g = build_graph()
    flow = nx.DiGraph([(u, v) for u, v, d in g.edges(data=True) if d["type"] in ("drives", "connects")])
    ev_by_rule = defaultdict(list)
    for l in evidence["links"]:
        ev_by_rule[l["rule_id"]].append(l)

    searched = [rel(p) for p in OBSERVE_FILES + ASSERT_FILES]
    gaps, per_rule, n_assert = [], {}, 0
    for r in rules:
        node = f"rule:{r['id']}"
        tps = sorted(v.split(":", 1)[1] for _, v, d in g.out_edges(node, data=True) if d["type"] == "checked_by")
        terms, signals = rule_terms(g, flow, node)
        base = {"rule_id": r["id"], "rule_text": r["text"], "quote": " ".join(r["quote"].split()),
                "source": f"{r['source_file']}:{r['line']}", "kind_of_rule": r["kind"]}
        row = {"testpoints": len(tps), "signals": len(signals)}

        if not tps:
            chk = checker_hits(terms) if terms else []
            gaps.append({**base, "gap_kind": "no_testpoint",
                         "missing": "no testpoint was linked to this rule (the AI found none whose text covers it)",
                         "searched": {"testpoints_considered": "all testpoints in the testplans (step J, AI); none passed the quote check",
                                      "registers_behind_rule": sorted(terms), "realized_by": [s.split(":", 1)[1] for s in signals],
                                      "checker_hits_for_those_registers": len(chk),
                                      "checker_hit_samples": _first(chk)}})
        else:
            links = ev_by_rule[r["id"]]
            labels = {l["testpoint"]: l["label"] for l in links}
            if links and all(l["label"] == "unevidenced" for l in links):
                gaps.append({**base, "gap_kind": "unevidenced",
                             "missing": "every linked testpoint is covered on paper only: its test code names none of the rule's registers",
                             "searched": {"links": [{"testpoint": l["testpoint"], "tests": l.get("tests"), "registers_searched": l["terms"],
                                                     "stimulus_hits": l.get("n_stimulus_hits", 0)} for l in links]}})
            row["labels"] = labels

        if signals:
            sig = signal_hits(signals)
            chk = checker_hits(terms) if terms else []
            allh = chk + sig
            n_assert += sum(h["kind"] == "assertion" for h in allh)
            row["observed_by_scoreboard_or_cov"] = sum(h["kind"] != "assertion" for h in allh)
            row["observed_by_assertion"] = sum(h["kind"] == "assertion" for h in allh)
            if not allh:
                gaps.append({**base, "gap_kind": "unobserved",
                             "missing": "no scoreboard line, covergroup line or assertion names this rule's registers or signals",
                             "searched": {"registers_behind_rule": sorted(terms), "realized_by": [s.split(":", 1)[1] for s in signals],
                                          "files": searched, "hits": 0}})
        else:
            row["observed"] = "not judged: the AI gave this rule no realized_by signal"
        per_rule[r["id"]] = row

    order = {k: i for i, k in enumerate(KINDS)}
    gaps.sort(key=lambda x: (order[x["gap_kind"]], x["rule_id"]))
    for i, x in enumerate(gaps, 1):
        x["gap_id"] = f"G{i:02d}"
    counts = {k: sum(x["gap_kind"] == k for x in gaps) for k in KINDS}
    unjudged = [rid for rid, row in per_rule.items() if row.get("observed", "").startswith("not judged")]
    rules_with_gap = sorted({x["rule_id"] for x in gaps})
    meta = {"rules": len(rules), "gaps": len(gaps), "by_kind": counts, "rules_with_any_gap": len(rules_with_gap),
            "rules_not_judged_for_observation": len(unjudged),
            "rules_observed_by_any_assertion": sum(1 for row in per_rule.values() if row.get("observed_by_assertion")),
            "assertion_hits_total": n_assert, "files_searched": searched,
            "evidence_unchecked_links": sum(l["label"] == "unchecked" for l in evidence["links"])}
    doc = {"meta": meta, "gaps": gaps, "per_rule": per_rule}
    OUT_JSON.write_text(json.dumps(doc, indent=1) + "\n")
    OUT_MD.write_text(render(doc))
    return doc


def _first(hits, n=3):
    seen, out = set(), []
    for h in sorted(hits, key=lambda h: (h["file"], h["line"])):
        k = (h["file"], h["line"])
        if k not in seen:
            seen.add(k); out.append({"file": h["file"], "line": h["line"], "snippet": h["snippet"]})
    return out[:n]


def render(doc):
    m = doc["meta"]
    out = ["# Atlas gap report: rv_timer", "",
           "Candidate gaps only. Nothing here is confirmed until you review it in step M.", "",
           f"- Rules checked: **{m['rules']}**   Gaps listed: **{m['gaps']}** (on {m['rules_with_any_gap']} rules)"]
    out += [f"- {KINDS[k]}: **{n}**" for k, n in m["by_kind"].items()]
    out += [f"- Rules observed by a formal assertion: **{m['rules_observed_by_any_assertion']}** "
            f"({m['assertion_hits_total']} assertion hits in sva/ and fpv/)",
            f"- Rules not judged for observation (the AI gave them no RTL signal): **{m['rules_not_judged_for_observation']}**",
            f"- Evidence links step K could not decide (shared library tests / no register): **{m['evidence_unchecked_links']}**", ""]
    for kind, title in KINDS.items():
        items = [x for x in doc["gaps"] if x["gap_kind"] == kind]
        out += [f"## {title} ({len(items)})", ""]
        if not items:
            out += ["None found.", ""]
        for x in items:
            out += [f"### {x['gap_id']}  {x['rule_id']}: {x['rule_text']}", "",
                    f"- **Rule quote** ({x['source']}): \"{x['quote']}\"",
                    f"- **What is missing:** {x['missing']}"]
            s = x["searched"]
            if kind == "no_testpoint":
                out.append(f"- **Searched:** {s['testpoints_considered']}")
                out.append(f"- Registers behind the rule: {', '.join(s['registers_behind_rule']) or 'none found'}; "
                           f"RTL signals: {', '.join(s['realized_by']) or 'none given'}")
                out.append(f"- Scoreboard/coverage lines naming those registers: {s['checker_hits_for_those_registers']}")
                out += [f"  - `{h['file'].split('/dv/')[-1]}:{h['line']}`  {h['snippet']}" for h in s["checker_hit_samples"]]
            elif kind == "unevidenced":
                for l in s["links"]:
                    out.append(f"- **Searched:** testpoint `{l['testpoint']}` (tests {', '.join(l['tests'] or [])}) for registers "
                               f"{', '.join(l['registers_searched'])}: {l['stimulus_hits']} hits")
            else:
                out.append(f"- **Searched:** {', '.join(f.split('/')[-1] for f in s['files'])} for registers "
                           f"{', '.join(s['registers_behind_rule']) or '(none)'} and signals {', '.join(s['realized_by'])}: 0 hits")
            out.append("")
    return "\n".join(out)


def main(argv):
    doc = find_gaps()
    m = doc["meta"]
    print(f"{m['rules']} rules -> {m['gaps']} candidate gaps on {m['rules_with_any_gap']} rules")
    for k, n in m["by_kind"].items():
        print(f"  {k:13s} {n}")
    print(f"  rules observed by a formal assertion: {m['rules_observed_by_any_assertion']};  rules not judged for observation: {m['rules_not_judged_for_observation']}")
    print(f"\nSaved {rel(OUT_MD)} and {rel(OUT_JSON)}")


if __name__ == "__main__":
    main(sys.argv)
