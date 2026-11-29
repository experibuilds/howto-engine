-- HowTo — initial schema: config (portal-editable, versioned), engine logs, feedback, waitlist
create extension if not exists pgcrypto;

-- ───────── admins (portal access) ─────────
create table public.admins (
  user_id uuid primary key references auth.users(id) on delete cascade,
  created_at timestamptz not null default now()
);
create or replace function public.is_admin() returns boolean
language sql stable security definer set search_path = public as
$$ select exists (select 1 from public.admins where user_id = auth.uid()) $$;

-- ───────── config tables ─────────
create table public.regions (
  code text primary key,                 -- DE, PK
  name text not null,
  currency text not null,
  default_lang text not null,
  langs text[] not null,
  enabled boolean not null default true,
  updated_at timestamptz not null default now()
);

create table public.cities (
  id bigint generated always as identity primary key,
  region text not null references public.regions(code),
  name text not null,
  aliases text[] not null default '{}',
  lat double precision, lng double precision,
  unique (region, name)
);

create table public.intent_types (
  key text primary key,                  -- buy_new, sell, government …
  label jsonb not null,                  -- {"en": "...", "de": "...", "ur": "...", "roman_ur": "..."}
  source_group text not null,            -- which source list it uses: shop, marketplace, rent, howto, gov, legal, business, travel, services, learn
  sort int not null default 0,
  enabled boolean not null default true
);

create table public.sources (
  id bigint generated always as identity primary key,
  region text not null references public.regions(code),
  domain text not null,                  -- may include a path: reddit.com/r/germany
  name text not null,
  groups text[] not null,                -- source_group keys it serves
  kind text not null check (kind in ('marketplace','shop','comparison','classifieds','forum','social','gov','legal','news','directory','travel','education','services')),
  trust real not null default 0.7 check (trust between 0 and 1),
  access text not null default 'search_index' check (access in ('search_index','official_api')),
  status text not null default 'active' check (status in ('active','suggested','rejected','paused')),
  note text,
  suggested_by_feedback bigint,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (region, domain)
);

create table public.ranking_weights (
  id bigint generated always as identity primary key,
  region text references public.regions(code),     -- null = all regions
  intent text references public.intent_types(key), -- null = all intents
  weights jsonb not null,                -- {"relevance":.3,"price":.25,...}
  updated_at timestamptz not null default now(),
  unique nulls not distinct (region, intent)
);

create table public.prompts (
  key text primary key,                  -- intent_parse, extract, answer
  body text not null,
  model_role text not null default 'fast',
  updated_at timestamptz not null default now()
);

create table public.models (
  id bigint generated always as identity primary key,
  role text not null,                    -- fast | extract | vision
  provider text not null,                -- groq | openrouter | gemini
  model text not null,
  priority int not null,                 -- lower = tried first
  enabled boolean not null default true,
  unique (role, provider, model)
);

create table public.settings (            -- feature flags, limits, misc (server-driven)
  key text primary key,
  value jsonb not null,
  kind text not null default 'setting' check (kind in ('flag','limit','setting')),
  description text,
  updated_at timestamptz not null default now()
);

create table public.ui_texts (
  key text not null,
  lang text not null,                    -- en, de, ur, roman_ur
  text text not null,
  updated_at timestamptz not null default now(),
  primary key (key, lang)
);

create table public.theme_tokens (
  mode text primary key check (mode in ('dark','light','motion','type')),
  tokens jsonb not null,
  updated_at timestamptz not null default now()
);

-- ───────── versioning / rollback for every config table ─────────
create table public.config_history (
  id bigint generated always as identity primary key,
  table_name text not null,
  op text not null,
  row_key text not null,
  old_row jsonb,
  new_row jsonb,
  changed_by uuid default auth.uid(),
  changed_at timestamptz not null default now()
);

create or replace function public.log_config_change() returns trigger
language plpgsql security definer set search_path = public as $$
declare k text;
begin
  if tg_op = 'UPDATE' and to_jsonb(new) ? 'updated_at' then new.updated_at := now(); end if;
  k := coalesce(
    to_jsonb(coalesce(new, old)) ->> 'key',
    to_jsonb(coalesce(new, old)) ->> 'code',
    to_jsonb(coalesce(new, old)) ->> 'mode',
    to_jsonb(coalesce(new, old)) ->> 'id');
  if tg_table_name = 'ui_texts' then k := k || ':' || (to_jsonb(coalesce(new, old)) ->> 'lang'); end if;
  insert into public.config_history (table_name, op, row_key, old_row, new_row)
  values (tg_table_name, tg_op, k,
          case when tg_op <> 'INSERT' then to_jsonb(old) end,
          case when tg_op <> 'DELETE' then to_jsonb(new) end);
  return coalesce(new, old);
end $$;

do $$
declare t text;
begin
  foreach t in array array['regions','cities','intent_types','sources','ranking_weights','prompts','models','settings','ui_texts','theme_tokens'] loop
    execute format('create trigger %I before insert or update or delete on public.%I for each row execute function public.log_config_change()', t || '_history', t);
  end loop;
end $$;

-- roll one history entry back (portal "undo")
create or replace function public.rollback_config(history_id bigint) returns void
language plpgsql security definer set search_path = public as $$
declare h public.config_history; pk text;
begin
  if not public.is_admin() then raise exception 'admins only'; end if;
  select * into h from public.config_history where id = history_id;
  if h.id is null then raise exception 'unknown history id'; end if;
  pk := case h.table_name when 'regions' then 'code' when 'theme_tokens' then 'mode'
        when 'prompts' then 'key' when 'settings' then 'key' when 'intent_types' then 'key'
        when 'ui_texts' then 'key,lang' else 'id' end;
  if h.op = 'INSERT' then
    execute format('delete from public.%I where (%s) = (select %s from jsonb_populate_record(null::public.%I, $1))', h.table_name, pk, pk, h.table_name) using h.new_row;
  else
    execute format('delete from public.%I where (%s) = (select %s from jsonb_populate_record(null::public.%I, $1))', h.table_name, pk, pk, h.table_name) using h.old_row;
    execute format('insert into public.%I overriding system value select * from jsonb_populate_record(null::public.%I, $1)', h.table_name, h.table_name) using h.old_row;
  end if;
end $$;

-- ───────── engine logs, answers, feedback ─────────
create table public.queries (
  id uuid primary key default gen_random_uuid(),
  device_id text,                        -- anonymous install id
  user_id uuid references auth.users(id),
  text text not null,
  lang text,
  region text references public.regions(code),
  city text,
  lat double precision, lng double precision,
  intent jsonb,
  clarifying_question text,
  sources_used text[],
  results_found int,
  models text[],
  tokens int,
  latency_ms int,
  error text,
  created_at timestamptz not null default now()
);
create index on public.queries (created_at desc);
create index on public.queries (region, created_at desc);

create table public.answers (
  id bigint generated always as identity primary key,
  query_id uuid not null references public.queries(id) on delete cascade,
  rank int not null,                     -- 1 = top pick
  title text, url text, source_domain text,
  price numeric, currency text, location text, distance_km real,
  score int, metrics jsonb, why text, steps jsonb,
  created_at timestamptz not null default now()
);
create index on public.answers (query_id);

create table public.feedback (
  id bigint generated always as identity primary key,
  query_id uuid not null references public.queries(id) on delete cascade,
  answer_id bigint references public.answers(id) on delete set null,
  kind text not null check (kind in ('acted','found_better','know_better','wrong','not_local')),
  better_url text,
  note text,
  device_id text,
  created_at timestamptz not null default now()
);
create index on public.feedback (kind, created_at desc);

create table public.answer_cache (
  cache_key text primary key,            -- hash(normalized query + region + city + lang)
  response jsonb not null,
  expires_at timestamptz not null
);

create table public.waitlist (
  id bigint generated always as identity primary key,
  email text not null unique check (email ~* '^[^@\s]+@[^@\s]+\.[^@\s]+$'),
  region text,
  lang text,
  created_at timestamptz not null default now()
);

-- key metric: % acted on top pick vs found better
create or replace view public.metrics_daily with (security_invoker = true) as
select date_trunc('day', q.created_at) as day, q.region,
  count(distinct q.id) as queries,
  count(distinct f.query_id) filter (where f.kind = 'acted') as acted,
  count(distinct f.query_id) filter (where f.kind in ('found_better','know_better')) as found_better,
  round(avg(q.latency_ms)) as avg_latency_ms
from public.queries q left join public.feedback f on f.query_id = q.id
group by 1, 2;

-- ───────── RLS ─────────
do $$
declare t text;
begin
  foreach t in array array['admins','regions','cities','intent_types','sources','ranking_weights','prompts','models','settings','ui_texts','theme_tokens','config_history','queries','answers','feedback','answer_cache','waitlist'] loop
    execute format('alter table public.%I enable row level security', t);
  end loop;
  -- app may read public config; admins may write it
  foreach t in array array['regions','cities','intent_types','ui_texts','theme_tokens'] loop
    execute format('create policy "public read" on public.%I for select using (true)', t);
    execute format('create policy "admin write" on public.%I for all using (public.is_admin()) with check (public.is_admin())', t);
  end loop;
  -- internal config: admins only (engine uses service role)
  foreach t in array array['sources','ranking_weights','prompts','models','settings','config_history','queries','answers','feedback','answer_cache','waitlist'] loop
    execute format('create policy "admin all" on public.%I for all using (public.is_admin()) with check (public.is_admin())', t);
  end loop;
end $$;
create policy "admins see self" on public.admins for select using (user_id = auth.uid());
create policy "anyone joins waitlist" on public.waitlist for insert with check (true);
-- public feature flags readable by the app
create policy "public flags" on public.settings for select using (kind = 'flag');
