-- HowTo — portal access: table grants (RLS still decides row access), admin-callable learner

-- API roles need table privileges; RLS policies (admin-only / public-read) stay the gatekeeper
grant usage on schema public to anon, authenticated;
grant select, insert, update, delete on all tables in schema public to authenticated;
grant usage, select on all sequences in schema public to authenticated;
grant select on public.regions, public.cities, public.intent_types, public.ui_texts, public.theme_tokens, public.settings to anon;
grant insert on public.waitlist to anon;
grant usage, select on sequence public.waitlist_id_seq to anon;

-- views used by the dashboard / export
grant select on public.metrics_daily, public.metrics_by_intent, public.training_examples to authenticated;

-- learner: callable from the portal by admins only
create or replace function public.admin_run_learner() returns bigint
language plpgsql security definer set search_path = public as $$
begin
  if not public.is_admin() then raise exception 'admins only'; end if;
  return public.learn_from_feedback();
end $$;
revoke all on function public.admin_run_learner() from public, anon;
grant execute on function public.admin_run_learner() to authenticated;
grant execute on function public.rollback_config(bigint) to authenticated;
grant execute on function public.is_admin() to anon, authenticated;
