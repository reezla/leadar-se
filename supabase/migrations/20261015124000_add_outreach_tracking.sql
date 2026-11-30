-- Outreach tracking: a status summary on each company plus one log row per sent email.
alter table public.companies
  add column if not exists outreach_status text not null default 'new',
  add column if not exists last_email_type text,
  add column if not exists last_email_at timestamptz,
  add column if not exists next_followup_at date,
  add column if not exists outreach_notes text;

alter table public.companies
  drop constraint if exists companies_outreach_status_values,
  add constraint companies_outreach_status_values
    check (
      outreach_status in (
        'new', 'contacted', 'replied', 'meeting', 'customer', 'not_interested', 'do_not_contact'
      )
    );

alter table public.companies
  drop constraint if exists companies_last_email_type_values,
  add constraint companies_last_email_type_values
    check (last_email_type is null or last_email_type in ('initial', 'followup_1', 'followup_2'));

create index if not exists companies_outreach_status_idx
  on public.companies (outreach_status);

create index if not exists companies_next_followup_at_idx
  on public.companies (next_followup_at);

create table if not exists public.outreach_emails (
  id bigint generated always as identity primary key,
  organization_number text not null
    references public.companies (organization_number) on delete cascade,
  recipient_email text not null,
  recipient_name text,
  email_type text not null,
  sent_at timestamptz not null,
  subject text not null default '',
  body text not null default '',
  gmail_thread_url text,
  created_at timestamptz not null default now(),
  constraint outreach_emails_type_values
    check (email_type in ('initial', 'followup_1', 'followup_2'))
);

create index if not exists outreach_emails_company_sent_idx
  on public.outreach_emails (organization_number, sent_at desc);

alter table public.outreach_emails enable row level security;
revoke all on table public.outreach_emails from public, anon, authenticated;
grant select, insert, update, delete on table public.outreach_emails to service_role;
grant usage, select on sequence public.outreach_emails_id_seq to service_role;
