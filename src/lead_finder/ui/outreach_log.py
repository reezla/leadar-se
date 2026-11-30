from __future__ import annotations

import logging
from datetime import UTC, date, datetime, time

import streamlit as st

from lead_finder.models import OutreachTracking, ScoredCompany, SentEmail
from lead_finder.outreach_tracking import (
    EMAIL_TYPES,
    STATUSES,
    after_email,
    email_type_label,
    last_email_display,
    next_email_type,
    status_label,
    with_tracking,
)
from lead_finder.ui.copy_field import render_readonly_field
from lead_finder.use_company_search import SearchResult
from lead_finder.use_company_store import StoreError, get_company_store

logger = logging.getLogger(__name__)


def render_outreach_section(scored: ScoredCompany) -> None:
    """Outreach status, follow-up date, notes and the full log of emails sent."""
    org = scored.company.organization_number
    tracking = scored.tracking
    st.markdown("**Outreach**")
    status_column, last_column, followup_column = st.columns(3)
    status_column.caption("Status")
    status_column.write(status_label(tracking.status))
    last_column.caption("Last email")
    last_column.write(last_email_display(tracking) or "None sent")
    followup_column.caption("Next follow-up")
    followup_column.write(
        "Not set" if tracking.next_followup_at is None else tracking.next_followup_at.isoformat()
    )
    _status_form(org, tracking)
    emails = _sent_emails(org)
    if emails is None:
        st.caption("The email log could not be loaded.")
    else:
        _email_history(org, emails)
    _log_form(scored)


def _status_form(org: str, tracking: OutreachTracking) -> None:
    with (
        st.expander("Change status, follow-up or notes"),
        st.form(f"outreach_status_{org}", border=False),
    ):
        statuses = list(STATUSES)
        status = st.selectbox(
            "Status",
            statuses,
            index=statuses.index(tracking.status) if tracking.status in statuses else 0,
            format_func=status_label,
        )
        followup = st.date_input(
            "Next follow-up",
            value=tracking.next_followup_at,
            format="YYYY-MM-DD",
            help="Leave empty when no follow-up is planned.",
        )
        notes = st.text_area("Notes", value=tracking.notes, height=90)
        if st.form_submit_button("Save"):
            updated = tracking.model_copy(
                update={
                    "status": status,
                    "next_followup_at": followup if isinstance(followup, date) else None,
                    "notes": notes.strip(),
                }
            )
            _save_tracking(org, updated)


def _email_history(org: str, emails: list[SentEmail]) -> None:
    if not emails:
        st.caption("No emails logged for this company yet.")
        return
    with st.expander(f"Emails sent ({len(emails)})"):
        for index, email in enumerate(emails):
            if index:
                st.divider()
            who = email.recipient_email
            if email.recipient_name:
                who = f"{email.recipient_name} ({email.recipient_email})"
            st.caption(
                f"{email.sent_at.strftime('%Y-%m-%d %H:%M')} · "
                f"{email_type_label(email.email_type)} · to {who}"
            )
            render_readonly_field(
                "Subject",
                email.subject or "No subject",
                key=f"sent_subject_{org}_{index}",
            )
            render_readonly_field(
                "Email",
                email.body or "No text saved",
                key=f"sent_body_{org}_{index}",
                multiline=True,
                height=260,
            )
            if email.gmail_thread_url:
                st.link_button("Open in Gmail", email.gmail_thread_url)


def _log_form(scored: ScoredCompany) -> None:
    org = scored.company.organization_number
    profile = scored.website
    person = None if profile is None else profile.decision_maker
    recipient = (person.email if person else "") or (
        (profile.suggested_recipient if profile else "") or ""
    )
    with (
        st.expander("Log a sent email"),
        st.form(f"outreach_log_{org}", border=False, clear_on_submit=True),
    ):
        types = list(EMAIL_TYPES)
        email_type = st.selectbox(
            "Type",
            types,
            index=types.index(next_email_type(scored.tracking)),
            format_func=email_type_label,
        )
        sent_day = st.date_input("Sent on", value=date.today(), format="YYYY-MM-DD")
        to_column, name_column = st.columns(2)
        to = to_column.text_input("To", value=recipient)
        name = name_column.text_input("Name", value=(person.name if person else ""))
        subject = st.text_input("Subject")
        body = st.text_area("Email text", height=200)
        link = st.text_input("Gmail link (optional)")
        if st.form_submit_button("Log email"):
            if not to.strip():
                st.error("Add the address the email was sent to.")
                return
            email = SentEmail(
                organization_number=org,
                recipient_email=to.strip(),
                recipient_name=name.strip(),
                email_type=email_type,
                sent_at=_sent_at(sent_day),
                subject=subject.strip(),
                body=body.strip(),
                gmail_thread_url=link.strip() or None,
            )
            _log_email(scored, email)


def _sent_at(day: object) -> datetime:
    picked = day if isinstance(day, date) else date.today()
    if picked == date.today():
        return datetime.now(UTC)
    return datetime.combine(picked, time(12, 0), tzinfo=UTC)


def _sent_emails(org: str) -> list[SentEmail] | None:
    key = f"sent_emails_{org}"
    cached = st.session_state.get(key)
    if isinstance(cached, list):
        return cached
    store = get_company_store()
    if store is None:
        return None
    try:
        emails = store.list_sent_emails(org)
    except StoreError:
        logger.exception("Could not load the email log")
        return None
    st.session_state[key] = emails
    return emails


def _log_email(scored: ScoredCompany, email: SentEmail) -> None:
    store = get_company_store()
    if store is None:
        st.error("Supabase is not configured, so the email cannot be logged.")
        return
    outcome = store.log_email(email)
    if outcome.error:
        st.error(f"The email was not logged. {outcome.error}")
        return
    org = scored.company.organization_number
    st.session_state.pop(f"sent_emails_{org}", None)
    _save_tracking(org, after_email(scored.tracking, email))


def _save_tracking(org: str, tracking: OutreachTracking) -> None:
    store = get_company_store()
    if store is None:
        st.error("Supabase is not configured, so the status cannot be saved.")
        return
    outcome = store.update_tracking(org, tracking)
    if outcome.error:
        st.error(f"The status was not saved. {outcome.error}")
        return
    for key, value in list(st.session_state.items()):
        if isinstance(value, SearchResult):
            st.session_state[key] = with_tracking(value, org, tracking)
    st.rerun()
