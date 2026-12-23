---
type: code
description: "Стройка (PSC + E&F private construction + лимит секторов): Стройка — PSC внутри форка: частный сектор и казна платят за строительные товары, частная стройка — кредит банков из пула, рычаг — ставка."
project: vic3
tags: [форк, код]
uses: ["[[vanilla/Механики/Стройка]]", "[[psc/Механики/Стройка (PSC)]]", "[[vanilla/Термины/Частное строительство]]"]
replaces: ["[[vanilla/Потоки/Казна оплачивает стройку]]", "[[vanilla/Потоки/Сектора покупают стройматериалы]]"]
paths: ["common/buildings/ld_pm_retooling.txt", "common/on_actions/ld_pm_retooling.txt", "common/production_method_groups/ld_pm_retooling.txt", "common/production_methods/ld_pm_retooling.txt", "common/script_values/ld_pm_retooling.txt", "common/scripted_effects/ld_pm_retooling.txt", "common/production_methods/ld_ownership_evolution_pm.txt", "common/script_values/ld_land_buyout_values.txt", "common/script_values/ld_ownership_evolution_values.txt", "common/static_modifiers/ld_ownership_evolution.txt", "common/buildings/zz_PSC_construction.txt", "common/building_groups/zz_PSC_building_groups.txt", "common/production_methods/zz_PSC_construction.txt", "common/production_method_groups/PSC_construction.txt", "common/goods/PSC_goods.txt", "common/defines/PSC_defines.txt", "common/history/global/PSC_global.txt", "common/history/buildings/PSC_buildings.txt", "common/modifier_type_definitions/PSC_building_modifier_types.txt", "common/static_modifiers/PSC_modifiers.txt", "common/alert_types/PSC_alert_types.txt", "common/on_actions/PSC_on_actions.txt", "common/scripted_effects/PSC_scripted_effects.txt", "common/scripted_effects/PSC_delay_event_switch.txt", "common/script_values/PSC_construction_values.txt", "common/scripted_guis/PSC_construction_sguis.txt", "gui/PSC_construction_panel.gui", "gui/shared/PSC_construction_spending_options.gui", "gui/PSC_construction_expense_widget.gui", "gui/PSC_states_panel_buildings.gui", "gui/PSC_goods_texticons.gui", "common/game_concepts/PSC_game_concepts.txt", "gui/scripted_widgets/PSC_scripted_widgets.txt", "common/scripted_effects/ld_psc_market_fill.txt", "common/script_values/ld_psc_market_fill_values.txt", "common/script_values/ld_psc_private_allocation.txt", "common/script_values/ld_pb_overbuild_values.txt", "common/script_values/ld_pb_remap_pcs_values.txt", "common/on_actions/ld_pb_overbuild_counter.txt", "common/on_actions/ld_pb_ai_sector_downsize.txt", "common/scripted_effects/ld_pb_ai_sector_downsize_effects.txt", "common/static_modifiers/ld_pb_overbuild_modifiers.txt", "common/messages/ld_pb_overbuild_messages.txt", "common/scripted_buttons/ld_pb_css_private_ban_buttons.txt", "common/scripted_guis/ld_pb_fso_sguis.txt", "gui/scripted_widgets/ld_pb_fso_widgets.gui", "gui/ld_national_capacity_chart.gui", "common/static_modifiers/ld_rate_private_construction.txt", "common/pop_needs/ld_household_construction.txt", "common/buy_packages/00_ef_buy_packages.txt", "common/production_methods/ld_household_construction_pms.txt", "common/building_groups/00_ef_building_groups.txt", "common/buildings/ef_11_private_infrastructure.txt", "common/script_values/00_financial_scripted_value.txt", "common/scripted_effects/09_introduction_building_lvl.txt", "common/history/buildings/00_ef_building.txt", "common/defines/zz_ef_reinvestment_defines.txt", "common/scripted_guis/00_financial_scripted_guis.txt", "common/scripted_effects/ld_psc_log.txt", "common/script_values/PSC_set_values.txt", "common/script_values/PSC_event_values.txt", "common/scripted_effects/PSC_production_method_building_switch.txt", "common/script_values/ld_pb_ai_construction_values.txt"]
---
# Стройка (PSC + E&F private construction + лимит секторов)

## Переоснащение

`python tools/regen_ld_pm_retooling.py --check` проверяет списки производственных методов ванили и форка,
ранги и сгенерированные файлы. При изменении порядка сначала пересмотреть ранги и контрольную сумму.
В охвате 51 тип здания и 91 группа. Три группы с одним методом не требуют обработчиков.

`ld_rt_init` один раз сохраняет поколения и уровни после лобби или на первом месячном импульсе старого сейва.
`on_production_method_changed` сравнивает активные методы с максимумами штата по типу здания и группе.
Новый уровень созревает 90 дней. Ожидание предложения ограничено 180 днями. С первого заказа
на здание действует один срок 180 дней. Только для заказов в работе
или ожидании раз в неделю пересчитывается товар и доля оплачиваемых уровней. Недостаток предложения
может уменьшить счёт или оставить здание без заказа. Переход на временный метод и возврат защищены от рекурсии.
Если ИИ или игрок сменил технический метод во время заказа, обработчик смены возвращает метод
из `ld_rt_pm_$B$`. Недельный пересчёт также проверяет активный метод.

В `pmg_ld_rt` расход на уровень задан через `level_scaled`. Бюджет в неделю при базовых ценах равен
0,275 × очки строительства × 10 × цена выбранного стройтовара × 7 / 180. Входы делятся на 0,85
для компенсации штрафа. Доля стройтовара 80 %, остальное приходится на инструменты или поровну
на инструменты и двигатели. Ограничения — свободное предложение, 5 % продаж стройтовара на рынок
за день и округление вниз до доступного диапазона. Итог зависит от цен и пропускной способности.

Для проверки включить `ld_debug_logs_on`. Счётчики страны `retool_n` и `retool_lvl` накопительные.
В `EFK|…|retool` поле `pm` — индекс в группе с нуля, `days` — остаток до переключения.
Поля товаров показывают заявки всего рынка перед сменой, через неделю и при снятии.
Сравнить у одного здания активный метод, входы, расходы и рыночные заявки с контрольной веткой
без переключения и после истечения срока. Сами счётчики не доказывают покупку.

## Стройтовары и регулятор

Исходная механика — [[vanilla/Механики/Стройка|стройка в игре]]. Схему закупок и оплаты задаёт
[[psc/Механики/Стройка (PSC)#Потоки — что меняется против ваниль|встроенный PSC]].
Форк меняет два расчёта независимо друг от друга.

- [[Частное строительство в форке|Частная доля]] — в `private_construction_increase` цель зависит от свободных денег
  пула, [[Ставка ЦБ|ставки ЦБ]] и кредитного лимита банков. В логе `EFZ` кредитный множитель виден в `cf`.
- [[Строительство в форке|Заказ регулятора]] — `zz_ef_psc_fill_update` пересчитывает коэффициент по каждому стройтовару.
  В штате `zz_ef_psc_fill_v` выбирает коэффициент товара действующего метода. Он ограничивает пропускную способность
  регулятора и число очков при нехватке товара ([[ADR-0243 — Регулятор стройки — не больше предложения рынка|ADR-0243]]).

**Решения.** [[ADR-0054 — Частная стройка — только на деньги населения и банков|ADR-0054]], [[ADR-0047 — Выкуп сектора PSC — проводка казна → пул|ADR-0047]], [[ADR-0001 — Где нет секторов — натуральные хозяйства производят немного|ADR-0001]], [[ADR-0002 — Сколько дают натуральные хозяйства — столько, сколько покупают|ADR-0002]], [[ADR-0244 — Аудит PSC и закупка регулятора по рынку — в R9|ADR-0244]] (аудит PSC; правила — [[ADR-0162 — Цикл PSC|ADR-0162]])
(`docs/решения/`); отменённые [[ADR-0159 — Регулятор стройки покупает все четыре стройматериала|ADR-0159]], [[ADR-0161 — В регуляторе стройки работают рабочие|ADR-0161]] — [[2026-10-14 этап R9]], «Перенесено».

Число секторов ограничено уровнями городских центров и ключевой ставкой; сверх лимита копится «перестройка»
(`speculative_share_2`, штраф к пропускной способности), ИИ сносит лишнее. Домохозяйства и ЖКХ покупают стройтовары.
Настоящее здание стройки — `building_construction_sector` (PSC); E&F-овского `building_ef_private_construction` в форке
нет, его имя остаётся только в названиях скрипт-значений `building_ef_private_construction_lvl*`.

## Файлы

`ld_quarter_cash` учитывает наличность, баланс за 13 недель и удорожание долга на два процентных пункта.
`ld_quarter_room` добавляет безопасный остаток кредита. ИИ сокращает недельную госстройку на одну
тринадцатую ожидаемой нехватки, ограничивает закупки металла и выкуп облигаций.

Условия смены формы собственности задаёт `ld_ownership_evolution_values.txt`, методы и модификаторы — `ld_ownership_evolution_pm.txt` и `ld_ownership_evolution.txt`. Компенсация за землю в `ld_land_buyout_values.txt` учитывает все варианты родительского закона `law_peasant_proprietorship`.
**PSC (ядро)**
- `common/buildings/zz_PSC_construction.txt` — `building_construction_sector` (REPLACE: ai_value, `can_build_private` по
  лимиту, PMG `pmg_base_building_construction_sector` + `pmg_market_liquidity`), `building_construction_regulator`
  (невидимое государственное здание, 1 на штат).
- `common/building_groups/zz_PSC_building_groups.txt` — `bg_construction` (частная, parent `bg_private_infrastructure`),
  `bg_construction_regulator`.
- `common/production_methods/zz_PSC_construction.txt` — PM сектора
  `pm_wooden/iron_frame/steel_frame/arc_welded_buildings` (вход: материалы; выход: `*_construction`; выпуск
  «акций» E&F `manufacture_stock` снят — [[ADR-0180 — Товары-«акции» E&F|ADR-0180]]; выход стройтоваров больше на его выручку по базовым ценам: 24 / 64 /
  136 / 204 — [[ADR-0186 — Стройка без «акций»|ADR-0186]]; железо × 2 — 128, чтобы сектора покрывали заказы регуляторов без цены нехватки, [[ADR-0249 — Регулятор стройки не больше предложения рынка — вместе с выпуском|ADR-0249]],
  принято ночью), PM регулятора `pm_{wood,iron,steel,arc_welded}_point_conversion` (`country_construction_add`;
  вход — 10 единиц своего стройтовара на очко).
- `common/production_method_groups/PSC_construction.txt` — `pmg_construction_regulator`.
- `common/goods/PSC_goods.txt` — `wood_/iron_/steel_/arc_welded_construction`.
- `common/defines/PSC_defines.txt` — `CONSTRUCTION_CAMP_BUILDING = building_construction_regulator`.
- `common/history/global/PSC_global.txt` (запуск цикла), `common/history/buildings/PSC_buildings.txt` (регуляторы по
  штатам).
- `common/modifier_type_definitions/PSC_building_modifier_types.txt`, `common/static_modifiers/PSC_modifiers.txt` —
  `construction_throughput_mult`, `country_private_construction_allocation_add`,
  `state_construction_efficiency_increase`.
- `common/alert_types/PSC_alert_types.txt` — `insufficient_construction_for_investment`.
- `common/on_actions/PSC_on_actions.txt` — недельный цикл + реакции на смену PM/постройку/технологию.
- `common/scripted_effects/PSC_scripted_effects.txt` — `set_construction_point_demand` (главный),
  `set_construction_regulator_level`, `set_state_construction_efficiency`, `set_government_construction_spending`,
  `set_new_point_conversion_method`, `set_new_regulator_point_conversion_method`,
  `set_point_conversion_method_from_tech`, `check_construction_spending_level`.
- `common/scripted_effects/PSC_delay_event_switch.txt`, `PSC_my_trigger_event.txt`,
  `PSC_production_method_building_switch.txt` — разнос запуска по дням недели; создание регулятора с нужным PM.
- `common/script_values/PSC_construction_values.txt` — до 1838 года при наличии банковского лимита спрос на стройку умножается на 0,9.
  При долговой нагрузке выше 65 % недельный дефицит уменьшает лимит госстройки вплоть до нуля.
  Расчёт трат/долей/эффективности (корень
  `calculate_total_construction_spending`, `privatisation_spending_percent`, `state_construction_spending_allocation`,
  `state_construction_allocation`, `construction_ordering`, `ai_construction_demand`, `goods_efficiency_per_level` —
  эффективность стройки штата на уровень сектора, по методу 0,01 / 0,02 / 0,04 / 0,06;
  sqrt-рекурсия). `PSC_set_values.txt` — константы;
  `PSC_event_values.txt` — календарь недели.
- `common/scripted_guis/PSC_construction_sguis.txt` — кнопки уровня трат (`psc_button_*_sgui`),
  `psc_save_real_construction_cost`, `psc_test_show`.
- `gui/PSC_construction_panel.gui` (панель стройки), `gui/shared/PSC_construction_spending_options.gui` (ползунок/кнопки
  трат), `gui/PSC_construction_expense_widget.gui` (триггер сохранения фактических трат),
  `gui/PSC_states_panel_buildings.gui`, `gui/PSC_goods_texticons.gui`. `common/game_concepts/PSC_game_concepts.txt` —
  понятие `concept_construction_spending`; `gui/scripted_widgets/PSC_scripted_widgets.txt` — регистрация виджета трат
  (`gui/PSC_construction_expense_widget.gui`); оба файла — одна строка без перевода строки.

**Ledgerdemain (`ld_*`) над PSC**
- Снята и лежит в архиве: закупка регулятора по рынку ([[ADR-0244 — Аудит PSC и закупка регулятора по рынку — в R9|ADR-0244]], [[ADR-0250 — Закупка регулятора по рынку — очки по базовой цене товара метода|ADR-0250]] — смесь стройтоваров: очки −21 % в R9 и −7…−16 %
  в R9б.2, дерево уходит в нехватку; `_archive/psc_regulator_market_mix/`, вопрос В.R9б.5 в [[2026-10-17 этап R9б]]).
- `common/scripted_effects/ld_psc_market_fill.txt`, `common/script_values/ld_psc_market_fill_values.txt` — регулятор не
  больше предложения рынка ([[ADR-0243 — Регулятор стройки — не больше предложения рынка|ADR-0243]], [[ADR-0249 — Регулятор стройки не больше предложения рынка — вместе с выпуском|ADR-0249]]): `zz_ef_psc_fill_update` в начале недели PSC — на стране
  `var:zz_ef_psc_k_<товар>` (`wood`, `iron`, `steel`, `arc_welded`) = прошлое k × продажи / заказы стройтовара на рынке
  страны, в пределах [`zz_ef_psc_k_min` 0,05; 1] (заказов нет — 1); в штате `zz_ef_psc_fill_v` — k товара метода его
  регулятора (1 без регулятора и в штате без стройсекторов: там метод регулятора — по технологии, а не по секторам,
  `set_point_conversion_method_from_tech`, и товара на рынке может не быть — принято ночью); пропускная регулятора и
  очки штата × k. Регулятор игры берёт деньги за весь заказ, а
  недостающее на рынке сгорает (статья «движок: оплачено сверх продаж рынка», [[ADR-0202 — Разрыв|ADR-0202]]) — k сводит заказы регуляторов к
  предложению, как металл (`zz_ef_mt_k_*`); выпуск стройсекторов поднят, чтобы они окупались без цены нехватки ([[ADR-0249 — Регулятор стройки не больше предложения рынка — вместе с выпуском|ADR-0249]],
  выход методов — выше).
- `common/script_values/ld_psc_private_allocation.txt` — REPLACE `private_construction_increase` (цель
  `zz_ef_psc_private_target`: доход + простаивающий пул (остаток `ld_domestic_pool` за
  `zz_ef_psc_idle_release_weeks` = 13 недель, при глубине ниже 45 % или заполнении дерева либо железа ниже 90 % — 26 недель, [[ADR-0254 — Свободные деньги пула — частной стройке быстрее|ADR-0254]]) + ставка, × рычаг кредита `zz_ef_psc_credit_f` — от 0,5 без
  свободного лимита банков до 1, когда свободный лимит страны `var:zz_ef_bk_free_cr` ≥ 13 недель нового делового
  кредита ([[ADR-0241 — Лимит кредита — у каждого банка свой|ADR-0241]], принято ночью; [[banks]]).
- `common/script_values/ld_pb_overbuild_values.txt` — лимит и перестройка: `zz_pb_ef_css_levels`,
  `zz_pb_ef_urban_center_levels`, `zz_pb_ef_css_rate_factor`, `zz_pb_ef_overcap_target/gap`, `zz_pb_ef_overbuild_step`,
  цена выкупа `zz_pb_ef_state_css_buyout`, порядок сноса `zz_pb_ef_state_css_downsize_order`.
- `common/script_values/ld_pb_remap_pcs_values.txt` — `pcs_construction_sector_headroom_by_base_rate`;
  `ld_pb_ai_construction_values.txt` — бонус ИИ от дороговизны стройтоваров.
- `common/on_actions/ld_pb_overbuild_counter.txt` — месячный счётчик перестройки (`zz_pb_ef_overbuild_counter`).
- `common/on_actions/ld_pb_ai_sector_downsize.txt` + `common/scripted_effects/ld_pb_ai_sector_downsize_effects.txt` — ИИ
  сносит по уровню (`zz_pb_ef_css_downsize_one`); выкуп частных уровней — проводка казна → пул, получатель — вклады
  населения (`zz_ef_post_eng`, `CLAIM = zz_ef_pop_deposits`); методы нового здания (каркас, ликвидность) включаются
  только если их нет — `activate_production_method` на активном методе добавляет зданию его копию, и выход считается по
  каждой.
- `common/static_modifiers/ld_pb_overbuild_modifiers.txt` — `zz_pb_ef_overbuilt_economy`
  (`building_construction_sector_throughput_add`); `common/messages/ld_pb_overbuild_messages.txt` —
  `zz_pb_ef_overbuild_rising`.
- `common/scripted_buttons/ld_pb_css_private_ban_buttons.txt` — AI-кнопки запрета/разрешения частных секторов;
  `common/scripted_guis/ld_pb_fso_sguis.txt` — видимость секций журнала и те же ban/allow для игрока.
- `gui/scripted_widgets/ld_pb_fso_widgets.gui` — пересобранный журнал «Financial Stability Office»
  (`financial_center_je_2`): секции пузыря и перепроизводства; `gui/ld_national_capacity_chart.gui` — копия диаграммы
  E&F (не стройка, лишь в списке подсистемы).
- `common/static_modifiers/ld_rate_private_construction.txt` (+ `zz_ef_rate_construction_mult` в
  `ld_money_model_values.txt`, запись в `ld_money_model.txt:1058`) — вклад ставки ЦБ в долю частной стройки.

**Домохозяйства**
- `common/pop_needs/ld_household_construction.txt` — `popneed_household_construction` (4 стройтовара); подключён в
  `common/buy_packages/00_ef_buy_packages.txt` (`wealth_1..9`).
- `common/production_methods/ld_household_construction_pms.txt` — 10 `INJECT:` в натуральные PM
  (`pm_home_workshops_*_subsistence_*`: +0.06 `wood_construction`, рисовые — 0.12; [[ADR-0002 — Сколько дают натуральные хозяйства — столько, сколько покупают|ADR-0002]]) и 4 `REPLACE:` ванильных PM
  городского центра (`pm_market_stalls/squares/covered_markets/arcades`: вход — стройтовар). Ключи — ванильные имена,
  поэтому refs=0 в индексе. Аркады берут 3,43 единицы стройтовара и электричество. Медь входит в стоимость
  стройтовара вместе со стеклом и сталью, её закупает сам сектор (5 меди и 35 инструментов).

**E&F**
- `common/building_groups/00_ef_building_groups.txt:72` — группа `bg_ef_private_construction` (зданий в ней нет; на неё
  ссылается запись `bg_ef_private_construction_score` в `INJECT:building_financial_district`,
  `common/buildings/ef_11_private_infrastructure.txt:39`).
- `common/buildings/ef_11_private_infrastructure.txt` — не здание: `INJECT` PMG `pmg_market_liquidity` в порт/железную дорогу/торговый центр и `investment_scores` в `building_financial_district`
  (`bg_construction_score` живой, `bg_ef_private_construction_score` — в группу без зданий).
- `common/script_values/00_financial_scripted_value.txt:123-190` — переопределены:
  `building_urban_center_lvl_by_base_rate` (лимит), `building_ef_private_construction_lvl` (= сумма уровней
  `building_construction_sector`), `..._lvl_to_build`, `..._lvl_state`.
- `common/scripted_effects/09_introduction_building_lvl.txt` — ~50 тыс. строк: валюты/центробанк/ФЦ, не стройка.
- `common/history/buildings/00_ef_building.txt` — стартовые `create_building building_construction_sector` (213
  `create_building`, ~28 — сектор; рудники — не выше того, что держит ресурс штата) с владельцами-банками/компаниями;
  `00_a_ef_history_var_init.txt` — предзапись переменных (стройки не касается).
- `common/defines/zz_ef_reinvestment_defines.txt` — `REINVESTMENT_SUBSISTENCE_FRACTION_REDUCTION = 0.38`,
  `OWNER_COMPANY_PRIVATIZATION_CHANCE_MULTIPLIER = 0.35`; `zzzz_ef_credit_def.txt` (кредитный лимит) и
  `00_ef_defines.txt` (приватизация закомментирована) со стройкой не связаны.
- `common/scripted_guis/00_financial_scripted_guis.txt:1643-1798` — кнопки стимула `speculative_share_9..12_button`
  (ставят `var:zz_pb_ef_stimulus_mult` на 1080 дней, +10..+40 к `speculative_share_2`).

## Поток / порядок

Каждый квартал `ld_land_buyout` сравнивает цену замещённых уровней по закону до ограничения вкладом
(`ld_land_due`) и частный взаимозачёт плюс фактическую оплату казны (`ld_land_paid`). Доля утраченных
натуральных уровней даёт до −2 одобрения землевладельцев, повторная недоплата ещё до −2 пропорционально
непокрытой доле. Пересчёт каждый квартал, срок 95 дней. Надбавка финансовых районов к покупке ферм до 0,40.
1. `history/global/PSC_global.txt` -> `set_construction_start`: запуск `set_construction_weekly_on_action` и
   `set_construction_country` для всех стран.
2. `on_monthly_pulse` -> `set_construction_weekly_on_action`: для каждой страны глобальная `added_days` -> цикл по дням
   месяца, `delay_event_switch` ставит `set_construction_country` и `set_spending_value` с задержкой (шаг 1+6 = раз в 7
   дней).
3. `set_construction_country` (раз в игровую дату) -> `set_construction_point_demand` (страна, недельный, при изученной
   `urbanization`):
   - снимает старый модификатор `country_private_construction_allocation_add`;
   - `privatisation_percent_estimate` (сглаживание по `privatisation_percent_weeks`), обнуляет
     `national_production`/`weighted_total`, по штатам суммирует производство `*_construction`
     (`sum_construction_types_production`);
   - `corrected_private_allocation` -> `max_government_construction_spending` -> `check_construction_spending_level`
     (игрок 0.25 по умолчанию; ИИ = `ai_construction_demand` / макс) -> `limited_government_construction_spending`;
   - `private_construction_increase` (в форке = `zz_ef_psc_private_target - corrected_private_allocation`) кладётся
     модификатором `country_private_construction_allocation_add`;
   - `total_construction_spending` и по штатам в порядке `construction_ordering` (`ordered_scope_state`: `min = 0`,
     `max = 1000`, `check_range_bounds = no` — все штаты): `set_construction_regulator_level` (регулятор растёт до
     уровня сектора, не сносится — [[ADR-0162 — Цикл PSC|ADR-0162]]), `state_construction_spending_allocation` (доля штата — по стоимости его
     выпуска: выпуск × базовая цена / `weighted_total`; от 0 до остатка трат страны
     `var:psc_remaining_construction_spending` — переменная страны, уменьшается после каждого штата и снимается после
     цикла), `set_state_construction_efficiency` (модификатор на сектор), `state_construction_allocation` × k рынка
     товара регулятора (`zz_ef_psc_fill_v`, [[ADR-0243 — Регулятор стройки — не больше предложения рынка|ADR-0243]]) -> `construction_throughput_mult` на регуляторе; в начале недели —
     `zz_ef_psc_fill_update` (k рынка);
   - `prev_estimated_investment_pool = investment_pool + investment_pool_net_income`.
4. `set_spending_value` (только игрок) -> `set_government_construction_spending`.
5. `on_production_method_changed`, `on_building_built` (сектор) -> `set_new_point_conversion_method` (PM регулятора = PM
   сектора; в штате без регулятора — ничего); `on_acquired_technology` -> `set_point_conversion_method_from_tech`.
6. `on_monthly_pulse_country`: `zz_pb_ef_overbuild_counter` (месяц: `speculative_share_2` += шаг к цели
   `zz_pb_ef_overcap_target`, модификатор `zz_pb_ef_overbuilt_economy` x значение, уведомление, бар
   `financial_center_je_2`) и `zz_pb_ef_ai_sector_downsize` (ИИ; раз в 3 месяца: если `speculative_share_2 >= 10` и
   сектора выше лимита — `zz_pb_ef_css_downsize_one` в штате по `zz_pb_ef_state_css_downsize_order`).
7. Строительство вне цикла: `can_build_private` сектора (`owner` без `zz_pb_ef_css_private_ban`, уровни <=
   `building_urban_center_lvl_by_base_rate` или `building_urban_center_lvl`), `ai_value` (0 при превышении лимита).

## Переменные
| имя | смысл | пишет | читает |
|---|---|---|---|
| `zz_ef_psc_k_<товар>` (страна) | k рынка стройтовара ([[ADR-0243 — Регулятор стройки — не больше предложения рынка\|ADR-0243]]) | `zz_ef_psc_fill_update` | `zz_ef_psc_fill_v`, лог `EFZ` |
| `last_construction_run` (страна) | дата последнего пересчёта | `set_construction_country`, `psc_save_real_construction_cost` | `psc_test_show`, `on_acquired_construction_tech` |
| `construction_spending_level` (страна) | доля макс. госрасходов на стройку | `check_construction_spending_level`, `psc_button_*_sgui` | `max_government_construction_at_spending_level` |
| `max_government_construction_spending`, `max_government_construction_at_spending_level`, `limited_government_construction_spending`, `total_construction_spending` | расходы | `set_construction_point_demand`, sgui | значения PSC, GUI |
| `real_construction_spending` | фактические траты (из GUI) | `psc_save_real_construction_cost` | `calculate_government_construction_spending` |
| `privatisation_percent_estimate`, `prev_estimated_investment_pool` | доля пула, прошлая оценка | `set_construction_point_demand` | `privatisation_spending_percent*`, `zz_ef_psc_private_income` |
| `corrected_private_allocation`, `prev_construction_allocation`, `weekly_income_multiplier` | поправка долей | `set_construction_point_demand` | `private_construction_increase`, `calculate_max_government_construction_spending` |
| `national_production`, `weighted_total`, `state_construction_production` | производство стройтоваров (страна/штат); `weighted_total` — сумма выпуск × базовая цена по штатам | `set_construction_point_demand` | аллокации |
| `speculative_share_2` | штраф перестройки 0..100 (общая с E&F-кнопками/журналом) | `zz_pb_ef_overbuild_counter`, кнопки 9..12 | downsize, ban-кнопки, `speculative_share_2_penality`, JE-бар |
| `zz_pb_ef_ob_old` | прошлое значение | counter | counter |
| `zz_pb_ef_stimulus_mult` (таймер 1080 дн.) | множитель ставки в лимите вместо 5 | `speculative_share_9..12_button` | `zz_pb_ef_css_rate_mult` |
| `zz_pb_ef_css_private_ban`, `..._cooldown` | запрет частных секторов (6 мес. перерыв) | ban/allow-кнопки и sgui | `can_build_private`, `ai_nationalization_desire` (10 при запрете) |
| `zz_pb_ef_ai_downsize_timer` | период сноса ИИ | downsize | downsize |
| `base_rate_percentage` (E&F) | ставка (доля) | E&F/ld_money_model | лимит, counter, downsize |
| `zz_ef_rate_constr_applied` | вклад ставки в долю, % | `ld_money_model.txt:1058` | `zz_ef_psc_rate_share` |

## Вызовы и связи
- Лимит секторов: `building_urban_center_lvl_by_base_rate` = (уровни `building_urban_center` x
  `zz_pb_ef_css_rate_factor` + x0.25), min 1. Тот же ключ читают E&F-кнопки/GUI
  (`building_ef_private_construction_lvl > ...`) и `zz_pb_ef_overbuild_pct`.
- С моделью денег `ld_*`: читаются `investment_pool*` и `zz_ef_pool_need` (`ld_money_model_values.txt:183`); ставка ЦБ
  входит через `zz_ef_rate_constr_applied`. Пишут деньги: только `zz_pb_ef_css_downsize_one` (выкуп сектора:
  `add_treasury -X` и `add_investment_pool +X`, X = доля частных x уровень x 15000, перенос казна -> пул без
  сторон-контрагентов).
- Сектор «акций» не выпускает ([[ADR-0180 — Товары-«акции» E&F|ADR-0180]]) и содержит
  `pmg_market_liquidity` (`pm_market_liquidity_currency`, сохраняется при сносе уровня).
- Покупатели `*_construction`: регулятор (очки), домохозяйства (`popneed_household_construction`), ЖКХ (4 PM городских
  центров).
- GUI: панель стройки (`construction_panel`), журнал FSO (`financial_center_je_2`: `zz_pb_ef_fso_bubble_widget`,
  `zz_pb_ef_fso_overcap_widget`, sgui `zz_pb_ef_fso_*`, `zz_pb_ef_css_private_{ban,allow}_sgui`); алерт
  `insufficient_construction_for_investment` выключен (`valid = { always = no }`: пул при стройке PSC не «простаивает»;
  снятое — `_archive/psc_audit_r9/`).
- ИИ-цены: `ai_construction_sector_price_pressure_bonus` в `ai_value` сектора.

## Логи
`EFZ` (при логах, раз в неделю PSC на страну, `zz_ef_psc_log` в `common/scripted_effects/ld_psc_log.txt`): `total` —
траты на стройку, `alloc` — роздано штатам, `pts` — очки, купленные на них (× K рынка, [[ADR-0243 — Регулятор стройки — не больше предложения рынка|ADR-0243]]), `rest` — не роздано,
`prod` — выпуск стройтоваров страны, `gov` — государственная часть трат, `wtot` — сумма выпуск × базовая цена по
штатам, `csec_profit`, `csec_lv` — прибыль и уровни стройсекторов, `cf` — рычаг кредита частной доли ([[ADR-0241 — Лимит кредита — у каждого банка свой|ADR-0241]]), `kw`,
`ki` — k дерева и железа. Сводка
по годам —
`tools/ld_psc_sum.py`. Уведомление
игроку: `zz_pb_ef_overbuild_rising` (рост полосы `speculative_share_2` на 10).

## Прочие файлы
- `common/script_values/PSC_set_values.txt` — константы PSC (`privatisation_percent_weeks`, цены строительных товаров,
  `construction_goods_per_point` …).
- `common/script_values/PSC_event_values.txt` — `calculate_added_days` (дни до начала недели для событий PSC).
- `my_trigger_event` (обёртка `trigger_event` по on_action) — из CMF (его файл com_trigger_event.txt), тело то же, что
  было у PSC.
- `common/scripted_effects/PSC_production_method_building_switch.txt` — `production_method_building_switch`.
- `common/script_values/ld_pb_ai_construction_values.txt` — помощники ИИ по цене строительных товаров рынка.
