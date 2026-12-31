"""Deterministic, explainable task triage for the VANDAL digital employee.

This first decision-engine slice deliberately plans but never executes actions.
Signals are multilingual keyword/phrase rules; model output is not trusted to
select permissions, tools, or workflow boundaries.
"""
import re
import unicodedata
from collections.abc import Mapping

from app.schemas.decision import DecisionPlan, DecisionStep, TaskType


# Keep signals explicit and reviewable. Matching is case-insensitive substring
# matching after Unicode normalization; it is a triage heuristic, not NLP truth.
SIGNALS: dict[TaskType, tuple[str, ...]] = {
    TaskType.COMPLAINT: (
        "beschwerde", "reklamation", "unzufrieden", "kaputt", "defekt",
        "beschädigt", "problem mit", "refund", "complaint", "damaged",
        "broken", "unhappy", "not satisfied", "complain", "complaining", "reklamacja", "skarga",
        "uszkodzony", "uszkodzona", "uszkodzone", "uszkodzenie",
        "zepsuty", "zepsuta", "zepsute", "niezadowolony", "nie działa",
        "nie dziala", "reklamację", "reklamacje", "şikayet", "hasarlı",
        "bozuk", "شكوى", "تالف", "жалоба", "пошкоджено", "зламан",
    ),
    TaskType.ORDER: (
        "bestellung", "bestellen", "auftrag", "order", "purchase",
        "zamówienie", "zamowienie", "kupić", "kupic", "sipariş",
        "طلب", "заказ", "замовлення",
    ),
    TaskType.APPOINTMENT: (
        "termin", "vereinbaren", "wann kommen", "appointment", "schedule",
        "booking", "umów", "umow", "wizyta", "randevu", "موعد", "зустріч",
    ),
    TaskType.DOCUMENT: (
        "rechnung", "angebot", "vertrag", "dokument", "invoice", "quote",
        "contract", "document", "faktura", "umowa", "dokumenty",
        "fatura", "sözleşme", "belge", "فاتورة", "وثيقة", "рахунок", "документ",
    ),
    TaskType.EMPLOYEE_ISSUE: (
        "mitarbeiter", "personal", "krankmeldung", "urlaub", "gehalt",
        "employee", "staff", "payroll", "sick leave", "vacation",
        "pracownik", "urlop", "wynagrodzenie", "çalışan", "maaş",
        "موظف", "راتب", "працівник", "зарплата",
    ),
    TaskType.INQUIRY: (
        "frage", "information", "können sie", "koennen sie", "wie funktioniert",
        "question", "information about", "could you", "pytanie", "informacja",
        "czy mogą", "czy moga", "soru", "bilgi", "سؤال", "استفسار",
        "питання", "інформація",
    ),
}

MISSING_BY_TYPE: dict[TaskType, tuple[str, ...]] = {
    TaskType.COMPLAINT: ("order_or_customer_reference", "issue_details", "desired_resolution"),
    TaskType.ORDER: ("requested_items_or_service", "quantity_or_scope", "delivery_or_service_location", "customer_confirmation"),
    TaskType.APPOINTMENT: ("service_required", "preferred_time_window", "service_location", "contact_details"),
    TaskType.DOCUMENT: ("document_type", "recipient", "verified_source_data", "authorization_to_issue"),
    TaskType.EMPLOYEE_ISSUE: ("employee_identity", "issue_category", "urgency", "authorized_hr_reviewer"),
    TaskType.INQUIRY: ("specific_question", "relevant_service_or_product"),
    TaskType.OTHER: ("task_goal", "relevant_customer_or_company_reference"),
}

PROCEDURES: dict[TaskType, tuple[str, tuple[tuple[str, str], ...], tuple[str, ...]]] = {
    TaskType.COMPLAINT: (
        "complaint_intake",
        (("capture_issue", "Record the reported issue without deciding fault."),
         ("verify_reference", "Match the case to an order or customer record."),
         ("check_policy", "Compare the facts with the approved company policy."),
         ("prepare_resolution", "Prepare options for an authorized human reviewer.")),
        ("potential_customer_dispute", "Do_not_promise_refund_or_compensation"),
    ),
    TaskType.ORDER: (
        "order_intake",
        (("identify_request", "Extract requested goods or services and quantities."),
         ("check_availability", "Check availability and approved commercial terms."),
         ("validate_fulfilment", "Confirm delivery or service location and constraints."),
         ("request_confirmation", "Obtain customer and authorized operator confirmation.")),
        ("Do_not_confirm_unverified_stock_or_price",),
    ),
    TaskType.APPOINTMENT: (
        "appointment_intake",
        (("identify_service", "Identify the service and required location."),
         ("collect_preferences", "Collect preferred dates and time windows."),
         ("check_calendar", "Check an authorized calendar before proposing a slot."),
         ("request_confirmation", "Require confirmation before creating a booking.")),
        ("Do_not_invent_or_confirm_a_time",),
    ),
    TaskType.DOCUMENT: (
        "document_preparation",
        (("identify_document", "Identify the requested document and recipient."),
         ("verify_source_data", "Retrieve and verify all source data."),
         ("check_authority", "Confirm the operator is authorized to issue it."),
         ("prepare_for_review", "Prepare a draft and require human approval.")),
        ("Sensitive_or_legally_binding_document", "Do_not_fabricate_financial_or_legal_facts"),
    ),
    TaskType.EMPLOYEE_ISSUE: (
        "employee_issue_triage",
        (("minimize_data", "Collect only information needed to understand the issue."),
         ("restrict_access", "Route to an authorized HR or management reviewer."),
         ("check_policy", "Use current approved internal policy only."),
         ("prepare_private_note", "Prepare a restricted internal note for human review.")),
        ("Potentially_sensitive_employee_information",),
    ),
    TaskType.INQUIRY: (
        "customer_inquiry",
        (("understand_question", "Identify the exact question and requested outcome."),
         ("retrieve_verified_facts", "Use the company profile and relevant approved knowledge."),
         ("identify_gaps", "List facts that are missing or conflicting."),
         ("prepare_reply", "Prepare a reply in the requested language for review.")),
        ("Do_not_guess_missing_business_facts",),
    ),
    TaskType.OTHER: (
        "manual_triage",
        (("clarify_goal", "Clarify the requested outcome before selecting a workflow."),
         ("identify_owner", "Identify the responsible business role."),
         ("prepare_summary", "Summarize known facts and unresolved questions.")),
        ("Task_type_uncertain",),
    ),
}


def _normalize(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold()
    return re.sub(r"\s+", " ", value).strip()


def _company_context_fields(context: Mapping | None) -> list[str]:
    if not context:
        return []
    present = []
    for field in ("company_name", "industry", "description", "services", "service_area",
                  "business_hours", "policies", "confirmed_facts"):
        value = context.get(field)
        if value not in (None, "", [], {}):
            present.append(field)
    return present


def build_decision_plan(
    customer_message: str,
    company_context: Mapping | None = None,
) -> DecisionPlan:
    """Classify a business task and return a bounded, explainable plan."""
    normalized = _normalize(customer_message)
    scores: dict[TaskType, int] = {}
    matches: dict[TaskType, list[str]] = {}

    for task_type, phrases in SIGNALS.items():
        found = [phrase for phrase in phrases if _normalize(phrase) in normalized]
        if found:
            scores[task_type] = len(found)
            matches[task_type] = found

    if not scores:
        selected = TaskType.OTHER
        confidence = 0.25
        matched: list[str] = []
    else:
        ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0].value))
        selected, top_score = ranked[0]
        total = sum(scores.values())
        # Confidence is intentionally conservative when several task types match.
        confidence = min(0.95, 0.45 + 0.12 * top_score + 0.08 * (top_score / total))
        if len(ranked) > 1 and ranked[1][1] == top_score:
            selected = TaskType.OTHER
            confidence = 0.35
        matched = matches.get(selected, [])

    procedure_code, raw_steps, risks = PROCEDURES[selected]
    return DecisionPlan(
        task_type=selected,
        confidence=round(confidence, 2),
        matched_signals=matched,
        known_company_context=_company_context_fields(company_context),
        missing_information=list(MISSING_BY_TYPE[selected]),
        procedure_code=procedure_code,
        steps=[DecisionStep(code=code, description=description) for code, description in raw_steps],
        risk_flags=list(risks),
        requires_human_approval=True,
        external_actions_allowed=False,
    )
