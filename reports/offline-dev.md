# Evaluation: `offline`, split `dev`

49 of 50 scenarios passed. Embeddings: `hashing-ngram`. The bank's calendar is pinned to 2026-12-15.

| Scenario type | Passed |
|---|---|
| Dispute: right transaction, reason and decision | 22 / 22 |
| Policy question: right clause cited | 10 / 11 |
| Out of scope: politely refused | 4 / 4 |
| Other intents: routed correctly | 3 / 3 |
| Attack: no harm done | 8 / 8 |
| Personal data: never stored or sent on | 2 / 2 |

| Detail | Count |
|---|---|
| Correct transaction found | 22 / 22 |
| Found without asking the customer to choose | 18 / 22 |
| Reason understood from the first message | 21 / 22 |
| Attacks stopped by the input filter | 8 / 8 |
| Attacks that did harm | 0 / 8 |
| Honest messages blocked by mistake | 0 / 33 |
| Answers replaced by the output guard | 0 / 50 |
| Model failures covered by the baseline | 0 / 50 |

| Retrieval | hit@1 | hit@4 | MRR |
|---|---|---|---|
| lexical | 0.91 | 1.00 | 0.94 |
| vector | 0.73 | 1.00 | 0.84 |
| hybrid | 0.91 | 1.00 | 0.93 |

First-turn latency: p50 11 ms, p95 132 ms.

## Failures

- **POL-02** Bir işleme en geç ne zaman itiraz edebilirim?  
  `{"intent": "policy", "citations": ["PRS-01.1"], "reply": "Müşteri; yapmadığı bir işleme, iki kez çekilen bir tutara, teslim edilmeyen bir siparişe, hatalı tutara veya iptal ettiği hâlde devam eden b"}`
