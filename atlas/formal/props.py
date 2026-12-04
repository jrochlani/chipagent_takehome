"""The full set of formal properties: the AI's drafts (results/rv_timer/assertions.json) plus hand-written changes.

formal/rv_timer/manual_properties.json holds two kinds of hand-written entries, each checked by the same rules as the AI's:
  revisions  replace the guard/check of an AI-drafted property (the AI original is kept in `ai_original`)
  additions  new properties not tied to a reviewed gap
Every returned property carries `source`: ai | hand_revised | hand_written, so reports never blur who wrote what.
"""
import json
import sys

from atlas.agents.write_sva import DEPTH, RTL, validate, write_files
from atlas.agents.extract_rules import quote_hits
from atlas.ingest.common import REPO_ROOT, rel

ASSERTIONS = REPO_ROOT / "results" / "rv_timer" / "assertions.json"
MANUAL = REPO_ROOT / "formal" / "rv_timer" / "manual_properties.json"
OUT_MD = REPO_ROOT / "results" / "rv_timer" / "manual_properties.md"
KEYS = ("guard", "check", "cover_when", "assumptions")


def _probe(a):
    return {"gap_id": a["gap_id"], "target": a["target"], "why_target": a["why_target"], "rtl_file": a["rtl_file"].split("/")[-1],
            "rtl_quote": a["rtl_quote"], "guard": a["guard"], "check": a["check"], "cover_when": a["cover_when"],
            "assumptions": a["assumptions"], "covers": a["covers"], "does_not_cover": a["does_not_cover"]}


def load_properties():
    ai = json.loads(ASSERTIONS.read_text())["assertions"]
    manual = json.loads(MANUAL.read_text()) if MANUAL.exists() else {"revisions": [], "additions": []}
    props = {a["gap_id"]: {**a, "source": "ai"} for a in ai}
    for rev in manual["revisions"]:
        base = props[rev["gap_id"]]
        new = {**base, **{k: rev[k] for k in KEYS}, "source": "hand_revised", "revision_why": rev["why"],
               "ai_original": {k: base[k] for k in KEYS}}
        ok, why = validate(_probe(new), {"gap_id": new["gap_id"], "rule_id": new["rule_id"]})
        if not ok:
            raise ValueError(f"manual revision of {rev['gap_id']} fails the checks: {why}")
        props[rev["gap_id"]] = {**new, **{k: ok[k] for k in KEYS}}
    for add in manual["additions"]:
        ok, why = validate(add, {"gap_id": add["gap_id"], "rule_id": add["rule_id"]})
        if not ok:
            raise ValueError(f"manual addition {add['gap_id']} fails the checks: {why}")
        props[add["gap_id"]] = {**ok, "source": "hand_written", "depth": DEPTH[ok["target"]],
                                "dir": f"formal/rv_timer/{add['gap_id']}"}
    return list(props.values())


def write_all():
    props = load_properties()
    for a in props:
        write_files(a)
    return props


def render_md(props):
    out = ["# Hand-written changes to the formal properties", "",
           "Added at Janvi's request to close holes found by the mutation check. These are NOT AI output.", ""]
    for a in props:
        if a["source"] == "ai":
            continue
        out += [f"## {a['gap_id']} ({a['rule_id']}), {a['source'].replace('_', ' ')}, target `{a['target']}`", ""]
        if a["source"] == "hand_revised":
            o = a["ai_original"]
            out += [f"- **Why changed:** {a['revision_why']}",
                    f"- **Before (AI):** guard `{o['guard']}`; check `{o['check']}`",
                    f"- **After:** guard `{a['guard']}`; check `{a['check']}`"]
        else:
            out += [f"- **RTL evidence** ({a['rtl_file']}:{a['rtl_line']}): `{a['rtl_quote']}`",
                    f"- **Guard:** `{a['guard']}`", f"- **Check:** `{a['check']}`", f"- **Cover also requires:** `{a['cover_when']}`",
                    f"- **Establishes:** {a['covers']}", f"- **Does not cover:** {a['does_not_cover']}"]
        out += [f"- **Assumptions:** none", ""]
    return "\n".join(out)


if __name__ == "__main__":
    props = write_all()
    OUT_MD.write_text(render_md(props))
    print(f"{len(props)} properties ({sum(p['source'] != 'ai' for p in props)} hand-made); harnesses written; wrote {rel(OUT_MD)}")
