---
type: code
description: "Точки входа и порядок шага: Где мод входит в движок: хуки on_actions, история, планировщик, порядок шагов, логи."
project: vic3
tags: [форк, код]
paths: ["tools/ld_audit_facts.py", "common/scripted_effects/ld_state_policy.txt", "common/scripted_triggers/ld_state_policy.txt", "common/script_values/ld_state_policy.txt", "common/scripted_buttons/ld_state_policy.txt", "common/journal_entries/ld_state_policy.txt", "common/history/*", "common/on_actions/00_ef_on_action.txt", "common/on_actions/PSC_on_actions.txt", "common/on_actions/ld_*_on_actions.txt", "common/on_actions/ld_new_country_immediate_init.txt", "common/scripted_effects/00_on_action_main.txt", "common/scripted_effects/10_new_country_var.txt", "common/scripted_effects/ld_country_init.txt", "common/history/global/*.txt", "common/history/states/01_ef_states.txt", "common/history/buildings/*.txt", "events/ld_new_country_immediate_init_events.txt", "events/ld_world_month_events.txt", "events/ld_panic_events.txt", "events/ld_bank_crash_events.txt", "events/ld_start_setup_events.txt", "events/00_ef_economic_event.txt", "common/history/countries/*", "common/history/buildings/*", "common/on_actions/ld_revolution_on_actions.txt", "common/script_values/ld_revolution_values.txt", "common/on_actions/ld_roles_on_actions.txt", "common/on_actions/ld_scheduler_on_actions.txt", "common/scripted_effects/ld_scheduler.txt", "common/scripted_effects/01_stockpile_scripted_effects.txt", "common/scripted_effects/ld_*.txt", "common/scripted_triggers/ld_logs_triggers.txt", "common/game_rules/ld_game_rules.txt", "gui/ld_logs_hook.gui", "gui/scripted_widgets/ld_logs_hook.txt", "common/scripted_guis/ld_logs_debug.txt", "events/ld_logs_events.txt", "events/ld_scenario_events.txt", "common/scripted_effects/08_list_effect.txt", "common/scripted_effects/ld_listing.txt", "common/scripted_effects/ld_bank_seed.txt", "common/scripted_effects/ld_monetary_policy.txt", "common/scripted_effects/ld_standard_switch.txt", "common/scripted_effects/ld_metal_accounts.txt", "common/scripted_effects/ld_subject_metal.txt", "common/scripted_effects/ld_currency_intro.txt", "common/scripted_effects/ld_bond_ledger.txt", "common/scripted_effects/ld_money_model.txt", "common/scripted_effects/ld_acc_log.txt", "common/scripted_effects/ld_clearing.txt", "common/scripted_effects/ld_ledger.txt", "common/scripted_effects/ld_bank_subjects.txt", "common/scripted_effects/ld_nr_deposits.txt", "common/scripted_effects/ld_roles.txt", "common/scripted_effects/ld_claims.txt", "common/scripted_effects/ld_exchange_trade.txt", "common/scripted_effects/ld_investment_fund.txt", "common/scripted_effects/ld_world_month.txt", "common/scripted_effects/ld_fc.txt", "common/scripted_effects/ld_exchange.txt", "common/scripted_effects/ld_psc_log.txt", "common/script_values/ld_psc_log_values.txt", "common/scripted_effects/ld_money_log_rest.txt"]
---
# Точки входа и порядок шага

В `EFW|all` поля `pop_week` и `pop_month` дают последнюю выплату и сумму между снимками.
`land_due` и `land_paid` — последний квартал, `bc_late` — остаток просрочки. По всем книгам, включая
местные, `cap_active`, `cap_sleep` и `cap_liq` взаимоисключающие, ликвидация имеет приоритет.
`EFJ|bank_book` содержит номер книги в стране, признаки местной книги, сна и ликвидации. В `ld_audit_facts.v7`
остаток равен страновому капиталу минус три группы. В годовом ряду суммируется только месячная выплата,
прочие новые показатели берутся на конец года. Старые журналы не дают разбивки.
**Смысл.** Где мод входит в движок: хуки `on_actions`, история, планировщик, порядок шагов, логи. **Понятия:**
[[Планировщик]], [[Старт игры]], [[Новая страна]], [[Мост GUI]], [[Роли стран]].

Мод подключается к движку через ванильные хуки `on_actions` (месячный/полугодовой/годовой/5-летний пульс страны, старт
игры, создание страны, смена PM, бой) и через GLOBAL-блоки `common/history/*`. E&F вешает на хуки по одному «корневому»
on_action, `ld_*` и PSC добавляют свои. Недельного пульса страны в движке нет: недельную цепочку модели денег ведёт
самовозобновляемый on_action (`trigger_event = { on_action = ... days = 7 }`).

В `tools/ld_run_report.py` счётчики ошибок учитывают блоки с путём файла, включая `Div/0 near`.
Копии логов исключаются целиком. В `err_fork` входят имена с префиксом `ld_` и пути, найденные в форке.

В `tools/ld_run_report.py` календарь рядов исключает неполные срезы стран до расчёта индексов.
Признаки потери — меньше 80 % медианного числа стран или уменьшение охвата при пропуске EFI между
полными выгрузками. Датированные события сохраняются. В хронологии `default_enter` означает касание
лимита, `bankruptcy_declared` — объявление банкротства страны, `bank_fail` — крах банка. Каждая
запись `ai_parity` соответствует шагу корректировки паритета. В сводке соседние месяцы образуют кампанию.
Входы в дефолт одной страны с интервалом до трёх месяцев образуют эпизод. Списания считаются по
`principal_writeoff`. Паники в пределах 90 дней группируются до нового банкротства.
В `bank_minor` попадают только крахи при нескольких книгах, вкладе менее 100 и 0,1 % домашних вкладов,
когда каждая потеря, дыра и спасение меньше 0,01 % ВВП. При неполных данных событие остаётся в хронологии.
`crunch` разделён по наличию паники на старте. Подтверждение без паники требует двух месяцев стресса
или квартального падения кредитов на 5 % при полном охвате. В `bk_last` входят книги финального месяца.

В отчёте `tools/ld_run_report.py` состав валютных союзов берётся на последнюю общую дату записей `mu`.
В `audit_facts.jsonl` строки `class_portfolios` повторяют мировую оценку вкладки 3 на даты сейвов, `exchange_summary`
содержит месячные показатели каждой биржи, `gold_point_breach` указывает строки журнала с выходом за 3 %.
На дату сейва `tech_progress` даёт число живых стран и их долю мирового ВВП по каждой технологии.
`policy_matrix` группирует страны отдельно по экономическому закону, валютному стандарту и грамотности
(число грамотных к численности рабочей силы). Средние и медианы считаются по странам, доля финансовых районов и компаний
по всем уровням собственности. Железные дороги определяются по открывающей технологии `railways`.
При точном совпадении даты и однозначном теге `log_countries` считает страны с записью `EFW|all`.
M2/ВВП и кредиты/вклады считаются по суммам пар из этих записей, паи и акции по `EFU` на ту же дату.
Без наблюдений поля журнала остаются пустыми.
В `bank_liquidity` касса и расширенное покрытие делятся на один отток. К сумме кассы, половины облигаций и госзаймов
и свободной доли линии ЦБ из журнала добавляется половина вложений как оценка залога. Доля затронутых
вкладов считается по книгам до списания, в старом журнале при расхождении для единственного банка берётся его книга.
В `audit_facts.jsonl` и подсказках графиков `gdp_outlier` отмечает ВВП выше 2,5 медианы двух соседних
месяцев. Пропуски не заполняются, исходные значения сохраняются.

## Файлы
- `common/on_actions/00_ef_on_action.txt` — корневые on_action E&F (`ef_on_*_pulse_country`, `ef_on_battle_ended`,
  `com_topbar_setup_ef`).
- `common/on_actions/PSC_on_actions.txt` — PSC: распределение очков стройки по дням месяца, пересчёт метода конверсии
  при смене PM/технологии/постройке сектора.
- `common/on_actions/ld_*_on_actions.txt` — `ld_bank`, `ld_capitalization`, `ld_cb_rate`, `ld_money_model`
  — месячные хуки модели; `common/on_actions/ld_new_country_immediate_init.txt`, `ld_stockpile_state_var_init` —
  инициализация переменных; `ld_pb_ai_sector_downsize`, `ld_pb_overbuild_counter` — штраф перестройки (PSC). Имена
  on_action и эффектов внутри сохранили префикс `zz_ef_*` / `zz_pb_ef_*`.
- `common/scripted_effects/00_on_action_main.txt` — 15 тыс. строк: все эффекты, которые зовут `ef_on_*`: пульсы ЦБ/ФЦ,
  ИИ-торговля валютой, ИИ-стройка, инфляция, исторические события по датам, сбросы счётчиков кризисов.
- `common/scripted_effects/10_new_country_var.txt` — `new_country_var_ef`: заводит все переменные страны и её штатов (15
  тыс. строк); части — `new_country_var_ef_state` (штат; только не заданное), `_economy`, `_financial`, `_stockpile` —
  их же вызывает история.
- `common/scripted_effects/ld_country_init.txt` — `zz_ef_country_init` (одна точка «страна появилась», любой root),
  `zz_ef_country_vars_init` (root — страна).
- `common/history/global/*.txt`, `common/history/states/01_ef_states.txt`, `common/history/buildings/*.txt` — стартовые
  данные (см. «Старт игры»).
- `events/ld_new_country_immediate_init_events.txt` — скрытое событие `zz_ef_newcountry.1` (root — страна для
  `zz_ef_country_vars_init`).
- `events/ld_world_month_events.txt` — скрытое событие `ld_world_month.1` (мировое E&F месяца у страны №1 по рангу,
  `ld_world_month.txt`).
- `events/ld_panic_events.txt` — скрытые события `ld_panic.1` / `.2` (сообщение о начале и конце паники, root — страна;
  `ld_trust.txt`, [[ADR-0236 — Паника|ADR-0236]]).
- `events/ld_bank_crash_events.txt` — событие выбора `ld_bank_crash.1` при банкротстве банка с непокрытым остатком
  (спасение из казны vs списание на вкладчиков через `add_pop_wealth`, `ld_bank_subjects.txt`).
- `events/ld_start_setup_events.txt` — скрытые события `ld_start_setup.1` / `.2` (настройка старта E&F каждой стране при
  новой игре, root — страна).
- `events/00_ef_economic_event.txt` — события E&F (запускаются из `ef_on_yearly_pulse_event_at_date` и эффектов);
  описаны в подсистеме ef-core.

## Поток / порядок
Все хуки списочные: порядок выполнения on_action из разных файлов не гарантирован (имена файлов не задают порядок;
`ld_capitalization_on_actions.txt` собирает шаги в ОДИН on_action именно ради порядка). Пульсы размазаны по дням:
месячный пересчитывает ~1/30 стран в день, годовой — ~1/365.

### При старте игры (новая кампания)
Порядок обработки: `common/history/countries/*` (технологии) → `common/history/buildings/*` (до global!) →
`history/global/*` (по имени файла) → `history/states`.

`history/countries/ld_start_technologies.txt` — технологии стартовых денежных законов 36 стран (34 ЦБ истории:
`banking`, `currency_standards`, `central_banking`, `metalique_standard`; PBC, WUR — без `central_banking`): проверка
законов движком видит технологии истории стран, а не выданные скриптом истории.
| шаг | файл | что делает |
|---|---|---|
| 1 | `history/buildings/00_a_ef_history_var_init.txt` | заводит `country_already_financial_center=0`, `gdp_view_fc=5`, пока global ещё не отработал (иначе `financial_center_modifier` читает пустую переменную) |
| 1а | `central_bank_modifier`, `financial_center_modifier` (`09_introduction_building_lvl.txt`) | вызываются из истории до global: `central_bank_modifier` в историческом вызове не делает ничего, пока нет `base_demande_currency_fix` (модификаторы ставит первый месячный пульс `update_modifiers_bc_fc_ns`); `financial_center_modifier` вызывает `*_fixed_var` через сохранённую страну `scope:financial_center_country` (в истории `root` пуст) |
| 2 | `history/buildings/00_ef_building.txt` (4250 строк) | `BUILDINGS = { every_country }`: сначала `establish_bank_and_ef_compagnie` (компании-банки до центробанков), затем `create_building` (финцентры, шахты), ЦБ — `initialize_historic_macro_facilities_bc` (модификатор `has_central_bank`, размер 5 / 20 — [[ADR-0251 — Здание ЦБ E&F building_bank — в архив\|ADR-0251]]), `financial_center_modifier`, `is_valid_country_hmm`; PM исторических шахт (`pm_no_explosives`, `pm_no_steam_automation`) |
| 3 | `history/buildings/PSC_buildings.txt` | при технологии `urbanization` — `building_construction_regulator` в каждом штате, `set_point_conversion_method_from_tech` |
| 4 | `history/global/00_ef_economic_global_variable.txt` (55 тыс.) | `GLOBAL = every_country`: ~6300 `set_variable` на страну (тестовые, золото/серебро, инфляция, кредитный рейтинг, переменные по каждой из 95 валют `<cur>`), ~3900 `set_global_variable` (флаги валют, `<cur>_global_monetary_reference_order_limitation`), ~1800 `add_to_global_variable_list` (`monetary_systeme_list`, `financial_product_list`, списки по валютам). Переменные стран — вызов `new_country_var_ef_economy` (`10_new_country_var.txt`), после него — глобальные |
| 5 | `history/global/00_ef_financial_global_variable.txt` | `new_country_var_ef_financial`: переменные облигаций/акций/займов по странам (436 `set_variable`) |
| 6 | `history/global/00_ef_stockpile_global_variable.txt` | `new_country_var_ef_stockpile`: `looting_1_year` (счётчик грабежа ЦБ), `zz_ef_country_vars_set` (признак «страна уже инициализирована») |
| 7 | `history/global/01_ef_state_global_variable.txt` | `GLOBAL = every_state`: `new_country_var_ef_state` — переменные штатов (`gold_state_1`, `silver_state_1`, `test_var_*`, `stockpiling_*_state_1`) |
| 8 | `history/global/99_ef_history_global_variable.txt` (2,7 тыс.) | исторические начальные условия: 312 `activate_law` (денежные системы, валюта страны), стартовые `gold_state_1`/`silver_state_1` через `var:central_bank_location`, `set_institution_investment_level`, `add_amendment` (биметаллические коэффициенты FRA/USA/NET и др.), 3 `create_pop`, `add_ideology = ideology_monetary_*` для ИГ; свою валюту ЦБ кладёт в `stockpiling_<cur>_state_1` (10 % оборота E&F), чужих валют не раздаёт (`_archive/ef_start_fx_reserves/`); казну до предела резервов не пополняет |
| 9 | `history/global/PSC_global.txt` | `trigger_event = { on_action = set_construction_start }` — запуск PSC-стройки |
| 10 | `history/global/ld_start_currency_standards.txt` | после 99: `currency_standards` странам с подушным налогом |
| 11 | `history/global/zz_ef_init_stockpiling_state_vars.txt` | заводит 7 переменных `stockpiling_*_var_state_1` штатам (охрана `has_variable`) |
| 12 | `history/states/01_ef_states.txt` | `s:STATE_X = add_modifier silver_mine_max_level` (60 штатов, множитель = макс. уровень серебряной шахты) |
После лобби `on_game_started_after_lobby`: `com_topbar_setup_ef` (E&F: добавляет 7 элементов верхней панели
`com_topbar_element_inflation / law_*_standard / law_subject` и ставит их всем странам в `com_topbar_second_line`)
`zz_ef_sched_start` (`ld_scheduler_on_actions.txt`: планировщик — зонд бюджетного тика; на первом тике после первой
недели (не раньше 8.1) `zz_ef_sched_probe_step` делает настройку старта E&F один раз — каждой стране скрытые события
`ld_start_setup.1` (из годового пульса) и `.2` (месячный хаб), `ld_start_setup.txt`, `events/ld_start_setup_events.txt`,
— шаги модели со следующего дня) и `zz_ef_init_stockpile_state_vars` (`ld_stockpile_state_var_init.txt`:
`zz_ef_seed_stockpile_state_vars` — проход `every_state` для старых сейвов). PSC: `set_construction_start` (из history)
→ `set_construction_weekly_on_action` + `set_construction_country` для каждой страны.

### При создании страны
| ванильный хук | эффекты | подсистема |
|---|---|---|
| `on_country_formed`, `on_become_independent` | `zz_ef_newcountry_on_*` → `zz_ef_country_init` | инициализация страны |
| `on_revolution_start/_end`, `on_secession_start/_end`, `on_civil_war_won` | `common/on_actions/ld_revolution_on_actions.txt`: на старте революции / отделения восставшей сразу `zz_ef_country_init`; восставшей — `var:zz_ef_rv_from` (революция) / `var:zz_ef_sec_from` (отделение) = страна; лог `EFV` (проба: что существует в какой момент; значения `common/script_values/ld_revolution_values.txt`) | победа революции — та же денежная система (в работе) |
| `on_country_released_as_independent / _own_subject / _company_subject / _overlord_subject` | `zz_ef_newcountry_on_*` → `scope:target = { zz_ef_country_init }` | то же (root здесь — сюзерен; переменные — в событии, root — новая страна) |
| первый заход планировщика (страны А / Б) | `zz_ef_sched_slot_assign` → `zz_ef_country_init` (реестр счетов; переменные, если их нет) | инициализация страны |
| месячный пульс (страна без хука — создана событием) | `ef_on_monthly_pulse_recurence` (`00_on_action_main.txt`): нет `zz_ef_country_vars_set` → `zz_ef_country_vars_init`; без ЦБ — `law_no_monetary_system` + `law_no_market_liquidity`; с ЦБ — снять `has_central_bank` (новая страна ЦБ не наследует), `central_bank_modifier`, те же законы; `foreign_exchange_controls` на 23 месяца | инициализация / валютный режим |
Идемпотентность: переменные — по `zz_ef_country_vars_set` (флаг ставит сам `new_country_var_ef`), реестр — по
`zz_ef_registry`. Порядок внутри `new_country_var_ef`: состояния, экономика, финансы, грабёж (`looting_1_year`).

### Месячный пульс страны (`on_monthly_pulse_country`)
На хуке — только `zz_ef_monthly_unscheduled` (`ld_scheduler_on_actions.txt`, вместо `ef_on_monthly_pulse_country` в
`00_ef_on_action.txt`): страны вне планировщика (В, без роли, цепочка не запущена). Страны А / Б получают месячные шаги
из планировщика (`zz_ef_sched_monthly`) в порядке таблицы ниже, раз в календарный месяц, в свой день месяца:
| on_action | эффекты по порядку | подсистема |
|---|---|---|
| `ef_on_monthly_pulse_country` (E&F) | 1) `ef_on_monthly_pulse_recurence`: `update_modifiers_bc_fc_ns`, `com_topbar_save_game_compatibility_EF`, `remove_suject_currency`/`subject_currency` (валюта сюзерена для подданных), `is_at_war_monthly_pulse`, `is_in_revolution_monthly_pulse`, `maximum_number_companies_exceeded_monthly_pulse`, блоки «новая страна» (см. выше); 2) если `has_central_bank`: `central_bank_ef_on_monthly_pulse_country` (ниже) | ядро E&F |
| `central_bank_ef_on_monthly_pulse_country` (порядок) | `currency_strength_modifier`, `inflation_modifier`, 5× `inflation_on_*_market_value_fluctuations` (потребит./энерг./сырьё/промтовары/воен.), `money_value_dif_01_market_value_fluctuations`; игрок: `monetary_policy_inflation_base_rate`, `monetary_policy_inflation`/`_reset`/`_reset_law`; рынок свой: `trade_balance`; при `foreign_exchange_controls`: `devaluation_on`/`revaluation_on` | ЦБ / инфляция |
| `on_monthly_pulse` (мир, раз в месяц, после старта) | `zz_ef_roles_monthly` → `zz_ef_world_month_fire` → событие `ld_world_month.1` у страны №1 по рангу (root — она) → `zz_ef_world_month_ef` (`ld_world_month.txt`): `global_gold_silver_production` (курс серебра к золоту — один на месяц), при медиане 0 / 1 — `currency_law_list` + `money_value_global_var` + `median_currency_value`, держатель `global_monetary_reference` — `global_monetary_reference_global_var_fixe`; на старте — из `zz_ef_start_setup` между `.1` и `.2` | мировое E&F ([[ADR-0058 — Мировые расчёты E&F — раз в месяц у одной страны из планировщика\|ADR-0058]]) |
| `zz_ef_bank_monthly` (`ld_bank`) | `zz_ef_bank_seed_step` — посев частных банков при первом пульсе | модель денег: банки |
| `zz_ef_capitalization_monthly` (`ld_capitalization`) | `zz_ef_rich_literacy_update`, `zz_ef_listing_update`, `zz_ef_cap_monthly_update`, `zz_ef_listing_log`, затем `zz_ef_mass_shareholding` (модификатор по `zz_ef_msh_points`) | акции / капитализация |
| `zz_ef_cb_rate_monthly` (`ld_cb_rate`) | `zz_ef_risk_monthly`; счётчик `zz_ef_cb_rate_month` 0..2, на 3 — `zz_ef_cb_rate_step` (квартальный шаг ставки ЦБ); сид `zz_ef_rate_bias` | ставка ЦБ |
| `zz_ef_money_model_monthly` (`ld_money_model`) | `zz_ef_money_model_monthly_step` (порядок: `zz_ef_silver_rate_update`, `zz_ef_currency_trade_step`, `zz_ef_rate_policy_costs`, `zz_ef_gov_rate_step`, `zz_ef_mp_step`; лог EFX) | модель денег |
| `zz_pb_ef_ai_sector_downsize` (`ld_pb_ai_sector_downsize`; условие: ИИ, `base_rate_percentage`) | таймер `zz_pb_ef_ai_downsize_timer`, раз в 3 мес. при `speculative_share_2>=10` и избытке секторов — `zz_pb_ef_css_downsize_one` | PSC: перестройка |
| `zz_pb_ef_overbuild_counter` (`ld_pb_overbuild_counter`) | индекс `speculative_share_2` (шаг `zz_pb_ef_overbuild_step`), модификатор `zz_pb_ef_overbuilt_economy`, уведомление `zz_pb_ef_overbuild_rising`, полоса JE | PSC: перестройка |
| `zz_ef_init_stockpile_state_vars_monthly_backstop` (`ld_stockpile_state_var_init`) | `zz_ef_seed_stockpile_state_vars_backstop` — один проход за игру по глобальной переменной | инициализация |
Хук `on_monthly_pulse` (не страновый) — роли стран `zz_ef_roles_monthly` (`common/on_actions/ld_roles_on_actions.txt` →
`zz_ef_roles_world_pass`, `money-model.md`, «Роли»); PSC: `set_construction_weekly_on_action` (раскладывает
`set_construction_country` и `set_spending_value` по дням месяца через `delay_event_switch`).

### Планировщик модели денег (недельные и месячные шаги)
Одна глобальная цепочка `zz_ef_sched_day` (`common/on_actions/ld_scheduler_on_actions.txt`,
`common/scripted_effects/ld_scheduler.txt`) на якорной стране от дня бюджетного тика: день недели `zz_ef_sched_d`, номер
недели `zz_ef_sched_week`; А — недельный шаг `zz_ef_money_model_step` в свой день `zz_ef_week_slot`, Б — тоже каждую
неделю (фаза `zz_ef_week_phase` задаёт неделю моста у Б — раз в 4 — и день месячных шагов); месячные шаги (хаб E&F и
`ld_*`) — раз в календарный месяц в свой день месяца `zz_ef_m_offset`, порядок фиксирован (`zz_ef_sched_monthly`);
мировой проход (окна мировой строки и клиринга) — в конце дня 6. Подробно — `money-model.md`, «Поток / порядок», п. 0.
Порядок в `zz_ef_money_model_step` (`ld_money_model.txt`): `zz_ef_probe_newyear_cash`, `zz_ef_fx_metal_update`,
`zz_ef_cbfx_week_step`, `zz_ef_am_sweep`, `zz_ef_bond_ledger_step`, `zz_ef_metal_start_step` (+ `_cb_before`,
`_cb_after`, `zz_ef_metal_start_log`), `zz_ef_cb_metal_start_step`, `zz_ef_consol_step`, `zz_ef_business_credit_step`,
`zz_ef_metal_week_step`, далее агрегаты M0..M3 и лог EFW; `zz_ef_money_hook_receive` вызывается из моста GUI. PSC-хук:
`on_production_method_changed`, `on_building_built`, `on_acquired_technology` (см. PSC).

### Полугодовой пульс (`on_half_yearly_pulse_country`)
`ef_on_half_yearly_pulse_country`:
| условие | эффекты |
|---|---|
| всегда | `ef_on_half_yearly_pulse_recurence`: `ai_building_strategy` (ИИ строит частные железные дороги в штатах с `state_market_access < 0.80`), `fluctuations_gdp_1_year`, `economic_sentiment_index_base_JE_fixe_half_year_pulse`, `law_no_monetary_system` |
| `has_central_bank` | `central_bank_ef_on_half_yearly_pulse_country`: игрок — `monetary_policy_ideology_dynamic`; `has_central_bank_SS_BS_GS_GES_NISO` — `fluctuations_money_value_1_year`, `leading_producer_of_oil`; ИИ — `ai_credit_at_central_bank`, `ai_refund_central_bank`; золотой обменный — `reference_currency_in_gold_fixe`; береговые порты — `is_treaty_port_disable_pm_market_liquidity`; ранг №1 — `fluctuations_silver_to_gold_rate_1_year`, `global_arbitrage_bank_variable_list`; ИИ — `base_rate_change` (пустое тело); `crisis_general_reset_count`; держатель `global_monetary_reference` — `privat_bank_buy_currency` (пустое) |
| `has_financial_center` | `financial_center_ef_on_half_yearly_pulse_country`: только `interest_per_month_from_foreign_debt_investment` (снимок/крах капитализации вынесены в месячный `zz_ef_cap_monthly_*`) |
| `global_monetary_reference` | `money_value_global_var` |

### Годовой пульс (`on_yearly_pulse_country`)
`ef_on_yearly_pulse_country` по порядку: (держатель `global_monetary_reference`) `national_capacity_variable_list`,
`country_index_variable_list`, `central_bank_debt_variable_list`, `median_currency_value`, `global_monetary_reference_1`
→ `ef_on_yearly_pulse_recurence` (`fluctuations_gdp_5_year`, `_10_year`, `is_at_war_years_pulse`) →
`ef_on_yearly_pulse_reset` (сбросы лимитов, `looting_1_year_on_action` —
`common/scripted_effects/01_stockpile_scripted_effects.txt`, обнуление годового счётчика грабежа, 29×
`clear_<good>_contract_1_year`) → `central_bank_ef_on_yearly_pulse_country` (проценты ЦБ в золоте, накопленная инфляция,
`monetary_systeme_transition` для ИИ, `credit_at_central_bank_interest_per_week[_off]`,
`central_bank_production_methods`, `_3` для золотого обменного стандарта, `money_value_target_modification`,
`extreme_weak_currency_solution[_player]`, `*_count_reset_condition`, арбитраж биметаллизма до 1873
`private_bank_arbitrage_gold_drain/_silver_drain`) → `financial_center_ef_on_yearly_pulse_country`
(`ai_buy_central_bank_debt`, `sovereign_bond_yields`, `bond_maturity_on_action`) → `country_credit_rating` (ранг ≥ unrecognized_power) → `gdp_view_on_action`,
`macro_facilities_on_action_bc`, `has_tech_central_bank_but_no_building_central_bank`,
`has_currency_law_but_no_building_central_bank`, `gdp_view_on_action_fc`,
`has_tech_financial_center_but_no_building_financial_center`, `has_second_financial_center` →
`ef_on_yearly_pulse_event_at_date` (исторические события по датам: объединение Германии/Италии, события
`00_ef_economic_event.5..65`, `silver_crisis_progress`).

### 5-летний пульс
- `on_five_year_pulse_country` → `ef_on_five_year_pulse_country`: ЦБ — `central_bank_ef_on_five_year_pulse_country` (ИИ
  не подданный: `money_value_target_modification`; страна №1: `scandinavian_leader_list_1_list`); ФЦ —
  `fiancial_center_ef_on_five_year_pulse_country` (`position_regulator`).

### Прочие хуки
| хук | on_action → эффекты |
|---|---|
| `on_battle_ended` | `ef_on_battle_ended` → `enemy_stats_is_occuped` при `enemy_stats_is_occuped >= 1` |
| `on_acquired_technology` (PSC) | `on_acquired_construction_tech` → `set_point_conversion_method_from_tech` |
| `on_building_built` (PSC) | `on_construction_sector_built` → `set_new_point_conversion_method` |
| решение `00_ai_loooting_decisions_1` (ИИ) | `enemy_capital_is_occuped` (грабёж ЦБ-штата), событие `00_ef_economic_event.35` игрокам; `looting_1_year_on_action` годом |

## Переменные
| имя | смысл | пишет | читает |
|---|---|---|---|
| `zz_ef_country_vars_set` | страна уже инициализирована E&F | `new_country_var_ef` (рядом с `looting_1_year`), history `00_ef_stockpile_global_variable` | `zz_ef_country_init`, `zz_ef_newcountry.1`, `ef_on_monthly_pulse_recurence` |
| `base_rate_percentage` | ставка ЦБ (признак инициализации для `zz_pb_ef_*`) | `new_country_var_ef`, `zz_ef_cb_rate_step` | `zz_pb_ef_overbuild_counter`, `zz_pb_ef_ai_sector_downsize` |
| `zz_ef_week_slot`, `zz_ef_week_phase`, `zz_ef_m_offset`, `global_var:zz_ef_week_slot_n` | день недели шага страны (0..6), фаза 4 недель (0..3), день месяца месячных шагов / счётчик выданных слотов | `zz_ef_sched_slot_assign` | планировщик (`ld_scheduler.txt`) |
| глобальные `zz_ef_sched_alive`, `zz_ef_sched_d`, `zz_ef_sched_week`, `zz_ef_dom`, `zz_ef_month_n` | планировщик жив / день недели / неделя / день месяца / месяц | `ld_scheduler.txt`, `ld_roles_on_actions.txt` | `ld_scheduler.txt` |
| `zz_ef_cb_rate_month` | счётчик месяцев до шага ставки (0..2) | `zz_ef_cb_rate_monthly` | оно же |
| `speculative_share_2` | индекс перестройки | `zz_pb_ef_overbuild_counter` | `financial_center_je_2` |
| `last_construction_run` | дата последнего PSC-пересчёта | `set_construction_country` | PSC |
| `country_already_financial_center`, `gdp_view_fc` | стартовые флаги ФЦ | `00_a_ef_history_var_init`, history global | `financial_center_modifier` |
| `global_monetary_reference` (модификатор) | единственная страна — держатель общих списков/медианы | `global_monetary_reference_1` | `ef_on_*` гейты |

## Вызовы и связи
- Модель денег `ld_*`: месячные хуки зовут эффекты из `common/scripted_effects/ld_*.txt`; из тел E&F зовутся
  `zz_ef_cb_rate_step`, `zz_ef_std_switch_before/after`, `zz_ef_mp_init/_clear`, `zz_ef_crisis_redeem` (в
  `01_economic_scripted_effects.txt`), `zz_ef_cur_intro` (в `09_introduction_building_lvl.txt`).
- Эффекты E&F, меняющие металл денежной власти (`zz_ef_am_*` страны, [[ADR-0148 — Счета денежной власти|ADR-0148]]): `enemy_capital_is_occuped`,
  `zz_ef_crisis_redeem` (через `zz_ef_rq_crisis_resell`); в штат ЦБ (`gold_state_1` / `silver_state_1`, забирает
  `zz_ef_am_sweep`) — стартовые значения `99_ef_history_global_variable.txt` и кнопка
  `transfer_gold_to_central_bank_metal_reserves`.
- GUI: верхняя панель — `com_topbar_setup_ef`; пульсы GUI не вызывают, но scripted_guis зовут `reset_*`,
  `stockpiling_capital_state_transfert`, `reset_debt_in_national_currency_player`.

## Логи

`EFJ|sovereign_event` фиксирует вход в дефолт, выход, объявление банкротства, списание основного долга и дипломатическую реакцию. В число дефолтов входит только `default_enter`. Реестр проверяет переходы до очистки требований. Стройку и фонд погашения ограничивает большая из нагрузок по лимиту игры и по расчётному лимиту. Рейтинг использует расчётный лимит.

`EFM|cpi_gap` хранит последний вход расчёта давления на цены. Из общей разницы предложений и заявок вычтены финансовые товары, строительные товары PSC и металлы. [[Биржа]] финансового центра не закупает товарные облигации и не выпускает товарные паи. До технологии взаимных фондов подписка доступна только высшему классу, событие `early_subscription` отмечено `pre_mutual`.
Логи пишутся `debug_log` в `game.log`/`debug.log`, формат `EFx|дата|страна|метка|поле значение|…`. **Все записи — только
при условии `zz_ef_logs_on`** (`common/scripted_triggers/ld_logs_triggers.txt`): правило игры «Ledgerdemain: отладочные
журналы» (`common/game_rules/ld_game_rules.txt`, по умолчанию выключено; локализация `ld_game_rules_l_*.yml`) или
глобальная переменная `zz_ef_logs_on` — её ставит игра в режиме отладки (`-debug_mode`: в интерфейсе есть
`[InDebugMode]`, в скрипте нет — скрытый виджет `gui/ld_logs_hook.gui`, регистрация
`gui/scripted_widgets/ld_logs_hook.txt`, приёмник `zz_ef_logs_debug_sg` в `common/scripted_guis/ld_logs_debug.txt`) или
скрытое событие `zz_ef_logs.1` (`events/ld_logs_events.txt`, консоль `event zz_ef_logs.1`; скрипт прогона песочницы шлёт
его сам). Событие `zz_ef_logs.2` выключает логи до конца партии и ставит `zz_ef_logs_off` — режим отладки их больше не
включает (замер скорости без логов, `-NoModLogs`). Каждая строка обёрнута:
`if = { limit = { zz_ef_logs_on = yes } debug_log = "…" }`; эффект `zz_ef_money_log_rest` (только строки лога) —
условием в месте вызова. Гейтов-флагов нет, кроме отмеченных. Эффекты ниже — единицы кода, на каком шаге вызываются
указано в колонке «шаг». Накопители, которые читают только логи, тоже копятся только при `zz_ef_logs_on`: мировые суммы
`EFG` (`zz_ef_wld_in`, `_out`, `_nocl`, `_subj_in/_out`, `_hume(_abs)`, `_n`, `_n0`, `_in_m`, `_out_m`, `_trade_m`,
`_abr_m`, `_div_m`, `_bond_m`, `_sub`, `_waint` — `zz_ef_world_acc`), «прочее» мира `EFJ|WORLD` (`zz_ef_wld_other*`,
`ld_ledger.txt`), мировая линия металла `EFV` (`zz_ef_wm_*`, `zz_ef_wm_add`), счётчики моста (`zz_ef_hook_calls`,
`zz_ef_hook_probe_calls`). Модель читает и копит всегда: `zz_ef_wld_gpm_*`, `zz_ef_wld_wexp/wimp/wfee`,
`zz_ef_wld_waown/wfown`. В строке лога страну выводить через `THIS`: `SCOPE.sCountry('…')` в `debug_log` выводит пусто.

| префикс | файл:строка | что пишет | шаг |
|---|---|---|---|
| EFE | `common/scripted_effects/08_list_effect.txt:210,267,288` | великие державы: рейтинг (`country_credit_note_fixe`), покрытие, резервы в золоте; кандидаты на эталонную валюту; выбранная (`pick`) | годовой, `national_capacity_variable_list` (держатель `global_monetary_reference`) |
| EFL | `common/scripted_effects/ld_listing.txt:76` | уровни HQ, доля листинговых, дивиденды, капитализация, `cap_gdp`, дисконт | месячный `zz_ef_capitalization_monthly` → `zz_ef_listing_log` |
| EFK | `common/scripted_effects/ld_bank_seed.txt:36` | рынок: уровни банков (`zz_ef_bank_l`), `tc` (`zz_ef_bank_w`) | месячный `zz_ef_bank_seed_step` |
| EFK | `common/scripted_effects/ld_bank_seed.txt:570` | штат: желаемое число банков (`zz_ef_bank_n`) | `zz_ef_bank_seed_state` |
| EFM | `common/scripted_effects/ld_monetary_policy.txt:65,130,179` | `done` (завершение девальвации/ревальвации: покрытие, цель), `step` (шаг: направление, взведён ли), `ai_parity` (ИИ меняет паритет) | месячный `zz_ef_mp_step`; `zz_ef_mp_complete` |
| EFM | `common/scripted_effects/ld_standard_switch.txt:107` | смена денежного стандарта: старый/новый паритет | на смене закона, `zz_ef_std_switch_after` (из `01_economic_scripted_effects.txt:9565`) |
| EFM | `common/scripted_effects/ld_metal_accounts.txt:251` | `metal_start`: начальный металл ЦБ, что сделано | недельный, `zz_ef_metal_start_log` |
| EFM | `common/scripted_effects/ld_subject_metal.txt` | `metal_heir` (металл населения, банков и денежной власти исчезнувшей страны перешёл владельцу её столицы — итоги наследника) | мировой проход недели `zz_ef_metal_heir_world` |
| EFH | `common/scripted_effects/ld_subject_metal.txt` | `gone` (исчезнувшая страна, `tag`) и следующей строкой `heir` (её наследник, `tag`) — по ним скрипт прогона пересаживается на наследника, когда страна игрока исчезла ([[ADR-0209 — «Конец игры» в прогоне\|ADR-0209]]) | мировой проход недели `zz_ef_metal_heir_world` |
| EFM | `common/scripted_effects/ld_currency_intro.txt` | `cur_intro_parity`: ввод валюты — стандарт и паритет до и после | `zz_ef_cur_intro` (из `introduction_new_currency`) |
| EFT | `common/scripted_effects/ld_metal_accounts.txt:514` | потоки металла ЦБ/банков/населения за неделю | недельный `zz_ef_metal_week_step` |
| EFV | `common/scripted_effects/ld_metal_accounts.txt:521` | WORLD: суммы металла по ЦБ (с кубышкой казны) / банкам / населению, кубышка казны отдельно (`tr_g`, `tr_s`), баланс закупок/продаж; рынки мира за неделю — добыча, потребление, заказы покупки и продажи золота и серебра (`prod_*`, `cons_*`, `buyo_*`, `sello_*`, в товарах), цены | недельный `zz_ef_world_metal_log` (из `ld_money_model.txt:742`) |
| EFQ | `common/scripted_effects/ld_metal_accounts.txt:580` | сверка металла (`oth_g/oth_s`, ЦБ, стандарт) | `zz_ef_metal_reconcile` |
| EFB | `common/scripted_effects/ld_bond_ledger.txt:94` | книга облигаций страны: принципал, на руках, проценты, погашение, списание | недельный `zz_ef_bond_ledger_step` |
| EFW | `common/scripted_effects/ld_money_model.txt:260` | M0..M3, оборот, ЦБ, заграница, дельты (только игрок или ВВП > 20 млн) | недельный `zz_ef_money_model_step` |
| EFW | `common/scripted_effects/ld_acc_log.txt` | `acc`: все счета подсказки денег (M0–M3, наличные, накопления, вклады, касса предприятий и зданий «Банк», пул, долг ЦБ, кредиты, капитал и облигации банков, казна и её облигации, чистая позиция, облигации за рубежом, валюта в ЦБ, наша валюта за рубежом, резервы ЦБ, покрытие, инфляция, индекс цен), ВВП, экспорт, импорт, сальдо рынка, «прочее»; строка `WORLD|acc` — суммы по странам с моделью | месячный: страна — `zz_ef_money_model_monthly_step`, мир — `zz_ef_world_month_ef` |
| EFW | `common/scripted_effects/ld_acc_log.txt` | `budget` (В.R4б.14): бюджет недели по движку — доходы и расходы всего и фиксированные (`inc`, `exp`, `fix_inc`; постоянных расходов движок 1.13 скрипту не даёт), армия `mil`, чеканка `mint` (`zz_ef_raw_minting_week`: `country_minting_add` × (1 + `country_minting_mult`)), долг `debt` и `credit`, пул брутто и нетто, перевод пула на частную стройку `pool_constr` | месяц, вместе с `acc` |
| EFW / EFV | `common/scripted_effects/ld_acc_log.txt` (`zz_ef_all_log`, значения — `ld_run_log_values.txt`) | `EFW|<страна>|all` — каждая страна с моделью раз в месяц: тег (`tag`, у переименованной страны тот же), ВВП, M2, цены, покрытие, ЦБ, пул и его приход / расход / перевод на стройку, казна, долг, кредит, облигации за границей, доходы и расходы, накопления, вклады, кредиты, капитал банков, металл населения, его доля и цель, сданное в ЦБ / банки, металл банков, ЦБ (`cbm`) и кубышки казны (`trm`) отдельно, радикалы, лоялисты, уровень жизни, грамотность, легитимность, уровни государства и частников; рынок страны (`mkt`), статья «движок: оплачено сверх продаж рынка» нарастающим итогом (`leak_cum`), у владельца рынка — разрыв его рынка за те же шаги (`gap_cum`; отчёт `run-report` сравнивает по рынкам, [[ADR-0204 — Пробы в логах при закрытии\|ADR-0204]]); `EFV|<владелец рынка>|mkt` — золото и серебро рынка: заказы, продажи, выпуск, потребление, доля исполнения, цены | месяц, `zz_ef_world_month_ef` (при логах) |
| EFG | `common/scripted_effects/ld_money_model.txt:608` | WORLD: потоки валюты по миру | недельный (через `zz_ef_world_acc`) |
| EFN | `common/scripted_effects/ld_clearing.txt` | WORLD: расчёт клиринга недели — сведено внутри групп металла и между ними, комиссия, не сведено миром, металлом, долгом недели, мировая строка | `zz_ef_clr_settle` (конец недели, при логах) |
| EFA | `common/scripted_effects/ld_money_model.txt:419` | проценты, ЦБ, прямые инвестиции | `zz_ef_bridge_apply` (недельный шаг) |
| EFR | `common/scripted_effects/ld_money_model.txt:446` | внешние потоки, сбережения, депозиты, пул банков | `zz_ef_bridge_apply` (недельный шаг; числа моста — `zz_ef_money_hook_receive`` |
| EFX | `common/scripted_effects/ld_money_model.txt:915` | стандарт, ЦБ, `money_value_0`, цель, покрытие, металл, M2 | месячный `zz_ef_money_model_monthly_step` |
| EFJ | `common/scripted_effects/ld_ledger.txt` | `tr_jump`: необъяснённый сдвиг казны за шаг больше `zz_ef_other_tr_jump_min` (300 тыс.) — резерв золота, его предел, долг, кредит, пул, война; сверка по запасам: «прочее» страны логов и любой страны с «прочим» недели больше `zz_ef_other_log_min` (20 тыс.) (запас, изменение, часть пула, часть казны и её изменение, казна за вычетом долга, бюджет недели, пул, книга банков, капитал, вклады, недель в шаге, роль; потоки пула недели — изменение, взносы, перевод в казну, новый и гашеный бизнес-кредит, вклады на стройку, доход пула брутто и нетто; части книги банков `b_*` — вклады чужих ЦБ в реестре и ещё не проведённые в пул, фонда, кредит ЦБ, деньги казны, потреб- и бизнес-кредит, облигации, вложения, купленные уровни); `WORLD` — сумма изменений «прочего» за неделю, из них казна, сумма модулей, число стран | недельный шаг (`zz_ef_reconcile`), мировой проход (`zz_ef_other_world_log`) |
| EFJ | `common/scripted_effects/ld_ledger.txt` | `lvl`: шаг, отнёсший кратное к выкупу уровней, — пул, казна, изменение уровней государства (`d_govlv`), недель в шаге, уровни государства и частников, уровни «Банка» государства и всего, пул и его приход / расход, необъяснённое казны — отличить приватизацию от случайного кратного | недельный (`zz_ef_reconcile`) |
| EFJ | `common/scripted_effects/ld_money_model.txt` (начало `zz_ef_money_model_step`) | `bank_cap`: капитал банков, его изменение за прошлый шаг и известные статьи — проценты по вкладам, по потребительскому и бизнес-кредиту, по кредиту ЦБ, вкладам нерезидентов и фонда, вклад банков в фонд; вклады, доходность кредитов, ставка вкладов | недельный, страны логов |
| EFJ | `common/scripted_effects/ld_acc_log.txt` | `comp`: счёт компании ([[ADR-0220 — Счёт компании\|ADR-0220]]) — уровни компании и её доля кассы зданий страны по уровням; `comp_sum`: касса зданий, уровни страны и компаний, касса на уровень (страны логов) | месяц мира с логами, `zz_ef_all_log` |
| EFJ | `common/scripted_effects/ld_bank_subjects.txt` | `bank_subj`: субъекты-банки страны ([[ADR-0173 — Кто такой банк\|ADR-0173]]) — число, уровни «Банка» страны, государства, компаний (по окну), масштаб уровней компаний, «частных банкиров», сумма долей; `bank_subj_co` — субъект-компания: уровни, доля (страны логов) | недельный (`zz_ef_bk_subj_step`, после сверки) |
| EFJ | `common/scripted_effects/ld_money_model.txt` | `opening_money` — M0 и M2 после открытия счетов | старт |
| EFJ | `common/scripted_effects/ld_fund_books.txt` | `early_subscription` — выданные паи населения класса U до технологии взаимных фондов | подписка |
| EFX | `common/scripted_effects/ld_money_model.txt` | `convertible` — активный размен, `vtp` — отношение к собственному паритету | денежный шаг |
| EFW | `common/scripted_effects/ld_acc_log.txt` | `all` — остаток фонда погашения `term_fund` | месяц |
| EFK | `common/scripted_effects/ld_bank_subjects.txt` | `bank_fail` — вклады страны `home_dep` до выплаты потерь | банкротство |
| EFJ | `common/scripted_effects/ld_bank_subjects.txt` | `bank_sum`: книга по банкам ([[ADR-0174 — Что делится по банкам\|ADR-0174]]) — расхождение суммы субъектов со счетами страны (`diff`) и картами (`map_diff`), 0; остатки недели по счетам (`r_cap`, `r_dep`, `r_cc`, `r_bc`, `r_cbd`, `r_inv`, `r_mg`), капитал и его доля в доходных активах, плечо (`lev`), свободный лимит кредита (`free`), свободные деньги пула (`pfree`, [[ADR-0248 — Покупки банков на бирже и выплата казне — из свободных денег пула\|ADR-0248]]), рост делового кредита сверх него (`over`, [[ADR-0241 — Лимит кредита — у каждого банка свой\|ADR-0241]]), ставка делового кредита страны (`bc_rate`, [[ADR-0240 — Кредит стройке\|ADR-0240]]); `bank_book` (`bank_book_co` — имя компании) — счета субъекта: вид, уровни, доля, ставка, капитал, вклады, кредиты, долг ЦБ, активы, металл, доля в пуле, свободный лимит, ставка кредита (`lrate`), ликвидные активы и отток за четыре недели (`liquid_assets`, `4w_outflow`) (страны логов) | недельный (`zz_ef_bk_book_step`) |
| EFJ | `common/scripted_effects/ld_bank_subjects.txt` | `bank_div`: капитал банков сверх норматива — владельцам за месяц ([[ADR-0242 — Капитал банков сверх норматива — владельцам\|ADR-0242]]): компаниям-банкам (`co`), населению — «частные банкиры» (`pop`), казне — «госбанки» (`tr`, не больше свободных денег пула `pfree`, [[ADR-0248 — Покупки банков на бирже и выплата казне — из свободных денег пула\|ADR-0248]]); капитал после и его доля в доходных активах | месячный (`zz_ef_bk_div_step`, `zz_ef_bank_monthly`) |
| EFK | `common/scripted_effects/ld_nr_deposits.txt` | `nr_short`: вклады чужих ЦБ сняты сверх пула — недостающее (`short`) ЦБ дал банкам кредитом (без ЦБ — в капитал банков), выплачено из пула (`paid`) | недельный `zz_ef_nr_dep_step` |
| EFK | `common/scripted_effects/ld_bank_subjects.txt` | `bank_fail`: банкротство субъекта-компании ([[ADR-0178 — Банкротство банка\|ADR-0178]]) — дыра, вклады населения, потери населения и фонда, уровни | месячный (`zz_ef_bk_fail_step`) |
| EFY | `common/scripted_effects/ld_roles.txt` | WORLD: число стран по ролям А / Б / В, смен за месяц, ВВП 40-й и 50-й страны; строка `move` — смена роли страны (прежняя роль, месяцев в ней, месяцев ниже 50-го места, ВВП) | месячный проход `zz_ef_roles_world_pass` |
| EFI | `common/scripted_effects/ld_claims.txt` | WORLD: число требований, итоги должников, расхождения (деньги, облигации, паи); страна — расхождение по должнику | `zz_ef_rq_world_check` из `zz_ef_world_month_ef` (месяц, при логах) |
| EFD | `common/scripted_effects/ld_exchange_trade.txt` | биржа: строка страны биржи за неделю (активов в стакане, шаги bid / ask фонда, его место); строка должника по активу со сделками (`asset|kind` 1 — деньги, 2 — облигации; множители `mul_m` / `mul_b`; шаг цены расчёта, сведено, взял / отдал фонд, всего продаж и покупок); `player|side|kind|amount` — заявка игрока (сторона 1 — покупка, 2 — продажа); `arb` — арбитраж биметаллизма ЦБ (законное и мировое соотношения, золото и серебро ЦБ, прибыль фонда, комиссия); `WORLD` за месяц — заявки, активы, сделки, стоимость в золоте (аукцион, покупки и продажи фондов, ЦБ-эмитенты в валютных точках `cb_buy_g` / `cb_sell_g`, между биржами `cross_g`), металл обменных ЦБ, их валюта в покрытии, множитель пирамиды резервов, чужие деньги, взаимные остатки и их доля, золото арбитража ; `xch_month` — показатели месяца биржи ([[ADR-0183 — Показатели биржи вместо пунктов индекса\|ADR-0183]]): оборот в золоте `to_g` (деньги `to_m_g`, облигации `to_b_g`), сделки, доля из-за границы `foreign`, комиссия `fee_g`, капитализация по рынку `cap_g` и по базе `cap_base_g`, перегрев `heat`, участники, активы, оборот 12 месяцев `year_to_g`, капитал фонда `fund_g`, оценка пая `nav`, своя биржа `has`, куплено / продано по видам держателя `b_/s_<cb|bk|pp|tr>_g` | неделя: `zz_ef_xch_clear_exchange` (мировой проход); месяц: `zz_ef_xch_month_log` из `zz_ef_world_month_ef` (при логах), `xch_month` — `zz_ef_xch_month_roll` оттуда же |
| EFU | `common/scripted_effects/ld_investment_fund.txt` | фонд биржи: вклад, капитал, паёв на руках (итог вида f), приток из-за границы за неделю, стартовый вклад, проценты, ёмкость; доход страны с комиссий биржи и деньги казны с биржи за последний шаг | `zz_ef_fund_log` из `zz_ef_world_month_ef` (месяц, при логах) |
| EFH | `common/scripted_effects/ld_world_month.txt`, `common/scripted_effects/ld_fc.txt`, `common/scripted_effects/ld_exchange.txt` | WORLD: число бирж мира и стран по маршрутам (`own`, `market`, `bloc`, `lever`, `world`; месяц, при логах); страна — `bind`: штат биржи из истории (старт); `route`: маршрут биржи страны логов (`how` — 1 своя, 2 хозяин рынка, 3 свой блок, 4 сильнейший блок, 5 мировая; `exchange`) | `zz_ef_world_month_ef`, `zz_ef_fc_bind`, `zz_ef_xch_route` |
| EFZ | `common/scripted_effects/ld_psc_log.txt` | стройка PSC за неделю: траты, роздано штатам, очки, остаток, выпуск стройтоваров, прибыль и уровни стройсекторов (`common/script_values/ld_psc_log_values.txt`), рычаг кредита частной доли (`cf`, [[ADR-0241 — Лимит кредита — у каждого банка свой\|ADR-0241]]), k рынка дерева и железа (`kw`, `ki`, [[ADR-0243 — Регулятор стройки — не больше предложения рынка\|ADR-0243]]) (`construction.md`, «Логи») | `zz_ef_psc_log` |
| EFC | `common/scripted_effects/ld_money_model.txt:1177,1179` | кризисный выкуп валюты: должно/выплачено; эмитент | `zz_ef_crisis_redeem` (из `zz_ef_rq_crisis_resell`) |
| EFO / EFF | `common/scripted_effects/ld_money_log_rest.txt:5` / `6–10` | остаток баланса / статьи по зданиям, банкам, заграничные, казна, ЦБ | недельный `zz_ef_money_log_rest` (из `ld_money_model.txt:544`) |
| EFM | `common/scripted_effects/ld_acc_log.txt` (`zz_ef_mkt_week_log`) | рынок страны (тег владельца `mkt`), у владельца — баланс рынка движка `bal`, разрыв рынка `gap` и по группам товаров мода (`gap_fin` — облигации, акции, валюты; `gap_psc` — стройматериалы PSC; `gap_metal` — золото и серебро; [[ADR-0204 — Пробы в логах при закрытии\|ADR-0204]]), заказы покупки и продажи; отчёт `run-report`, разбор — `tools/ld_mkt_check.py` | недельный, после `EFO` |
Других `debug_log` в `common/` и `events/` нет (grep по `debug_log` и `log =`).

## Государственная политика

Дневник `ld_state_policy` доступен игроку после открытия банковской книги. Кнопки меняют флаги
`ld_mode_*`. ИИ пересматривает их в соответствующей фазе расчёта. Условия и пороги лежат в одноимённых
файлах `common/scripted_triggers/` и `common/script_values/`. Смена режима не отменяет обязательств.

- `ld_term_step` ведёт два среза внутреннего требования банков. Новые фактически оплаченные выдачи
  попадают в короткий остаток, который убывает на 1/13 за неделю. Это оценка концентрации при отсутствии
  календаря движка. При дефиците, отрицательном прогнозе и пике выше недельного дохода половина переходит
  в десятилетние бумаги. Прогноз учитывает амортизацию и премию 0,5 п. п. Проценты с премией ниже 20% дохода.
  Номинал остаётся в том же активе, кредитный лимит стройки не расходуется.
- `ld_tax_margin` удерживает 5% положительного остатка полученных процентов после расходов на вклады и ЦБ.
  Платежи бизнеса сначала покрывают проценты. Дивиденды компаний и индексов облагаются при получении,
  у фондов до зачисления на обе стороны счёта. Выкуп паёв и валютные сделки исключены.
  Платёж ограничен свободным пулом. ИИ требует дефицит и финцентр или вклады выше 10% ВВП,
  выходит при оттоке, свободном предпринимательстве, панике, дефолте или восстановлении банков.
- `ld_bc_settle` оплачивает до 1 п. п. первого купона по 10% выдач на частную стройку банков сверх
  норматива капитала. Признак нехватки финансирования — расходы стройки выше взносов при положительном
  результате бизнеса и инфраструктурного сектора. ИИ дополнительно требует низкого отношения кредитов
  к вкладам. Расход ограничен профицитом и резервами.
- `ld_bridge_decide` при панике и нехватке ликвидности на четыре недели выдаёт под половину деловых
  кредитов за вычетом долга ЦБ мост с премией 2 п. п. Переоценка залога, истечение 90 дней или передача
  книги требуют расчёта в ближайший шаг. Остаток закреплён за книгой, просрочка ведёт к санации.
  При неположительном капитале действует обязательное урегулирование. ИИ выбирает мост для платёжеспособных.

Строка `EFK|дата|страна|policy|debt/tax/bc/bridge|on/off/use/repay/resolution/loss|amount N`
фиксирует смену режима или операцию в местных деньгах. Для обмена это номинал, для налога и льготы
сумма проводки, для моста выдача, погашение или потеря. В `tools/ld_run_report.py` вкладка проверок
показывает счётчики по странам, в `audit_facts.jsonl` запись `policy` содержит также суммы.
