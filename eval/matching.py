"""Shared by steps P and Q: line up the AI's links with Janvi's hand labels.

A label row says "feature F is (not) checked_by testpoint T" or "realized_by signal S". The AI's links are made for RULES.
The 9 rules taken from the features block of rv_timer.hjson (R01-R09) sit right under their feature, so a rule belongs to the
feature with the greatest line number not past the rule's line, in the same file. A label row counts as PROPOSED when any rule
of that feature has an AI link of the same type to the same candidate.

Only these 9 rules can be compared with the labels. The other 37 rules (from README and the docs) have no hand labels.
"""
import csv
import json
from collections import defaultdict

from atlas.ingest.common import REPO_ROOT

RES = REPO_ROOT / "results" / "rv_timer"
LABELS = REPO_ROOT / "eval" / "labels.csv"


def feature_of_rule(rule, features):
    """Feature id for an hjson-sourced rule, else None. `features`: list of (id, source_file, line)."""
    best = None
    for fid, src, line in features:
        if src == rule["source_file"] and line <= rule["line"] and (best is None or line > best[1]):
            best = (fid, line)
    return best[0] if best else None


def load():
    graph = json.loads((RES / "graph.json").read_text())
    features = [(n["id"], n["source_file"], n["line"]) for n in graph["nodes"] if n["type"] == "feature"]
    rules = json.loads((RES / "rules.json").read_text())["rules"]
    links = json.loads((RES / "links.json").read_text())["links"]
    rule_feature = {r["id"]: feature_of_rule(r, features) for r in rules if r["source_file"].endswith("rv_timer.hjson")}
    proposed = defaultdict(set)                      # (feature, type, candidate) -> {rule ids}
    for l in links:
        f = rule_feature.get(l["rule_id"])
        if f:
            proposed[(f, l["type"], l["target"])].add(l["rule_id"])
    rows = list(csv.DictReader(LABELS.open()))
    return rule_feature, proposed, rows


def compare():
    """-> list of dicts: each label row plus `proposed` (bool) and the rules that proposed it."""
    _, proposed, rows = load()
    out = []
    for r in rows:
        key = (r["requirement_id"], r["link_type"], r["candidate_id"])
        out.append({**r, "proposed": key in proposed, "by_rules": sorted(proposed.get(key, []))})
    return out


def unlabeled_proposals():
    """AI links for the 9 hjson rules whose (feature, type, candidate) is not one of the 36 labeled rows."""
    _, proposed, rows = load()
    labeled = {(r["requirement_id"], r["link_type"], r["candidate_id"]) for r in rows}
    return sorted(k for k in proposed if k not in labeled)
