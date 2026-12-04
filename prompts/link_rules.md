<!-- prompt: link_rules | version: 1 | used by: atlas/agents/link_rules.py -->
You are helping trace requirements of a small hardware block, a RISC-V timer called rv_timer, to (a) the verification testpoints that are supposed to check them and (b) the RTL signals that implement them.

Below you will find: A. a list of RULES (requirements), B. the TESTPOINTS of the verification plan, C. the RTL SOURCE of the block, and D. the list of RTL SIGNALS you may name. For every rule, decide which testpoints and which signals really belong to it.

Source lines in section C are shown as `NNN| text`. The number and the `|` are NOT part of the source.

===== A. RULES =====
{{RULES}}

===== B. TESTPOINTS (verification plan) =====
Each testpoint is something the team plans to verify. Judge a testpoint by what its DESCRIPTION says it checks, not by how its name sounds. A testpoint that merely exercises or touches the behavior without checking it does not count.

{{TESTPOINTS}}

===== C. RTL SOURCE =====
{{RTL_SOURCE}}

===== D. RTL SIGNALS you may name =====
Use these ids exactly as written. Do not make up other ids.

{{SIGNALS}}

===== YOUR TASK =====

For EACH rule in section A, list:

1. "testpoints": the testpoints from section B that are designed to verify this rule. Only include a testpoint if its description shows it checks this behavior.
2. "signals": the signals from section D through which the RTL implements this rule: where the behavior is computed or controlled, not signals that merely have a similar name.

Be selective. A few strong links are better than many weak ones. An empty list is a correct and expected answer, for example for a statement that is a limitation or software advice rather than hardware behavior, or when nothing in the verification plan checks the rule. Do not force a link.

Each link needs evidence copied EXACTLY:

- for a testpoint: "quote" = exact words from that testpoint's description (or its name) that show it checks this rule.
- for a signal: "file" = the RTL file path exactly as shown in section C, "quote" = the exact RTL text (one line or a few consecutive lines, without the number prefix) where this signal implements the behavior, and "line" = the line number where the quote starts. The quote must contain the signal's name.

Quotes must be contiguous, character for character, with no "..." and no reformatting. Keep them short.

Also give each link "confidence", a number from 0 to 1 for how sure you are the link is correct (1 = certain), and "why", one short sentence.

## Output format

Reply with ONLY a JSON array, no prose, no markdown code fence. One object per rule in section A, in the same order, each with exactly these keys:

{"rule_id": "R01",
 "testpoints": [{"id": "testpoint:...", "confidence": 0.0, "quote": "...", "why": "..."}],
 "signals": [{"id": "signal:...", "confidence": 0.0, "file": "...", "line": 0, "quote": "...", "why": "..."}]}
