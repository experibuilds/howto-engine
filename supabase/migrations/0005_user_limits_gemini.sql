-- HowTo — per-account daily limits (portal-editable) + Gemini as extra free fallback

create table public.account_limits (
  subject text primary key,              -- Supabase user id (uuid as text) or device id
  daily_queries int not null check (daily_queries >= 0),
  plan text not null default 'custom',   -- free | custom | tester | blocked
  note text,
  updated_at timestamptz not null default now()
);
alter table public.account_limits enable row level security;
create policy "admin all" on public.account_limits for all using (public.is_admin()) with check (public.is_admin());
-- history + rollback must know this table's key column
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
        when 'ui_texts' then 'key,lang' when 'account_limits' then 'subject' else 'id' end;
  if h.op = 'INSERT' then
    execute format('delete from public.%I where (%s) = (select %s from jsonb_populate_record(null::public.%I, $1))', h.table_name, pk, pk, h.table_name) using h.new_row;
  else
    execute format('delete from public.%I where (%s) = (select %s from jsonb_populate_record(null::public.%I, $1))', h.table_name, pk, pk, h.table_name) using h.old_row;
    execute format('insert into public.%I overriding system value select * from jsonb_populate_record(null::public.%I, $1)', h.table_name, h.table_name) using h.old_row;
  end if;
end $$;

create trigger account_limits_history before insert or update or delete on public.account_limits
  for each row execute function public.log_config_change();

-- free plan default: 4 questions per account per day
insert into public.settings (key, value, kind, description) values
 ('queries_per_device_per_day', '4', 'limit', 'free plan: questions per account (user or device) per day; per-account overrides in account_limits')
on conflict (key) do update set value = excluded.value, description = excluded.description;

-- Gemini as last-resort free fallback (needs GEMINI_API_KEY on the server)
insert into public.models (role, provider, model, priority) values
 ('fast', 'gemini', 'gemini-2.5-flash', 40),
 ('extract', 'gemini', 'gemini-2.5-flash', 40)
on conflict (role, provider, model) do nothing;
