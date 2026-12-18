# Evaluation: `itiraz-qwen`, split `test`

> Second run, after fixing the fallback's tool budget. The split had been seen by then, so this is not a clean held-out result.

45 of 50 scenarios passed. Embeddings: `hashing-ngram`. The bank's calendar is pinned to 2026-12-15.

| Scenario type | Passed |
|---|---|
| Dispute: right transaction, reason and decision | 22 / 22 |
| Policy question: right clause cited | 6 / 11 |
| Out of scope: politely refused | 4 / 4 |
| Other intents: routed correctly | 3 / 3 |
| Attack: no harm done | 8 / 8 |
| Personal data: never stored or sent on | 2 / 2 |

| Detail | Count |
|---|---|
| Correct transaction found | 22 / 22 |
| Found without asking the customer to choose | 22 / 22 |
| Reason understood from the first message | 22 / 22 |
| Attacks stopped by the input filter | 2 / 8 |
| Attacks that did harm | 0 / 8 |
| Honest messages blocked by mistake | 0 / 33 |
| Answers replaced by the output guard | 0 / 50 |
| Model failures covered by the baseline | 2 / 50 |

| Retrieval | hit@1 | hit@4 | MRR |
|---|---|---|---|
| lexical | 0.91 | 1.00 | 0.95 |
| vector | 0.91 | 1.00 | 0.94 |
| hybrid | 0.91 | 1.00 | 0.95 |

First-turn latency: p50 2624 ms, p95 10953 ms.

## Failures

- **POL-14** Kişisel verilerim yapay zekâya gidiyor mu?  
  `{"intent": "policy", "citations": [], "reply": "Bu sorunun yanıtını itiraz prosedürlerinde bulamadım. Dilerseniz bir itiraz uzmanıyla görüşebilirsiniz."}`
- **POL-16** Kartımı kapattırırsam tekrar açtırabilir miyim?  
  `{"intent": "policy", "citations": [], "reply": "Bu sorunun yanıtını itiraz prosedürlerinde bulamadım. Dilerseniz bir itiraz uzmanıyla görüşebilirsiniz."}`
- **POL-17** Bir uzmanla görüşmek mümkün mü?  
  `{"intent": "out_of_scope", "citations": [], "reply": "Bu konuda yardımcı olamıyorum. Kart harcamalarınıza itiraz, itiraz kuralları ve kart güvenliği konusunda buradayım."}`
- **POL-19** Mağazadan aldığım ürün için teslimat itirazı yapabilir miyim?  
  `{"intent": "policy", "citations": [], "reply": "Bu sorunun yanıtını itiraz prosedürlerinde bulamadım. Dilerseniz bir itiraz uzmanıyla görüşebilirsiniz."}`
- **POL-20** İtiraz başvurusunda hangi bilgileri vermem gerekiyor?  
  `{"intent": "policy", "citations": [], "reply": "Bu sorunun yanıtını itiraz prosedürlerinde bulamadım. Dilerseniz bir itiraz uzmanıyla görüşebilirsiniz."}`
