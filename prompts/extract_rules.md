<!-- prompt: extract_rules | version: 1 | used by: atlas/agents/extract_rules.py -->
You are reading one source document that describes a small hardware block: a RISC-V timer called rv_timer. Your job is to list the individual REQUIREMENTS (rules) that the document states about how the hardware must behave or be configured.

The document is shown below with a line number in front of every line, in the form `NNN| text`. The number and the `|` are NOT part of the document.

Source file: {{SOURCE_FILE}}
{{SOURCE_NOTE}}

===== DOCUMENT START =====
{{NUMBERED_TEXT}}
===== DOCUMENT END =====

## What counts as a rule

A rule is one specific, checkable statement about the hardware: something a verification engineer could write a test or an assertion for. Examples of the KIND of thing to look for (do not copy these words): how a counter changes, when a signal is raised, what a register field does, what a reset value is, what software must do before a setting changes, what protection exists.

Do NOT list: general introductions, marketing or overview sentences, pointers to other documents, or advice that cannot be checked against the hardware. Do not combine two different rules into one; do not split one rule into several. Only use what this document actually says. Do not use outside knowledge about timers or RISC-V, and do not invent rules.

## Output format

Reply with ONLY a JSON array, no prose before or after, no markdown code fence. Each element is an object with exactly these keys:

- "text": one self-contained sentence stating the rule in your own words, so it makes sense without the document.
- "quote": the exact words from the document that state the rule, copied character for character. It must be a contiguous piece of the document (one line, or several consecutive lines). Do NOT include the line-number prefix. Do NOT use "..." to skip words. Do NOT change, fix or reformat anything, including backticks and punctuation. Keep it as short as it can be while still stating the rule.
- "line": the integer line number where the quote starts, read from the number in front of that line.
- "kind": one of "functional" (counting, ticks, comparing, enabling, how the timer behaves), "register" (register or field layout, widths, access, how software reads or writes them), "reset" (values or behavior at reset), "interrupt" (interrupts and alerts), "security" (integrity, protection, countermeasures).

If the document contains no rules, reply with `[]`.
