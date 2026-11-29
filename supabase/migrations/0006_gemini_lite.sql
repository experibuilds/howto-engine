-- Gemini 2.5 retired Oct 2026; flash-lite-latest answers in ~0.6s on the free tier (flash-latest was too slow)
update public.models set model = 'gemini-flash-lite-latest', priority = 25 where provider = 'gemini';
