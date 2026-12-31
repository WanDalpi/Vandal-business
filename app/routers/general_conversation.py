"""Authenticated, tool-free general conversation API, separate from connected apps."""
from __future__ import annotations

import logging
import os
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from openai import OpenAI
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.agent.conversation import (
    ConversationGenerationError,
    ConversationRouteRequired,
    generate_general_reply,
)
from app.db.models import User
from app.db.session import get_db
from app.security.authorization import get_current_user, require_company_permission
from app.schemas.decision import TaskType
from app.services.decision_engine import build_decision_plan
from app.services.ai_mode import AIProviderModeError, generative_provider_enabled


logger = logging.getLogger(__name__)
router = APIRouter(tags=["general-conversation"])


def _log_conversation_failure(stage: str, exc: Exception) -> None:
    """Log safe failure metadata only; never log exception messages or request content."""
    root_cause = exc
    for _ in range(4):
        cause = root_cause.__cause__
        if not isinstance(cause, BaseException):
            break
        root_cause = cause

    logger.warning(
        "General conversation failed during %s "
        "(exception=%s, status=%s, code=%s, request_id=%s)",
        stage,
        type(root_cause).__name__,
        getattr(root_cause, "status_code", None),
        getattr(root_cause, "code", None),
        getattr(root_cause, "request_id", None),
    )


_OFFLINE_TASK_LABELS: dict[str, dict[TaskType, str]] = {
    "pl": {
        TaskType.COMPLAINT: "reklamacja",
        TaskType.INQUIRY: "zapytanie klienta",
        TaskType.ORDER: "zamówienie",
        TaskType.DOCUMENT: "sprawa dokumentowa",
        TaskType.EMPLOYEE_ISSUE: "sprawa pracownicza",
        TaskType.APPOINTMENT: "termin",
    },
    "de": {
        TaskType.COMPLAINT: "Reklamation",
        TaskType.INQUIRY: "Kundenanfrage",
        TaskType.ORDER: "Bestellung",
        TaskType.DOCUMENT: "Dokumentenaufgabe",
        TaskType.EMPLOYEE_ISSUE: "Personalangelegenheit",
        TaskType.APPOINTMENT: "Termin",
    },
    "en": {
        TaskType.COMPLAINT: "complaint",
        TaskType.INQUIRY: "customer inquiry",
        TaskType.ORDER: "order",
        TaskType.DOCUMENT: "document task",
        TaskType.EMPLOYEE_ISSUE: "employee matter",
        TaskType.APPOINTMENT: "appointment",
    },
    "tr": {
        TaskType.COMPLAINT: "şikâyet",
        TaskType.INQUIRY: "müşteri sorusu",
        TaskType.ORDER: "sipariş",
        TaskType.DOCUMENT: "belge görevi",
        TaskType.EMPLOYEE_ISSUE: "çalışan konusu",
        TaskType.APPOINTMENT: "randevu",
    },
    "uk": {
        TaskType.COMPLAINT: "скарга",
        TaskType.INQUIRY: "запит клієнта",
        TaskType.ORDER: "замовлення",
        TaskType.DOCUMENT: "документне завдання",
        TaskType.EMPLOYEE_ISSUE: "кадрове питання",
        TaskType.APPOINTMENT: "зустріч",
    },
    "ar": {
        TaskType.COMPLAINT: "شكوى",
        TaskType.INQUIRY: "استفسار عميل",
        TaskType.ORDER: "طلب",
        TaskType.DOCUMENT: "مهمة مستند",
        TaskType.EMPLOYEE_ISSUE: "مسألة موظف",
        TaskType.APPOINTMENT: "موعد",
    },
}


_OFFLINE_GENERAL_MESSAGES = {
    "pl": (
        "Cześć! Jestem VANDAL. Działam teraz w trybie offline: mogę uporządkować zgłoszenie, "
        "rozpisać kroki i wyszukiwać treści w aktywnych dokumentach firmy po słowach kluczowych. "
        "Nie generuję swobodnych odpowiedzi AI ani nie wysyłam wiadomości. Otwórz panel „Aufgaben”, "
        "aby przygotować plan do zatwierdzenia przez człowieka."
    ),
    "de": (
        "Hallo! Ich bin VANDAL. Ich arbeite derzeit offline: Ich kann Vorgänge strukturieren, "
        "Arbeitsschritte planen und aktive Firmendokumente lokal per Stichwort durchsuchen. "
        "Ich generiere keine freien KI-Antworten und versende keine Nachrichten. Öffne „Aufgaben“, "
        "um einen Plan zur menschlichen Prüfung zu erstellen."
    ),
    "en": (
        "Hello! I am VANDAL. I am currently offline: I can structure business requests, prepare "
        "deterministic work plans and search active company documents locally by keywords. "
        "I cannot generate free-form AI replies or send messages. Open “Aufgaben” to create a "
        "plan for human review."
    ),
    "tr": (
        "Merhaba! Ben VANDAL. Şu anda çevrimdışı çalışıyorum: iş taleplerini yapılandırabilir, "
        "deterministik iş planları hazırlayabilir ve etkin şirket belgelerinde yerel anahtar kelime "
        "araması yapabilirim. Serbest yapay zekâ yanıtları oluşturamam veya mesaj gönderemem. "
        "İnsan onayı için plan oluşturmak üzere “Aufgaben” bölümünü açın."
    ),
    "uk": (
        "Вітаю! Я VANDAL. Зараз я працюю офлайн: можу структурувати бізнес-запити, готувати "
        "детерміновані плани та шукати ключові слова в активних документах компанії. Я не створюю "
        "вільні відповіді ШІ й не надсилаю повідомлення. Відкрийте «Aufgaben», щоб підготувати план "
        "для перевірки людиною."
    ),
    "ar": (
        "مرحباً! أنا VANDAL. أعمل حالياً دون اتصال بنموذج توليدي: يمكنني تنظيم طلبات العمل، وإعداد "
        "خطط محددة، والبحث محلياً بالكلمات المفتاحية في مستندات الشركة النشطة. لا أُنشئ ردوداً حرة "
        "بالذكاء الاصطناعي ولا أرسل رسائل. افتح قسم «Aufgaben» لإعداد خطة لمراجعتها من قبل شخص."
    ),
}


def _offline_language(message: str) -> str:
    """Choose a conservative fixed offline response language from visible text."""
    lowered = message.casefold()
    if any("\u0600" <= character <= "\u06ff" for character in message):
        return "ar"
    if any(character in lowered for character in "іїєґ"):
        return "uk"
    if any(character in lowered for character in "ıişğçöü"):
        return "tr"
    polish_markers = (
        "cześć", "dzień", "proszę", "prosze", "możesz", "mozesz", "chcę",
        "chce", "potrzebuję", "potrzebuje", "zrób", "zrob", "reklamacja",
        "reklamację", "reklamacje", "zamów", "zamow", "hej", "byku",
    )
    if any(marker in lowered for marker in polish_markers):
        return "pl"
    german_markers = (
        "ä", "ö", "ü", "ß", "guten tag", "hallo", "bitte", "danke",
        "ich", "möchte", "moechte", "können", "koennen", "reklamation",
    )
    if any(marker in lowered for marker in german_markers):
        return "de"
    return "en"


def _offline_general_reply(message: str) -> str:
    """Return a transparent, deterministic offline response without model calls."""
    language = _offline_language(message)
    plan = build_decision_plan(message)
    task_label = _OFFLINE_TASK_LABELS[language].get(plan.task_type)
    if task_label is None:
        return _OFFLINE_GENERAL_MESSAGES[language]

    responses = {
        "pl": (
            f"Rozpoznałem prawdopodobną sprawę: {task_label}. Otwórz panel „Aufgaben”, "
            "aby utworzyć uporządkowany plan. To tylko propozycja do zatwierdzenia przez człowieka; "
            "VANDAL nie wykona wiadomości, rezerwacji, płatności ani żadnej innej zewnętrznej czynności."
        ),
        "de": (
            f"Ich habe wahrscheinlich einen Vorgang erkannt: {task_label}. Öffne „Aufgaben“, "
            "um einen strukturierten Plan zu erstellen. Der Plan ist nur ein Vorschlag zur "
            "menschlichen Freigabe; VANDAL führt keine Nachrichten, Buchungen, Zahlungen oder "
            "sonstigen externen Aktionen aus."
        ),
        "en": (
            f"I detected a likely business task: {task_label}. Open “Aufgaben” to create a "
            "structured plan. It is only a proposal for human review; VANDAL will not send "
            "messages, book appointments, make payments or perform other external actions."
        ),
        "tr": (
            f"Muhtemel iş konusu: {task_label}. Yapılandırılmış bir plan oluşturmak için “Aufgaben” "
            "bölümünü açın. Bu yalnızca insan incelemesi için bir öneridir; VANDAL mesaj, rezervasyon, "
            "ödeme veya başka bir harici işlem gerçekleştirmez."
        ),
        "uk": (
            f"Ймовірно визначено бізнес-завдання: {task_label}. Відкрийте «Aufgaben», щоб створити "
            "структурований план. Це лише пропозиція для перевірки людиною; VANDAL не надсилає "
            "повідомлення, не бронює, не здійснює платежі та не виконує зовнішніх дій."
        ),
        "ar": (
            f"تم تحديد مهمة عمل محتملة: {task_label}. افتح قسم «Aufgaben» لإنشاء خطة منظمة. "
            "هذه مجرد مقترح لمراجعة بشرية؛ لن يرسل VANDAL رسائل أو يحجز مواعيد أو يجري مدفوعات "
            "أو ينفذ أي إجراء خارجي."
        ),
    }
    return responses[language]


class ConversationContextItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class GeneralConversationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=4000)
    context: list[ConversationContextItem] = Field(default_factory=list, max_length=8)


class GeneralConversationResponse(BaseModel):
    answer: str
    mode: Literal["generative", "offline"] = "generative"


@router.post(
    "/api/companies/{company_id}/agent/conversation",
    response_model=GeneralConversationResponse,
)
def general_conversation(
    company_id: UUID,
    payload: GeneralConversationRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Answer ordinary conversation only; capability requests are routed elsewhere."""
    require_company_permission(
        db=db,
        user=current_user,
        company_id=company_id,
        permission="conversation:write",
    )

    try:
        provider_configured = generative_provider_enabled()
    except AIProviderModeError:
        raise HTTPException(
            status_code=503,
            detail="VANDAL_AI_MODE must be either 'offline' or 'auto'.",
        ) from None
    if not provider_configured:
        return GeneralConversationResponse(
            answer=_offline_general_reply(payload.message),
            mode="offline",
        )

    api_key = os.getenv("OPENAI_API_KEY", "").strip()

    try:
        answer = generate_general_reply(
            client=OpenAI(api_key=api_key),
            user_message=payload.message,
            conversation_context=[item.model_dump() for item in payload.context],
            model=os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
        )
    except ConversationRouteRequired as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "capability_required",
                "intent": exc.analysis.intent,
                "message": "This request belongs in a dedicated business capability.",
            },
        ) from None
    except ConversationGenerationError as exc:
        _log_conversation_failure("conversation_generation", exc)
        raise HTTPException(
            status_code=502,
            detail="VANDAL could not safely generate a conversational response.",
        ) from None
    except Exception as exc:
        _log_conversation_failure("conversation_request", exc)
        raise HTTPException(
            status_code=502,
            detail="VANDAL could not safely generate a conversational response.",
        ) from None

    return GeneralConversationResponse(answer=answer, mode="generative")
