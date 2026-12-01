-- 0010 · portal redesign (#1 + #2): per-step pipeline numbers + versioned username blocklist
-- Safe to re-run.

-- 1 ─ per-question trace (no user content): status, step timings, hits/candidates per step, provider results
alter table public.queries add column if not exists trace jsonb;

-- 2 ─ pipeline view: one row per day (last 60 days) with what happened at each step
create or replace view public.pipeline_daily with (security_invoker = true) as
with q as (
  select date_trunc('day', created_at)::date as day,
         coalesce(trace ->> 'status',
                  case when cached then 'cached'
                       when clarifying_question is not null then 'clarify'
                       when error like 'failed:%' then 'failed'
                       when error in ('no_results','no_candidates') then 'no_results'
                       when error is not null then 'failed'
                       else 'answer' end) as status,
         latency_ms, trace
  from public.queries
  where created_at > now() - interval '60 days'
)
select day,
  count(*)                                                     as questions,
  count(*) filter (where status = 'answer')                    as answered,
  count(*) filter (where status = 'cached')                    as cached,
  count(*) filter (where status = 'clarify')                   as clarify,
  count(*) filter (where status = 'no_results')                as no_results,
  count(*) filter (where status = 'failed')                    as failed,
  count(*) filter (where (trace ->> 'open_web')::boolean)      as open_web_tried,
  count(*) filter (where (trace ->> 'answer_from_open_web')::boolean) as open_web_answers,
  count(*) filter (where trace is not null)                    as traced,
  round(avg((trace -> 'timings' ->> 'understand')::numeric))   as ms_understand,
  round(avg((trace -> 'timings' ->> 'search')::numeric))       as ms_search,
  round(avg((trace -> 'timings' ->> 'extract')::numeric))      as ms_extract,
  round(avg((trace -> 'timings' ->> 'open_web_search')::numeric)) as ms_open_web,
  round(avg(latency_ms) filter (where status = 'answer'))      as ms_total_fresh,
  round(percentile_cont(0.9) within group (order by latency_ms) filter (where status = 'answer')) as ms_p90_fresh,
  round(avg((trace ->> 'sources')::numeric), 1)                as avg_sources,
  round(avg((trace ->> 'raw_hits')::numeric), 1)               as avg_raw_hits,
  round(avg((trace ->> 'candidates')::numeric), 1)             as avg_candidates,
  round(avg((trace ->> 'extracted')::numeric), 1)              as avg_extracted,
  round(avg((trace ->> 'ranked')::numeric), 1)                 as avg_ranked
from q group by day;

-- 3 ─ search providers: calls, results and failures per day
create or replace view public.provider_daily with (security_invoker = true) as
select date_trunc('day', q.created_at)::date as day,
       split_part(p.key, '+', 1) as provider,
       count(*) as calls,
       count(*) filter (where p.value::text like '"error%') as failures,
       round(avg(case when jsonb_typeof(p.value) = 'number' then p.value::text::numeric end), 1) as avg_results
from public.queries q, jsonb_each(q.trace -> 'providers') p
where q.created_at > now() - interval '60 days' and q.trace ? 'providers'
group by 1, 2;

grant select on public.pipeline_daily, public.provider_daily to authenticated;

-- 4 ─ username blocklist joins the versioned config (History + one-click undo)
create or replace function public.log_config_change() returns trigger
language plpgsql security definer set search_path = public as $$
declare k text;
begin
  if tg_op = 'UPDATE' and to_jsonb(new) ? 'updated_at' then new.updated_at := now(); end if;
  k := coalesce(
    to_jsonb(coalesce(new, old)) ->> 'key',
    to_jsonb(coalesce(new, old)) ->> 'code',
    to_jsonb(coalesce(new, old)) ->> 'mode',
    to_jsonb(coalesce(new, old)) ->> 'subject',
    to_jsonb(coalesce(new, old)) ->> 'term',
    to_jsonb(coalesce(new, old)) ->> 'id');
  if tg_table_name = 'ui_texts' then k := k || ':' || (to_jsonb(coalesce(new, old)) ->> 'lang'); end if;
  insert into public.config_history (table_name, op, row_key, old_row, new_row)
  values (tg_table_name, tg_op, k,
          case when tg_op <> 'INSERT' then to_jsonb(old) end,
          case when tg_op <> 'DELETE' then to_jsonb(new) end);
  return coalesce(new, old);
end $$;

create or replace function public.rollback_config(history_id bigint) returns void
language plpgsql security definer set search_path = public as $$
declare h public.config_history; pk text;
begin
  if not public.is_admin() then raise exception 'admins only'; end if;
  select * into h from public.config_history where id = history_id;
  if h.id is null then raise exception 'unknown history id'; end if;
  pk := case h.table_name when 'regions' then 'code' when 'theme_tokens' then 'mode'
        when 'prompts' then 'key' when 'settings' then 'key' when 'intent_types' then 'key'
        when 'ui_texts' then 'key,lang' when 'account_limits' then 'subject'
        when 'username_blocklist' then 'term' else 'id' end;
  if h.op = 'INSERT' then
    execute format('delete from public.%I where (%s) = (select %s from jsonb_populate_record(null::public.%I, $1))', h.table_name, pk, pk, h.table_name) using h.new_row;
  else
    execute format('delete from public.%I where (%s) = (select %s from jsonb_populate_record(null::public.%I, $1))', h.table_name, pk, pk, h.table_name) using h.old_row;
    execute format('insert into public.%I overriding system value select * from jsonb_populate_record(null::public.%I, $1)', h.table_name, h.table_name) using h.old_row;
  end if;
end $$;

drop trigger if exists username_blocklist_history on public.username_blocklist;
create trigger username_blocklist_history before insert or update or delete on public.username_blocklist
  for each row execute function public.log_config_change();
