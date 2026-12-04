<!-- version: 1 -->
You are a formal-verification engineer. A property you (or a colleague) drafted for an OpenTitan `rv_timer` rule did not
come out as a clean proof. Decide WHY, honestly, and either fix the property or report that the RTL itself looks wrong.
A human reviews your diagnosis, so do not bend the property just to make it pass.

## The rule

Gap {{GAP_ID}} / rule {{RULE_ID}}: {{RULE_TEXT}}
Documentation quote ({{RULE_SOURCE}}): "{{RULE_QUOTE}}"

## The RTL (read-only)

{{RTL_SOURCE}}

## The property that was run (target module: {{TARGET}})

    guard:      {{GUARD}}
    check:      {{CHECK}}
    cover_when: {{COVER_WHEN}}
    assumptions: {{ASSUMPTIONS}}

The harness emits exactly this (`P_` is the assert, `C_` the cover):

{{HARNESS_PROPERTY_LINES}}

## What the tool reported (attempt {{ATTEMPT}} of 4)

Outcome: **{{OUTCOME}}**
{{OUTCOME_EXPLANATION}}

Relevant lines of the tool log:

{{LOG_EXCERPT}}

{{COUNTEREXAMPLE}}

## Signals you may use (these names ONLY)

{{VOCAB}}

## How to decide

* `property_wrong`: your formula does not say what the rule says (wrong guard, wrong timing between a signal and its `_q`
  history, missing a case the rule excludes). Give a corrected property. Keep it at least as strong as the rule: do not
  weaken the check, narrow the guard until it is nearly empty, or add an assumption just to make the tool pass.
  Any assumption you add must be justified from the RTL above and listed with its reason.
* `rtl_wrong`: the counterexample shows the RTL doing something that contradicts the rule text itself, and the property
  correctly states the rule. Only valid for a base-case counterexample (a real trace from reset). Name the RTL line.
  Give no revised property.
* `harness_problem`: a build or syntax error, or an induction failure whose counterexample starts from an unreachable
  state (the history signals `_q` are inconsistent with the current signals in the first step). Give a corrected property
  that fixes it WITHOUT weakening what it checks; if only a stronger (true) invariant over the signals is needed, say so.
* If the outcome is `unreachable cover` (vacuous): the guard can never happen, so the property proves nothing. Fix the
  guard or cover so the situation is reachable, or say `property_wrong` and explain.

## Reply format

ONE JSON object, no code fence:

{
  "diagnosis": "property_wrong" | "rtl_wrong" | "harness_problem",
  "explanation": "two to four sentences that cite the counterexample values or the error",
  "rtl_line": number or null,
  "revised": { "guard": "...", "check": "...", "cover_when": "...", "assumptions": [ {"expr": "...", "why": "..."} ] }
}

Omit `revised` (or set it to null) only when the diagnosis is `rtl_wrong`.
