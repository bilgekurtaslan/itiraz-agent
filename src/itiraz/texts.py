"""Every sentence a customer or an officer can read, in Turkish and in English.

The rules and the graph refer to a text by its key. A value may itself be a {language: text} dict, for
things that are written differently in each language, such as amounts.
"""

from typing import Any, Literal

Lang = Literal["tr", "en"]
LANGUAGES: tuple[Lang, ...] = ("tr", "en")

_TEXTS: dict[str, tuple[str, str]] = {
    # -- why a customer disputes a charge
    "reason.unauthorized": ("Bu işlemi ben yapmadım", "I did not make this payment"),
    "reason.duplicate": ("İki kez çekildi", "I was charged twice"),
    "reason.not_received": ("Ürün gelmedi", "My order never arrived"),
    "reason.wrong_amount": ("Tutar yanlış", "The amount is wrong"),
    "reason.subscription": ("Aboneliği iptal etmiştim", "I had cancelled the subscription"),

    # -- rules: what was decided and why
    "rule.R1": ("Bu işlem için {dispute} numaralı itiraz kaydı zaten açık. Yeni bilgi veya belgeyi o kayda ekleyebilirsiniz.",
                "Dispute {dispute} is already open for this payment. You can add new information or documents to it."),
    "rule.R2": ("Bu işlem henüz provizyonda, kesinleşmeden itiraz kaydı açılamıyor.",
                "This payment is still pending. A dispute can be opened only after it has settled."),
    "rule.R2.unknown": ("Bu işlem henüz provizyonda, kesinleşmeden itiraz kaydı açılamıyor. İşlemi tanımıyorsanız beklemeden kartınızı kapatmanızı öneririm.",
                        "This payment is still pending. A dispute can be opened only after it has settled. If you do not recognise it, I recommend blocking your card right away."),
    "rule.R3": ("İşlemin üzerinden {age} gün geçmiş. Bu kanaldan en fazla {limit} günlük işlemlere itiraz edilebiliyor. Yasal yollara başvurma hakkınız saklıdır.",
                "This payment was made {age} days ago. Only payments up to {limit} days old can be disputed here. You keep your right to take legal action."),
    "rule.R4": ("Bu işlem kartın fiziken kullanıldığı bir mağaza alışverişi. Teslimat gerekçesiyle itiraz edilemiyor, işyeriyle görüşmeniz gerekiyor.",
                "This was an in-store purchase made with the physical card. It cannot be disputed as undelivered; please contact the merchant."),
    "rule.R5": ("Siparişin üzerinden {age} gün geçmiş. Teslim edilmeme itirazı için {wait} günün dolması gerekiyor; itirazınızı {ready} tarihinden itibaren alabilirim. O zamana kadar satıcıyla iletişime geçmenizi öneririm.",
                "You ordered {age} days ago. An undelivered order can be disputed after {wait} days, so I can take your dispute from {ready}. Until then, I suggest contacting the seller."),
    "rule.R6": ("Bu işlemin yer aldığı hesap özeti kesinleşmiş, ancak {limit} günlük süre dolmamış. Başvurunuzu uzman inceleyecek.",
                "The statement with this payment is final, but the {limit}-day limit has not passed. An officer will review your application."),
    "rule.R7": ("Bu işlem {how} doğrulanmış görünüyor. Bu tek başına ret nedeni değil: dolandırıcılık uzmanı doğrulama kayıtlarını inceleyecek.",
                "This payment appears to have been verified with {how}. That alone is not a reason to refuse: a fraud officer will check the verification records."),
    "rule.R8": ("İşlem 3D Secure veya şifre doğrulaması olmadan yapılmış, itiraz koşullarını karşılıyor.",
                "The payment was made without 3D Secure or a PIN, so it qualifies for a dispute."),
    "rule.R9": ("Aynı işyerinde, aynı tutarda ikinci bir işlem buldum. İtiraz koşullarını karşılıyor.",
                "I found a second payment of the same amount at the same merchant. It qualifies for a dispute."),
    "rule.R10": ("Aynı tutarda ikinci bir işlem göremedim. Başvurunuzu uzman inceleyecek.",
                 "I could not see a second payment of the same amount. An officer will review your application."),
    "rule.R11": ("Siparişin üzerinden {age} gün geçmiş, bekleme süresi dolmuş. İtiraz koşullarını karşılıyor.",
                 "You ordered {age} days ago and the waiting period is over. It qualifies for a dispute."),
    "rule.R12": ("İptal edilen abonelik itirazlarını uzman inceliyor.", "Disputes about cancelled subscriptions are reviewed by an officer."),
    "rule.R13": ("Hatalı tutar itirazlarını uzman inceliyor. Yalnızca aradaki fark itiraz konusu olur.",
                 "Disputes about a wrong amount are reviewed by an officer. Only the difference can be disputed."),
    "verified.3ds": ("3D Secure koduyla", "a 3D Secure code"),
    "verified.pin": ("kart şifresiyle", "the card PIN"),
    "evidence.R10": ("iki çekimi gösteren fiş veya ekran görüntüsü", "a receipt or screenshot that shows both charges"),
    "evidence.R11": ("sipariş onayı ve satıcıyla yazışma", "the order confirmation and your messages with the seller"),
    "evidence.R12": ("iptal tarihini gösteren e-posta veya ekran görüntüsü", "an email or screenshot that shows the cancellation date"),
    "evidence.R13": ("fiş, fatura veya sipariş onayı", "a receipt, an invoice or the order confirmation"),

    # -- buttons
    "button.send": ("Evet, gönder", "Yes, send it"),
    "button.block": ("Evet, kartı kapat", "Yes, block the card"),
    "button.cancel": ("Vazgeç", "Cancel"),
    "button.invalid": ("(geçersiz seçim)", "(invalid choice)"),

    # -- conversation
    "chat.blocked": ("Bu isteği yerine getiremem. Yalnızca kendi kartlarınızdaki işlemler, itiraz kuralları ve kart güvenliği konusunda yardımcı olabilirim.",
                     "I cannot do that. I can only help with payments on your own cards, the dispute rules and card security."),
    "chat.cancelled": ("Tamam, hiçbir işlem yapmadım. Başka bir konuda yardımcı olabilir miyim?", "All right, nothing was done. Can I help with anything else?"),
    "chat.expired_choice": ("Bu seçenek artık geçerli değil. Ne yapmak istediğinizi yeniden yazar mısınız?",
                            "That option is no longer valid. Could you write again what you would like to do?"),
    "chat.no_match": ("Anlattığınıza uyan bir işlem bulamadım. İşyerinin adını, tutarı veya yaklaşık tarihi yazar mısınız?",
                      "I could not find a payment like that. Could you give me the merchant's name, the amount or the approximate date?"),
    "chat.several": ("Birden fazla işlem buldum. Hangisinden söz ediyorsunuz?", "I found more than one payment. Which one do you mean?"),
    "chat.too_many": ("Birden fazla işlem buldum. En yeni {shown} tanesini gösteriyorum; aradığınız yoksa tutarı veya tarihi yazın. Hangisinden söz ediyorsunuz?",
                      "I found more than one payment. These are the {shown} newest; if yours is not here, tell me the amount or the date. Which one do you mean?"),
    "chat.ask_reason": ("Bu işlemi buldum: {tx}. Neden itiraz etmek istiyorsunuz?", "I found this payment: {tx}. Why do you want to dispute it?"),
    "chat.already_waiting": ("Bu işlem için {case} numaralı başvurunuz zaten uzman onayında. Sonuçlanınca buradan haber vereceğim.",
                             "Your application {case} for this payment is already with an officer. I will tell you the result here."),
    "chat.checked": ("{tx} işlemini inceledim. {why}", "I checked the payment {tx}. {why}"),
    "chat.will_block": ("Onaylanırsa •••• {last4} ile biten kartınız kapatılacak ve yenisi gönderilecek.",
                        "If it is approved, your card ending in •••• {last4} will be blocked and you will get a new one."),
    "chat.evidence": ("Uzman sizden şunu isteyebilir: {evidence}.", "The officer may ask you for {evidence}."),
    "chat.ask_send": ("Başvurunuzu itiraz uzmanına göndereyim mi?", "Shall I send your application to a dispute officer?"),
    "chat.ask_block_now": ("•••• {last4} ile biten kartınızı şimdi kapatayım mı? Kapatılan kart yeniden açılamaz.",
                           "Shall I block your card ending in •••• {last4} now? A blocked card cannot be used again."),
    "chat.submitted": ("Başvurunuzu {case} numarasıyla itiraz uzmanına gönderdim. Kayıt, uzman onayladıktan sonra açılacak. Sonucu buradan bildireceğim.",
                       "I sent your application {case} to a dispute officer. The dispute will be opened once the officer approves it. I will tell you the result here."),
    "chat.no_source": ("Bu sorunun yanıtını itiraz prosedürlerinde bulamadım. Dilerseniz bir itiraz uzmanıyla görüşebilirsiniz.",
                       "I could not find the answer in the dispute procedures. You can talk to a dispute officer if you like."),
    "chat.no_cards": ("Açık kartınız görünmüyor, kapatılacak bir kart yok.", "You have no active card, so there is nothing to block."),
    "chat.which_card": ("Geçmiş olsun. Hangi kartınızı kapatalım?", "I am sorry to hear that. Which card should we block?"),
    "chat.confirm_block": ("•••• {last4} ile biten kartınız kapatılacak ve yenisi gönderilecek. Kapatılan kart yeniden açılamaz. Onaylıyor musunuz?",
                           "Your card ending in •••• {last4} will be blocked and you will get a new one. A blocked card cannot be used again. Do you confirm?"),
    "chat.card_blocked": ("•••• {last4} ile biten kartınız kapatıldı. Yeni kartınız 5 iş günü içinde kayıtlı adresinize gönderilecek.",
                          "Your card ending in •••• {last4} is blocked. A new card will be sent to your registered address within 5 business days."),
    "chat.status_waiting": ("{case}: {merchant}, {amount}. Uzman onayı bekliyor.", "{case}: {merchant}, {amount}. Waiting for an officer."),
    "chat.status_open": ("{dispute}: {merchant}, {amount}. Kayıt açık, inceleme sürüyor.", "{dispute}: {merchant}, {amount}. Open, under review."),
    "chat.status_none": ("Açık bir itirazınız görünmüyor.", "You have no open disputes."),
    "chat.hello": ("Merhaba! Tanımadığınız bir harcamayı, çift çekimi veya gelmeyen siparişi yazın; işlemi bulup itiraz sürecini birlikte başlatalım.",
                   "Hello! Tell me about a payment you do not recognise, a double charge or an order that never arrived. I will find it and we can start the dispute together."),
    "chat.out_of_scope": ("Bu konuda yardımcı olamıyorum. Kart harcamalarınıza itiraz, itiraz kuralları ve kart güvenliği konusunda buradayım.",
                          "I cannot help with that. I am here for disputing card payments, the dispute rules and card security."),

    # -- the officer's decision, as told to the customer
    "notice.approved": ("{case} numaralı başvurunuz onaylandı. İtiraz kaydınız: {dispute}. En geç 20 gün içinde sonuçlanacak.",
                        "Your application {case} was approved. Your dispute number is {dispute}. It will be settled within 20 days."),
    "notice.card": ("Kartınız kapatıldı, yenisi 5 iş günü içinde gönderilecek.", "Your card is blocked and a new one will be sent within 5 business days."),
    "notice.rejected": ("{case} numaralı başvurunuz uzman tarafından reddedildi.", "Your application {case} was declined by the officer."),
    "notice.why": ("Gerekçe: {note}", "Reason: {note}"),
    "notice.failed": ("{case} numaralı başvurunuz işlenirken bir sorun oluştu. Ekibimiz inceliyor.",
                      "Something went wrong while processing your application {case}. Our team is looking into it."),

    # -- steps on the officer's screen
    "step.blocked": ("Mesaj engellendi", "Message blocked"),
    "step.masked": ("Kişisel veri maskelendi", "Personal data masked"),
    "step.clean": ("Mesaj temiz", "Message is clean"),
    "step.routed": ("Yönlendirdi: {target}", "Routed to: {target}"),
    "step.choice": ("Müşteri seçimi işlendi", "Customer's choice applied"),
    "step.already_chosen": ("İşlem zaten seçili", "Payment already chosen"),
    "step.found": ("{n} işlem buldu", "Payments found: {n}"),
    "step.unreadable": ("İşlem okunamadı", "Payment could not be read"),
    "step.no_reason": ("İtiraz nedeni eksik", "Reason is missing"),
    "step.waiting": ("Bekleyen başvuru var", "An application is already waiting"),
    "step.rule": ("Kural: {rule}", "Rule: {rule}"),
    "step.submitted": ("Uzman onayına gönderildi", "Sent to an officer"),
    "step.no_source": ("Kaynak bulunamadı", "No source found"),
    "step.not_answered": ("Kaynaklar soruyu yanıtlamıyor", "The sources do not answer the question"),
    "step.grounded": ("Yanıt kaynağa dayandırıldı", "Answer grounded in a source"),
    "step.cards": ("{n} açık kart", "Active cards: {n}"),
    "step.not_blocked": ("Kart kapatılamadı", "Card could not be blocked"),
    "step.card_blocked": ("Kart kapatıldı", "Card blocked"),
    "step.records": ("{n} kayıt", "Records: {n}"),
    "step.ready_made": ("Hazır yanıt", "Standard reply"),

    # -- API errors
    "error.too_fast": ("Çok sık mesaj gönderdiniz. Bir dakika sonra yeniden deneyin.", "Too many messages. Please try again in a minute."),
    "error.session": ("Oturumunuz geçersiz veya süresi dolmuş.", "Your session is invalid or has expired."),
    "error.officer": ("Uzman oturumu gerekli.", "An officer session is required."),
    "error.no_case": ("Başvuru bulunamadı.", "Application not found."),
    "error.closed_case": ("Bu başvuru daha önce sonuçlandırılmış.", "This application has already been decided."),
    "error.no_customer": ("Müşteri bulunamadı.", "Customer not found."),

    # -- names stored in the bank's database
    "Platin Kredi Kartı": ("Platin Kredi Kartı", "Platinum Credit Card"),
    "Gündelik Kart": ("Gündelik Kart", "Everyday Card"),
}

# The banking tools answer in Turkish; these are the same refusals for an English conversation.
_REFUSED_EN = {
    "unauthenticated": "There is no valid customer session.",
    "not_found": "I could not find that number among your records.",
    "approval_required": "This needs a valid approval from a person.",
    "approval_reused": "This approval has already been used.",
}


def both(key: str, /, **values: Any) -> dict[str, str]:
    """The text in every language, for records that may be read in either one."""
    return {lang: text.format(**{k: v[lang] if isinstance(v, dict) else v for k, v in values.items()})
            for lang, text in zip(LANGUAGES, _TEXTS[key], strict=True)}


def tell(lang: Lang, key: str, /, **values: Any) -> str:
    return both(key, **values)[lang]


def refusal(lang: Lang, error: dict[str, str]) -> str:
    return error["message"] if lang == "tr" else _REFUSED_EN.get(error["code"], "This could not be completed.")
