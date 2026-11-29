-- HowTo — seed config (all editable later from the portal)
insert into public.regions (code, name, currency, default_lang, langs) values
 ('DE', 'Germany', 'EUR', 'de', '{en,de}'),
 ('PK', 'Pakistan', 'PKR', 'roman_ur', '{en,ur,roman_ur}');

insert into public.cities (region, name, aliases, lat, lng) values
 ('DE','Berlin','{}',52.52,13.405),('DE','Hamburg','{}',53.551,9.994),('DE','München','{Munich,Muenchen}',48.137,11.575),
 ('DE','Köln','{Cologne,Koeln}',50.938,6.96),('DE','Frankfurt am Main','{Frankfurt}',50.11,8.682),('DE','Stuttgart','{}',48.776,9.183),
 ('DE','Düsseldorf','{Duesseldorf}',51.227,6.773),('DE','Leipzig','{}',51.34,12.375),('DE','Dortmund','{}',51.514,7.468),
 ('DE','Essen','{}',51.456,7.012),('DE','Bremen','{}',53.079,8.802),('DE','Dresden','{}',51.05,13.738),
 ('DE','Hannover','{Hanover}',52.376,9.732),('DE','Nürnberg','{Nuremberg,Nuernberg}',49.452,11.077),
 ('PK','Karachi','{KHI}',24.861,67.01),('PK','Lahore','{LHR}',31.52,74.359),('PK','Islamabad','{ISB}',33.684,73.048),
 ('PK','Rawalpindi','{Pindi}',33.598,73.044),('PK','Faisalabad','{}',31.418,73.079),('PK','Multan','{}',30.157,71.525),
 ('PK','Peshawar','{}',34.015,71.525),('PK','Quetta','{}',30.184,67.0),('PK','Hyderabad','{}',25.396,68.377),
 ('PK','Sialkot','{}',32.493,74.531),('PK','Gujranwala','{}',32.161,74.188);

insert into public.intent_types (key, label, source_group, sort) values
 ('buy_new',       '{"en":"Buy new","de":"Neu kaufen","ur":"نیا خریدیں","roman_ur":"Naya khareedna"}', 'shop', 10),
 ('buy_used',      '{"en":"Buy used","de":"Gebraucht kaufen","ur":"استعمال شدہ خریدیں","roman_ur":"Used khareedna"}', 'marketplace', 20),
 ('sell',          '{"en":"Sell","de":"Verkaufen","ur":"بیچیں","roman_ur":"Bechna"}', 'marketplace', 30),
 ('rent',          '{"en":"Rent","de":"Mieten","ur":"کرائے پر لیں","roman_ur":"Kiraye pe lena"}', 'rent', 40),
 ('rent_out',      '{"en":"Rent out","de":"Vermieten","ur":"کرائے پر دیں","roman_ur":"Kiraye pe dena"}', 'rent', 50),
 ('borrow',        '{"en":"Borrow","de":"Leihen","ur":"ادھار لیں","roman_ur":"Udhaar lena"}', 'rent', 60),
 ('lend',          '{"en":"Lend","de":"Verleihen","ur":"ادھار دیں","roman_ur":"Udhaar dena"}', 'rent', 70),
 ('hire_service',  '{"en":"Hire someone","de":"Dienstleister finden","ur":"کسی کو ہائر کریں","roman_ur":"Kisi ko hire karna"}', 'services', 80),
 ('go',            '{"en":"Go somewhere","de":"Hinkommen","ur":"کہیں جائیں","roman_ur":"Kahin jana"}', 'travel', 90),
 ('learn',         '{"en":"Learn","de":"Lernen","ur":"سیکھیں","roman_ur":"Seekhna"}', 'learn', 100),
 ('get_done',      '{"en":"Get it done","de":"Erledigen","ur":"کام کروائیں","roman_ur":"Kaam karwana"}', 'howto', 110),
 ('government',    '{"en":"Government paperwork","de":"Behördengang","ur":"سرکاری کام","roman_ur":"Sarkari kaam"}', 'gov', 120),
 ('legal',         '{"en":"Legal help","de":"Rechtliches","ur":"قانونی مدد","roman_ur":"Qanooni madad"}', 'legal', 130),
 ('start_business','{"en":"Start a business","de":"Firma gründen","ur":"کاروبار شروع کریں","roman_ur":"Business shuru karna"}', 'business', 140),
 ('sell_business', '{"en":"Sell a business","de":"Firma verkaufen","ur":"کاروبار بیچیں","roman_ur":"Business bechna"}', 'business_sale', 150),
 ('find_job',      '{"en":"Find a job","de":"Job finden","ur":"نوکری ڈھونڈیں","roman_ur":"Naukri dhoondna"}', 'jobs', 160);

-- sources: reached only through search-API indexes or official APIs (no direct scraping)
insert into public.sources (region, domain, name, groups, kind, trust, note) values
-- DE marketplaces / classifieds
 ('DE','kleinanzeigen.de','Kleinanzeigen','{marketplace,rent,services,jobs}','classifieds',0.80,null),
 ('DE','ebay.de','eBay','{marketplace,shop}','marketplace',0.80,null),
 ('DE','facebook.com/marketplace','Facebook Marketplace','{marketplace,rent}','social',0.55,'indexed public listings only'),
 ('DE','facebook.com/groups','Facebook Groups','{marketplace,rent,howto}','social',0.45,'indexed public posts only'),
 ('DE','vinted.de','Vinted','{marketplace}','marketplace',0.75,null),
 ('DE','momox.de','momox','{marketplace}','marketplace',0.75,'sell books/media/clothes'),
 ('DE','rebuy.de','rebuy','{marketplace,shop}','shop',0.80,'refurbished'),
 ('DE','backmarket.de','Back Market','{marketplace,shop}','shop',0.75,'refurbished'),
 ('DE','mobile.de','mobile.de','{marketplace}','classifieds',0.85,'cars'),
 ('DE','autoscout24.de','AutoScout24','{marketplace}','classifieds',0.85,'cars'),
 ('DE','quoka.de','Quoka','{marketplace}','classifieds',0.55,null),
 ('DE','markt.de','markt.de','{marketplace}','classifieds',0.55,null),
-- DE new shops / price comparison
 ('DE','idealo.de','idealo','{shop}','comparison',0.85,null),
 ('DE','geizhals.de','Geizhals','{shop}','comparison',0.85,null),
 ('DE','check24.de','CHECK24','{shop,services}','comparison',0.75,null),
 ('DE','billiger.de','billiger.de','{shop}','comparison',0.70,null),
 ('DE','amazon.de','Amazon','{shop}','shop',0.80,null),
 ('DE','otto.de','OTTO','{shop}','shop',0.80,null),
 ('DE','mediamarkt.de','MediaMarkt','{shop}','shop',0.80,null),
 ('DE','saturn.de','Saturn','{shop}','shop',0.80,null),
 ('DE','galaxus.de','Galaxus','{shop}','shop',0.80,null),
 ('DE','mydealz.de','mydealz','{shop}','forum',0.70,'deal community'),
-- DE rent / borrow / housing
 ('DE','immobilienscout24.de','ImmoScout24','{rent}','classifieds',0.85,null),
 ('DE','wg-gesucht.de','WG-Gesucht','{rent}','classifieds',0.80,null),
 ('DE','immowelt.de','immowelt','{rent}','classifieds',0.80,null),
 ('DE','fairmondo.de','Fairmondo','{shop}','shop',0.65,null),
 ('DE','nebenan.de','nebenan.de','{rent,services}','social',0.65,'neighbours lend/borrow'),
 ('DE','fainin.com','fainin','{rent}','marketplace',0.60,'rent from neighbours'),
 ('DE','leihbar.de','Leihbar','{rent}','directory',0.55,null),
-- DE services / jobs
 ('DE','myhammer.de','MyHammer','{services}','services',0.75,null),
 ('DE','check24.de/handwerker','CHECK24 Profis','{services}','services',0.70,null),
 ('DE','helpling.de','Helpling','{services}','services',0.70,null),
 ('DE','arbeitsagentur.de','Bundesagentur für Arbeit','{jobs,gov}','gov',0.95,null),
 ('DE','stepstone.de','StepStone','{jobs}','directory',0.80,null),
 ('DE','indeed.com','Indeed','{jobs}','directory',0.75,null),
-- DE government / legal
 ('DE','bund.de','bund.de','{gov,howto}','gov',0.95,null),
 ('DE','service.berlin.de','Service Berlin','{gov}','gov',0.95,null),
 ('DE','muenchen.de','muenchen.de','{gov}','gov',0.95,null),
 ('DE','hamburg.de','hamburg.de','{gov}','gov',0.95,null),
 ('DE','verwaltung.bund.de','Verwaltungsportal','{gov}','gov',0.95,null),
 ('DE','elster.de','ELSTER','{gov,business}','gov',0.95,'taxes'),
 ('DE','make-it-in-germany.com','Make it in Germany','{gov,jobs}','gov',0.90,null),
 ('DE','verbraucherzentrale.de','Verbraucherzentrale','{legal,howto}','legal',0.90,null),
 ('DE','anwalt.de','anwalt.de','{legal}','legal',0.70,null),
 ('DE','frag-einen-anwalt.de','Frag einen Anwalt','{legal}','forum',0.60,null),
 ('DE','gesetze-im-internet.de','Gesetze im Internet','{legal}','legal',0.95,null),
-- DE business
 ('DE','existenzgruender.de','Existenzgründungsportal','{business}','gov',0.95,null),
 ('DE','gruenderplattform.de','Gründerplattform','{business}','gov',0.90,null),
 ('DE','ihk.de','IHK','{business,business_sale}','gov',0.90,null),
 ('DE','nexxt-change.org','nexxt-change','{business_sale}','marketplace',0.85,'business succession exchange'),
 ('DE','dub.de','DUB Unternehmensbörse','{business_sale}','marketplace',0.75,null),
 ('DE','gruenderszene.de','Gründerszene','{business}','news',0.70,null),
-- DE forums / social / howto
 ('DE','reddit.com/r/germany','r/germany','{howto,gov,legal,rent,travel}','forum',0.65,'indexed only'),
 ('DE','reddit.com/r/de','r/de','{howto}','forum',0.60,'indexed only'),
 ('DE','reddit.com/r/Finanzen','r/Finanzen','{business,howto}','forum',0.65,'indexed only'),
 ('DE','reddit.com/r/berlin','r/berlin','{howto,rent,services}','forum',0.60,'indexed only'),
 ('DE','gutefrage.net','gutefrage','{howto,legal,learn}','forum',0.55,null),
 ('DE','toytowngermany.com','Toytown Germany','{howto,gov}','forum',0.65,null),
-- DE travel / learn
 ('DE','bahn.de','Deutsche Bahn','{travel}','travel',0.90,null),
 ('DE','bvg.de','BVG','{travel}','travel',0.90,null),
 ('DE','flixbus.de','FlixBus','{travel}','travel',0.80,null),
 ('DE','volkshochschule.de','Volkshochschule','{learn}','education',0.85,null),
 ('DE','goethe.de','Goethe-Institut','{learn}','education',0.90,null),
-- PK marketplaces / classifieds
 ('PK','olx.com.pk','OLX Pakistan','{marketplace,rent,services,jobs}','classifieds',0.75,null),
 ('PK','facebook.com/marketplace','Facebook Marketplace','{marketplace,rent}','social',0.50,'indexed public listings only'),
 ('PK','facebook.com/groups','Facebook Groups','{marketplace,rent,howto,services}','social',0.45,'indexed public posts only'),
 ('PK','pakwheels.com','PakWheels','{marketplace}','classifieds',0.85,'cars & bikes'),
 ('PK','zameen.com','Zameen','{rent,marketplace}','classifieds',0.80,'property'),
 ('PK','graana.com','Graana','{rent}','classifieds',0.70,'property'),
 ('PK','gari.pk','Gari.pk','{marketplace}','classifieds',0.65,'cars'),
 ('PK','whatmobile.com.pk','WhatMobile','{shop}','comparison',0.75,'phone prices'),
-- PK new shops / comparison
 ('PK','daraz.pk','Daraz','{shop,marketplace}','marketplace',0.75,null),
 ('PK','priceoye.pk','PriceOye','{shop}','shop',0.80,null),
 ('PK','telemart.pk','Telemart','{shop}','shop',0.70,null),
 ('PK','mega.pk','Mega.pk','{shop}','comparison',0.70,null),
 ('PK','ishopping.pk','iShopping','{shop}','shop',0.65,null),
 ('PK','homeshopping.pk','HomeShopping','{shop}','shop',0.65,null),
 ('PK','shophive.com','Shophive','{shop}','shop',0.65,null),
 ('PK','naheed.pk','Naheed','{shop}','shop',0.75,'Karachi supermarket'),
 ('PK','imtiaz.com.pk','Imtiaz','{shop}','shop',0.75,'supermarket'),
 ('PK','alfatah.pk','Al-Fatah','{shop}','shop',0.75,'supermarket'),
-- PK services / jobs
 ('PK','mauqa.pk','Mauqa','{services}','services',0.60,null),
 ('PK','gharpar.co','GharPar','{services}','services',0.60,null),
 ('PK','rozee.pk','Rozee.pk','{jobs}','directory',0.80,null),
 ('PK','mustakbil.com','Mustakbil','{jobs}','directory',0.65,null),
-- PK government / legal
 ('PK','pakistan.gov.pk','Pakistan.gov.pk','{gov}','gov',0.95,null),
 ('PK','nadra.gov.pk','NADRA','{gov}','gov',0.95,'ID cards'),
 ('PK','passport.gov.pk','DGI&P Passport','{gov,travel}','gov',0.95,null),
 ('PK','fbr.gov.pk','FBR','{gov,business}','gov',0.95,'taxes'),
 ('PK','secp.gov.pk','SECP','{business,business_sale}','gov',0.95,'company registration'),
 ('PK','eservices.punjab.gov.pk','Punjab e-Services','{gov}','gov',0.90,null),
 ('PK','sindh.gov.pk','Sindh Government','{gov}','gov',0.90,null),
 ('PK','kmc.gos.pk','Karachi Metropolitan Corp.','{gov,business}','gov',0.85,null),
 ('PK','pakistancode.gov.pk','Pakistan Code','{legal}','legal',0.95,'laws'),
 ('PK','pbc.org.pk','Pakistan Bar Council','{legal}','legal',0.85,null),
-- PK business
 ('PK','smeda.org','SMEDA','{business}','gov',0.90,null),
 ('PK','invest.gov.pk','Board of Investment','{business}','gov',0.90,null),
 ('PK','propakistani.pk','ProPakistani','{business,shop,howto}','news',0.65,null),
 ('PK','dawn.com','Dawn','{business,gov,legal}','news',0.80,null),
 ('PK','tribune.com.pk','Express Tribune','{business,gov}','news',0.75,null),
-- PK forums / social / travel / learn
 ('PK','reddit.com/r/pakistan','r/pakistan','{howto,gov,legal,business}','forum',0.60,'indexed only'),
 ('PK','reddit.com/r/karachi','r/karachi','{howto,services,rent,travel}','forum',0.60,'indexed only'),
 ('PK','reddit.com/r/lahore','r/lahore','{howto,services,rent}','forum',0.60,'indexed only'),
 ('PK','reddit.com/r/islamabad','r/islamabad','{howto,services,rent}','forum',0.60,'indexed only'),
 ('PK','pakrail.gov.pk','Pakistan Railways','{travel}','travel',0.85,null),
 ('PK','bookme.pk','Bookme','{travel}','travel',0.75,null),
 ('PK','careem.com','Careem','{travel}','travel',0.75,null),
 ('PK','digiskills.pk','DigiSkills','{learn}','education',0.85,null),
 ('PK','vu.edu.pk','Virtual University','{learn}','education',0.85,null);

insert into public.ranking_weights (region, intent, weights) values
 (null, null, '{"relevance":0.30,"price":0.25,"trust":0.15,"freshness":0.10,"distance":0.10,"completeness":0.10}'),
 (null, 'government', '{"relevance":0.35,"price":0.0,"trust":0.35,"freshness":0.15,"distance":0.05,"completeness":0.10}'),
 (null, 'legal', '{"relevance":0.35,"price":0.05,"trust":0.35,"freshness":0.10,"distance":0.05,"completeness":0.10}'),
 (null, 'start_business', '{"relevance":0.35,"price":0.05,"trust":0.30,"freshness":0.10,"distance":0.05,"completeness":0.15}'),
 (null, 'learn', '{"relevance":0.35,"price":0.20,"trust":0.20,"freshness":0.05,"distance":0.10,"completeness":0.10}');

insert into public.models (role, provider, model, priority) values
 ('fast','groq','openai/gpt-oss-120b',10),('fast','groq','openai/gpt-oss-20b',20),('fast','openrouter','openrouter/free',30),
 ('extract','groq','openai/gpt-oss-120b',10),('extract','groq','openai/gpt-oss-20b',20),('extract','openrouter','openrouter/free',30),
 ('vision','groq','qwen/qwen3.8-27b',10),('vision','openrouter','nvidia/nemotron-3.5-super-vl:free',20);

insert into public.settings (key, value, kind, description) values
 ('search_providers', '["keenable","tavily","exa"]', 'setting', 'order to call; all run in parallel'),
 ('results_per_provider', '8', 'limit', null),
 ('max_candidates', '24', 'limit', 'results sent to the extractor'),
 ('max_clarifying_questions', '1', 'limit', null),
 ('cache_ttl_hours', '{"shop":12,"marketplace":3,"rent":6,"gov":168,"legal":168,"business":168,"default":24}', 'setting', null),
 ('default_radius_km', '{"DE":30,"PK":25}', 'setting', 'drop local results farther than this unless they ship'),
 ('queries_per_device_per_day', '20', 'limit', 'free-tier protection'),
 ('require_source_for_numbers', 'true', 'flag', 'fees/thresholds shown only with a cited source'),
 ('show_alternatives', 'true', 'flag', null),
 ('feedback_enabled', 'true', 'flag', null),
 ('urdu_script_enabled', 'true', 'flag', null),
 ('maintenance_mode', 'false', 'flag', null);

insert into public.theme_tokens (mode, tokens) values
 ('dark',  '{"ground":"#0B0C10","surface":"#15171E","surface2":"#1D2029","line":"#262934","text":"#F3EFE6","muted":"#9A9890","accent":"#FFB547","alt":"#8E83FF","good":"#5FD39A","bad":"#E9705B"}'),
 ('light', '{"ground":"#F3EFE6","surface":"#FFFFFF","surface2":"#F3EFE6","line":"#E4DED1","text":"#14151A","muted":"#5E5B53","accent":"#FFB547","accentText":"#8A5200","alt":"#5B4FE0","good":"#1D7A4E","bad":"#C2412D"}'),
 ('type',  '{"display":"Bricolage Grotesque","body":"Instrument Sans","mono":"IBM Plex Mono","urdu":"Noto Nastaliq Urdu"}'),
 ('motion','{"springDamping":18,"springStiffness":180,"ringMs":1400,"revealMs":420,"cardTiltDeg":4,"haptics":true}');

insert into public.ui_texts (key, lang, text) values
 ('home.title','en','What are you doing for the first time?'),
 ('home.title','de','Was machst du zum ersten Mal?'),
 ('home.title','ur','آپ پہلی بار کیا کر رہے ہیں؟'),
 ('home.title','roman_ur','Aap pehli baar kya kar rahe hain?'),
 ('answer.pick','en','The pick'),('answer.pick','de','Die Wahl'),('answer.pick','ur','بہترین انتخاب'),('answer.pick','roman_ur','Behtareen choice'),
 ('feedback.acted','en','I went with it'),('feedback.acted','de','Hab ich genommen'),('feedback.acted','ur','یہی لیا'),('feedback.acted','roman_ur','Yehi liya'),
 ('feedback.better','en','I know better'),('feedback.better','de','Ich kenne was Besseres'),('feedback.better','ur','مجھے بہتر پتا ہے'),('feedback.better','roman_ur','Mujhe behtar pata hai');

insert into public.prompts (key, body, model_role) values
 ('intent_parse', 'Parse a first-time request. Detect language and script (en, de, ur, roman_ur) and answer in the same. Return JSON {type: one of the enabled intent keys, item, budget_amount, currency, city, region, lang, search_queries: 3 short queries in the language the local sources use (Roman Urdu/English for Pakistani marketplaces), clarifying_question|null (max one, only if the answer would change a lot)}', 'fast'),
 ('extract', 'Extract decision candidates. One candidate per result idx; never copy fields between results. Drop search-listing pages, keep single listings/pages. Every fee, threshold or deadline must quote the result it came from, else omit it. Return JSON {candidates:[{idx,title,price,currency,location,posted,ships_nationwide,relevance,trust,freshness,distance,completeness,steps,why}]} with why in the user''s language and script.', 'extract');
