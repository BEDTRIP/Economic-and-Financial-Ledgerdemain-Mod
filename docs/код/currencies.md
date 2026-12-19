---
type: code
description: "Валюты, законы, стандарты, эталон, союзы: Валюта — данные страны (var:zz_ef_cur; законы валют E&F — в архиве, R8в), стандарт — закон «чем обеспечены деньги»."
project: vic3
tags: [форк, код]
paths: ["common/script_values/ld_crisis_policy.txt", "common/scripted_effects/ld_crisis_policy.txt", "common/law_groups/01_ef_laws.txt", "common/laws/01_ef_monetary_system.txt", "common/laws/01_ef_monetary_policy.txt", "common/script_values/01_economic_currency_scripted_value.txt", "common/script_values/ld_reference_currency_values.txt", "common/scripted_triggers/ld_reference_currency_triggers.txt", "common/scripted_effects/ld_reference_strength.txt", "common/scripted_effects/ld_standard_switch.txt", "common/scripted_triggers/ld_customs_union_triggers.txt", "common/history/global/ld_start_currency_standards.txt", "common/scripted_triggers/00_ef_custom_trigger.txt", "common/scripted_effects/08_list_effect.txt", "common/history/global/00_ef_economic_global_variable.txt", "localization/*/ld_currency_national_l_*.yml", "gui/ld_cb_rate_panel.gui", "common/treaty_articles/ld_monetary_integration.txt", "common/scripted_effects/ld_monetary_union.txt", "common/scripted_triggers/ld_monetary_union_triggers.txt", "common/script_values/ld_monetary_union_values.txt", "common/journal_entries/ld_monetary_union_je.txt", "common/static_modifiers/ld_monetary_union.txt", "gui/ld_economy_panel.gui"]
---
# Валюты, законы, стандарты, эталон, союзы
**Смысл.** Валюта — данные страны (`var:zz_ef_cur`; законы валют E&F — в архиве, R8в), стандарт — закон «чем обеспечены
деньги». Пять видов стандарта: без системы, металлический (золото, серебро, биметалл), обменный (апгрейд металлического:
покрытие ещё и валютами обменоспособных эмитентов), внешневалютный (подданный, зависит от якоря), фиат. Курс — к
паритету, сила — к эталону. **Понятия:** [[Денежный стандарт]] (таблица свойств), [[Валюта страны]], [[Паритет]],
[[Курс к паритету]], [[Покрытие]], [[Размен]], [[Обменный стандарт]], [[Внешневалютный стандарт]], [[Якорь]],
[[Биметаллизм]], [[Смена стандарта]], [[Эталонная валюта]], [[Сила валюты]]. **Решения:** [[ADR-0071 — Стандарт × закон ЦБ — таблица 5 × 3|ADR-0071]], [[ADR-0072 — Без денежной системы — своей валюты нет|ADR-0072]], [[ADR-0073 — Валюта у каждого тега своя, кроме валютных союзов|ADR-0073]], [[ADR-0074 — Курс по стандарту|ADR-0074]], [[ADR-0075 — Покрытие — одно число|ADR-0075]], [[ADR-0076 — Обменные стандарты — апгрейд металлического, три закона по металлу|ADR-0076]], [[ADR-0077 — Формирование валют E&F|ADR-0077]], [[ADR-0078 — Символ валюты — две буквы страны + знак слова|ADR-0078]], [[ADR-0079 — Частный ЦБ — компания|ADR-0079]], [[ADR-0080 — Металлы симметричны|ADR-0080]], [[ADR-0081 — Соотношение биметаллизма — параметр стандарта, рычаг денежной власти|ADR-0081]], [[ADR-0082 — Денежная власть — один субъект|ADR-0082]], [[ADR-0088 — Веса ИИ для выбора стандарта и соотношения биметаллизма — схемой в R11|ADR-0088]], [[ADR-0085 — Металл внешневалютного подданного — в его ЦБ и в его покрытии|ADR-0085]], [[ADR-0039 — Деньги движка — одна единица учёта для всех стран|ADR-0039]],
ADR-0049–3.5 (`docs/решения/`). **От E&F, не решалось:** ценность фиата 0,01.

Деньги движка — одна единица для всех стран ([[ADR-0039 — Деньги движка — одна единица учёта для всех стран|ADR-0039]]): паритет `var:money_value_target_1` (металл на национальную
единицу; исторический из E&F — фунт 7,32, франк 0,75) задаёт курс между валютами и подписи; металл в деньгах — по
постоянной `zz_ef_metal_per_money` (серебро — по рыночному курсу). Таможенный союз даёт члену свою валюту на чужом
рынке.

## Динамика кризиса

В `01_ef_monetary_system.txt` работают `ai_will_do` и `ai_enact_weight_modifier`. Из отсутствия стандарта
при положительных уровнях банков ИИ выбирает ведущий металл по выпуску рынка, при наличии обоих допускает
биметаллизм (вес 150). Для обменного того же металла (250) нужны технология, разменные требования и рост
месячного оборота выше 0,5% ВВП за последние 90 дней. [[Фиат]] (500) доступен ИИ при памяти кризиса.
Технология открывает закон. Право участника союза проверяет `zz_ef_mu_own_laws`.

`zz_ef_crisis_watch` в месячном шаге до девальвации фиксирует падение покрытия ниже нормы, длительность
покрытия ниже 25% и максимум паритета в пределах стандарта. При 24 месяцах дефицита, панике, крахе банка
или валютном кризисе `zz_ef_crisis_memory` сохраняется 730 дней. Параметры — в `ld_crisis_policy.txt`.
Переоценка — [[claims]].

## Файлы
- `common/law_groups/01_ef_laws.txt` — группы законов: `lawgroup_monetary_policy`, `lawgroup_monetary_system`.
- Законы валют E&F (95 `law_<cur>_currency`, `law_no_market_liquidity`, группа `lawgroup_currency_type`) — в
  `_archive/ef_currency_laws/` (R8в, шаг 5): валюта — `var:zz_ef_cur = flag:<cur>`; ставят история E&F
  (`99_ef_history_global_variable.txt`), союз (`ld_monetary_union.txt`); новая страна без банка — без валюты
  (`00_on_action_main.txt`); все проверки валюты E&F (`has_law = law_type:law_<cur>_currency`, 2190 мест) —
  `var:zz_ef_cur ?= flag:<cur>`. Список валют для генераторов — `tools/data/ld_currencies.txt`.
- `common/laws/01_ef_monetary_system.txt` — `law_no_monetary_system`, `law_fiat_standard`, `law_silver_standard`,
  `law_bimetallism_standard`, `law_gold_standard`, обменные `law_gold_exchange_standard`,
  `law_silver_exchange_standard`, `law_bimetallism_exchange_standard`, `law_external_exchange_standard`; `on_activate` /
  `on_enact` зовёт `on_activate_monetary_system_law` (01_economic_scripted_effects.txt:9545, тело E&F +
  `zz_ef_std_switch_before/_after`).
- Соотношение биметаллизма — параметр страны `var:zz_ef_bimet_ratio` ([[ADR-0081 — Соотношение биметаллизма — параметр стандарта, рычаг денежной власти|ADR-0081]]; группа законов E&F и поправки — в
  `_archive/ef_bimetallic_ratio_laws/`): старт — история (`99_ef_history_global_variable.txt`: FRA 15,5, USA 16,1, NET
  15,6), латинский союз (`00_ef_divers_je.txt`) — 15,5, переход на биметаллизм без своего — 15; читает
  `bimetallic_rate_gold_to_silver` (`00_economic_scripted_value.txt`; у остальных стандартов — рыночный курс
  `gold_to_silver_rate`). Смена денежной властью — R4 / R10.
- `common/laws/01_ef_monetary_policy.txt` — `law_no_monetary_policy`, `law_revaluation`, `law_devaluation`,
  `law_large_monetary_policy` (три последних — с технологией `monetary_policy_tools`, не `central_banking`; на уровне
  ЦБ: `central-bank.md`).
- `common/script_values/01_economic_currency_scripted_value.txt` (294 тыс. строк, 93 повтора на валюту; индекс ниже).
- `common/script_values/ld_reference_currency_values.txt` — сила валюты к эталону, торговый множитель, металл в золоте,
  учётные значения для карточек банка (`zz_ef_bank_capital`, `zz_ef_v_d_*`, `zz_ef_fx_money`,
  `zz_ef_bank_assets/liabilities`), торговля неделя.
- `common/scripted_triggers/ld_reference_currency_triggers.txt` — `zz_ef_reference_candidate`.
- `common/scripted_effects/ld_reference_strength.txt` — `zz_ef_reference_strength_step`, `zz_ef_currency_trade_step`.
- `common/scripted_effects/ld_standard_switch.txt` — `zz_ef_std_switch_before/_after`: смена стандарта сохраняет
  стоимость денег в золоте.
- `common/scripted_triggers/ld_customs_union_triggers.txt` (генерируется `tools/regen_ef_customs_union.py`) —
  `zz_ef_cu_member`, `zz_ef_currency_own`. Торговля стран одного рынка — `money-model.md`, «Торговля — одна проводка».
- `common/history/global/ld_start_currency_standards.txt` — старт: страны с подушным налогом без технологии
  `currency_standards` (E&F перенёс её в эру 2) получают её. Исследование не меняет стандарт. Грузится после `99_ef_history_global_variable.txt`.
- `common/scripted_triggers/00_ef_custom_trigger.txt` — `is_reference_currency` (:582), `is_reference_currency_no`
  (:587), `is_strong/balanced/weak_currency` (:592-:637, тело E&F, сравнение с `zz_ef_currency_strength` вместо
  медианы), `is_extreme_weak_currency` (:623), `market_goods_is_currency` (:1423).
- `common/scripted_effects/08_list_effect.txt` :202 `national_capacity_variable_list` — раз в год
  (`ef_on_yearly_pulse_country`, `on_actions/00_ef_on_action.txt:139`) выбор эталона: кандидаты
  `zz_ef_reference_candidate`, по `national_capacity_in_gold`, позиция 0 → модификатор `global_monetary_reference`;
  кандидатов нет ([[ADR-0114 — Эталон без кандидатов|ADR-0114]]) — эталон остаётся у прежнего, фиатного тоже, пока страна есть (лог `EFE|…|keep`), эталона
  нет совсем — крупнейшая по `national_capacity_in_gold` великая держава с ЦБ при любом стандарте
  (`EFE|…|pick|no_candidate_no_reference`); лог `EFE|`.
- Ввод валюты ([[ADR-0132 — Ввод валюты E&F не трогает страну, у которой уже есть валюта и паритет|ADR-0132]]): технология `currency_standards` и здание ЦБ зовут `introduction_new_currency`
  (`09_introduction_building_lvl.txt`: строит ЦБ, если банка нет), тот — `zz_ef_cur_intro` (`ld_currency_intro.txt`).
  Страна с паритетом больше `zz_ef_cur_intro_par_min` (0,011, заглушка фиата E&F — 0,01) не меняется; на заглушке фиата
  (`zz_ef_cur_placeholder`), кроме изоляциониста — хозяина рынка (остаётся на фиате) — серебряный стандарт до 1873,
  золотой после; паритет — хозяина рынка × его курс к паритету, в металле нового стандарта, без хозяина рынка —
  `zz_ef_cur_intro_par_silver` (22,5) / `_gold` (1,5) («принято, проверить», R11). Металла ввод не даёт — новый ЦБ
  покупает его на рынке. Название — своё (`zz_ef_cur_set`); валюта по культуре E&F (`currency_identifiers_<cur>`) и 95
  копий ввода (`introduction_of_<cur>`) — `_archive/ef_currency_introduction/`. Лог `EFM|…|cur_intro_parity`.

### Индекс `01_economic_currency_scripted_value.txt` (на каждую валюту `<cur>`)
- :228-:294 общие `base_demande_currency*`, `target_demand_currency*`, `enough_foreign_currrency`.
- лидер валюты — триггер `zz_ef_cur_leader` (`ld_reference_currency_triggers.txt`, [[ADR-0156 — Лидер валюты — свойство страны|ADR-0156]]: ЦБ на стандарте, не
  привязан банком к чужой валюте, не последователь союза); `leading_currency_type` (число лидеров),
  `weighted_average_currency_value` (среднее `money_value_in_gold` лидеров → `money_value_median`), `is_reference_type`
  — в `ld_reference_currency_values.txt`; 95 списков и модификаторов лидера E&F — `_archive/ef_currency_leaders/`.
- `currency_of_player_is_<cur>` = `global_var:currency_of_player_is_<cur>` (это script_value, не триггер; глобальные
  переменные обнуляются в `common/history/global/00_ef_economic_global_variable.txt:1859..`); `currency_of_player`
  (сумма) — `01_economic_currency_scripted_value.txt:2107`.
- `money_value_<cur>` = `global_var:money_value_<cur>_global_var` (его ставит `money_value_<cur>_global_var`,
  `01_economic_scripted_effects.txt`: значение лидера валюты с наибольшей `national_capacity_in_gold`);
  `money_value_in_gold_<cur>`, `money_value_<cur>_related_to_country_law` (:4854, пересчёт под стандарт).
- `money_supply_state` (+`_monthly`) — цепочка `if has_law <cur>_currency add stockpiling_<cur>_state`.
- :8871 `pop_savings`, :9066 `pop_savings_monthly`; :15013.. `<cur>_c_market_goods_*`,
  `stockpiling_<cur>_state/_private_bank`, `<cur>_c_total/global_stokpile`; `buy_/sell_<cur>_in_gold_market_panel`.
- :24090 `buy_sell_currency_in_metal_market_panel` (его читает GUI биржи валют).
- :277203.. торговля в золоте: `export_/import_to/from/in_<cur>`, `*_value_in_gold(_week)`, `trade_balance_*`,
  `debt_in_national_currency_*`, `excess_foreign_state_currency_*`, `currency_identifiers_<cur>` (есть ли хоть один —
  триггер `zz_ef_has_currency_identifier`, `00_ef_custom_trigger.txt`), `valid_<cur>_metal_reserve_type`.

Таблица 95 валют (название, символ, ISO, страны и паритет на 1836) — `currency-table.md` (генерируется).

## Поток / порядок
- Старт: `99_ef_history_global_variable.txt` выдаёт законы валют; страна без закона — на `law_no_market_liquidity`
  (первый закон группы). Валюта страны — `var:zz_ef_cur` = `flag:<cur>` только из закона (`zz_ef_cur_set`, [[ADR-0072 — Без денежной системы — своей валюты нет|ADR-0072]],
  С17); без закона переменной нет, название — национальное слово. Лестницы модели по валютам (клиринг, резервы ЦБ,
  вклады нерезидентов, `zz_ef_fx_liab`, `zz_ef_cur_par_update`) читают переменную, не закон.
- Раз в месяц: мировой проход (`zz_ef_world_month_ef`) — `zz_ef_reference_strength_step` (страна с
  `global_monetary_reference`, при любом стандарте и роли: `global_var:zz_ef_ref_vtp` — её курс к паритету,
  `global_var:zz_ef_ref_cpi` — её индекс цен; фиатному эталону без цены золота дня перехода — с текущей); месячный шаг
  страны (`zz_ef_money_model_monthly_step`) — `zz_ef_currency_trade_step` (только страны с ЦБ, не эталон).
- Раз в год (`ef_on_yearly_pulse_country`, `on_actions/00_ef_on_action.txt:139`, зовёт страна-эталон):
  `national_capacity_variable_list` → пересев эталона. Кандидат: великая держава, ЦБ, рейтинг ≥ 6 (BBB),
  металлический/золотодевизный стандарт, нет дефолта ЦБ, покрытие ≥ 25%.
- Смена закона стандарта: `on_activate_monetary_system_law` → `zz_ef_std_switch_before` (запомнить стандарт и паритет) →
  тело E&F (паритет E&F `money_value_target_pre_set` — только если `zz_ef_std_switch_metal` нет: прежнего металлического
  паритета нет или новый стандарт не металлический) → `zz_ef_std_switch_after` (пересчёт паритета по
  `silver_to_gold_rate`/`gold_to_silver_rate`; металл `zz_ef_am_silver` / `zz_ef_am_gold` не переводится — ЦБ держит оба
  металла, покрытие считает их по мировой цене, [[ADR-0163 — Металл клиринга|ADR-0163]]). Пересчёт — по металлу стандарта
  (`zz_ef_metal_gold/_silver/_bimet`), не по закону.
- Обменные стандарты ([[ADR-0076 — Обменные стандарты — апгрейд металлического, три закона по металлу|ADR-0076]]) — три закона по металлу: золотой, серебряный и биметаллический обменный (технология
  `gold_exchange_standard`; открыты с любого металлического и друг с друга, с них — золотой и биметаллизм). Это
  металлический стандарт с бонусом: покрытие — свой металл **и** валюты обменоспособных эмитентов (ниже); ценность
  валюты (`money_value_0` = `zz_ef_metal_value`) и ставка ЦБ — свои, как у металлического. [[Металл]] — закон, сменить
  металл — сменить закон; соотношение биметаллизма (`zz_ef_bimet_ratio`, рычаг `zz_ef_can_bimet_ratio`) — и у
  биметаллического обменного. ИИ рассматривает обменный своего металла. Эталон в
  руках страны (`var:reference_currency_owned_by_the_country_fixe`, `reference_currency_in_gold_fixe`) — требования её
  ЦБ к эмитенту-эталону (`zz_ef_rq_cb_m`, [[ADR-0277 — Переход ИИ на золотодевизный стандарт без запасов валют E&F|ADR-0277]]), а не запас валюты E&F в штатах. Триггеры
  металла (`ld_metal_triggers.txt`): `zz_ef_metal_gold/_silver/_bimet` (закон или якорь), `zz_ef_metal_*_law` (свой
  закон), `zz_ef_exchange_std` (один из трёх обменных). Металл ЦБ, паритет, покрытие, клиринг,
  `money_value_target_real_in_gold` читают их; переход между стандартами одного металла запасы и паритет не меняет.
  Статусные переменные E&F `var:law_<закон>` — и для двух новых (`set_reset_monetary_system_status`,
  `10_new_country_var.txt`).
- Подданный с ЦБ на чужом рынке — на внешневалютном стандарте (`law_external_exchange_standard`, E&F `subject_currency`
  на старте и в месячном пульсе): своя валюта, якорь `var:zz_ef_anchor` — сюзерен (сюзерен сам привязан — его якорь),
  `zz_ef_anchor_update` (`ld_anchor.txt`; `subject_currency`, месячный шаг и недельный, когда якорь исчез). Курс — якоря
  (`zz_ef_value_to_parity`); ценность своей валюты `money_value_0` — свой паритет × курс якоря к его паритету (иначе 0 и
  кризис E&F на падении); металл — закона якоря (фунт — золото, рубль — серебро; якорь на фиате — металла нет, курс
  плавает с якорем); запасы ЦБ подданного остаются в своём металле ([[ADR-0163 — Металл клиринга|ADR-0163]]) и входят в покрытие по мировой цене; в
  клиринге рассчитывается через сюзерена, эмитентом вкладов и курса валюты не считается ([[ADR-0073 — Валюта у каждого тега своя, кроме валютных союзов|ADR-0073]], [[ADR-0085 — Металл внешневалютного подданного — в его ЦБ и в его покрытии|ADR-0085]]).

## Переменные
| имя | смысл | пишет | читает |
|---|---|---|---|
| `var:zz_ef_cur` | валюта страны — `flag:<ключ>` (нет переменной — нет валюты, слово — национальное; [[ADR-0072 — Без денежной системы — своей валюты нет\|ADR-0072]], С17) | история E&F, ввод валюты `introduction_of_<cur>`, союз (`zz_ef_mu_sync` / `zz_ef_mu_leave`), новая страна без банка — снимается; `zz_ef_cur_set` (`ld_currency_var.txt`, генератор `regen_ld_currency_data`) — только название и курс эмитента | `currency_symbol` (знак валюты с особым знаком — `zz_ef_sym_cur_<cur>`), `zz_ef_cur_name_set` (слово валюты); лестницы по валютам: `zz_ef_cur_par_update`, клиринг (`ld_clearing*`, `ld_cbfx.txt`), `zz_ef_fx_reserves_metal`, `zz_ef_fx_liab`, `zz_ef_nr_dep_step` |
| `var:zz_ef_cur_noun` | название валюты у **всех** стран: «<прилагательное страны> <слово>» («Британский фунт», «Российский рубль»); эмитент валюты страны — сама страна (Верхняя Канада на фунте — «Верхнеканадский фунт»).  Слово `flag:<слово>`: валюта закона / культуры E&F — слово валюты (`zz_ef_cur_name_set`, `ld_currency_var.txt`; `spe_uni` — национальное); без `zz_ef_cur` — национальное по основной культуре: сперва культура (все основные — одной: гривна, крона, лит, лат, манат), затем язык (все основные — одного: марка, лев, лек, така, ринггит, толар), затем наследие любой основной (на все 110 наследий; `zz_ef_cur_noun_set`, `ld_currency_national.txt`). Название — `currency_name`: без денежной системы — «металл по весу» (`zz_ef_cur_none`, [[ADR-0072 — Без денежной системы — своей валюты нет\|ADR-0072]]: своей валюты нет), иначе `zz_ef_cur_nat_<слово>` (`localization/*/ld_currency_national_l_*.yml`; рус. — основа прилагательного игры + окончание по роду слова; названий E&F по ключу валюты и запасных в `currency_name` нет — слово у всех стран с загрузки игры); лог `EFM|…|cur_nat` | `zz_ef_cur_names` (всем странам на загрузке — `on_actions/ld_currency_name_on_actions.txt`), `zz_ef_cur_set` (шаг старта — всем странам, новая страна, январь у А / Б), `on_activate` законов валют | `currency_name` |
| `var:zz_ef_rq_gpm`, `var:zz_ef_rq_conv` (эмитент) | золото на единицу денег эмитента за границей (курс к паритету `zz_ef_value_to_parity`) и размен на металл (`zz_ef_convertible_v`) — эмитент: ЦБ не на внешневалютном стандарте (`zz_ef_nr_issuer`) | `zz_ef_cur_par_update` (`ld_currency_var.txt`): месячный шаг, `zz_ef_cur_set`; `zz_ef_clr_put_own` | оценка требований (`claims.md`): палата клиринга, резервы ЦБ, покрытие |
| `zz_ef_value_to_parity` (значение) | курс единицы денег страны к паритету ([[ADR-0074 — Курс по стандарту\|ADR-0074]]): металлический, обменный стандарт и «без системы» — 1; фиат — плавающий: 1 на день перехода, дальше × (цены эталона / свои) с тех пор (`var:zz_ef_fiat_p0`, `_r0` — `zz_ef_std_switch_after`) × курс эталона (`global_var:zz_ef_ref_vtp`; эталон на металле — 1); фиатный эталон сам ([[ADR-0116 — Фиат в золоте\|ADR-0116]]) — его индекс цен в день перехода / сейчас (`var:zz_ef_fiat_p0` / `var:zz_ef_prev_price`); внешневалютный — у якоря (сюзерен, иначе хозяин рынка; `zz_ef_value_to_parity_own`) | `ld_reference_currency_values.txt` | сила валюты, оценка требований (`var:zz_ef_rq_gpm`) |
| `var:money_value_target_1` | паритет (металл на единицу) | история E&F, `zz_ef_std_switch_after`, `zz_ef_mp_complete` | `zz_ef_value_to_parity`, `zz_ef_metal_target_in_gold`, `zz_ef_mp_can_work` |
| `global_var:money_value_<cur>_global_var` | курс валюты `<cur>` | E&F | `money_value_<cur>` |
| `global_var:money_value_median` | медиана E&F | E&F | `is_reference_currency` (E&F) |
| `global_var:zz_ef_ref_vtp`, `global_var:zz_ef_ref_cpi` | value_to_parity и индекс цен эталона | `zz_ef_reference_strength_step` (мировой проход месяца) | `zz_ef_currency_strength`, курс фиатных (`zz_ef_value_to_parity_own`), торговый множитель |
| `var:zz_ef_fiat_v0` | стоимость фиатных денег в золоте в день перехода: старый паритет, серебряный × `silver_to_gold_rate` ([[ADR-0116 — Фиат в золоте\|ADR-0116]]) | `zz_ef_fiat_v0_set` — `zz_ef_std_switch_after`; старые сейвы — `zz_ef_reference_strength_step` | `money_value_0` (E&F, фиат: × `zz_ef_value_to_parity_own`; без неё — 0,01), `money_value_in_gold` |
| `zz_ef_std_old`, `zz_ef_std_parity_old/_new` | старый металл (1 серебро, 2 би, 3 золото; обменный — по своему металлу, из `var:law_<закон>` E&F) и паритет при смене | `zz_ef_std_switch_*` | они же |
| `var:zz_ef_anchor` | якорь внешневалютного стандарта (страна-эмитент) | `zz_ef_anchor_update` | `zz_ef_metal_*`, `zz_ef_value_to_parity`, `bimetallic_rate_gold_to_silver` |
| `global_monetary_reference` | модификатор эталона | `08_list_effect.txt:300-306` | `zz_ef_currency_trade_step`, `is_*_currency` |
| `zz_ef_currency_trade` | модификатор торговли от силы (`static_modifiers/ld_currency_trade.txt`), множитель `zz_ef_currency_trade_m` — реальный перекос курса: b = (1 / сила) × (индекс цен эталона `global_var:zz_ef_ref_cpi` / свой `var:zz_ef_prev_price`), (b − 1) × 40, в −50..50 (R3.4) | `zz_ef_currency_trade_step` | движок |

## Вызовы и связи
- Сила: `zz_ef_currency_strength` = `zz_ef_value_to_parity` / `global_var:zz_ef_ref_vtp`; пороги 1.25 / 0.75
  (`is_strong/weak_currency`). Подмена E&F: `difference_with_average_gold_exchange_rate_currencies`,
  `money_value_median_and_money_value_in_gold_ratio` (`00_economic_scripted_value.txt:4707, 8279`).
- Покрытие `zz_ef_cb_cover` = `national_capacity` / денежная масса — **одно число** ([[ADR-0075 — Покрытие — одно число|ADR-0075]]): резервы ЦБ по рынку в
  металле стандарта (`zz_ef_reserves_in_gold`) — оба металла (второй — по мировой цене месяца); у металлического —
  только металл; у обменного (и внешневалютного, фиата) — плюс чужие деньги обменоспособных эмитентов:
  `zz_ef_fx_reserves_metal` — требования ЦБ (`claims.md`) по курсу эмитента `var:zz_ef_rq_gpm`, если `var:zz_ef_rq_conv`
  эмитента ≠ 0 (эмитент на стандарте с металлом и покрытие ≥ 25 %, `zz_ef_convertible_v`; ставит `zz_ef_cur_par_update`
  раз в месяц — у двух стран, держащих валюту друг друга, расчёт не зацикливается).
- Членство в ТС: `zz_ef_cu_member` читают `ld_money_model.txt`, `ld_clearing_values.txt`,
  `00_economic_scripted_value.txt` (`money_value`/`money_value_in_gold` для члена).
- Валютные союзы — ниже, «Валютные союзы»; союзы E&F (Латинский, Скандинавский) — `_archive/ef_monetary_unions/`.
- GUI: биржа валют (`buy_sell_currency_in_metal_market_panel`, `buy_/sell_<cur>_in_gold_market_panel`), карточки банка
  (значения `zz_ef_v_*`), панель ставки (`gui/ld_cb_rate_panel.gui`, другой документ).

## Валютные союзы (R8в, шаг 4)
[[Валютные союзы]]; [[ADR-0130 — Валютный союз — общая валюта|ADR-0130]], [[ADR-0138 — Валютный союз — один механизм, статья договора «Монетарная интеграция»|ADR-0138]], ADR-0140–19.
- `common/treaty_articles/ld_monetary_integration.txt` — статья «Монетарная интеграция» (`kind = directed`): источник
  вступает в союз цели (цель — глава или вне союзов; обе вне союзов — основание), у обеих технология `central_banking`
  (`unlocked_by_technologies` и `can_ratify`), отношения не ниже «сердечных», глава — с ЦБ; `requirement_to_maintain` —
  член союза блока остаётся в блоке; `on_entry_into_force` → `zz_ef_mu_join`, `on_withdrawal` → `zz_ef_mu_split` (в обе
  стороны). ИИ: `inherent_accept_score` слагаемыми с подписями (база, отношения, сила валют, металл, рынок, великая
  держава, блок с «Объединением рынков» 3, исторический список), `evaluation_chance` — выше у Франции / Швеции с записью
  и у лидера блока с принципом.
- `common/scripted_effects/ld_monetary_union.txt` — `zz_ef_mu_join`, `zz_ef_mu_head_pick` (глава: лидер блока с другим
  членом в блоке, иначе член с ЦБ и наибольшим престижем — `zz_ef_mu_head_score`), `zz_ef_mu_leave` (своя валюта —
  `zz_ef_cur_set`, паритет союза), `zz_ef_mu_split` (ветка разорвавшего — по цепочке `var:zz_ef_mu_link`: двое и больше
  — новый союз, один — выходит; оставшиеся — новый глава), `zz_ef_mu_sync` (последователь: законы денежной системы и
  политики главы `activate_law` — смена стандарта сохраняет стоимость в золоте; `var:zz_ef_cur`, `zz_ef_cur_noun`,
  `money_value_target_1`, `zz_ef_bimet_ratio`, `base_rate_percentage` главы), `zz_ef_mu_head_law_changed` (из
  `on_activate_monetary_system_law` и законов денежной политики — последователи сразу берут новый закон),
  `zz_ef_mu_world_step` (мировой проход месяца: покрытие союза `var:zz_ef_mu_cover`, борьба за главенство
  `zz_ef_mu_struggle` — претендент с престижем ≥ 1,2 главы 12 месяцев, ниже 1,15 — провал; синхронизация).
- `common/scripted_triggers/ld_monetary_union_triggers.txt` — `zz_ef_mu_member`, `_is_head`, `_follower`, `_tech`,
  `_cb`, `_own_laws` (в `can_enact` законов `01_ef_monetary_system.txt`, `01_ef_monetary_policy.txt`), `_bloc_head`,
  `_same_metal`, списки исторических союзов `_latin_list`, `_scand_list`, цели и провал записей.
- `common/script_values/ld_monetary_union_values.txt` — порог борьбы (`zz_ef_mu_struggle_start` 1,2, `_fail` 1,15,
  `_months` 12 — `NPowerBlocs`), части покрытия `zz_ef_mu_cover_num` / `_den`, счётчики записей дневника.
- `common/journal_entries/ld_monetary_union_je.txt` — `ld_monetary_union_je` (лидер блока: половина блока в союзе —
  модификатор `ld_mu_union_prestige`), `ld_latin_union_je` (Франция), `ld_scandinavian_union_je` (Швеция): половина
  списка — `ld_mu_historic_prestige`; страна списка в другом союзе — провал; 25 лет — срок.
- `common/static_modifiers/ld_monetary_union.txt` — награды записей (престиж; числа — R11).
- Связи: покрытие `zz_ef_cb_cover` члена — союза; ставка `zz_ef_money_rate` последователя — главы; клиринг — группа
  `10000 + номер союза`, платежи между членами целиком требованием в общей валюте (`ld_clearing.txt`); январский
  `zz_ef_cur_set` у последователя перекрывается `zz_ef_mu_sync`.
- Лог: `EFM|…|mu_join` / `mu_join_through` / `mu_sync` (паритет до и после) / `mu_leave` / `mu_head` / `mu` (месяц:
  покрытие, паритет, стандарт, престиж).

## Рост стоимости валюты (таблица «Динамика стоимости валюты»; от E&F, окна — ADR-0187)
- `fluctuations_money_value_1_year` (полугодовой пульс страны с ЦБ, `00_on_action_main.txt`), `_5_year`, `_10_year`
  (годовой): база `money_value_var_half_<N>_year` = `money_value_rapported_inflation` на счёте 1, на счёте 3 / 6 / 11 —
  `money_value_dif_<N>` = (сейчас − база) / база, база следующего окна — то же значение, счёт 1, флаг `zz_ef_mv_ok_<N>`;
  первый вызов страны только ставит `zz_ef_mv_seen_<N>` (`01_economic_scripted_effects.txt`).
  `money_value_dif_<N>_final` — 0 без флага (его читают кризис валюты и рейтинги); таблица `gui/ld_economy_panel.gui` —
  «—» по `zz_ef_mv_ok_<N>_v`.

## Логи
- `EFM|…|std_switch|old …` — смена стандарта (`ld_standard_switch.txt:150`).
- `EFE|…|note…|cover…|std…|cb…|ref…`, `EFE|…|cand`, `EFE|…|pick` — кандидаты и выбор эталона (`08_list_effect.txt:210`).
