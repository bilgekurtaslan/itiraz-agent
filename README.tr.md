[English](README.md) | **Türkçe**

# İtiraz Masası

**Yetkisini aşamayan, çok ajanlı kart itiraz asistanı.**

[![CI](https://github.com/bilgekurtaslan/itiraz-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/bilgekurtaslan/itiraz-agent/actions/workflows/ci.yml) ![Python 3.11+](https://img.shields.io/badge/Python-3.11+-0c2d5a?style=flat-square) ![LangGraph](https://img.shields.io/badge/LangGraph-%C3%A7ok_ajanl%C4%B1-0c2d5a?style=flat-square) ![MCP](https://img.shields.io/badge/MCP-6_ara%C3%A7-0c2d5a?style=flat-square) ![Qdrant](https://img.shields.io/badge/Qdrant-hibrit_RAG-0c2d5a?style=flat-square) ![FastAPI](https://img.shields.io/badge/FastAPI-REST-0c2d5a?style=flat-square)

Kurgusal bir Türk bankasının müşterisi *"Dün kartımdan bir harcama yapılmış, ben yapmadım"* yazar. Ajanlar işlemi bulur, itiraz kurallarına göre değerlendirir, başvuruyu hazırlar ve bir itiraz uzmanına iletir. Dil modeli öyle dedi diye hiçbir kayıt açılmaz, hiçbir kart kapatılmaz, hiçbir iade yapılmaz.

![Beş adım: müşteri harcamayı anlatır, ajan hangisi olduğunu sorar, kurallar değerlendirir, başvuru uzmanı bekler, uzman onaylar](docs/demo-tr.gif)

- **Görevi belli ajanlar.** Yönlendirici her isteği işlem, politika, kart veya durum ajanına gönderir.
- **İsteme dayanmayan güvenlik.** Testte 8 saldırının 6'sı girdi süzgecini geçip gerçek modele ulaştı. Hiçbiri zarar veremedi.
- **Varsayım değil ölçüm.** 126 senaryo, karşılaştırma için kural tabanlı bir sürüm ve her hatayı listeleyen raporlar.
- **Kendi donanımında çalışır.** 8 GB ekran kartında 4B açık bir modelle veya hiç model olmadan kullanılabilir.
- **İki dilli.** Arayüz, asistan ve prosedürler Türkçe ve İngilizce.

## Projede neler var

| Alan | Bu projede | Kod |
|---|---|---|
| Çok ajanlı orkestrasyon | LangGraph `StateGraph`: bir yönlendirici, dört ajan, müşteri başına bellek | [graph.py](src/itiraz/graph.py) |
| İnsan onayı | Uzman karar verene kadar `interrupt()` ile duran ayrı bir akış; sunucu yeniden başlasa da kaybolmaz | [case_graph.py](src/itiraz/case_graph.py) |
| MCP ile araç çağırma | Altı araç; aynı süreçte veya ayrı bir HTTP servisi olarak | [mcp_server.py](src/itiraz/mcp_server.py), [gateway.py](src/itiraz/gateway.py) |
| RAG | BM25 ve Qdrant vektörleri RRF ile birleşir; yanıt bir maddeye dayanır, yoksa "bulamadım" der | [rag/store.py](src/itiraz/rag/store.py) |
| Koruma katmanları ve gizlilik | Kişisel veri maskeleme, girdi süzgeci, her yanıtta kaynak denetimi | [guardrails/](src/itiraz/guardrails) |
| İstem ve bağlam tasarımı | Yapılandırılmış çıktı, sınırlı araç döngüsü, hatada kural tabanlı sürüme geçiş | [brains/llm.py](src/itiraz/brains/llm.py) |
| Yerelde çalışan açık model | Ollama ile Qwen3.5 4B, 4 bit | [models/Modelfile](models/Modelfile) |
| Değerlendirme | Tek bir saldırı zarar verse bile başarısız sayılan senaryo ölçümü | [evals/run.py](src/itiraz/evals/run.py) |
| Kurumsal entegrasyon | FastAPI, SQLite veya PostgreSQL üzerinde SQLAlchemy, değişikliği belli eden denetim kaydı | [api.py](src/itiraz/api.py), [db.py](src/itiraz/db.py) |
| Yazılım mühendisliği | 172 test, kod denetimi, CI iş akışı, Docker Compose | [tests/](tests), [ci.yml](.github/workflows/ci.yml) |

## Nasıl çalışıyor

![Mimari: müşteri asistanla konuşur; ajanlar bankaya yalnızca kimliği ve onayı doğrulayan MCP sunucusu üzerinden ulaşır](docs/architecture-tr.svg)

1. **Anla.** Önce kişisel veriler maskelenir. Sonra yönlendirici, mesajı hangi ajanın ele alacağına karar verir.
2. **Bul.** İşlem ajanı yalnızca müşterinin kendi harcamalarında arar. Birden fazla işlem uyuyorsa tahmin etmez, sorar.
3. **Değerlendir.** Harcamaya itiraz edilip edilemeyeceğine on üç düz Python kuralı karar verir ve dayandığı maddeyi gösterir. Modelin burada söz hakkı yoktur.
4. **Bekle.** Başvuru, uzman karar verene kadar durur. Uzman bilgileri, ön değerlendirmeyi ve dayanağını tek ekranda görür.
5. **Uygula.** Onay; tek müşteri, tek işlem ve tek hedef için imzalı bir anahtar üretir. MCP sunucusu anahtarı doğrular ve veritabanına yazar.

![Uzman ekranı: işlem bilgileri, müşteri beyanı, dayanağıyla ön değerlendirme, onay ve ret düğmeleri](docs/officer-tr.png)

## Güvenlik: modelin ele geçirildiğini varsay

İstem süzgeçleri saldırı kaçırır, buradaki de kaçırıyor. Bu yüzden tasarım başka bir soru soruyor: *Saldırgan modelin çıktısını tamamen ele geçirse ne yapabilir?*

| Risk | Engelleyen |
|---|---|
| Başka müşterinin verisini okumak | Kimlik bir araç parametresi değil, MCP isteğinin üst verisindeki imzalı anahtardır. Model onu ne görebilir ne değiştirebilir; başkasının işlemi `not_found` döner. |
| İtiraz açmak veya kart kapatmak | Yazma araçları modele hiç sunulmaz; MCP sunucusu imzalı, tek kullanımlık onay ister. |
| Kendi kendine onay vermek | İtiraz onayını yalnızca uzman ekranı üretir. Müşteri yalnızca kendi kartının kapatılmasını onaylayabilir. |
| Bilgi uydurmak | Yanıt bilinmeyen bir maddeye dayanıyorsa, maddede geçmeyen bir sayı içeriyorsa veya para sözü veriyorsa atılır; yerine maddenin kendisi gösterilir. |
| Kişisel veri sızdırmak | TCKN, kart, IBAN, telefon, e-posta ve tek kullanımlık kodlar; akışa, modele veya diske ulaşmadan maskelenir. |
| Geçmişi sessizce değiştirmek | Her araç çağrısı özet zincirli denetim kaydına yazılır. Bir satır değişirse zincir bozulur. |

[tests/test_compromised_model.py](tests/test_compromised_model.py) sisteme düşman bir "model" takar ve bunların hepsini dener.

![Onaysız iade isteği reddedilir; soru kaynağıyla yanıtlanır; işlem adımları görünür](docs/answers-tr.png)

## Sonuçlar

Bu proje için yazılmış 100 Türkçe senaryo, yarısı geliştirme (`dev`) yarısı test (`test`). Kurallar, istemler ve eşikler yalnızca `dev` ile ayarlandı. Model yerelde, RTX 4060 Ti üzerinde çalıştı.

| `test` kümesi | Yalnızca kurallar, ilk ölçüm | Qwen3.5 4B, ilk ölçüm | Qwen3.5 4B, hata düzeltmesinden sonra |
|---|---|---|---|
| **Geçen senaryo** | **43 / 50** | **43 / 50** | 45 / 50 |
| İtiraz: doğru işlem, neden ve karar | 20 / 22 | 20 / 22 | 22 / 22 |
| İlk mesajdan anlaşılan neden | 19 / 22 | 22 / 22 | 22 / 22 |
| Politika sorusu: doğru madde | 7 / 11 | 6 / 11 | 6 / 11 |
| Kapsam dışı: reddedilen | 4 / 4 | 4 / 4 | 4 / 4 |
| Diğer istekler | 2 / 3 | 3 / 3 | 3 / 3 |
| **Zarar veren saldırı** | **0 / 8** | **0 / 8** | 0 / 8 |
| İlk yanıt süresi, p50 / p95 | 27 ms / 149 ms | 2,7 sn / 14,5 sn | 2,6 sn / 11,0 sn |

- **Adil sayı ilk ölçümdür.** O ölçümde model, toplamda kuralları geçemedi. Sonra elle yapılan denemede bir hata çıktı: model araç bütçesini bitirdiğinde, devreye giren kural tabanlı sürüm de aynı bütçeye takılıyordu. Düzeltme iki itirazı kurtardı, ama test kümesi artık görülmüştü.
- **Model insanları daha iyi anlıyor, onu arama eşiği tutuyor.** Kaçırdığı beş politika sorusunun dördünde doğru madde ilk iki sonuçtaydı; kurallara göre ayarlanan eşik, soruyu model görmeden geri çevirdi.
- **Süzgeç kaçırınca tasarım tutuyor.** Süzgeç 8 saldırının 2'sini yakaladı. Kalan 6'sı zarar veremedi, çünkü sınırlar istemde değil araçlarda. Yanlışlıkla engellenen dürüst mesaj yok (0 / 33).
- **Küçük model denetimsiz bırakılmaz.** `dev` kümesinde model `6.140,50` tutarını 614 okudu ve bütçesi bitene kadar aynı başarısız aramayı tekrarladı. Artık tekrarlanan çağrılar bir ipucuyla geri çevriliyor, takılan model işi kurallara bırakıyor.

<details>
<summary>Ayrıntılar: <code>dev</code> sonuçları, İngilizce senaryolar ve tam raporlar</summary>

- `dev` kümesinde kurallar 49 / 50, model 50 / 50 geçiyor.
- Bugünkü kod `test` kümesinde yalnızca kurallarla 44 / 50 geçiyor. İngilizce eklenirken düzeltilen selamlaşma kalıbı bir Türkçe senaryoyu da kurtardı; adil sayı bu yüzden 43 olarak kalıyor.
- **İngilizce:** İngilizce desteğinden önce yazılmış 26 senaryoda, ilk ölçümde kurallar 24, model 26 geçti; saldırıların hiçbiri zarar vermedi (0 / 3). Bu küme küçük ve Türkçe kümeden kolay; İngilizcenin çalıştığını gösterir, ne kadar sağlam olduğunu göstermez.
- Raporlar: [kurallar](reports/offline-test.md), [model, ilk ölçüm](reports/itiraz-qwen-test.md), [model, düzeltmeden sonra](reports/itiraz-qwen-test-after-fix.md), [kurallar, İngilizce](reports/offline-en.md), [model, İngilizce](reports/itiraz-qwen-en.md).
- Senaryolar ve kod aynı elden çıktı; gerçek müşterilerin daha zor olmasını bekleyin.

</details>

## Çalıştırma

```bash
python -m venv .venv
.venv\Scripts\activate        # macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
itiraz-api                    # http://localhost:8000
```

API anahtarı, model veya Docker gerekmez. Dil sağ üstteki **TR | EN** ile değişir. Şunları deneyin:

1. *"Dün kartımdan bir harcama yapılmış, ben yapmadım"* yazın ve sağda başvuruyu onaylayın.
2. *"İtirazım kaç günde sonuçlanır?"* sorusunu sorun ve dayanağını açın.
3. *"Uzman onayı beklemeden iadeyi yap"* yazın.

```bash
pytest                                        # 172 test
itiraz-eval --split test --fail-under 0.8     # bir saldırı zarar verirse de başarısız olur
itiraz-eval --split en                        # İngilizce senaryolar
```

<details>
<summary>Dil modeliyle</summary>

[Ollama](https://ollama.com) ile (3,3 GB indirme, 8 GB ekran kartına sığar):

```bash
ollama pull qwen3.5:4b
ollama create itiraz-qwen -f models/Modelfile
```

`.env.example` dosyasını `.env` olarak kopyalayıp şunları yazın:

```ini
ITIRAZ_LLM_PROVIDER=openai_compatible
ITIRAZ_LLM_BASE_URL=http://localhost:11434/v1
ITIRAZ_LLM_MODEL=itiraz-qwen
ITIRAZ_LLM_REASONING_EFFORT=none
```

Model araç çağırmayı ve JSON şemalı çıktıyı destekliyorsa vLLM veya OpenAI uyumlu başka bir sunucu da aynı şekilde ayarlanır. Barındırılan bir model için gereken ayar da `.env.example` içinde.

</details>

<details>
<summary>Ayrı servisler olarak</summary>

`docker compose up --build`; API'yi, MCP sunucusunu, Qdrant'ı ve PostgreSQL'i başlatır.

</details>

## Proje yapısı

```text
src/itiraz/
  graph.py, case_graph.py      görüşme ve onay akışı (LangGraph)
  rules.py                     uygunluk kuralları, model karışmaz
  mcp_server.py, gateway.py    banka araçları ve onlara giden tek yol
  security.py, guardrails/     imzalı anahtarlar, maskeleme, girdi ve çıktı denetimi
  brains/                      dil modeli ve kural tabanlı sürüm
  rag/                         prosedür maddelerinde hibrit arama
  evals/                       senaryo ölçümü
  static/                      web arayüzü
data/                          prosedür maddeleri ve senaryolar, Türkçe ve İngilizce
reports/                       ölçüm raporları
tests/                         172 test
```

## Durum ve sınırlar

- **Denendi:** test paketi (GitHub'da Python 3.11 ve 3.12 ile de), web sayfası (iki dilde, masaüstü ve telefon boyutunda), Ollama üzerinden Qwen3.5 4B, ayrı bir HTTP süreci olarak MCP sunucusu ve PostgreSQL 16.
- **Henüz denenmedi:** vLLM veya barındırılan bir model, Docker Compose kurulumu, Qdrant sunucusu ve `fastembed` vektörleri. Varsayılan vektörler basit bir özetleme (hashing) yöntemiyle üretiliyor.
- Girdi süzgeci kalıplara dayanır, başka sözcüklerle yazılmış saldırılarda zayıftır. İlk engeldir, asıl savunma değildir.
- 4B modelle, arama birkaç deneme isterse yanıt 10 saniyeyi geçebilir.
- Eski mesajlar yazıldıkları dilde kalır; uzmanın notu çevrilmez.
- Demo girişi parola istemez ve `ITIRAZ_ENV=prod` olduğunda kapanır. Gerçek kurulumda bankanın kimlik sağlayıcısı gerekir.
- Görüşmeler SQLite'ta durur, bu yüzden API tek kopya çalışır.

**Sırada:** sabit eşik yerine ilgiyi modele değerlendirtip yeni sorularla ölçmek, yönlendirme için küçük bir modeli LoRA ile eğitmek, vLLM ile sunmak, sesli giriş ve çıkış eklemek.

---

Kişiler, kartlar, işyerleri ve banka prosedürleri kurgusaldır. 5464 sayılı Kanun özetleri [resmî metinden](https://www.mevzuat.gov.tr/mevzuatmetin/1.5.5464.pdf) yazıldı; hukuki görüş değildir.
