create table public.corporate_actions (
  id uuid not null default extensions.uuid_generate_v4 (),
  symbol text not null,
  action_type text not null,
  ex_date date not null,
  record_date date null,
  announcement_date date null,
  ratio numeric null,
  amount numeric null,
  notes text null,
  source text null,
  bse_ann_id text null,
  created_at timestamp with time zone not null default now(),
  constraint corporate_actions_pkey primary key (id),
  constraint corporate_actions_symbol_action_type_ex_date_key unique (symbol, action_type, ex_date)
) TABLESPACE pg_default;

create index IF not exists idx_corp_actions_symbol_date on public.corporate_actions using btree (symbol, ex_date desc) TABLESPACE pg_default;


create table public.daily_prices (
  symbol text not null,
  date date not null,
  open numeric not null,
  high numeric not null,
  low numeric not null,
  close numeric not null,
  adj_close numeric null,
  volume bigint not null,
  delivery_qty bigint null,
  delivery_pct numeric null,
  vwap numeric null,
  source text not null default 'yfinance'::text,
  created_at timestamp with time zone not null default now(),
  updated_at timestamp with time zone not null default now(),
  constraint daily_prices_pkey primary key (symbol, date)
) TABLESPACE pg_default;

create index IF not exists idx_daily_prices_symbol on public.daily_prices using btree (symbol) TABLESPACE pg_default;
create index IF not exists idx_daily_prices_date on public.daily_prices using btree (date desc) TABLESPACE pg_default;


create table public.fundamentals (
  id uuid not null default extensions.uuid_generate_v4 (),
  symbol text not null,
  report_date date not null,
  report_type text not null default 'quarterly'::text,
  pe_ratio numeric null,
  pb_ratio numeric null,
  ps_ratio numeric null,
  ev_ebitda numeric null,
  market_cap numeric null,
  enterprise_value numeric null,
  revenue numeric null,
  net_income numeric null,
  ebitda numeric null,
  eps numeric null,
  roe numeric null,
  roce numeric null,
  debt_to_equity numeric null,
  current_ratio numeric null,
  revenue_growth numeric null,
  earnings_growth numeric null,
  source text not null default 'screener'::text,
  created_at timestamp with time zone not null default now(),
  constraint fundamentals_pkey primary key (id),
  constraint fundamentals_symbol_report_date_report_type_key unique (symbol, report_date, report_type)
) TABLESPACE pg_default;

create index IF not exists idx_fundamentals_symbol_date on public.fundamentals using btree (symbol, report_date desc) TABLESPACE pg_default;


create table public.ingestion_log (
  id uuid not null default extensions.uuid_generate_v4 (),
  job_name text not null,
  run_at timestamp with time zone not null default now(),
  status text not null,
  symbols_attempted integer null,
  rows_inserted integer null default 0,
  rows_updated integer null default 0,
  rows_skipped integer null default 0,
  error_msg text null,
  duration_secs numeric null,
  metadata jsonb null,
  constraint ingestion_log_pkey primary key (id)
) TABLESPACE pg_default;

create index IF not exists idx_ingestion_log_job on public.ingestion_log using btree (job_name, run_at desc) TABLESPACE pg_default;


create view public.latest_prices as
select
  nc.symbol,
  nc.name,
  nc.sector,
  dp.date,
  dp.close,
  dp.adj_close,
  dp.volume,
  dp.delivery_pct,
  dp.vwap
from
  nifty_constituents nc
  join daily_prices dp on dp.symbol = nc.symbol
where
  nc.is_active = true
  and dp.date = (
    (
      select
        max(d2.date) as max
      from
        daily_prices d2
      where
        d2.symbol = nc.symbol
    )
  );


create table public.news_events (
  id uuid not null default extensions.uuid_generate_v4 (),
  symbol text null,
  event_date date not null,
  published_at timestamp with time zone null,
  headline text not null,
  summary text null,
  source text not null,
  url text null,
  category text null,
  sentiment_score numeric null,
  sentiment_label text null,
  bse_ann_id text null,
  is_processed boolean not null default false,
  created_at timestamp with time zone not null default now(),
  metadata jsonb null default '{}'::jsonb,
  bse_scripcode text null,
  constraint news_events_pkey primary key (id),
  constraint uq_news_symbol_url_scrip unique (symbol, url, bse_scripcode)
) TABLESPACE pg_default;

create index IF not exists idx_news_symbol_date on public.news_events using btree (symbol, event_date desc) TABLESPACE pg_default;

create index IF not exists idx_news_date on public.news_events using btree (event_date desc) TABLESPACE pg_default;

create index IF not exists idx_news_unprocessed on public.news_events using btree (is_processed) TABLESPACE pg_default
where
  (is_processed = false);

create unique INDEX IF not exists uq_news_bse_ann_id on public.news_events using btree (bse_ann_id) TABLESPACE pg_default
where
  (bse_ann_id is not null);

create unique INDEX IF not exists uq_news_rss on public.news_events using btree (source, event_date, headline) TABLESPACE pg_default
where
  (bse_ann_id is null);


create table public.nifty_constituents (
  symbol text not null,
  name text not null,
  sector text null,
  industry text null,
  index_name text not null default 'NIFTY100'::text,
  added_date date null,
  removed_date date null,
  is_active boolean not null default true,
  isin text null,
  updated_at timestamp with time zone not null default now(),
  bse_scripcode text null,
  company_name text null,
  constraint nifty_constituents_pkey primary key (symbol, index_name)
) TABLESPACE pg_default;


create view public.price_returns as
select
  symbol,
  date,
close,
adj_close,
lag(adj_close, 63) over w as close_3m_ago,
lag(adj_close, 126) over w as close_6m_ago,
lag(adj_close, 252) over w as close_1y_ago,
round(
  (
    adj_close / NULLIF(lag(adj_close, 63) over w, 0::numeric) - 1::numeric
  ) * 100::numeric,
  2
) as return_3m,
round(
  (
    adj_close / NULLIF(lag(adj_close, 126) over w, 0::numeric) - 1::numeric
  ) * 100::numeric,
  2
) as return_6m,
round(
  (
    adj_close / NULLIF(lag(adj_close, 252) over w, 0::numeric) - 1::numeric
  ) * 100::numeric,
  2
) as return_1y
from
  daily_prices
window
  w as (
    partition by
      symbol
    order by
      date
  );


create table public.score_snapshots (
  symbol text not null,
  snapshot_date date not null,
  value_score double precision null,
  momentum_score double precision null,
  sector_score double precision null,
  composite_score double precision null,
  avg_sentiment_7d double precision null,
  constraint score_snapshots_pkey primary key (symbol, snapshot_date)
) TABLESPACE pg_default;