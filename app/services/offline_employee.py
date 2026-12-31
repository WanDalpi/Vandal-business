"""Deterministic, explicitly non-generative customer reply templates."""
from __future__ import annotations

from app.schemas.decision import DecisionPlan, TaskType
from app.schemas.employee import EmployeeDraft


class OfflineDraftLanguageError(ValueError):
    """The requested locale has no reviewed offline reply templates."""


_TASK_LABELS = {
    "pl": {
        "complaint": "reklamacja",
        "inquiry": "zapytanie klienta",
        "order": "zamówienie",
        "appointment": "termin",
        "document": "sprawa dokumentowa",
        "employee_issue": "sprawa pracownicza",
        "other": "sprawa do ręcznej kwalifikacji",
    },
    "de": {
        "complaint": "Reklamation",
        "inquiry": "Kundenanfrage",
        "order": "Bestellung",
        "appointment": "Termin",
        "document": "Dokumentenaufgabe",
        "employee_issue": "Personalangelegenheit",
        "other": "manuell zu prüfender Vorgang",
    },
    "en": {
        "complaint": "complaint",
        "inquiry": "customer inquiry",
        "order": "order",
        "appointment": "appointment",
        "document": "document request",
        "employee_issue": "employee matter",
        "other": "request for manual review",
    },
    "tr": {
        "complaint": "şikâyet",
        "inquiry": "müşteri sorusu",
        "order": "sipariş",
        "appointment": "randevu",
        "document": "belge talebi",
        "employee_issue": "çalışan konusu",
        "other": "manuel inceleme gerektiren konu",
    },
    "uk": {
        "complaint": "скарга",
        "inquiry": "запит клієнта",
        "order": "замовлення",
        "appointment": "зустріч",
        "document": "запит щодо документа",
        "employee_issue": "кадрове питання",
        "other": "запит для ручного розгляду",
    },
    "ar": {
        "complaint": "شكوى",
        "inquiry": "استفسار عميل",
        "order": "طلب",
        "appointment": "موعد",
        "document": "طلب مستند",
        "employee_issue": "مسألة موظف",
        "other": "طلب يحتاج إلى مراجعة بشرية",
    },
}


_MISSING = {
    "pl": {
        "order_or_customer_reference": "Numer zamówienia lub klienta",
        "issue_details": "Szczegóły problemu",
        "desired_resolution": "Oczekiwany sposób rozwiązania",
        "requested_items_or_service": "Zamawiany produkt lub usługa",
        "quantity_or_scope": "Ilość lub zakres",
        "delivery_or_service_location": "Adres dostawy lub wykonania usługi",
        "customer_confirmation": "Potwierdzenie klienta",
        "service_required": "Wymagana usługa",
        "preferred_time_window": "Preferowany termin lub przedział godzin",
        "service_location": "Miejsce wykonania usługi",
        "contact_details": "Dane kontaktowe",
        "document_type": "Rodzaj dokumentu",
        "recipient": "Odbiorca dokumentu",
        "verified_source_data": "Zweryfikowane dane źródłowe",
        "authorization_to_issue": "Uprawnienie do wystawienia dokumentu",
        "employee_identity": "Tożsamość pracownika",
        "issue_category": "Kategoria sprawy",
        "urgency": "Pilność sprawy",
        "authorized_hr_reviewer": "Upoważniona osoba z HR",
        "specific_question": "Dokładne pytanie",
        "relevant_service_or_product": "Powiązana usługa lub produkt",
        "task_goal": "Cel zadania",
        "relevant_customer_or_company_reference": "Odniesienie do klienta lub firmy",
    },
    "de": {
        "order_or_customer_reference": "Bestell- oder Kundennummer",
        "issue_details": "Details zum Problem",
        "desired_resolution": "Gewünschte Lösung",
        "requested_items_or_service": "Gewünschtes Produkt oder Dienstleistung",
        "quantity_or_scope": "Menge oder Umfang",
        "delivery_or_service_location": "Liefer- oder Leistungsadresse",
        "customer_confirmation": "Bestätigung des Kunden",
        "service_required": "Benötigte Dienstleistung",
        "preferred_time_window": "Bevorzugter Termin oder Zeitraum",
        "service_location": "Einsatzort",
        "contact_details": "Kontaktdaten",
        "document_type": "Dokumentart",
        "recipient": "Empfänger des Dokuments",
        "verified_source_data": "Geprüfte Ausgangsdaten",
        "authorization_to_issue": "Berechtigung zur Ausstellung",
        "employee_identity": "Identität des Mitarbeiters",
        "issue_category": "Kategorie des Anliegens",
        "urgency": "Dringlichkeit",
        "authorized_hr_reviewer": "Zuständige HR-Prüfung",
        "specific_question": "Konkrete Frage",
        "relevant_service_or_product": "Betroffene Dienstleistung oder Produkt",
        "task_goal": "Ziel der Aufgabe",
        "relevant_customer_or_company_reference": "Kunden- oder Unternehmensreferenz",
    },
    "en": {
        "order_or_customer_reference": "Order or customer reference",
        "issue_details": "Details of the issue",
        "desired_resolution": "Desired resolution",
        "requested_items_or_service": "Requested item or service",
        "quantity_or_scope": "Quantity or scope",
        "delivery_or_service_location": "Delivery or service location",
        "customer_confirmation": "Customer confirmation",
        "service_required": "Required service",
        "preferred_time_window": "Preferred date or time window",
        "service_location": "Service location",
        "contact_details": "Contact details",
        "document_type": "Document type",
        "recipient": "Document recipient",
        "verified_source_data": "Verified source data",
        "authorization_to_issue": "Authority to issue the document",
        "employee_identity": "Employee identity",
        "issue_category": "Issue category",
        "urgency": "Urgency",
        "authorized_hr_reviewer": "Authorized HR reviewer",
        "specific_question": "Specific question",
        "relevant_service_or_product": "Relevant service or product",
        "task_goal": "Task goal",
        "relevant_customer_or_company_reference": "Customer or company reference",
    },
    "tr": {
        "order_or_customer_reference": "Sipariş veya müşteri numarası",
        "issue_details": "Sorunun ayrıntıları",
        "desired_resolution": "İstenen çözüm",
        "requested_items_or_service": "İstenen ürün veya hizmet",
        "quantity_or_scope": "Miktar veya kapsam",
        "delivery_or_service_location": "Teslimat veya hizmet adresi",
        "customer_confirmation": "Müşteri onayı",
        "service_required": "Gerekli hizmet",
        "preferred_time_window": "Tercih edilen tarih veya saat aralığı",
        "service_location": "Hizmet konumu",
        "contact_details": "İletişim bilgileri",
        "document_type": "Belge türü",
        "recipient": "Belge alıcısı",
        "verified_source_data": "Doğrulanmış kaynak verileri",
        "authorization_to_issue": "Belge düzenleme yetkisi",
        "employee_identity": "Çalışanın kimliği",
        "issue_category": "Konu kategorisi",
        "urgency": "Aciliyet",
        "authorized_hr_reviewer": "Yetkili İK inceleyicisi",
        "specific_question": "Açık soru",
        "relevant_service_or_product": "İlgili hizmet veya ürün",
        "task_goal": "Görev hedefi",
        "relevant_customer_or_company_reference": "Müşteri veya şirket referansı",
    },
    "uk": {
        "order_or_customer_reference": "Номер замовлення або клієнта",
        "issue_details": "Деталі проблеми",
        "desired_resolution": "Бажаний спосіб вирішення",
        "requested_items_or_service": "Потрібний товар або послуга",
        "quantity_or_scope": "Кількість або обсяг",
        "delivery_or_service_location": "Адреса доставки або послуги",
        "customer_confirmation": "Підтвердження клієнта",
        "service_required": "Потрібна послуга",
        "preferred_time_window": "Бажана дата або проміжок часу",
        "service_location": "Місце надання послуги",
        "contact_details": "Контактні дані",
        "document_type": "Тип документа",
        "recipient": "Одержувач документа",
        "verified_source_data": "Перевірені вихідні дані",
        "authorization_to_issue": "Повноваження на видачу документа",
        "employee_identity": "Особа працівника",
        "issue_category": "Категорія питання",
        "urgency": "Терміновість",
        "authorized_hr_reviewer": "Уповноважений фахівець HR",
        "specific_question": "Конкретне запитання",
        "relevant_service_or_product": "Відповідна послуга або товар",
        "task_goal": "Мета завдання",
        "relevant_customer_or_company_reference": "Посилання на клієнта або компанію",
    },
    "ar": {
        "order_or_customer_reference": "رقم الطلب أو العميل",
        "issue_details": "تفاصيل المشكلة",
        "desired_resolution": "الحل المطلوب",
        "requested_items_or_service": "المنتج أو الخدمة المطلوبة",
        "quantity_or_scope": "الكمية أو النطاق",
        "delivery_or_service_location": "عنوان التسليم أو تقديم الخدمة",
        "customer_confirmation": "تأكيد العميل",
        "service_required": "الخدمة المطلوبة",
        "preferred_time_window": "التاريخ أو الفترة الزمنية المفضلة",
        "service_location": "موقع الخدمة",
        "contact_details": "بيانات الاتصال",
        "document_type": "نوع المستند",
        "recipient": "مستلم المستند",
        "verified_source_data": "بيانات مصدر تم التحقق منها",
        "authorization_to_issue": "صلاحية إصدار المستند",
        "employee_identity": "هوية الموظف",
        "issue_category": "فئة الموضوع",
        "urgency": "مدى الاستعجال",
        "authorized_hr_reviewer": "مراجع الموارد البشرية المخول",
        "specific_question": "السؤال المحدد",
        "relevant_service_or_product": "الخدمة أو المنتج ذي الصلة",
        "task_goal": "هدف المهمة",
        "relevant_customer_or_company_reference": "مرجع العميل أو الشركة",
    },
}


_TEMPLATES = {
    "pl": {
        "complaint": "Dziękujemy za zgłoszenie. Przykro nam z powodu opisanej sytuacji. Aby sprawdzić sprawę, prosimy o numer zamówienia lub zlecenia oraz krótki opis problemu. Po weryfikacji będzie można ustalić możliwe dalsze kroki. Ta wiadomość nie oznacza uznania reklamacji ani przyznania rekompensaty.",
        "inquiry": "Dziękujemy za wiadomość. Chcemy udzielić rzetelnej odpowiedzi. Prosimy o doprecyzowanie pytania oraz wskazanie usługi lub produktu, którego dotyczy. Informacje wymagające potwierdzenia sprawdzimy przed udzieleniem odpowiedzi.",
        "order": "Dziękujemy za zainteresowanie naszą ofertą. Aby przygotować propozycję, prosimy o wskazanie produktu lub usługi, ilości lub zakresu oraz miejsca realizacji. Cena i dostępność wymagają potwierdzenia przed złożeniem wiążącej oferty.",
        "appointment": "Dziękujemy za wiadomość. Prosimy o wskazanie potrzebnej usługi, lokalizacji oraz preferowanych terminów. Termin nie jest jeszcze zarezerwowany ani potwierdzony; jego dostępność wymaga sprawdzenia.",
        "document": "Dziękujemy za wiadomość. Prosimy o wskazanie rodzaju dokumentu, odbiorcy oraz danych źródłowych potrzebnych do jego przygotowania. Dokument może zostać wystawiony dopiero po weryfikacji danych i uprawnień.",
        "employee_issue": "Dziękujemy za przekazanie informacji. Sprawa wymaga indywidualnej oceny przez upoważnioną osobę. Prosimy nie przesyłać dodatkowych wrażliwych danych przez niezabezpieczony kanał.",
        "other": "Dziękujemy za wiadomość. Aby skierować sprawę do właściwej osoby, prosimy o krótkie doprecyzowanie oczekiwanego rezultatu i kontekstu.",
    },
    "de": {
        "complaint": "Vielen Dank für Ihre Nachricht. Es tut uns leid, dass die beschriebene Situation aufgetreten ist. Bitte senden Sie uns Ihre Bestell- oder Auftragsnummer und eine kurze Beschreibung des Problems, damit der Vorgang geprüft werden kann. Mögliche nächste Schritte können erst nach der Prüfung festgelegt werden. Diese Nachricht bestätigt weder die Anerkennung der Reklamation noch eine Entschädigung.",
        "inquiry": "Vielen Dank für Ihre Nachricht. Wir möchten Ihre Frage zuverlässig beantworten. Bitte konkretisieren Sie Ihr Anliegen und nennen Sie die betreffende Dienstleistung oder das Produkt. Angaben, die noch geprüft werden müssen, werden vor einer Antwort verifiziert.",
        "order": "Vielen Dank für Ihr Interesse. Bitte nennen Sie das gewünschte Produkt oder die Dienstleistung, die Menge beziehungsweise den Umfang und den Einsatzort. Preis und Verfügbarkeit müssen vor einem verbindlichen Angebot bestätigt werden.",
        "appointment": "Vielen Dank für Ihre Nachricht. Bitte nennen Sie die gewünschte Dienstleistung, den Einsatzort und mögliche Zeitfenster. Ein Termin ist noch nicht gebucht oder bestätigt; die Verfügbarkeit muss zunächst geprüft werden.",
        "document": "Vielen Dank für Ihre Nachricht. Bitte nennen Sie die Dokumentart, den Empfänger und die für die Erstellung erforderlichen Ausgangsdaten. Das Dokument kann erst nach Prüfung der Angaben und der Berechtigung ausgestellt werden.",
        "employee_issue": "Vielen Dank für die Information. Das Anliegen muss individuell durch eine dazu berechtigte Person geprüft werden. Bitte übermitteln Sie keine weiteren sensiblen Daten über einen ungesicherten Kanal.",
        "other": "Vielen Dank für Ihre Nachricht. Bitte beschreiben Sie kurz das gewünschte Ergebnis und den Hintergrund, damit das Anliegen richtig zugeordnet werden kann.",
    },
    "en": {
        "complaint": "Thank you for contacting us. We are sorry to hear about the situation described. To review the case, please provide your order or reference number and a short description of the issue. Possible next steps can be determined after the details have been checked. This message does not confirm acceptance of liability or compensation.",
        "inquiry": "Thank you for your message. We would like to provide an accurate answer. Please clarify your question and identify the service or product it concerns. Any details that require verification will be checked before a response is given.",
        "order": "Thank you for your interest. Please specify the product or service, the quantity or scope, and the delivery or service location. Price and availability must be verified before a binding offer can be made.",
        "appointment": "Thank you for your message. Please specify the service, location, and preferred time windows. No appointment has been booked or confirmed; availability must be checked first.",
        "document": "Thank you for your message. Please specify the document type, recipient, and source information required to prepare it. A document can only be issued after the information and authorization have been verified.",
        "employee_issue": "Thank you for sharing this information. The matter requires individual review by an authorized person. Please do not send additional sensitive information through an unsecured channel.",
        "other": "Thank you for your message. Please briefly clarify the outcome you need and the relevant context so the request can be directed appropriately.",
    },
    "tr": {
        "complaint": "Mesajınız için teşekkür ederiz. Yaşadığınız duruma üzüldük. Konuyu inceleyebilmemiz için sipariş veya başvuru numaranızı ve sorunun kısa açıklamasını paylaşmanızı rica ederiz. Sonraki adımlar ancak bilgiler kontrol edildikten sonra belirlenebilir. Bu mesaj sorumluluk kabulü veya tazminat onayı anlamına gelmez.",
        "inquiry": "Mesajınız için teşekkür ederiz. Size doğru bilgi verebilmek için sorunuzu netleştirmenizi ve ilgili hizmeti veya ürünü belirtmenizi rica ederiz. Doğrulanması gereken bilgiler yanıt verilmeden önce kontrol edilecektir.",
        "order": "İlginiz için teşekkür ederiz. Lütfen istediğiniz ürün veya hizmeti, miktarı ya da kapsamı ve teslimat veya hizmet konumunu belirtiniz. Bağlayıcı teklif öncesinde fiyat ve uygunluk doğrulanmalıdır.",
        "appointment": "Mesajınız için teşekkür ederiz. Lütfen gerekli hizmeti, konumu ve tercih ettiğiniz zaman aralıklarını belirtiniz. Henüz bir randevu oluşturulmamış veya onaylanmamıştır; önce uygunluk kontrol edilmelidir.",
        "document": "Mesajınız için teşekkür ederiz. Lütfen belge türünü, alıcıyı ve hazırlık için gerekli kaynak bilgilerini belirtiniz. Belge ancak bilgiler ve yetki doğrulandıktan sonra düzenlenebilir.",
        "employee_issue": "Bilgilendirme için teşekkür ederiz. Konu, yetkili bir kişi tarafından özel olarak incelenmelidir. Lütfen güvenli olmayan kanallardan ek hassas bilgi göndermeyiniz.",
        "other": "Mesajınız için teşekkür ederiz. Talebinizi doğru kişiye yönlendirebilmemiz için beklediğiniz sonucu ve ilgili bağlamı kısaca açıklayınız.",
    },
    "uk": {
        "complaint": "Дякуємо за звернення. Нам шкода, що виникла описана ситуація. Щоб перевірити питання, надішліть, будь ласка, номер замовлення або звернення та короткий опис проблеми. Подальші кроки можна визначити після перевірки інформації. Це повідомлення не означає визнання відповідальності чи погодження компенсації.",
        "inquiry": "Дякуємо за повідомлення. Ми хочемо надати точну відповідь. Будь ласка, уточніть запитання та вкажіть послугу або товар, якого воно стосується. Інформацію, що потребує перевірки, буде перевірено перед відповіддю.",
        "order": "Дякуємо за інтерес. Будь ласка, вкажіть товар або послугу, кількість чи обсяг, а також місце доставки або виконання. Ціну та наявність потрібно підтвердити до надання обов’язкової пропозиції.",
        "appointment": "Дякуємо за повідомлення. Будь ласка, вкажіть потрібну послугу, місце та бажані проміжки часу. Зустріч ще не заброньована й не підтверджена; спочатку потрібно перевірити доступність.",
        "document": "Дякуємо за повідомлення. Будь ласка, вкажіть тип документа, одержувача та вихідні дані для підготовки. Документ можна видати лише після перевірки даних і повноважень.",
        "employee_issue": "Дякуємо за інформацію. Питання потребує індивідуального розгляду уповноваженою особою. Будь ласка, не надсилайте додаткові конфіденційні дані незахищеним каналом.",
        "other": "Дякуємо за повідомлення. Будь ласка, коротко уточніть бажаний результат і контекст, щоб звернення можна було передати належній особі.",
    },
    "ar": {
        "complaint": "شكراً لتواصلكم معنا. نأسف لسماع ما حدث. لمراجعة الحالة، يرجى تزويدنا برقم الطلب أو المرجع ووصف مختصر للمشكلة. يمكن تحديد الخطوات التالية بعد التحقق من التفاصيل. لا تعني هذه الرسالة الإقرار بالمسؤولية أو الموافقة على تعويض.",
        "inquiry": "شكراً على رسالتكم. نرغب في تقديم إجابة دقيقة. يرجى توضيح السؤال وتحديد الخدمة أو المنتج المعني. سيتم التحقق من المعلومات التي تحتاج إلى تأكيد قبل الرد.",
        "order": "شكراً لاهتمامكم. يرجى تحديد المنتج أو الخدمة والكمية أو النطاق وموقع التسليم أو تنفيذ الخدمة. يجب التحقق من السعر والتوفر قبل تقديم عرض ملزم.",
        "appointment": "شكراً على رسالتكم. يرجى تحديد الخدمة المطلوبة والموقع والفترات الزمنية المناسبة. لم يتم حجز الموعد أو تأكيده بعد؛ يجب التحقق من التوفر أولاً.",
        "document": "شكراً على رسالتكم. يرجى تحديد نوع المستند والمستلم والبيانات المصدرية اللازمة لإعداده. لا يمكن إصدار المستند إلا بعد التحقق من البيانات والصلاحيات.",
        "employee_issue": "شكراً لمشاركة هذه المعلومات. يتطلب الموضوع مراجعة فردية من شخص مخول. يرجى عدم إرسال بيانات حساسة إضافية عبر قناة غير آمنة.",
        "other": "شكراً على رسالتكم. يرجى توضيح النتيجة المطلوبة والسياق ذي الصلة بإيجاز حتى يمكن توجيه الطلب إلى الشخص المناسب.",
    },
}


_UNDERSTANDING = {
    "pl": "Wstępnie rozpoznana kategoria: {task}. Klasyfikacja jest regułowa i może wymagać korekty przez operatora.",
    "de": "Vorläufig erkannte Kategorie: {task}. Die Klassifizierung erfolgt regelbasiert und muss gegebenenfalls durch den Operator korrigiert werden.",
    "en": "Likely category: {task}. This is a deterministic rule-based classification and may need operator correction.",
    "tr": "Ön sınıflandırma: {task}. Sınıflandırma kurallara dayanır ve operatör tarafından düzeltilmesi gerekebilir.",
    "uk": "Попередньо визначена категорія: {task}. Класифікація базується на правилах і може потребувати коригування оператором.",
    "ar": "الفئة المحددة مبدئياً: {task}. يعتمد التصنيف على قواعد ثابتة وقد يحتاج إلى تصحيح من المشغّل.",
}


_OPERATOR_NOTE = {
    "pl": "Tryb offline: tekst utworzono z zatwierdzonego szablonu, nie przez model generatywny. Zweryfikuj treść, uzupełnij braki i oceń źródła. Wysyłka nie następuje automatycznie.",
    "de": "Offline-Modus: Der Text stammt aus einer festen Vorlage, nicht aus einem generativen Modell. Inhalt prüfen, fehlende Angaben ergänzen und Quellen bewerten. Es erfolgt kein automatischer Versand.",
    "en": "Offline mode: this text comes from a fixed template, not a generative model. Verify the content, fill missing details and review sources. Nothing is sent automatically.",
    "tr": "Çevrimdışı mod: metin üretken bir modelden değil, sabit bir şablondan oluşturuldu. İçeriği doğrulayın, eksik bilgileri tamamlayın ve kaynakları inceleyin. Otomatik gönderim yapılmaz.",
    "uk": "Офлайн-режим: текст створено за фіксованим шаблоном, а не генеративною моделлю. Перевірте зміст, доповніть відсутні дані та перегляньте джерела. Автоматичного надсилання немає.",
    "ar": "وضع عدم الاتصال: أُنشئ النص من قالب ثابت وليس من نموذج توليدي. تحقّق من المحتوى واستكمل المعلومات الناقصة وراجع المصادر. لا يتم إرسال أي شيء تلقائياً.",
}


_RISK = {
    "pl": {
        "complaint": "Nie uznawaj reklamacji ani nie obiecuj zwrotu lub rekompensaty bez weryfikacji.",
        "order": "Nie potwierdzaj ceny, dostępności ani przyjęcia zamówienia bez sprawdzenia.",
        "appointment": "Nie potwierdzaj ani nie rezerwuj terminu bez sprawdzenia kalendarza.",
        "document": "Nie wystawiaj dokumentu bez sprawdzonych danych i uprawnień.",
        "employee_issue": "Ogranicz dostęp do danych pracownika; wymagana osoba upoważniona.",
        "other": "Klasyfikacja niepewna; konieczna ręczna kwalifikacja.",
        "inquiry": "Nie podawaj niezweryfikowanych informacji o firmie.",
    },
    "de": {
        "complaint": "Reklamation nicht anerkennen und keine Erstattung oder Entschädigung ohne Prüfung zusagen.",
        "order": "Preis, Verfügbarkeit oder Auftragsannahme erst nach Prüfung bestätigen.",
        "appointment": "Keinen Termin ohne Kalenderprüfung bestätigen oder buchen.",
        "document": "Dokumente nur mit verifizierten Angaben und entsprechender Berechtigung ausstellen.",
        "employee_issue": "Zugriff auf Mitarbeiterdaten beschränken; zuständige Person erforderlich.",
        "other": "Klassifizierung unsicher; manuelle Zuordnung erforderlich.",
        "inquiry": "Keine ungeprüften Unternehmensangaben machen.",
    },
    "en": {
        "complaint": "Do not accept liability or promise a refund or compensation before review.",
        "order": "Do not confirm price, availability or order acceptance before verification.",
        "appointment": "Do not confirm or book a time before checking the calendar.",
        "document": "Do not issue documents without verified data and authorization.",
        "employee_issue": "Restrict access to employee information; an authorized reviewer is required.",
        "other": "Classification is uncertain; manual triage is required.",
        "inquiry": "Do not provide unverified company information.",
    },
    "tr": {
        "complaint": "İnceleme yapılmadan sorumluluk, iade veya tazminat sözü vermeyin.",
        "order": "Doğrulama olmadan fiyatı, uygunluğu veya sipariş kabulünü onaylamayın.",
        "appointment": "Takvim kontrol edilmeden randevuyu onaylamayın veya ayırmayın.",
        "document": "Doğrulanmış bilgi ve yetki olmadan belge düzenlemeyin.",
        "employee_issue": "Çalışan bilgilerine erişimi sınırlayın; yetkili inceleyici gereklidir.",
        "other": "Sınıflandırma belirsiz; manuel değerlendirme gereklidir.",
        "inquiry": "Doğrulanmamış şirket bilgisi vermeyin.",
    },
    "uk": {
        "complaint": "Не визнавайте відповідальність і не обіцяйте повернення чи компенсацію до перевірки.",
        "order": "Не підтверджуйте ціну, наявність або прийняття замовлення без перевірки.",
        "appointment": "Не підтверджуйте й не бронюйте час без перевірки календаря.",
        "document": "Не видавайте документи без перевірених даних і відповідних повноважень.",
        "employee_issue": "Обмежте доступ до даних працівника; потрібен уповноважений фахівець.",
        "other": "Класифікація невизначена; потрібне ручне опрацювання.",
        "inquiry": "Не надавайте неперевірену інформацію про компанію.",
    },
    "ar": {
        "complaint": "لا تقرّ بالمسؤولية ولا تعد بردّ الأموال أو التعويض قبل المراجعة.",
        "order": "لا تؤكد السعر أو التوفر أو قبول الطلب قبل التحقق.",
        "appointment": "لا تؤكد الموعد أو تحجزه قبل مراجعة التقويم.",
        "document": "لا تصدر مستندات دون بيانات موثقة وصلاحية مناسبة.",
        "employee_issue": "قيّد الوصول إلى بيانات الموظف؛ يلزم مراجع مخول.",
        "other": "التصنيف غير مؤكد؛ يلزم فرز يدوي.",
        "inquiry": "لا تقدم معلومات غير مؤكدة عن الشركة.",
    },
}


def _locale(value: str) -> str:
    return value.strip().lower().replace("_", "-").split("-", 1)[0]


def build_offline_employee_draft(
    *,
    decision_plan: DecisionPlan,
    reply_language: str,
    operator_language: str,
) -> EmployeeDraft:
    """Build a safe template draft without model calls or inferred company facts."""
    reply_locale = _locale(reply_language)
    operator_locale = _locale(operator_language)
    if reply_locale not in _TEMPLATES or operator_locale not in _TASK_LABELS:
        raise OfflineDraftLanguageError(
            "Offline reply templates currently support pl, de, en, tr, uk and ar."
        )

    task = decision_plan.task_type.value
    task_label = _TASK_LABELS[operator_locale][task]
    missing = [
        _MISSING[operator_locale].get(code, code.replace("_", " "))
        for code in decision_plan.missing_information
    ]
    risk_text = _RISK[operator_locale][task]
    additional_risks = [
        flag.replace("_", " ")
        for flag in decision_plan.risk_flags
        if flag and flag not in {
            "potential_customer_dispute",
            "Do_not_promise_refund_or_compensation",
            "Do_not_confirm_unverified_stock_or_price",
            "Do_not_invent_or_confirm_a_time",
            "Sensitive_or_legally_binding_document",
            "Do_not_fabricate_financial_or_legal_facts",
            "Potentially_sensitive_employee_information",
            "Do_not_guess_missing_business_facts",
            "Task_type_uncertain",
        }
    ]
    if additional_risks:
        risk_text = f"{risk_text} {'; '.join(additional_risks)}"

    return EmployeeDraft(
        understanding=_UNDERSTANDING[operator_locale].format(task=task_label),
        suggested_reply=_TEMPLATES[reply_locale][task],
        operator_note=_OPERATOR_NOTE[operator_locale],
        missing_information=missing,
        risk_flags=[risk_text],
    )
