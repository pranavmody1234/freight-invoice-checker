-- Paste into the Supabase SQL Editor and run once.
create table contract_rates (
  id bigint generated always as identity primary key,
  carrier text not null, origin text not null, destination text not null,
  min_weight_lb int not null, max_weight_lb int not null,
  base_rate numeric(10,2) not null, fuel_pct numeric(5,2) not null
);
create table contract_fees (
  id bigint generated always as identity primary key,
  carrier text not null, fee_type text not null, amount numeric(10,2) not null,
  unique (carrier, fee_type)
);
-- invoice_number is not unique on purpose: duplicates are something you must catch.
create table invoices (
  id bigint generated always as identity primary key,
  file text not null unique, invoice_number text, carrier text, invoice_date date,
  origin text, destination text, weight_lb numeric(10,2), total numeric(10,2),
  status text not null default 'needs_review'
    check (status in ('needs_review', 'approved', 'disputed')),
  input_tokens int, output_tokens int, created_at timestamptz not null default now()
);
create table invoice_charges (
  id bigint generated always as identity primary key,
  invoice_id bigint not null references invoices(id) on delete cascade,
  charge_type text not null, amount numeric(10,2) not null
);
create table findings (
  id bigint generated always as identity primary key,
  invoice_id bigint not null references invoices(id) on delete cascade,
  issue text not null, overcharge numeric(10,2)
);
-- Blocks public API access. Connect from Python with your database connection string.
alter table contract_rates enable row level security;
alter table contract_fees enable row level security;
alter table invoices enable row level security;
alter table invoice_charges enable row level security;
alter table findings enable row level security;
