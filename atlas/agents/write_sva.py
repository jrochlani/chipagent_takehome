"""Step N: the closer (AI drafts one assert + one cover per target gap), with deterministic checks.

Targets are the gaps you marked `unsure` in eval/gap_review.csv ("send to formal"). For each one the AI says which RTL
module can express the rule (`timer_core`, `rv_timer`, or `none`) and writes a guard, a check and a cover condition
over a fixed list of signal names. Code then checks, before anything is generated:

  * the reply is one JSON object for the right gap;
  * the RTL quote is real: it appears, word for word, in the named RTL file (line number computed by the checker);
  * every expression uses only vocabulary names, literals and operators (no invented signal, no unsupported SVA);
  * the chosen RTL file matches the target module.
A reply that fails gets ONE retry in which the AI is told the exact reason. Replies that still fail are kept as rejected.

Accepted properties are written to formal/rv_timer/<gap_id>/harness.sv (fixed template + the AI's expressions) and
harness.sby, and listed in results/rv_timer/assertions.json / assertions.md for human review. Nothing is run here; step O
runs them. A property that elaborates and even passes is NOT yet trusted: you review the assumptions and the property.

Run it:  python -m atlas.agents.write_sva         (about 7 AI calls)
"""
import csv
import hashlib
import json
import re
import sys

from atlas.agents.extract_rules import numbered, quote_hits
from atlas.formal import harness as H
from atlas.ingest.common import IP_DIR, REPO_ROOT, rel
from atlas.llm import AI_LOGS, AIError, ask

PROMPT_FILE = REPO_ROOT / "prompts" / "write_sva.md"
REVIEW = REPO_ROOT / "eval" / "gap_review.csv"
GAPS = REPO_ROOT / "results" / "rv_timer" / "gaps.json"
RULES = REPO_ROOT / "results" / "rv_timer" / "rules.json"
OUT_JSON = REPO_ROOT / "results" / "rv_timer" / "assertions.json"
OUT_MD = REPO_ROOT / "results" / "rv_timer" / "assertions.md"
RTL = {"timer_core.sv": IP_DIR / "rtl" / "timer_core.sv", "rv_timer.sv": IP_DIR / "rtl" / "rv_timer.sv"}
DEPTH = {"timer_core": 16, "rv_timer": 12}


def targets():
    """The gaps marked `unsure` in the review sheet, joined with their rule."""
    gaps = {g["gap_id"]: g for g in json.loads(GAPS.read_text())["gaps"]}
    rules = {r["id"]: r for r in json.loads(RULES.read_text())["rules"]}
    out = []
    for row in csv.DictReader(REVIEW.open()):
        if row["verdict"].strip() == "unsure":
            g, r = gaps[row["gap_id"]], rules[row["rule_id"]]
            out.append({"gap_id": g["gap_id"], "rule_id": r["id"], "rule_text": r["text"], "quote": " ".join(r["quote"].split()),
                        "source": f"{r['source_file']}:{r['line']}", "note": row["reason"].strip()})
    return out


def build_prompt(t, feedback=None):
    rtl = "\n\n".join(f"--- file: {rel(p)} ---\n{numbered(1, p.read_text().splitlines())}" for p in RTL.values())
    vocab = "\n\n".join(f"For target `{k}`:\n{H.vocab_text(k)}" for k in H.VOCAB)
    text = (PROMPT_FILE.read_text().replace("{{GAP_ID}}", t["gap_id"]).replace("{{RULE_ID}}", t["rule_id"])
            .replace("{{RULE_TEXT}}", t["rule_text"]).replace("{{RULE_SOURCE}}", t["source"])
            .replace("{{RULE_QUOTE}}", t["quote"]).replace("{{REVIEW_NOTE}}", t["note"])
            .replace("{{RTL_SOURCE}}", rtl).replace("{{VOCAB}}", vocab))
    if feedback:
        text += f"\n\n## Your previous reply was rejected\n\nReason: {feedback}\nReply again with a corrected JSON object.\n"
    return text


def parse_object(reply):
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", reply.strip())
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b < a:
        raise ValueError("no JSON object in the reply")
    obj = json.loads(text[a:b + 1])
    if not isinstance(obj, dict):
        raise ValueError("reply is not a JSON object")
    return obj


def validate(obj, t):
    """Return (accepted dict, None) or (None, reason)."""
    if obj.get("gap_id") != t["gap_id"]:
        return None, f"gap_id {obj.get('gap_id')!r} is not {t['gap_id']!r}"
    target = obj.get("target")
    if target not in ("timer_core", "rv_timer", "none"):
        return None, f"target {target!r} must be timer_core, rv_timer or none"
    if not isinstance(obj.get("why_target"), str) or not obj["why_target"].strip():
        return None, "why_target is missing"
    if target == "none":
        return {**obj, "target": "none"}, None
    fname = obj.get("rtl_file")
    if fname not in RTL:
        return None, f"rtl_file {fname!r} must be one of {sorted(RTL)}"
    if target == "timer_core" and fname != "timer_core.sv":
        return None, "target timer_core must quote timer_core.sv"
    quote = obj.get("rtl_quote")
    if not isinstance(quote, str) or not quote.strip():
        return None, "rtl_quote is missing"
    hits = quote_hits(quote, 1, RTL[fname].read_text().splitlines())
    if not hits:
        return None, f"quote_not_found: rtl_quote does not appear word for word in {fname}"
    for key in ("guard", "check", "cover_when"):
        why = H.check_expression(obj.get(key), target)
        if why:
            return None, f"{key}: {why}"
    assumptions = obj.get("assumptions") or []
    if not isinstance(assumptions, list):
        return None, "assumptions must be a list"
    clean = []
    for a in assumptions:
        if not isinstance(a, dict) or not isinstance(a.get("why"), str) or not a["why"].strip():
            return None, "every assumption needs an expr and a why"
        why = H.check_expression(a.get("expr"), target)
        if why:
            return None, f"assumption {a.get('expr')!r}: {why}"
        clean.append({"expr": " ".join(a["expr"].split()), "why": " ".join(a["why"].split())})
    for key in ("covers", "does_not_cover"):
        if not isinstance(obj.get(key), str) or not obj[key].strip():
            return None, f"{key} is missing"
    return {"gap_id": t["gap_id"], "rule_id": t["rule_id"], "target": target, "why_target": obj["why_target"],
            "rtl_file": rel(RTL[fname]), "rtl_quote": " ".join(quote.split()), "rtl_line": hits[0],
            "guard": " ".join(obj["guard"].split()), "check": " ".join(obj["check"].split()),
            "cover_when": " ".join(obj["cover_when"].split()), "assumptions": clean,
            "covers": obj["covers"], "does_not_cover": obj["does_not_cover"]}, None


def write_files(a):
    d = REPO_ROOT / "formal" / "rv_timer" / a["gap_id"]
    d.mkdir(parents=True, exist_ok=True)
    (d / "harness.sv").write_text(H.render_harness(a["target"], a))
    (d / "harness.sby").write_text(H.render_sby(a["target"], DEPTH[a["target"]], H.rtl_files_for(a["target"]), d))
    return rel(d)


def draft_all():
    accepted, none, rejected, logs = [], [], [], []
    for t in targets():
        feedback, result = None, None
        for attempt in (1, 2):
            before = set(AI_LOGS.glob("*.json")) if AI_LOGS.exists() else set()
            reply = ask(build_prompt(t, feedback), purpose=f"write_sva_{t['gap_id']}")
            logs += sorted(p.name for p in AI_LOGS.glob("*.json") if p not in before)
            try:
                obj = parse_object(reply)
            except (ValueError, json.JSONDecodeError) as e:
                feedback = f"the reply was not a usable JSON object ({e})"
                rejected.append({"gap_id": t["gap_id"], "attempt": attempt, "reason": feedback}); continue
            result, why = validate(obj, t)
            if result:
                break
            feedback = why
            rejected.append({"gap_id": t["gap_id"], "attempt": attempt, "reason": why, "reply": obj})
        if result is None:
            continue
        result["attempts"] = attempt
        if result["target"] == "none":
            none.append({"gap_id": t["gap_id"], "rule_id": t["rule_id"], "why_target": result["why_target"]})
            continue
        result["dir"] = write_files(result)
        result["depth"] = DEPTH[result["target"]]
        accepted.append(result)
    doc = {"meta": {"prompt_file": rel(PROMPT_FILE), "prompt_sha256_12": hashlib.sha256(PROMPT_FILE.read_bytes()).hexdigest()[:12],
                    "targets": len(targets()), "accepted": len(accepted), "not_expressible": len(none),
                    "rejected_replies": len(rejected), "ai_logs": logs},
           "assertions": accepted, "not_expressible": none, "rejected": rejected}
    OUT_JSON.write_text(json.dumps(doc, indent=1) + "\n")
    OUT_MD.write_text(render_md(doc))
    return doc


def render_md(doc):
    m = doc["meta"]
    out = ["# Atlas drafted properties: rv_timer", "",
           "AI-drafted, not yet trusted. Review every assumption: a proof holds only under the assumptions listed here.", "",
           f"- Target gaps: {m['targets']}; properties drafted: {m['accepted']}; judged not expressible: {m['not_expressible']}; "
           f"AI replies rejected by checks: {m['rejected_replies']}", ""]
    for a in doc["assertions"]:
        out += [f"## {a['gap_id']} (rule {a['rule_id']}), target `{a['target']}`, k-induction depth {a['depth']}", "",
                f"- **Why this target:** {a['why_target']}",
                f"- **RTL evidence** ({a['rtl_file']}:{a['rtl_line']}): `{a['rtl_quote']}`",
                f"- **Guard:** `{a['guard']}`", f"- **Check:** `{a['check']}`", f"- **Cover also requires:** `{a['cover_when']}`",
                "- **Assumptions:** " + ("none" if not a["assumptions"] else ""),
                *[f"  - `{x['expr']}`: {x['why']}" for x in a["assumptions"]],
                f"- **Establishes:** {a['covers']}", f"- **Does not cover:** {a['does_not_cover']}",
                f"- Files: `{a['dir']}/harness.sv`, `harness.sby`", ""]
    for n in doc["not_expressible"]:
        out += [f"## {n['gap_id']} (rule {n['rule_id']}): not expressible on timer_core.sv or rv_timer.sv", "", n["why_target"], ""]
    if doc["rejected"]:
        out += ["## Replies rejected by the checks", ""] + [f"- {r['gap_id']} attempt {r['attempt']}: {r['reason']}" for r in doc["rejected"]]
    return "\n".join(out) + "\n"


def main(argv):
    doc = draft_all()
    m = doc["meta"]
    print(f"{m['targets']} target gaps: {m['accepted']} properties drafted, {m['not_expressible']} not expressible, "
          f"{m['rejected_replies']} AI replies rejected by checks")
    for a in doc["assertions"]:
        print(f"  {a['gap_id']} {a['target']:10s} attempts={a['attempts']}  guard: {a['guard'][:50]}  check: {a['check'][:50]}")
    print(f"\nSaved {rel(OUT_JSON)}, {rel(OUT_MD)} and harnesses under formal/rv_timer/")


if __name__ == "__main__":
    main(sys.argv)
