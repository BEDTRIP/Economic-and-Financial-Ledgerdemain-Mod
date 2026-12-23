---
type: code
description: "ЦБ: ставка, денежная политика, кредит ЦБ, облигации ЦБ, премия за риск: ЦБ — опциональный субъект и обычный владелец денежной власти: ставка, паритет, кредит банкам и казне, металл."
project: vic3
tags: [форк, код]
paths: ["common/journal_entries/ld_policy.txt", "common/scripted_effects/ld_policy.txt", "common/scripted_triggers/ld_policy.txt", "common/static_modifiers/ld_policy.txt", "events/ld_policy.txt", "common/decisions/ld_war_convertibility.txt", "common/script_values/ld_war_monetary_values.txt", "common/scripted_effects/ld_war_monetary.txt", "common/scripted_triggers/ld_war_monetary_triggers.txt", "common/static_modifiers/ld_war_monetary.txt", "events/ld_war_convertibility.txt", "common/script_values/ld_cb_rate_values.txt", "common/on_actions/ld_cb_rate_on_actions.txt", "common/scripted_effects/ld_central_bank_rate.txt", "common/scripted_guis/ld_cb_rate_buttons.txt", "common/game_concepts/ld_cb_rate_concepts.txt", "common/scripted_guis/00_financial_scripted_guis.txt", "gui/ld_cb_rate_panel.gui", "common/scripted_effects/ld_rate_policy.txt", "common/static_modifiers/ld_rate_policy.txt", "common/static_modifiers/ld_gov_rate.txt", "common/static_modifiers/ld_rate_private_construction.txt", "common/scripted_effects/ld_monetary_policy.txt", "common/script_values/ld_monetary_policy_values.txt", "common/scripted_guis/ld_monetary_policy_buttons.txt", "common/scripted_triggers/ld_monetary_policy_triggers.txt", "common/laws/01_ef_monetary_policy.txt", "common/scripted_triggers/ld_bimet_ratio_triggers.txt", "common/scripted_guis/ld_bimet_ratio_buttons.txt", "common/script_values/ld_cb_loan_values.txt", "common/script_values/ld_cb_size_values.txt", "common/scripted_effects/ld_cb_size.txt", "common/static_modifiers/ld_cb_size_modifiers.txt", "common/script_values/ld_cb_bond_issuance_values.txt", "common/scripted_effects/ld_cb_bond_issuance.txt", "common/static_modifiers/ld_cb_bond_issuance.txt", "common/script_values/ld_risk_premium_values.txt", "common/scripted_effects/ld_risk_premium.txt", "common/law_groups/ld_central_bank.txt", "common/laws/ld_central_bank_laws.txt", "common/scripted_triggers/ld_cb_foreign_triggers.txt"]
---
# ЦБ: ставка, денежная политика, кредит ЦБ, облигации ЦБ, премия за риск
**Смысл.** ЦБ — опциональный субъект и обычный владелец денежной власти: ставка, паритет, кредит банкам и казне, металл.
**Понятия:** [[Центральный банк]], [[Ставка ЦБ]], [[Девальвация и ревальвация]], [[Премия за риск]],
[[Денежная власть]], [[Покрытие]]. **Решения:** [[ADR-0050 — Группа «Центральный банк»|ADR-0050]], [[ADR-0051 — Правила выпуска и ставки по стандарту|ADR-0051]], [[ADR-0076 — Обменные стандарты — апгрейд металлического, три закона по металлу|ADR-0076]], [[ADR-0079 — Частный ЦБ — компания|ADR-0079]], [[ADR-0082 — Денежная власть — один субъект|ADR-0082]], [[ADR-0045 — Кредит ЦБ казне — счёт реестра и проводки|ADR-0045]] (`docs/решения/`).
**Крайне слабая валюта** (`is_extreme_weak_currency`, [[ADR-0152 — Банкротства ЦБ E&F нет|ADR-0152]]): курс к паритету < `zz_ef_cb_crisis_vtp` (0,5) и покрытие
ЦБ < `zz_ef_cb_crisis_cover` (0,1) (`ld_reference_currency_values.txt`); банкротства ЦБ E&F нет
(`_archive/ef_central_bank_bankruptcy/`). **От E&F, не решалось:** валютный кризис (спад ценности > 50 % за полгода).

Ставка ЦБ (`var:base_rate_percentage`, доли: 0.05 = 5%) каждые 3 месяца шагает к цели: правило (нейтральная + инфляция +
рост денег + покрытие металлом) плюс политика игрока `var:zz_ef_rate_bias` (±2 пп, кнопки). Девальвация/ревальвация —
инструмент ЦБ с целью по покрытию; ИИ двигает паритет по правилу. Премия за риск правительства (рейтинг + стабильность +
валюта + долг + дефицит) входит в ставку государственных займов. Здания ЦБ нет ([[ADR-0251 — Здание ЦБ E&F building_bank — в архив|ADR-0251]]): ЦБ — модификатор
`has_central_bank`, его размер — по ВВП; чеканка и база закупки металла — по стандарту × размер, товар «облигации»
выпускают «Банки» страны с ЦБ — по размеру и долгу / ВВП.

## Динамика кризиса

При падении покрытия ниже нормы цель ставки на 90 дней получает +2 п. п. Годовая инфляция от 50%
или два квартала ускорения цен с опережающим ростом денег задают верх коридора. Фактический шаг остаётся
квартальным. При спирали без паники поток новых запросов рефинансирования сокращается вдвое до применения
лимитов. Два квартала замедления снимают флаг `zz_ef_spiral`. Регулировка паритета доступна и обменным
стандартам. Сигналы — [[currencies]].

## Файлы
- Ставка: `common/script_values/ld_cb_rate_values.txt` (правило, цель, шаг, значения в пп для GUI),
  `common/on_actions/ld_cb_rate_on_actions.txt` (`zz_ef_cb_rate_monthly`),
  `common/scripted_effects/ld_central_bank_rate.txt` (`zz_ef_cb_rate_step`).
- Война и размен ([[FORK-18 — Война и размен — остановка размена и контроль капитала|FORK-18]], [[FORK-41 — Война, блокада и расчёты с врагом — заморозка требований и клиринг|FORK-41]]): `common/decisions/ld_war_convertibility.txt` (`ld_suspend_convertibility`,
  `ld_resume_convertibility`), `events/ld_war_convertibility.txt` (`ld_war_conv.1` — возврат к паритету vs девальвация),
  `common/scripted_effects/ld_war_monetary.txt` (`zz_ef_war_monetary_month` — уход валюты из чужого покрытия,
  послевоенный выбор, `add_war_war_support` без удвоения при двух войнах),
  `common/scripted_triggers/ld_war_monetary_triggers.txt` (`ld_counterparty_blocked_by_war`, `zz_ef_is_total_war`),
  `common/script_values/ld_war_monetary_values.txt` (`zz_ef_war_monetary_disorder_v`, `zz_ef_clr_metal_transit_mult`),
  `common/static_modifiers/ld_war_monetary.txt`.
- Кнопки/подсказки: `common/scripted_guis/ld_cb_rate_buttons.txt` (`zz_ef_cb_rule_above_rate/_below_rate/_at_rate` —
  цвет блока правила), `common/game_concepts/ld_cb_rate_concepts.txt` (`concept_zz_ef_policy_rule_rate`,
  `concept_zz_ef_discretionary_adjustment`). Сами кнопки — `base_rate_increase` / `base_rate_reduce` в
  `common/scripted_guis/00_financial_scripted_guis.txt:1468, 1514` (тело E&F переписано под `zz_ef_rate_bias`). Панель —
  `gui/ld_cb_rate_panel.gui` (описана отдельно).
- Цена политики ставки: `common/scripted_effects/ld_rate_policy.txt` (`zz_ef_rate_policy_costs`),
  `common/static_modifiers/ld_rate_policy.txt` (`zz_ef_rate_policy_authority`, `_hard_money`, `_soft_money`).
- Ставка госзаймов: `common/static_modifiers/ld_gov_rate.txt` (`zz_ef_gov_rate_mult`, `zz_ef_gov_rate_add`; ставит
  `zz_ef_gov_rate_step` раз в месяц). Цель `zz_ef_gov_rate_target` = базовая ставка + премия `zz_ef_gov_rate_premium` ([[ADR-0195 — Ставка займов|ADR-0195]],
  [[ADR-0212 — Доходность и ставка|ADR-0212]]): риск `zz_ef_cb_rule_risk` + 2,5 × часть рейтингового риска выше 1,2 п.п. + ½ загрузки `zz_ef_risk_debt` (`ld_risk_premium_values.txt`: `zz_ef_gov_load` =
  `principal` / `zz_ef_real_credit_limit`, константы `zz_ef_gov_load_*`) + слагаемые игры кроме базы
  `zz_ef_gov_rate_game` (`zz_ef_gov_rate_game_base` 0,2, `_k` 0,25) + слово рынка `zz_ef_gov_rate_yield`
  (`var:zz_ef_gr_yield` из множителя облигаций `zz_ef_xmul_b`), × (1 + `zz_ef_gov_rate_corr`).
  Половина загрузки прибавляется после коррекции. Для неотрицательной суммы s премия равна L × s / (s + L).
  Предел L равен 1,5 п. п. для A и выше, 6 п. п. при дефолте, банкротстве или CCC–D и 3 п. п. в остальных случаях.
  База равна ключевой ставке. Для A и выше без дефолта и банкротства при загрузке до 65 % она ограничена диапазоном 3–3,5 %.
- Ставка → частная стройка: `common/static_modifiers/ld_rate_private_construction.txt` (множитель
  `zz_ef_rate_construction_mult`, `ld_money_model_values.txt:283`; ставит `ld_money_model.txt:1059`).
- Девальвация/ревальвация (генерируются `tools/regen_ef_monetary_policy.py`):
  `common/scripted_effects/ld_monetary_policy.txt` (`zz_ef_mp_init/_clear/_complete/_step`),
  `common/script_values/ld_monetary_policy_values.txt` (константы `zz_ef_mp_*`, выпуск/изъятие),
  `common/scripted_guis/ld_monetary_policy_buttons.txt` (`zz_ef_mp_visible`, `zz_ef_mp_target_m5/m1/p1/p5`,
  `zz_ef_mp_pace_minus/plus`), `common/scripted_triggers/ld_monetary_policy_triggers.txt` (`zz_ef_mp_can_work`,
  `zz_ef_mp_law_on`); законы `common/laws/01_ef_monetary_policy.txt`.
- Соотношение биметаллизма ([[ADR-0081 — Соотношение биметаллизма — параметр стандарта, рычаг денежной власти|ADR-0081]], руками): `common/scripted_triggers/ld_bimet_ratio_triggers.txt` —
  `zz_ef_can_bimet_ratio` (кто двигает рычаг: биметаллизм, ЦБ, `var:zz_ef_bimet_ratio`; условие — только здесь),
  `common/scripted_guis/ld_bimet_ratio_buttons.txt` — `zz_ef_bimet_ratio_minus/_plus` (±0,5, от 10 до 25), строка
  «Золото : серебро» в `gui/ld_cb_rate_panel.gui` после строки девальвации/ревальвации; читает
  `bimetallic_rate_gold_to_silver` (`00_economic_scripted_value.txt`). ИИ соотношение не двигает.
- Кредит ЦБ: `common/script_values/ld_cb_loan_values.txt` (`zz_ef_cb_loan_after_to_gdp`, `_now_to_gdp`); кнопка
  `set_debt_issued` — `00_financial_scripted_guis.txt:2294` (лимит 50% ВВП), `debt_issued_relative_GDP_reduce` (:2270).
- Размер ЦБ, чеканка, облигации ([[ADR-0251 — Здание ЦБ E&F building_bank — в архив|ADR-0251]]; здание ЦБ E&F `building_bank` — `_archive/ef_central_bank_building/`):
  `common/script_values/ld_cb_size_values.txt` (размер `zz_ef_cb_size_v` = `var:zz_ef_cb_size`; цель 5 × `gdp_view`;
  чеканка `zz_ef_cb_mint_v` = величина стандарта (`zz_ef_cb_mint_fiat` 250, `_metal` 1000 — и внешний стандарт,
  `_exchange` 2500) × размер; цель выпуска облигаций `zz_ef_cb_bond_target_v` = 10 × размер × множитель долга; выпуск
  «Банков» `zz_ef_cb_bond_banks_v`), `common/scripted_effects/ld_cb_size.txt` (`zz_ef_cb_set` — модификатор
  `has_central_bank`, размер, чеканка; `zz_ef_cb_size_update` — размер не меньше цели, не убывает;
  `zz_ef_cb_mint_update` — модификатор `zz_ef_cb_minting` × `zz_ef_cb_mint_v`, ±25 % `zz_ef_cb_mint_reval/_deval` при
  `law_revaluation/devaluation`), `common/static_modifiers/ld_cb_size_modifiers.txt`. Размер ставят: история
  (`initialize_historic_macro_facilities_bc`, 5 / 20), `macro_facilities_bc` (раз в год, с технологией
  `central_banking`), `introduction_new_currency`, закон (`zz_ef_cb_found`); экономический кризис — 5
  (`economic_crisis_destroy_central_bank`). База закупки металла денежной властью `zz_ef_cb_bldg_base_*_goods`
  (`ld_metal_accounts_values.txt`): золото 1 × размер (золотой стандарт, биметаллизм), серебро 10 × размер (серебряный),
  5 × размер (биметаллизм).
- [[Облигации]] ЦБ: `common/script_values/ld_cb_bond_issuance_values.txt` (множитель долга `zz_ef_cb_bond_output_shift`),
  `common/scripted_effects/ld_cb_bond_issuance.txt` (`zz_ef_cb_bond_issuance_update`: у страны с ЦБ метод «Банков»
  `pm_zz_ef_bank_bonds` — 5 на единицу рабочей силы, принято ночью; открыт законами ЦБ — без ЦБ владельцы его не
  выбирают; метод включается только в областях, где у «Банка» его нет: `activate_production_method` на активном методе
  добавляет его в здание ещё раз, и выход считается по каждой копии; на каждом «Банке»
  `zz_ef_cb_bond_issuance_low/_high` (`goods_output_bond_mult` ±0.01 за пункт) доводит выпуск «Банков» до цели),
  `common/static_modifiers/ld_cb_bond_issuance.txt`; группа методов «Банка» `pmg_zz_ef_bank_bonds` (`ld_bank_pmg.txt`,
  `ld_bank_pm.txt`).
- Премия за риск: `common/script_values/ld_risk_premium_values.txt`, `common/scripted_effects/ld_risk_premium.txt`.
- Закон «Центральный банк» (R3.2): группа `common/law_groups/ld_central_bank.txt` (`lawgroup_ld_central_bank`), законы
  `common/laws/ld_central_bank_laws.txt` (`law_ld_cb_state` / `_private` / `_none`; вид ЦБ читается законом, `has_law`).
  **ЦБ — законом ([[ADR-0149 — ЦБ появляется законом группы «Центральный банк»|ADR-0149]]):** государственный и частный — с технологией `central_banking`, при денежной системе;
  `on_activate` → `zz_ef_cb_found` (`ld_cb_law.txt`: здание ЦБ E&F размера 5 в столице, `central_bank_modifier` —
  модификатор `has_central_bank`, `central_bank_production_methods`; при металлическом стандарте ЦБ забирает у банков
  металл нормы покрытия банкнот `zz_ef_cb_found_take_gold/_silver`, известное движение сверки); «без ЦБ» →
  `zz_ef_cb_close` (здание снимается, модификатор тоже; металлический — металл власти банкам). ИИ принимает
  государственный и частный при технологии с одним весом `zz_ef_cb_law_ai_weight`. Институт без бонусов привязан
  к трём законам с ЦБ. Уровень `zz_ef_start_cb_level` задаётся после сверки закона в `ld_start_setup.txt`. Движок принимает в поле уровня только число, поэтому исторические уровни 2 и 3 задаются отдельными ветвями. При законе «[[Без денежной системы]]» стартовая сверка выбирает `law_ld_cb_none`.
  Появление и рост ЦБ E&F по ВВП (`macro_facilities_on_action_bc`, `has_currency_law_but_no_building_central_bank`,
  `introduction_new_currency`) — только при законе (`zz_ef_cb_law_has_cb`; готовность E&F — `zz_ef_cb_ready`,
  `ld_monetary_authority_triggers.txt`). Старт: история ставит закон по ЦБ истории (`zz_ef_cb_law_sync`,
  `history/global/ld_central_bank_law.txt`), год старта — государственный закон стране, готовой к ЦБ по E&F
  (`zz_ef_cb_law_start`, `ld_start_setup.txt`); месяц — ЦБ следует закону (`zz_ef_cb_law_follow`, хаб E&F
  `ef_on_monthly_pulse_country`: кризисы E&F снимают здание — закон его возвращает). [[Металл]] ЦБ покупают «Банки»
  ([[ADR-0167 — ЦБ без «Банков»|ADR-0167]]). Локализация `ld_cb_law_l_*.yml`. Виды ЦБ ([[ADR-0151 — Частный ЦБ от государственного|ADR-0151]]): прибыль ЦБ (проценты банков по кредиту ЦБ) —
  государственного в казну, частного и иностранного — в капитал держателя чартера (`zz_ef_issuer`, `ld_money_model.txt`); кредит
  казне — предел `zz_ef_cb_loan_cap` (государственный 50 % ВВП, при фиате без предела, частный 15 %;
  `ld_cb_loan_values.txt`, генератор `regen_ef_cb_loan.py`; кнопка игрока; ИИ E&F — в архиве,
  `_archive/ef_ai_cb_credit/`, [[ADR-0217 — Кредит ЦБ казне|ADR-0217]]); правило ставки — вес покрытия и инфляции `zz_ef_cb_kind_w_value` (частный 1,5,
  государственный 0,75). Частные на старте — Великобритания, Франция, США, Австрия, Нидерланды
  (`history/global/ld_central_bank_law.txt`).
- **Иностранный ЦБ** ([[ADR-0264 — Закон «Внешний ЦБ»|ADR-0264]], `law_ld_cb_foreign`): виден и доступен стране, где у иностранного банка есть местная
  книга (`zz_ef_cb_foreign_possible`, `common/scripted_triggers/ld_cb_foreign_triggers.txt`; [[ADR-0259 — Отделение межрыночного субъекта — часть субъекта|ADR-0259]], `banks.md`); ведёт
  себя как частный (`zz_ef_cb_private_like`: кредит казне, вес правила ставки, метод облигаций); прибыль — в капитал
  местной книги банка (`var:zz_ef_cb_fbook`, `ld_money_model.txt`), облигации — «Банк» в области, где страна банка
  владеет уровнями (`var:zz_ef_cb_bank_state`; своя — в `var:zz_ef_cb_bank_state_own` до конца закона); консоли — как у
  государственного (долг казны; принято ночью). Месяц (`zz_ef_cb_foreign_step`): книги нет или страна банка воюет с этой
  — закон сам сменяется на государственный (лог `EFK|cb_foreign_end`). ИИ — страна без `central_banking` при местной
  книге, вес `zz_ef_cb_foreign_ai_weight` (100, принято ночью). Страна владельца (`zz_ef_owner_country`) получает
  адресный дипломатический рычаг только на страну чартера независимо от фондирования (`ld_cb_charter_leverage_step` в
  `ld_diplomacy.txt`, раз в месяц; при отзыве или смене владельца вклад снимается, без блока применяется модификатор
  зависимости без передачи рычага чужому лидеру).
- Связанные файлы E&F с правкой в теле: `scripted_effects/01_economic_scripted_effects.txt`
  (`on_activate_law_revaluation/devaluation/no_monetary_policy` :35349-:42350 зовут `zz_ef_mp_init/_clear`; идеология
  «большая денежная политика» в `monetary_policy_ideology_dynamic` (:34557-:41604) учитывает `zz_ef_rate_policy_steps`),
  `scripted_effects/00_on_action_main.txt` (:17170 `update_modifiers_bc_fc_ns` → `zz_ef_cb_bond_issuance_update`).

## Поток / порядок
1. Месяц, `on_monthly_pulse_country` → `zz_ef_cb_rate_monthly`: `zz_ef_risk_monthly`; задаёт `zz_ef_rate_bias = 0`, если
   нет; ставку пересматривает ежемесячно, инфляционный сигнал — раз в три месяца.
2. `zz_ef_cb_rate_step`: `base_rate_percentage += zz_ef_cb_rate_next_step`; ставит `rise_base_rate`/`down_base_rate` на
   3 мес. (E&F читает их для арбитража, `00_on_action_main.txt:336`).
3. Цель: `zz_ef_cb_rate_rating_target` = нейтраль (3% металл / 2.5% фиат) + инфляция (фиат) + рост денег − ВВП (±) +
   покрытие (металл; только у ЦБ); казна как власть без ЦБ ([[ADR-0169 — Денежная власть без ЦБ|ADR-0169]]) — то же правило без покрытия, у стран без ЦБ ставка межбанка зависит от дефицита резервов.
   Коридор самостоятельного ЦБ 0,25–35 %, у зависимого стандарта сохраняется привязка к якорю
   ([[ADR-0076 — Обменные стандарты — апгрейд металлического, три закона по металлу|ADR-0076]]).
   Смещение игрока прибавляется к цели. Предельный месячный шаг — 0,25 п. п., при большом разрыве — 0,5, в кризис — 1.
4. Месячный шаг денежной модели (`ld_money_model.txt`): `zz_ef_rate_policy_costs` (:1043), `zz_ef_mp_step` (:1050),
   стройка (:1059), ставка госзаймов (:1393).
5. Девальвация/ревальвация: закон → `zz_ef_mp_init` (старт = цель = покрытие). Игрок двигает `zz_ef_mp_target` кнопками
   (взвод `zz_ef_mp_armed`); `zz_ef_mp_step` ежемесячно: девальвация печатает `add_treasury` (`zz_ef_mp_issue`),
   ревальвация изымает (`zz_ef_mp_withdraw`); цель достигнута → `zz_ef_mp_complete` (паритет × покрытие / стартовое,
   пауза 730 дней, `zz_ef_risk_parity_changed`, закон → `law_no_monetary_policy`). ИИ без закона: покрытие < 25% или >
   80% в течение 24 последовательных отсчётов запускает до пяти шагов по 5 %, затем паузу на 5 лет.
   В спокойной ветке пропуска `ld_mp_calm_reset` обнуляет оба счётчика и снимает остаток серии ИИ.
   В `parity_reset` записаны значения до сброса. Явная политика и действующая пауза сохраняются.
6. Премия: `zz_ef_cb_rule_risk` = `zz_ef_cb_rule_rating` (0.6 пп за балл ниже 10 из `country_credit_note_fixe`) +
   `zz_ef_cb_rule_stability` (дефолт, радикалы, легитимность, война, грамотность + `zz_ef_risk_fx` + `zz_ef_risk_debt` +
   `zz_ef_risk_deficit`), 0..8 пп; не входит в ставку ЦБ.
7. Месяц, `update_modifiers_bc_fc_ns` (все страны) → `zz_ef_cb_mint_update` (чеканка) и, у стран с ЦБ,
   `zz_ef_cb_bond_issuance_update`: метод облигаций — только у «Банка» компании-ЦБ (`var:zz_ef_cb_bank_state`, [[ADR-0274 — Облигации у «Банков» компании-ЦБ, консоль — долг того, чей ЦБ|ADR-0274]];
   нет компании-ЦБ — облигаций нет), множитель долга `var:zz_ef_cb_bond_shift` (долг% /
   `zz_ef_cb_bond_reference_debt_pct` = 50, 0..3×), пункты `var:zz_ef_cb_bond_pts` = (цель / выпуск «Банков» − 1) × 100
   — `zz_ef_cb_bond_issuance_low/_high` на каждом «Банке».

## Переменные
| имя | смысл | пишет | читает |
|---|---|---|---|
| `base_rate_percentage` | ставка ЦБ (доли) | история E&F, `zz_ef_cb_rate_step` | `zz_ef_cb_rate_gap`, `zz_ef_cb_rule_gap` |
| `base_rate_percentage_old` | ставка до шага | `zz_ef_cb_rate_step` | он же |
| `zz_ef_rate_bias` | политика игрока, ±0.02, шаг 0.005 | `base_rate_increase/reduce`, `zz_ef_cb_rate_monthly` (init 0) | `zz_ef_cb_rate_target`, `zz_ef_rate_policy_steps` |
| `zz_ef_cb_rate_month` | счётчик 0..2 до шага | `zz_ef_cb_rate_monthly` | `zz_ef_cb_rate_months_to_step` |
| `rise_base_rate`, `down_base_rate` | модификаторы направления шага (3 мес.) | `zz_ef_cb_rate_step` | E&F (`00_on_action_main.txt:336`, :8886) |
| `zz_ef_mp_start/target/prev/dyn/flow/cum/pace/armed/cooldown` | состояние девальвации/ревальвации | `zz_ef_mp_*`, кнопки | `zz_ef_mp_*_v`, панель |
| `zz_ef_mp_parity_before` | паритет до изменения | `zz_ef_mp_complete`, ИИ-блок `zz_ef_mp_step` | `zz_ef_risk_fx_parity_pen` |
| `zz_ef_mp_low_months`, `zz_ef_mp_high_months` | счётчики ИИ-правила | `zz_ef_mp_step` | он же |
| `zz_ef_bimet_ratio` | законное соотношение золото : серебро биметаллизма | история (FRA 15,5, USA 16,1, NET 15,6), `on_activate` биметаллизма (15, если нет), `zz_ef_bimet_ratio_minus/_plus` | `bimetallic_rate_gold_to_silver`, строка окна ставки ЦБ |
| `zz_ef_risk_fx_pen`, `zz_ef_risk_fx_step`, `zz_ef_risk_susp` | штраф за манипуляцию паритетом / приостановку обмена, затухание 60 мес. | `zz_ef_risk_fx_add`, `zz_ef_risk_monthly` | `zz_ef_risk_fx` |
| `zz_ef_risk_bal_avg` | скользящее (12 мес.) сальдо бюджета / ВВП | `zz_ef_risk_monthly` | `zz_ef_risk_balance_avg` |
| `zz_ef_risk_legit` | часть премии за легитимность (< 25 — 0,02, < 50 — 0,01), раз в месяц: триггер легитимности дорог | `zz_ef_risk_monthly` | `zz_ef_cb_rule_stability` |
| `zz_ef_cb_size` | размер ЦБ ([[ADR-0251 — Здание ЦБ E&F building_bank — в архив\|ADR-0251]]) | `zz_ef_cb_size_update`, история, кризис | `zz_ef_cb_size_v` |
| `zz_ef_cb_mint_set` | множитель чеканки, поставленный модификатору | `zz_ef_cb_mint_update` | он же |
| `zz_ef_cb_bond_shift`, `zz_ef_cb_bond_pts` | множитель долга выпуска облигаций (пункты), пункты модификатора «Банков» | `zz_ef_cb_bond_issuance_update` | `zz_ef_cb_bond_target_v`; «Банки» (`owner.var:`) |
| `credit_at_central_bank`, `government_loan`, `debt_issued_relative_GDP(_percentage)`, `zz_ef_cb_writeoff` | долг казны перед ЦБ — счёт реестра (деньги движка; `government_loan` — то же в валюте E&F), размер займа, списанное ЦБ без денег | `set_debt_issued`, `refund_credit_at_central_bank(_all)`, ИИ `ai_credit_at_central_bank` / `ai_refund_central_bank` — проводками (деньги казны помечены `zz_ef_tr_mark`) | `zz_ef_cb_loan_*`, `zz_ef_cb_bond_debt_pct`, `ld_money_model_values.txt:301` |
| `country_credit_note_fixe` | рейтинг E&F 0..12.5 | E&F | `zz_ef_cb_rule_rating`, `zz_ef_reference_candidate` |

## Вызовы и связи
- Кто зовёт: `ld_money_model.txt` — `zz_ef_rate_policy_costs`, `zz_ef_mp_step`, `zz_ef_gov_rate_*`, стройка;
  `base_rate_increase/reduce` — `zz_ef_rate_policy_costs`; E&F-законы — `zz_ef_mp_init/_clear`.
- Что читает ЦБ из денежной модели: `zz_ef_cb_cover`, `zz_ef_cover_normal`, `zz_ef_inflation`, `zz_ef_circ_growth_year`,
  `zz_ef_gdp_growth_year`, `zz_ef_budget_week`, `zz_ef_cb_start_due` (ИИ-политика курса — после стартового металла ЦБ),
  `zz_ef_value_floor_cover`.
- `zz_ef_mp_can_work` требует металлический стандарт и паритет (внешневалютный подданный не девальвирует — курс у
  якоря).
- Закон `law_revaluation/devaluation` блокирует кнопки ставки (повышение/снижение, E&F-условия сохранены).
- GUI: `gui/ld_cb_rate_panel.gui` — блоки ставки, правила, политики; строка девальвации скрыта по `zz_ef_mp_visible`
  (:9446); значения `zz_ef_cb_*_pp`, `zz_ef_mp_*_v`, `zz_ef_risk_*_pp` — для подсказок.

## Логи
- `EFM|…|done|…`, `EFM|…|step|…`, `EFM|…|ai_parity|…` — `ld_monetary_policy.txt` (завершение, месячный шаг, ИИ-паритет).
- Для ставки, облигаций и премии `debug_log` нет.

## Политические кризисы

В конце месячного шага после пересчёта доверия `ld_policy_month` сначала проверяет набег.
Для остальных слушаний `ld_rank_hearing` сравнивает длительность или базовую тяжесть сигнала с надбавкой
за острый кризис. При покрытии ниже 30% ИИ избегает покупок слабых валют и внешних облигаций.
Открыты одни слушания на страну. Через 45 дней исход дневника снимает эффекты с ГИ, движений и страны.
Срок в 60 дней страхует от зависания. Флаг `ld_*_seen` сбрасывается только после исчезновения сигнала.

| Дневник | Условие | Выбор |
| --- | --- | --- |
| `ld_je_run` | Паника | Гарантия за 100 авторитета убирает ускорение оттока до конца слушаний. Расчёт при банкротстве остаётся отдельным |
| `ld_je_peg` | Ставка главы от 8% при падении ВВП, сжатии или оттоке | Выход из договора через `withdraw` со штрафами и всеми статьями |
| `ld_je_parity` | Девальвация свыше 5% за месяц, остановка размена или спираль при фиате | Проверка эмитента или изменение соотношения металлов при биметаллизме |
| `ld_je_credit` | Три месяца ставки от 8% или сжатия, вне подчинения главе | Удешевление кредита |
| `ld_je_wages` | Два месяца инфляции свыше 8% годовых как приближение давления на зарплаты | Ужесточение кредита |
| `ld_je_charter` | У эмитента иностранный чартер или кризис частного чартера | Отчёт эмитента или независимость |

События `ld_policy.1`–`ld_policy.6` доступны и без движения. Начальная реакция ГИ −1, рост активности
существующих профильных движений +10%. Уступка снимает недовольство ГИ. Ставку меняют общие с кнопками
эффекты на 0,5 п. п. с обычной ценой вмешательства. Решения по ставке, договору и металлам сохраняются.
При оттоке, остановке размена или высокой инфляции ИИ исключает смягчение. При панике он реже повышает ставку.
