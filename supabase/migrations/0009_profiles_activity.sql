-- HowTo — usernames (#9) + account activity (#10)
-- Usernames are private (user + admins only). The app never writes them directly: only set_username() via the engine.

-- ───────── profiles ─────────
create table if not exists public.profiles (
  user_id uuid primary key references auth.users(id) on delete cascade,
  username text,
  username_changed_at timestamptz,          -- null until the first real change (the first pick is free)
  username_locked boolean not null default false,
  is_anonymous boolean,
  device_id text,
  app_version text,
  platform text,
  created_at timestamptz not null default now(),
  last_seen_at timestamptz,
  last_question_at timestamptz,
  last_feedback_at timestamptz,
  constraint username_format check (username is null or username ~ '^[A-Za-z][A-Za-z0-9_.]{2,19}$')
);
create unique index if not exists profiles_username_lower on public.profiles (lower(username));
create index if not exists profiles_last_seen on public.profiles (last_seen_at desc nulls last);

create table if not exists public.username_holds (     -- old names held so nobody grabs them right away
  username_lower text primary key,
  user_id uuid,
  held_until timestamptz not null,
  reason text
);

create table if not exists public.username_history (
  id bigint generated always as identity primary key,
  user_id uuid not null,
  old_username text,
  new_username text,
  by_admin boolean not null default false,
  created_at timestamptz not null default now()
);
create index if not exists username_history_user on public.username_history (user_id, created_at desc);

create table if not exists public.username_blocklist (
  term text primary key,                    -- lower case
  match text not null default 'contains' check (match in ('exact','contains')),
  note text
);

-- ───────── app events (no content, only kind + timestamps) ─────────
create table if not exists public.app_events (
  id bigint generated always as identity primary key,
  user_id uuid,
  device_id text,
  kind text not null check (kind in ('app_open','history_open','limit_hit')),
  app_version text,
  platform text,
  created_at timestamptz not null default now()
);
create index if not exists app_events_user on public.app_events (user_id, created_at desc);
create index if not exists app_events_kind on public.app_events (kind, created_at desc);
create index if not exists queries_user on public.queries (user_id, created_at desc);

-- ───────── settings (portal-editable) ─────────
insert into public.settings (key, value, kind, description) values
 ('username_change_days', '30', 'limit', 'days a user must wait between username changes (the first pick is free)'),
 ('username_hold_days', '14', 'limit', 'days an old username stays reserved after a change or account deletion'),
 ('default_region', '"DE"', 'setting', 'country used when the request has no country, city, location or written currency (language is never used)'),
 ('fx_rates', '{"EUR_PKR": 320}', 'setting', 'exchange rates to convert a budget written in another currency (e.g. 1 lakh while in Germany)')
on conflict (key) do nothing;

-- reserved / impersonation (contains), short reserved words (exact), and a starter profanity list (contains; extend in the portal)
insert into public.username_blocklist (term, match, note) values
 ('admin','contains','staff'),('howto','contains','staff'),('support','contains','staff'),('moderator','contains','staff'),
 ('official','contains','staff'),('staff','contains','staff'),('sysadmin','contains','staff'),('experibuild','contains','staff'),
 ('system','exact','reserved'),('root','exact','reserved'),('null','exact','reserved'),('undefined','exact','reserved'),
 ('team','exact','reserved'),('help','exact','reserved'),('api','exact','reserved'),('www','exact','reserved'),
 ('mod','exact','reserved'),('owner','exact','reserved'),('anonymous','exact','reserved'),('me','exact','reserved'),
 ('fuck','contains','en'),('shit','contains','en'),('bitch','contains','en'),('cunt','contains','en'),
 ('pussy','contains','en'),('whore','contains','en'),('slut','contains','en'),('nigg','contains','en'),
 ('porn','contains','en'),('nazi','contains','en'),('hitler','contains','en'),('retard','contains','en'),
 ('fotze','contains','de'),('hurensohn','contains','de'),('wichser','contains','de'),('arschloch','contains','de'),
 ('schlampe','contains','de'),('missgeburt','contains','de'),('spast','contains','de'),('kanake','contains','de'),
 ('bhenchod','contains','ur'),('behenchod','contains','ur'),('madarchod','contains','ur'),
 ('maderchod','contains','ur'),('chutiya','contains','ur'),('chootiya','contains','ur'),('harami','contains','ur'),
 ('kutta','contains','ur'),('kutti','contains','ur'),('gandu','contains','ur'),('bhosd','contains','ur'),
 ('choot','contains','ur'),('haramzada','contains','ur'),('kanjar','contains','ur')
on conflict (term) do nothing;

-- ───────── username rules ─────────
create or replace function public.username_problem(p_name text, p_user uuid) returns text
language plpgsql stable security definer set search_path = public as $$
declare
  n text := lower(coalesce(p_name, ''));
  flat text;
begin
  if n !~ '^[a-z][a-z0-9_.]{2,19}$' then return 'format'; end if;
  if n like '%..%' or n like '%.' then return 'format'; end if;
  if n ~ '[0-9]{7,}' then return 'looks_like_contact'; end if;                     -- phone numbers
  if n ~ '(^www\.|https?|\.(com|de|pk|net|org|io|app|info|me|co)$|gmail|hotmail|yahoo|outlook)' then return 'looks_like_contact'; end if;
  flat := translate(replace(replace(n, '_', ''), '.', ''), '013457@$', 'oieastas');
  if exists (select 1 from public.username_blocklist b
             where (b.match = 'exact' and (b.term = n or b.term = flat))
                or (b.match = 'contains' and (position(b.term in flat) > 0 or position(b.term in n) > 0))) then
    return 'not_allowed';
  end if;
  if exists (select 1 from public.profiles p where lower(p.username) = n and p.user_id is distinct from p_user) then return 'taken'; end if;
  if exists (select 1 from public.username_holds h where h.username_lower = n and h.held_until > now()
             and (h.user_id is null or h.user_id is distinct from p_user)) then return 'taken'; end if;
  return null;
end $$;

create or replace function public.username_available(p_name text) returns jsonb
language sql stable security definer set search_path = public as $$
  select jsonb_build_object('available', public.username_problem(p_name, null) is null,
                            'reason', public.username_problem(p_name, null));
$$;

create or replace function public.set_username(p_user uuid, p_name text, p_admin boolean default false) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  prof public.profiles;
  days int := coalesce((select (value #>> '{}')::int from public.settings where key = 'username_change_days'), 30);
  hold int := coalesce((select (value #>> '{}')::int from public.settings where key = 'username_hold_days'), 14);
  problem text;
  next_at timestamptz;
begin
  insert into public.profiles (user_id) values (p_user) on conflict (user_id) do nothing;
  select * into prof from public.profiles where user_id = p_user for update;
  if prof.username is not distinct from p_name then
    return jsonb_build_object('ok', true, 'username', prof.username,
      'next_change_at', case when prof.username_changed_at is null then null else prof.username_changed_at + make_interval(days => days) end);
  end if;
  if prof.username_locked and not p_admin then return jsonb_build_object('ok', false, 'error', 'locked'); end if;
  if not p_admin and prof.username is not null and prof.username_changed_at is not null
     and prof.username_changed_at > now() - make_interval(days => days) then
    return jsonb_build_object('ok', false, 'error', 'cooldown', 'next_change_at', prof.username_changed_at + make_interval(days => days));
  end if;
  problem := public.username_problem(p_name, p_user);
  if problem is not null and not (p_admin and problem = 'not_allowed') then
    return jsonb_build_object('ok', false, 'error', problem);
  end if;
  begin
    update public.profiles
       set username = p_name,
           username_changed_at = case when prof.username is null then null else now() end
     where user_id = p_user;
  exception when unique_violation then
    return jsonb_build_object('ok', false, 'error', 'taken');
  end;
  if prof.username is not null then
    insert into public.username_holds (username_lower, user_id, held_until, reason)
    values (lower(prof.username), p_user, now() + make_interval(days => hold), 'changed')
    on conflict (username_lower) do update set user_id = excluded.user_id, held_until = excluded.held_until, reason = excluded.reason;
  end if;
  delete from public.username_holds where username_lower = lower(p_name) and user_id = p_user;
  insert into public.username_history (user_id, old_username, new_username, by_admin) values (p_user, prof.username, p_name, p_admin);
  next_at := case when prof.username is null then null else now() + make_interval(days => days) end;
  return jsonb_build_object('ok', true, 'username', p_name, 'next_change_at', next_at);
end $$;

-- admins rename from the portal (bypasses cooldown and lock)
create or replace function public.admin_set_username(p_user uuid, p_name text) returns jsonb
language plpgsql security definer set search_path = public as $$
begin
  if not public.is_admin() then raise exception 'admins only'; end if;
  return public.set_username(p_user, p_name, true);
end $$;

-- delete-my-data: free the profile, keep the name held for the hold period
create or replace function public.delete_profile(p_user uuid) returns void
language plpgsql security definer set search_path = public as $$
declare
  hold int := coalesce((select (value #>> '{}')::int from public.settings where key = 'username_hold_days'), 14);
  u text;
begin
  select username into u from public.profiles where user_id = p_user;
  if u is not null then
    insert into public.username_holds (username_lower, user_id, held_until, reason)
    values (lower(u), null, now() + make_interval(days => hold), 'deleted')
    on conflict (username_lower) do update set user_id = null, held_until = excluded.held_until, reason = 'deleted';
  end if;
  delete from public.app_events where user_id = p_user;
  delete from public.username_history where user_id = p_user;
  delete from public.profiles where user_id = p_user;
end $$;

-- ───────── activity ─────────
create or replace function public.touch_activity(p_user uuid, p_device text, p_kind text, p_version text, p_platform text,
                                                 p_anonymous boolean) returns void
language plpgsql security definer set search_path = public as $$
begin
  if p_user is not null then
    insert into public.profiles (user_id, device_id, app_version, platform, is_anonymous, last_seen_at)
    values (p_user, p_device, p_version, p_platform, p_anonymous, case when p_kind = 'limit_hit' then null else now() end)
    on conflict (user_id) do update set
      device_id = coalesce(excluded.device_id, profiles.device_id),
      app_version = coalesce(excluded.app_version, profiles.app_version),
      platform = coalesce(excluded.platform, profiles.platform),
      is_anonymous = coalesce(excluded.is_anonymous, profiles.is_anonymous),
      last_seen_at = coalesce(excluded.last_seen_at, profiles.last_seen_at);
  end if;
  -- app_open is throttled to 1 per 30 min per account/device (the app throttles too)
  if p_kind = 'app_open' and exists (
      select 1 from public.app_events e where e.kind = 'app_open' and e.created_at > now() - interval '30 minutes'
        and ((p_user is not null and e.user_id = p_user) or (p_user is null and e.device_id = p_device))) then
    return;
  end if;
  insert into public.app_events (user_id, device_id, kind, app_version, platform)
  values (p_user, p_device, p_kind, p_version, p_platform);
end $$;

create or replace function public.on_query_activity() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  if new.user_id is not null then
    insert into public.profiles (user_id, device_id, last_question_at, last_seen_at) values (new.user_id, new.device_id, new.created_at, new.created_at)
    on conflict (user_id) do update set last_question_at = greatest(profiles.last_question_at, excluded.last_question_at),
                                        last_seen_at = greatest(profiles.last_seen_at, excluded.last_seen_at);
  end if;
  return null;
end $$;
drop trigger if exists queries_activity on public.queries;
create trigger queries_activity after insert on public.queries for each row execute function public.on_query_activity();

create or replace function public.on_feedback_activity() returns trigger
language plpgsql security definer set search_path = public as $$
declare uid uuid;
begin
  if new.kind = 'opened' then return null; end if;
  select user_id into uid from public.queries where id = new.query_id;
  if uid is not null then
    insert into public.profiles (user_id, last_feedback_at) values (uid, new.created_at)
    on conflict (user_id) do update set last_feedback_at = greatest(profiles.last_feedback_at, excluded.last_feedback_at);
  end if;
  return null;
end $$;
drop trigger if exists feedback_activity on public.feedback;
create trigger feedback_activity after insert on public.feedback for each row execute function public.on_feedback_activity();

-- backfill profiles for accounts that already asked something
insert into public.profiles (user_id, device_id, created_at, last_question_at, last_seen_at)
select q.user_id, (array_agg(q.device_id order by q.created_at desc))[1], min(q.created_at), max(q.created_at), max(q.created_at)
from public.queries q join auth.users u on u.id = q.user_id
group by q.user_id
on conflict (user_id) do nothing;

-- ───────── portal views ─────────
create or replace view public.account_activity with (security_invoker = true) as
with q as (
  select q.user_id,
    min(q.created_at) as first_question_at,
    count(*) filter (where q.created_at >= date_trunc('day', now())) as questions_today,
    count(*) filter (where q.created_at >= now() - interval '7 days') as questions_7d,
    count(*) filter (where q.created_at >= now() - interval '30 days') as questions_30d,
    count(*) as questions_all,
    count(*) filter (where q.cached) as cached_all,
    count(*) filter (where not q.cached and q.error is null and q.clarifying_question is null
                     and exists (select 1 from public.answers a where a.query_id = q.id)) as fresh_all,
    count(*) filter (where not q.cached and q.error is null and q.clarifying_question is null
                     and not exists (select 1 from public.answers a where a.query_id = q.id)) as no_result_all
  from public.queries q where q.user_id is not null group by q.user_id
), lastq as (
  select distinct on (user_id) user_id, text as last_question, region, city, lang
  from public.queries where user_id is not null order by user_id, created_at desc
), f as (
  select q.user_id,
    count(*) filter (where f.kind <> 'opened' and f.created_at >= now() - interval '7 days') as feedback_7d,
    count(*) filter (where f.kind = 'acted') as fb_went_with_it,
    count(*) filter (where f.kind in ('know_better','found_better')) as fb_know_better,
    count(*) filter (where f.kind in ('wrong','not_local')) as fb_negative,
    count(*) filter (where f.kind = 'opened') as fb_opened_link
  from public.feedback f join public.queries q on q.id = f.query_id where q.user_id is not null group by q.user_id
), e as (
  select user_id,
    count(*) filter (where kind = 'app_open' and created_at >= now() - interval '7 days') as opens_7d,
    count(*) filter (where kind = 'app_open' and created_at >= now() - interval '30 days') as opens_30d,
    count(*) filter (where kind = 'history_open') as history_reopens,
    count(*) filter (where kind = 'limit_hit') as limit_hits,
    count(*) filter (where kind = 'limit_hit' and created_at >= now() - interval '30 days') as limit_hits_30d
  from public.app_events where user_id is not null group by user_id
)
select p.user_id, p.user_id::text as user_key, p.username, p.username_locked, p.is_anonymous, p.platform, p.app_version,
  least(p.created_at, q.first_question_at) as first_seen_at,
  p.last_seen_at, p.last_question_at, p.last_feedback_at,
  lastq.last_question, lastq.region, lastq.city, lastq.lang,
  coalesce(q.questions_today, 0) as questions_today, coalesce(q.questions_7d, 0) as questions_7d,
  coalesce(q.questions_30d, 0) as questions_30d, coalesce(q.questions_all, 0) as questions_all,
  coalesce(q.fresh_all, 0) as fresh_all, coalesce(q.cached_all, 0) as cached_all, coalesce(q.no_result_all, 0) as no_result_all,
  coalesce(f.feedback_7d, 0) as feedback_7d, coalesce(f.fb_went_with_it, 0) as fb_went_with_it,
  coalesce(f.fb_know_better, 0) as fb_know_better, coalesce(f.fb_negative, 0) as fb_negative,
  coalesce(f.fb_opened_link, 0) as fb_opened_link,
  coalesce(e.opens_7d, 0) as opens_7d, coalesce(e.opens_30d, 0) as opens_30d,
  coalesce(e.history_reopens, 0) as history_reopens, coalesce(e.limit_hits, 0) as limit_hits,
  coalesce(e.limit_hits_30d, 0) as limit_hits_30d,
  coalesce(rc.count, 0) as used_today,
  coalesce(al.plan, 'free') as plan, al.daily_queries as limit_override
from public.profiles p
left join q on q.user_id = p.user_id
left join lastq on lastq.user_id = p.user_id
left join f on f.user_id = p.user_id
left join e on e.user_id = p.user_id
left join public.account_limits al on al.subject = p.user_id::text
left join public.rate_counters rc on rc.key = 'sub:' || p.user_id::text
      and rc.window_start = to_timestamp(floor(extract(epoch from now()) / 86400) * 86400);

create or replace view public.activity_daily with (security_invoker = true) as
with days as (select generate_series(current_date - 29, current_date, interval '1 day')::date as day),
act as (
  select created_at::date as day, user_id from public.app_events where user_id is not null and kind = 'app_open'
  union all
  select created_at::date, user_id from public.queries where user_id is not null
)
select d.day,
  (select count(distinct a.user_id) from act a where a.day = d.day) as active_users,
  (select count(*) from public.profiles p where p.created_at::date = d.day) as new_users,
  (select count(*) from public.queries q where q.created_at::date = d.day and q.user_id is not null) as questions,
  (select count(*) from public.app_events e where e.created_at::date = d.day and e.kind = 'app_open') as app_opens
from days d order by d.day;

-- ───────── access ─────────
alter table public.profiles enable row level security;
alter table public.username_holds enable row level security;
alter table public.username_history enable row level security;
alter table public.username_blocklist enable row level security;
alter table public.app_events enable row level security;
drop policy if exists "admin all" on public.profiles;
create policy "admin all" on public.profiles for all using (public.is_admin()) with check (public.is_admin());
drop policy if exists "admin all" on public.username_holds;
create policy "admin all" on public.username_holds for all using (public.is_admin()) with check (public.is_admin());
drop policy if exists "admin all" on public.username_history;
create policy "admin all" on public.username_history for all using (public.is_admin()) with check (public.is_admin());
drop policy if exists "admin all" on public.username_blocklist;
create policy "admin all" on public.username_blocklist for all using (public.is_admin()) with check (public.is_admin());
drop policy if exists "admin all" on public.app_events;
create policy "admin all" on public.app_events for all using (public.is_admin()) with check (public.is_admin());
grant select, insert, update, delete on public.profiles, public.username_holds, public.username_history,
  public.username_blocklist, public.app_events to authenticated;
grant select on public.account_activity, public.activity_daily to authenticated;

revoke all on function public.username_problem(text, uuid), public.username_available(text),
  public.set_username(uuid, text, boolean), public.delete_profile(uuid),
  public.touch_activity(uuid, text, text, text, text, boolean) from public, anon, authenticated;
grant execute on function public.username_problem(text, uuid), public.username_available(text),
  public.set_username(uuid, text, boolean), public.delete_profile(uuid),
  public.touch_activity(uuid, text, text, text, text, boolean) to service_role;
revoke all on function public.admin_set_username(uuid, text) from public, anon;
grant execute on function public.admin_set_username(uuid, text) to authenticated;
