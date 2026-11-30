import json
from datetime import UTC, date, datetime

import httpx

from lead_finder.company_store_client import HttpCompanyStore
from lead_finder.models import Company, OutreachTracking, ScoredCompany, SentEmail
from lead_finder.outreach_tracking import (
    after_email,
    followup_due,
    next_email_type,
    tracking_from_row,
    tracking_patch,
    with_latest_email,
    with_tracking,
)
from lead_finder.ui.result_rows import tracking_columns
from lead_finder.use_analyzed_companies import AnalyzedFilters, filter_analyzed
from lead_finder.use_company_search import SearchResult, SearchSummary
from lead_finder.use_company_store import scored_from_store_row

SENT = datetime(2026, 10, 15, 12, 21, tzinfo=UTC)


def test_first_email_marks_company_contacted_with_followup_a_week_later() -> None:
    tracking = after_email(OutreachTracking(), _email("initial"))
    assert tracking.status == "contacted"
    assert tracking.last_email_type == "initial"
    assert tracking.last_email_at == SENT
    assert tracking.next_followup_at == date(2026, 10, 22)


def test_last_followup_leaves_no_next_followup() -> None:
    tracking = after_email(OutreachTracking(status="contacted"), _email("followup_2"))
    assert tracking.next_followup_at is None
    assert tracking.last_email_type == "followup_2"


def test_logging_keeps_a_replied_status_and_sets_no_followup() -> None:
    tracking = after_email(OutreachTracking(status="replied"), _email("followup_1"))
    assert tracking.status == "replied"
    assert tracking.next_followup_at is None


def test_logging_an_older_email_does_not_move_the_summary_back() -> None:
    later = OutreachTracking(status="contacted", last_email_type="followup_1", last_email_at=SENT)
    older = _email("initial").model_copy(update={"sent_at": datetime(2026, 10, 1, tzinfo=UTC)})
    assert after_email(later, older) == later


def test_latest_email_adds_recipient_but_keeps_a_user_set_followup() -> None:
    tracking = OutreachTracking(
        status="meeting",
        last_email_type="initial",
        last_email_at=SENT,
        next_followup_at=date(2026, 12, 24),
    )
    shown = with_latest_email(tracking, _email("initial"))
    assert shown.last_recipient == "andre@example.se"
    assert shown.status == "meeting"
    assert shown.next_followup_at == date(2026, 12, 24)


def test_latest_email_fills_a_summary_that_was_never_saved() -> None:
    shown = with_latest_email(OutreachTracking(), _email("initial"))
    assert shown.status == "contacted"
    assert shown.last_email_at == SENT
    assert shown.last_recipient == "andre@example.se"


def test_a_reply_does_not_overwrite_the_email_sequence() -> None:
    reply = _email("reply_sent")
    shown = with_latest_email(OutreachTracking(), reply)
    assert shown.last_email_type is None
    assert shown.last_recipient == "andre@example.se"


def test_no_logged_email_leaves_tracking_alone() -> None:
    assert with_latest_email(OutreachTracking(), None) == OutreachTracking()


def test_followup_due_only_when_open_and_date_reached() -> None:
    due = OutreachTracking(status="contacted", next_followup_at=date(2026, 10, 22))
    assert followup_due(due, date(2026, 10, 22))
    assert not followup_due(due, date(2026, 10, 21))
    closed = due.model_copy(update={"status": "do_not_contact"})
    assert not followup_due(closed, date(2026, 11, 1))


def test_next_email_type_steps_through_the_sequence() -> None:
    assert next_email_type(OutreachTracking()) == "initial"
    assert next_email_type(OutreachTracking(last_email_type="initial")) == "followup_1"
    assert next_email_type(OutreachTracking(last_email_type="followup_1")) == "followup_2"


def test_tracking_round_trips_through_a_store_row() -> None:
    tracking = OutreachTracking(
        status="contacted",
        last_email_type="initial",
        last_email_at=SENT,
        next_followup_at=date(2026, 10, 22),
        notes="Ring efter mässan",
    )
    assert tracking_from_row(tracking_patch(tracking)) == tracking


def test_store_row_without_tracking_columns_reads_as_new() -> None:
    scored = scored_from_store_row({"organization_number": "5560000001", "name": "Test AB"})
    assert scored.tracking == OutreachTracking()


def test_unknown_status_falls_back_to_new() -> None:
    assert tracking_from_row({"outreach_status": "weird"}).status == "new"


def test_table_shows_status_last_email_and_followup() -> None:
    scored = _company("5560000001").model_copy(
        update={"tracking": after_email(OutreachTracking(), _email("initial"))}
    )
    assert tracking_columns(scored) == {
        "Contact status": "Contacted",
        "Last email": "2026-10-15 · Initial",
        "Sent to": "andre@example.se",
        "Follow-up": "2026-10-22",
    }
    assert tracking_columns(_company("5560000002"))["Contact status"] == ""


def test_outreach_filter_picks_status_and_due_followups() -> None:
    contacted = _company("5560000001").model_copy(
        update={
            "tracking": OutreachTracking(status="contacted", next_followup_at=date(2026, 10, 22))
        }
    )
    fresh = _company("5560000002")
    companies = [contacted, fresh]
    by_status = filter_analyzed(companies, AnalyzedFilters(outreach="contacted"))
    assert by_status == [contacted]
    due = filter_analyzed(companies, AnalyzedFilters(outreach="due"), today=date(2026, 10, 23))
    assert due == [contacted]
    assert filter_analyzed(companies, AnalyzedFilters(outreach="new")) == [fresh]


def test_with_tracking_updates_only_the_matching_company() -> None:
    result = SearchResult(
        companies=[_company("5560000001"), _company("5560000002")],
        summary=SearchSummary(fetched=2, matched=2, incomplete=0),
    )
    updated = with_tracking(result, "5560000002", OutreachTracking(status="replied"))
    assert [item.tracking.status for item in updated.companies] == ["new", "replied"]


def test_update_tracking_patches_one_company() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(204)

    store = _store(handler)
    outcome = store.update_tracking("5560000001", OutreachTracking(status="replied"))
    assert outcome.error == ""
    assert seen[0].method == "PATCH"
    assert seen[0].url.params["organization_number"] == "eq.5560000001"
    assert json.loads(seen[0].content)["outreach_status"] == "replied"


def test_log_email_posts_to_the_email_log() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(201)

    outcome = _store(handler).log_email(_email("initial"))
    assert outcome.error == ""
    assert seen[0].url.path.endswith("/outreach_emails")
    payload = json.loads(seen[0].content)
    assert payload["email_type"] == "initial"
    assert payload["subject"] == "Ortviken inifrån?"


def test_list_sent_emails_reads_newest_first() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["order"] == "sent_at.desc"
        row = {
            "organization_number": "5560000001",
            "recipient_email": "andre@example.se",
            "recipient_name": "André",
            "email_type": "initial",
            "sent_at": "2026-10-15T12:21:44+00:00",
            "subject": "Ortviken inifrån?",
            "body": "Hej André,",
            "gmail_thread_url": None,
        }
        return httpx.Response(200, json=[row])

    emails = _store(handler).list_sent_emails("5560000001")
    assert len(emails) == 1
    assert emails[0].recipient_name == "André"
    assert emails[0].sent_at.year == 2026


def _store(handler) -> HttpCompanyStore:  # type: ignore[no-untyped-def]
    return HttpCompanyStore(
        "https://example.supabase.co",
        "secret",
        transport=httpx.MockTransport(handler),
    )


def _email(email_type: str) -> SentEmail:
    return SentEmail(
        organization_number="5560000001",
        recipient_email="andre@example.se",
        recipient_name="André",
        email_type=email_type,
        sent_at=SENT,
        subject="Ortviken inifrån?",
        body="Hej André,",
    )


def _company(org: str) -> ScoredCompany:
    return ScoredCompany(
        company=Company(organization_number=org, name=f"Test {org}"),
        score=10,
        reasons=[],
    )
