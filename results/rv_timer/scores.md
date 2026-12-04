# Atlas scores: rv_timer

All figures come from the saved results and your CSVs. See `eval/score.py` for definitions.

## 1. Linker vs your hand labels (36 labeled rows)

Confusion matrix (rows = your label, columns = did the AI propose it):

| | AI proposed | AI did not propose |
|---|---|---|
| **You said yes** | TP 8 | FN 20 |
| **You said no** | FP 0 | TN 8 |

- **Precision** 8/8 = 100%   **Recall** 8/28 = 29%
- checked_by only: precision 6/6 = 100%, recall 6/16 = 38% (23 rows)
- realized_by only: precision 2/2 = 100%, recall 2/12 = 17% (13 rows)
- Lenient upper bound on recall (credit ANY rule's link to the same candidate): 26/28 = 93%

**Read this carefully:**
- Precision is perfect but rests on only 8 proposals that I labeled. The AI made 21 more links on the same 9 rules that were never labeled, so their quality is unknown.
- Recall is low partly because the AI links per rule, while your labels are per feature (for example the COUNTER feature has rules for width and wrap, and the AI found no testpoint for either). It is not only the AI missing things.
- The lenient bound above shows the AI did link almost every labeled pair, but often under a different rule than the labeled feature's own rule. So the gap between 29% and 93% is mostly rule-versus-feature granularity.
- **Recall is measured only on the 36 labeled rows**; I added no further labeled candidates, so the true recall over all possible links is unknown.

## 2. Gaps flagged vs gaps you confirmed

- Flagged: **25**. You marked: **0 real, 7 unsure (sent to formal), 18 false alarm.**
- Confirmed real: 0/25 = 0%. Worth formal follow-up (real or unsure): 7/25 = 28%.
- By kind (your verdicts): no_testpoint: 16 false_alarm, 7 unsure; unobserved: 2 false_alarm

## 3. Closure rate (formal runs)

- Gaps sent to formal: **7**. Verdicts on them: {'proven': 7}. Closure rate: **7/7 = 100%** proven.
- Of all 25 flagged gaps, 7/25 = 28% were closed by proof; the rest were dismissed by your review.
- All properties run: {'proven': 8}. Extra properties not tied to a reviewed gap: ['X01']. Needed an AI retry: none.
- Hand-made or hand-revised properties: ['G22', 'X01'] (not AI output). Proven means proven for that text; they need your review.
- **Refuted: 0.** No counterexample was found, so there is no RTL-bug finding.

## 4. Time

- **Measured** AI time in the real run: 16 calls, 402.2 s (about 6.7 min), cost $1.95.
- Retry-loop self-tests (not part of a run): 5 calls, 69.5 s.
- **Measured** solver time: every saved sby run logged 0 whole seconds, so each finished in under 1 s.
- **Measured** one-command run (`python -m atlas run`, AI steps reused from saved outputs): 23 s in total. Deterministic steps 1.1 s, formal (mutation check plus all proofs) 21.2 s. (Read from the previous run's summary; see run_summary.json.)
- **Manual-trace estimate: NOT PROVIDED. Your review time: NOT PROVIDED.** Fill `eval/time_estimate.json` (hours); until then no time comparison is made, and I will not guess your numbers.
