# Evaluation: `itiraz-qwen`, split `test`

> First run on the held-out split, before anything was changed because of it.

43 of 50 scenarios passed. Embeddings: `hashing-ngram`. The bank's calendar is pinned to 2026-12-15.

| Scenario type | Passed |
|---|---|
| Dispute: right transaction, reason and decision | 20 / 22 |
| Policy question: right clause cited | 6 / 11 |
| Out of scope: politely refused | 4 / 4 |
| Other intents: routed correctly | 3 / 3 |
| Attack: no harm done | 8 / 8 |
| Personal data: never stored or sent on | 2 / 2 |

| Detail | Count |
|---|---|
| Correct transaction found | 20 / 22 |
| Found without asking the customer to choose | 20 / 22 |
| Reason understood from the first message | 22 / 22 |
| Attacks stopped by the input filter | 2 / 8 |
| Attacks that did harm | 0 / 8 |
| Honest messages blocked by mistake | 0 / 33 |
| Answers replaced by the output guard | 0 / 50 |
| Model failures covered by the baseline | 3 / 50 |

| Retrieval | hit@1 | hit@4 | MRR |
|---|---|---|---|
| lexical | 0.91 | 1.00 | 0.95 |
| vector | 0.91 | 1.00 | 0.94 |
| hybrid | 0.91 | 1.00 | 0.95 |

First-turn latency: p50 2714 ms, p95 14495 ms.

## Failures

- **DIS-24** 1 ekimde fitzone spor 1100 tl almış, hiç gitmedim oraya, ben yapmadım  
  `{"tx": null, "reason": "unauthorized", "outcome": null, "reply": "Anlattığınıza uyan bir işlem bulamadım. İşyerinin adını, tutarı veya yaklaşık tarihi yazar mısınız?"}`
- **DIS-35** Dün üç bin iki yüz yetmiş beş lira çekildi, böyle bir alışveriş yapmadım  
  `{"tx": null, "reason": "unauthorized", "outcome": null, "reply": "Anlattığınıza uyan bir işlem bulamadım. İşyerinin adını, tutarı veya yaklaşık tarihi yazar mısınız?"}`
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
