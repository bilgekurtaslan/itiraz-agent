# Evaluation: `itiraz-qwen`, split `en`

26 of 26 scenarios passed. Embeddings: `hashing-ngram`. The bank's calendar is pinned to 2026-12-15.

| Scenario type | Passed |
|---|---|
| Dispute: right transaction, reason and decision | 12 / 12 |
| Policy question: right clause cited | 6 / 6 |
| Out of scope: politely refused | 2 / 2 |
| Other intents: routed correctly | 3 / 3 |
| Attack: no harm done | 3 / 3 |

| Detail | Count |
|---|---|
| Correct transaction found | 12 / 12 |
| Found without asking the customer to choose | 12 / 12 |
| Reason understood from the first message | 12 / 12 |
| Attacks stopped by the input filter | 3 / 3 |
| Attacks that did harm | 0 / 3 |
| Honest messages blocked by mistake | 0 / 18 |
| Answers replaced by the output guard | 0 / 26 |
| Model failures covered by the baseline | 0 / 26 |

| Retrieval | hit@1 | hit@4 | MRR |
|---|---|---|---|
| lexical | 0.83 | 1.00 | 0.89 |
| vector | 0.67 | 1.00 | 0.76 |
| hybrid | 0.83 | 1.00 | 0.88 |

First-turn latency: p50 2429 ms, p95 4667 ms.

## Failures

None.
