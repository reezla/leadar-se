-- One named decision-maker per company (VD, owner or technical head), next to the generic inbox.
alter table public.companies
  add column if not exists decision_maker_name text,
  add column if not exists decision_maker_title text,
  add column if not exists decision_maker_email text;
