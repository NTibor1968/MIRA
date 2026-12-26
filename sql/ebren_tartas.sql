-- MIRA: ébren tartás – a napi GitHub Actions ezt a függvényt hívja, hogy a Supabase ne szüneteltesse a projektet.
-- Csak az aktuális időt adja vissza, egyik táblához sem fér hozzá, ezért a publikus (publishable) kulccsal is hívható.
create or replace function public.mira_ebren()
returns timestamptz
language sql
stable
security invoker
set search_path = ''
as $$ select pg_catalog.now() $$;

revoke all on function public.mira_ebren() from public;
grant execute on function public.mira_ebren() to anon;

-- az API azonnal lássa az új függvényt
notify pgrst, 'reload schema';
