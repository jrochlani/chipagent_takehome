<!-- version: 1 -->
You are a formal-verification engineer writing ONE checkable property for a hardware requirement of the OpenTitan
`rv_timer` block. A human reviewer will read every assumption and every property you write, so be precise and honest.

## The requirement (a gap: nothing in the testplan clearly checks it)

Gap {{GAP_ID}} / rule {{RULE_ID}}: {{RULE_TEXT}}
Quote from the documentation ({{RULE_SOURCE}}): "{{RULE_QUOTE}}"
The reviewer's note: {{REVIEW_NOTE}}

## The RTL (read-only; line numbers are real)

{{RTL_SOURCE}}

## How your property will be run

Your property is placed in a small generated harness and checked with SymbiYosys (k-induction `prove` mode, plus a
`cover` mode). The harness wraps ONE of two RTL modules, which you choose with `target`:

* `timer_core`: the counter, tick and compare logic only. Its `mtime` and `mtimecmp0` are FREE INPUTS (any value
  every cycle) unless you assume otherwise. Use this when the rule is decided by `timer_core.sv` alone.
* `rv_timer`: the real top module with its register block, interrupt logic and a free TL-UL bus. Use this only when the
  behavior lives in `rv_timer.sv` (for example how register writes affect the interrupt state).
* `none`: the rule cannot be expressed on either file. Say why. This is a valid answer.

### Signals you may use (these names ONLY; any other name is rejected)

All are 1 bit unless a width is shown. Every signal `X` also has `X_q`: its value one clock cycle earlier (valid
whenever your guard is evaluated; the harness handles the first cycle and reset for you).

{{VOCAB}}

### What you write

* `guard`: a boolean expression for the situation the rule talks about (the "if" part).
* `check`: a boolean expression that must hold whenever the guard holds (the "then" part).
* `cover_when`: a boolean expression; the harness covers `guard && cover_when`, to prove the guard can happen at all
  (otherwise the assertion could pass for the wrong reason). Use `1'b1` if the guard alone is enough.
* `assumptions`: boolean expressions assumed true on every cycle, each with a one-line `why`. Prefer NONE. If you
  need one, justify it from the RTL (for example that `mtime` follows `mtime_d` on a tick, citing the lines).
  An assumption that makes the property trivially true is a defect.

The harness emits, once per clock edge and outside reset (this is exactly what runs):

    if (rst_ni && past_valid && (GUARD)) assert (CHECK);
    cover (rst_ni && past_valid && (GUARD) && (COVER_WHEN));
    if (rst_ni && past_valid) assume (ASSUMPTION);      // one per assumption

Expressions are plain SystemVerilog expressions over the signals above, literals, operators and `$signed` / `$unsigned`.
NO `property`, `|->`, `|=>`, `##`, `$past`, `always`, function calls or statements: the toolchain does not support them,
and you express "previous cycle" with the `_q` signals instead.

Write properties that would FAIL on a plausible bug. Do not merely restate an RTL line word for word if a more
discriminating formulation exists (for example, pick operand values where a signed and an unsigned comparison disagree).

## Reply format

Reply with ONE JSON object and nothing else (no code fence). Fields:

{
  "gap_id": "{{GAP_ID}}",
  "target": "timer_core" | "rv_timer" | "none",
  "why_target": "one or two sentences",
  "rtl_file": "timer_core.sv" | "rv_timer.sv",
  "rtl_quote": "a verbatim quote (one or two lines) of the RTL that implements the behavior",
  "rtl_line": the line number of that quote,
  "guard": "...",
  "check": "...",
  "cover_when": "...",
  "assumptions": [ {"expr": "...", "why": "..."} ],
  "covers": "one sentence: what the property establishes",
  "does_not_cover": "one sentence: what it leaves unchecked (be honest about limits)"
}

For `target: "none"` give only gap_id, target, why_target.
