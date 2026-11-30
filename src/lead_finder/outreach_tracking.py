from __future__ import annotations

from datetime import date, datetime, timedelta

from lead_finder.models import OutreachTracking, SentEmail
from lead_finder.use_company_search import SearchResult

STATUSES = {
    "new": "New",
    "contacted": "Contacted",
    "replied": "Replied",
    "meeting": "Meeting",
    "customer": "Customer",
    "not_interested": "Not interested",
    "do_not_contact": "Do not contact",
}
EMAIL_TYPES = {
    "initial": "Initial",
    "followup_1": "Follow-up 1",
    "followup_2": "Follow-up 2",
}
FOLLOWUP_DAYS = 7
# Statuses where nobody should get another automatic follow-up date.
_CLOSED = {"replied", "meeting", "customer", "not_interested", "do_not_contact"}


def status_label(status: str) -> str:
    return STATUSES.get(status, status.replace("_", " "))


def email_type_label(email_type: str | None) -> str:
    if not email_type:
        return ""
    return EMAIL_TYPES.get(email_type, email_type.replace("_", " "))


def tracking_from_row(row: dict[str, object]) -> OutreachTracking:
    status = str(row.get("outreach_status") or "new")
    return OutreachTracking(
        status=status if status in STATUSES else "new",
        last_email_type=_text(row.get("last_email_type")),
        last_email_at=_timestamp(row.get("last_email_at")),
        next_followup_at=_day(row.get("next_followup_at")),
        notes=str(row.get("outreach_notes") or ""),
    )


def tracking_patch(tracking: OutreachTracking) -> dict[str, object]:
    return {
        "outreach_status": tracking.status,
        "last_email_type": tracking.last_email_type,
        "last_email_at": (
            None if tracking.last_email_at is None else tracking.last_email_at.isoformat()
        ),
        "next_followup_at": (
            None if tracking.next_followup_at is None else tracking.next_followup_at.isoformat()
        ),
        "outreach_notes": tracking.notes or None,
    }


def after_email(tracking: OutreachTracking, email: SentEmail) -> OutreachTracking:
    """Move the company summary forward after logging a sent email."""
    latest = tracking.last_email_at
    if latest is not None and latest > email.sent_at:
        return tracking
    status = "contacted" if tracking.status == "new" else tracking.status
    followup = None
    if email.email_type != "followup_2" and status not in _CLOSED:
        followup = email.sent_at.date() + timedelta(days=FOLLOWUP_DAYS)
    return tracking.model_copy(
        update={
            "status": status,
            "last_email_type": email.email_type,
            "last_email_at": email.sent_at,
            "next_followup_at": followup,
            "last_recipient": email.recipient_email or None,
        }
    )


def with_latest_email(tracking: OutreachTracking, email: SentEmail | None) -> OutreachTracking:
    """Show who the latest logged email went to.

    When the company summary was never updated (email logged elsewhere), fill it from the
    email. An existing summary keeps its status and follow-up date as the user set them.
    """
    if email is None:
        return tracking
    if tracking.last_email_at is None and email.email_type in EMAIL_TYPES:
        return after_email(tracking, email)
    return tracking.model_copy(update={"last_recipient": email.recipient_email or None})


def followup_due(tracking: OutreachTracking, today: date) -> bool:
    if tracking.status in _CLOSED or tracking.next_followup_at is None:
        return False
    return tracking.next_followup_at <= today


def next_email_type(tracking: OutreachTracking) -> str:
    if tracking.last_email_type == "initial":
        return "followup_1"
    if tracking.last_email_type in {"followup_1", "followup_2"}:
        return "followup_2"
    return "initial"


def last_email_display(tracking: OutreachTracking) -> str:
    if tracking.last_email_at is None:
        return ""
    when = tracking.last_email_at.strftime("%Y-%m-%d")
    kind = email_type_label(tracking.last_email_type)
    return f"{when} · {kind}" if kind else when


def sent_email_row(email: SentEmail) -> dict[str, object]:
    return {
        "organization_number": email.organization_number,
        "recipient_email": email.recipient_email,
        "recipient_name": email.recipient_name or None,
        "email_type": email.email_type,
        "sent_at": email.sent_at.isoformat(),
        "subject": email.subject,
        "body": email.body,
        "gmail_thread_url": email.gmail_thread_url or None,
    }


def sent_email_from_row(row: dict[str, object]) -> SentEmail:
    return SentEmail(
        organization_number=str(row["organization_number"]),
        recipient_email=str(row.get("recipient_email") or ""),
        recipient_name=str(row.get("recipient_name") or ""),
        email_type=str(row.get("email_type") or "initial"),
        sent_at=_timestamp(row.get("sent_at")) or datetime.fromtimestamp(0),
        subject=str(row.get("subject") or ""),
        body=str(row.get("body") or ""),
        gmail_thread_url=_text(row.get("gmail_thread_url")),
    )


def with_tracking(result: SearchResult, org: str, tracking: OutreachTracking) -> SearchResult:
    companies = [
        item.model_copy(update={"tracking": tracking})
        if item.company.organization_number == org
        else item
        for item in result.companies
    ]
    return SearchResult(companies=companies, summary=result.summary)


def _text(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _timestamp(value: object) -> datetime | None:
    if isinstance(value, datetime):
        return value
    text = _text(value)
    if text is None:
        return None
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def _day(value: object) -> date | None:
    if isinstance(value, date):
        return value
    text = _text(value)
    if text is None:
        return None
    return date.fromisoformat(text[:10])
