-- HowTo — keep logs forever, open-web fallback, self-learning loop (trust, weights, examples) + training dataset

-- 1 ─ retention: 0 = keep forever (default now)
update public.settings set value = '0', description = 'days to keep query logs; 0 = forever'
 where key = 'retention_days';

create or replace function public.purge_old_data() returns void
language plpgsql security definer set search_path = public as $$
declare days int;
begin
  select coalesce((value)::text::int, 0) into days from public.settings where key = 'retention_days';
  if coalesce(days, 0) > 0 then
    delete from public.queries where created_at < now() - make_interval(days => days);
  end if;
  delete from public.answer_cache where expires_at < now();
  delete from public.rate_counters where window_start < now() - interval '2 days';
end $$;

-- 2 ─ new switches
insert into public.settings (key, value, kind, description) values
 ('open_web_fallback', 'true', 'flag', 'if whitelisted sources find nothing useful, search the wider web in that country (lower trust, labelled)'),
 ('open_web_trust', '0.35', 'setting', 'trust score given to wider-web results'),
 ('learning_enabled', 'true', 'flag', 'nightly self-learning from feedback'),
 ('learning_min_feedback', '5', 'setting', 'feedback events needed before a source trust is adjusted'),
 ('learning_min_weight_samples', '20', 'setting', 'feedback events needed per region+intent before weights are tuned'),
 ('learning_max_step', '0.05', 'setting', 'max change per weight per night'),
 ('learning_examples_per_intent', '3', 'setting', 'acted-on answers fed to the model as examples')
on conflict (key) do nothing;

alter table public.queries add column if not exists cached boolean not null default false;
alter table public.answers add column if not exists from_open_web boolean not null default false;

-- 3 ─ learning state
alter table public.sources add column if not exists trust_base real;
update public.sources set trust_base = trust where trust_base is null;
alter table public.sources add column if not exists learned_acted int not null default 0;
alter table public.sources add column if not exists learned_bad int not null default 0;

create table if not exists public.learned_examples (
  id bigint generated always as identity primary key,
  region text, intent text, lang text,
  query text not null,
  pick_title text, pick_url text, pick_why text,
  acted_count int not null default 1,
  created_at timestamptz not null default now(),
  unique (region, intent, pick_url)
);

create table if not exists public.learning_runs (
  id bigint generated always as identity primary key,
  ran_at timestamptz not null default now(),
  feedback_seen int, sources_adjusted int, weights_adjusted int, examples_added int,
  changes jsonb not null default '[]'
);

alter table public.learned_examples enable row level security;
alter table public.learning_runs enable row level security;
create policy "admin all" on public.learned_examples for all using (public.is_admin()) with check (public.is_admin());
create policy "admin all" on public.learning_runs for all using (public.is_admin()) with check (public.is_admin());

-- 3b ─ anti-manipulation: only "clean" feedback ever reaches the learner
alter table public.feedback drop constraint if exists feedback_kind_check;
alter table public.feedback add constraint feedback_kind_check
  check (kind in ('acted','found_better','know_better','wrong','not_local','opened'));

insert into public.settings (key, value, kind, description) values
 ('learning_min_distinct_accounts', '5', 'setting', 'distinct accounts needed before any learned change'),
 ('learning_max_feedback_per_account_day', '3', 'setting', 'feedback per account per day that counts for learning'),
 ('learning_min_seconds_after_answer', '8', 'setting', 'feedback faster than this after the answer is ignored'),
 ('learning_acted_requires_open', 'true', 'setting', '"I went with it" only counts if the user opened the link first'),
 ('learning_disagreement_cutoff', '0.85', 'setting', 'accounts that disagree with the majority more than this share are ignored')
on conflict (key) do nothing;

create or replace view public.feedback_clean with (security_invoker = true) as
with base as (
  select f.*, q.created_at as asked_at, q.region, q.intent ->> 'type' as intent,
         coalesce(q.user_id::text, q.device_id, f.device_id) as subject,
         row_number() over (partition by f.query_id, f.answer_id order by f.created_at desc) as last_vote
  from public.feedback f join public.queries q on q.id = f.query_id
  where f.kind <> 'opened'
), opened as (
  select distinct query_id, answer_id from public.feedback where kind = 'opened'
), cfg as (
  select
    coalesce((select (value)::text::int from public.settings where key='learning_min_seconds_after_answer'), 8) as min_s,
    coalesce((select (value)::text::int from public.settings where key='learning_max_feedback_per_account_day'), 3) as per_day,
    coalesce((select (value)::text::boolean from public.settings where key='learning_acted_requires_open'), true) as need_open,
    coalesce((select (value)::text::real from public.settings where key='learning_disagreement_cutoff'), 0.85) as cutoff
), filtered as (
  select b.*, row_number() over (partition by b.subject, date_trunc('day', b.created_at) order by b.created_at) as nth_today
  from base b, cfg
  where b.last_vote = 1                                                   -- one vote per answer (latest wins)
    and b.created_at >= b.asked_at + make_interval(secs => cfg.min_s)     -- no reflex clicks
    and (b.kind <> 'acted' or not cfg.need_open
         or exists (select 1 from opened o where o.query_id = b.query_id and (o.answer_id = b.answer_id or o.answer_id is null)))
    and b.subject not in (select subject from public.account_limits where plan in ('blocked','untrusted'))
), majority as (   -- per answer source: what most accounts say
  select a.source_domain, avg(case when f.kind = 'acted' then 1.0 else 0.0 end) as acted_rate
  from filtered f join public.answers a on a.id = f.answer_id group by 1
), contrarians as (  -- accounts that nearly always vote against the crowd
  select f.subject
  from filtered f join public.answers a on a.id = f.answer_id join majority m on m.source_domain = a.source_domain, cfg
  group by f.subject, cfg.cutoff
  having count(*) >= 5 and avg(case when (f.kind = 'acted') <> (m.acted_rate >= 0.5) then 1.0 else 0.0 end) > cfg.cutoff
)
select f.* from filtered f, cfg
where f.nth_today <= cfg.per_day                                          -- cap per account per day
  and f.subject not in (select subject from contrarians);

-- 4 ─ the nightly learner
create or replace function public.learn_from_feedback() returns bigint
language plpgsql security definer set search_path = public as $$
declare
  enabled boolean; min_fb int; min_acc int; min_w int; step real; n_ex int;
  run_changes jsonb := '[]'; n_src int := 0; n_w int := 0; n_ex_added int := 0; n_fb int;
  r record; cur jsonb; newj jsonb; k text; diff real; s real; run_id bigint;
begin
  select coalesce((select (value)::text::boolean from settings where key='learning_enabled'), true) into enabled;
  if not enabled then return null; end if;
  select coalesce((select (value)::text::int from settings where key='learning_min_feedback'), 5) into min_fb;
  select coalesce((select (value)::text::int from settings where key='learning_min_weight_samples'), 20) into min_w;
  select coalesce((select (value)::text::real from settings where key='learning_max_step'), 0.05) into step;
  select coalesce((select (value)::text::int from settings where key='learning_examples_per_intent'), 3) into n_ex;
  select coalesce((select (value)::text::int from settings where key='learning_min_distinct_accounts'), 5) into min_acc;
  select count(*) into n_fb from feedback_clean;

  -- a) source trust: Bayesian blend of curated trust and real outcomes
  for r in
    select q.region, a.source_domain,
           count(*) filter (where f.kind = 'acted') as acted,
           count(*) filter (where f.kind in ('found_better','know_better','wrong','not_local')) as bad,
           count(distinct f.subject) as accounts
    from feedback_clean f join answers a on a.id = f.answer_id join queries q on q.id = f.query_id
    where a.source_domain is not null
    group by 1, 2
  loop
    if r.acted + r.bad < min_fb or r.accounts < min_acc then continue; end if;
    update sources src
       set trust = greatest(0.05, least(0.99,
                   0.6 * coalesce(src.trust_base, src.trust) + 0.4 * ((r.acted + 1.0) / (r.acted + r.bad + 2.0)))),
           learned_acted = r.acted, learned_bad = r.bad
     where src.region = r.region
       and (r.source_domain = split_part(src.domain, '/', 1) or r.source_domain like '%.' || split_part(src.domain, '/', 1))
       and abs(src.trust - greatest(0.05, least(0.99,
                   0.6 * coalesce(src.trust_base, src.trust) + 0.4 * ((r.acted + 1.0) / (r.acted + r.bad + 2.0))))) > 0.005;
    if found then
      n_src := n_src + 1;
      run_changes := run_changes || jsonb_build_object('type','source_trust','region',r.region,'domain',r.source_domain,'acted',r.acted,'bad',r.bad);
    end if;
  end loop;

  -- b) weights per region+intent: move toward metrics that are high in acted-on picks and low in rejected ones
  for r in
    select q.region, q.intent ->> 'type' as intent,
           count(*) as n, count(distinct f.subject) as accounts,
           jsonb_build_object(
             'relevance',    avg((a.metrics->>'relevance')::real)    filter (where f.kind='acted') - avg((a.metrics->>'relevance')::real)    filter (where f.kind<>'acted'),
             'price',        avg((a.metrics->>'price')::real)        filter (where f.kind='acted') - avg((a.metrics->>'price')::real)        filter (where f.kind<>'acted'),
             'trust',        avg((a.metrics->>'trust')::real)        filter (where f.kind='acted') - avg((a.metrics->>'trust')::real)        filter (where f.kind<>'acted'),
             'freshness',    avg((a.metrics->>'freshness')::real)    filter (where f.kind='acted') - avg((a.metrics->>'freshness')::real)    filter (where f.kind<>'acted'),
             'distance',     avg((a.metrics->>'distance')::real)     filter (where f.kind='acted') - avg((a.metrics->>'distance')::real)     filter (where f.kind<>'acted'),
             'completeness', avg((a.metrics->>'completeness')::real) filter (where f.kind='acted') - avg((a.metrics->>'completeness')::real) filter (where f.kind<>'acted')
           ) as delta
    from feedback_clean f join answers a on a.id = f.answer_id join queries q on q.id = f.query_id
    where q.intent ->> 'type' in (select key from intent_types)
    group by 1, 2
    having count(*) >= min_w and count(distinct f.subject) >= min_acc and count(*) filter (where f.kind='acted') > 0 and count(*) filter (where f.kind<>'acted') > 0
  loop
    select weights into cur from ranking_weights where region = r.region and intent = r.intent;
    if cur is null then
      select weights into cur from ranking_weights where region is null and intent = r.intent;
    end if;
    if cur is null then
      select weights into cur from ranking_weights where region is null and intent is null;
    end if;
    newj := '{}';
    for k in select jsonb_object_keys(cur) loop
      diff := coalesce((r.delta ->> k)::real, 0);
      newj := newj || jsonb_build_object(k, greatest(0.0, (cur ->> k)::real + greatest(-step, least(step, diff * 0.5))));
    end loop;
    select sum(value::text::real) into s from jsonb_each(newj);
    if s > 0 then
      select jsonb_object_agg(key, round((value::text::real / s)::numeric, 3)) into newj from jsonb_each(newj);
    end if;
    if newj is distinct from cur then
      insert into ranking_weights (region, intent, weights) values (r.region, r.intent, newj)
      on conflict (region, intent) do update set weights = excluded.weights;
      n_w := n_w + 1;
      run_changes := run_changes || jsonb_build_object('type','weights','region',r.region,'intent',r.intent,'from',cur,'to',newj,'samples',r.n);
    end if;
  end loop;

  -- c) examples: picks people acted on become few-shot examples
  with acted as (
    select q.region, q.intent ->> 'type' as intent, q.lang, q.text, a.title, a.url, a.why, count(*) as c
    from feedback_clean f join answers a on a.id = f.answer_id join queries q on q.id = f.query_id
    where f.kind = 'acted' and a.url is not null
    group by 1,2,3,4,5,6,7
    having count(distinct f.subject) >= 2
  ), ins as (
    insert into learned_examples (region, intent, lang, query, pick_title, pick_url, pick_why, acted_count)
    select region, intent, lang, text, title, url, why, c from acted
    on conflict (region, intent, pick_url) do update set acted_count = excluded.acted_count
    returning (xmax = 0) as inserted
  )
  select count(*) filter (where inserted) into n_ex_added from ins;

  insert into learning_runs (feedback_seen, sources_adjusted, weights_adjusted, examples_added, changes)
  values (n_fb, n_src, n_w, n_ex_added, run_changes) returning id into run_id;
  return run_id;
end $$;
revoke all on function public.learn_from_feedback() from public, anon, authenticated;
grant execute on function public.learn_from_feedback() to service_role;

select cron.schedule('howto-learn', '41 2 * * *', 'select public.learn_from_feedback()');

-- 5 ─ anonymous training dataset (no user or device ids) for future fine-tuning / export
create or replace view public.training_examples with (security_invoker = true) as
select q.id as query_id, q.created_at, q.region, q.city, q.lang, q.text as question, q.intent,
       a.rank, a.title, a.url, a.source_domain, a.price, a.currency, a.score, a.metrics, a.why, a.steps,
       f.kind as feedback, f.better_url
from queries q
join answers a on a.query_id = q.id
left join feedback f on f.query_id = q.id and (f.answer_id = a.id or f.answer_id is null)
where q.error is null;

-- 6 ─ dashboard helpers
create or replace view public.metrics_by_intent with (security_invoker = true) as
select q.region, q.intent ->> 'type' as intent,
       count(distinct q.id) as queries,
       count(distinct f.query_id) filter (where f.kind = 'acted') as acted,
       count(distinct f.query_id) filter (where f.kind in ('found_better','know_better')) as found_better,
       round(avg(q.latency_ms)) as avg_latency_ms,
       round(100.0 * count(*) filter (where q.error is not null) / greatest(count(*), 1), 1) as error_pct
from queries q left join feedback f on f.query_id = q.id
group by 1, 2;
