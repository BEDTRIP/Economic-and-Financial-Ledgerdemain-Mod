---
type: code
description: "Клиринг, форекс, резервы, торговля валютой: Расчёты страны с заграницей за неделю: позиция страны (сальдо в золоте) → в конце недели позиции сводятся внутри групп металла, остаток — между группами; каждый…"
project: vic3
tags: [форк, код]
paths: ["common/scripted_effects/ld_clearing.txt", "common/script_values/ld_clearing_values.txt", "common/scripted_triggers/ld_clearing_triggers.txt", "common/scripted_guis/ld_cbfx.txt", "common/script_values/ld_fx_reserves_values.txt", "common/scripted_effects/ld_stockpile_state_var_seed.txt", "common/scripted_effects/ld_reference_strength.txt", "common/static_modifiers/ld_currency_trade.txt", "common/static_modifiers/ld_fx_holders_demand.txt", "common/modifier_type_definitions/ld_liquidity_currency_sell_orders.txt", "common/production_methods/00_ef_market_liquidity.txt", "common/scripted_effects/01_economic_scripted_effects.txt", "common/scripted_guis/09_ef_other.txt", "common/script_values/00_economic_scripted_value.txt", "gui/ld_economy_panel.gui", "gui/00_ef_deported_gui_1.gui"]
---
# Клиринг, форекс, резервы, торговля валютой
**Смысл.** Расчёты страны с заграницей за неделю: позиция страны (сальдо в золоте) → в конце недели позиции сводятся
внутри групп металла, остаток — между группами; плательщик закрывает открытые позиции набором: долей своей валютой
(требование получателя на плательщика), остальное — по стандарту получателя (металл, его валюта из резервов плательщика,
долг недели). Палаты и главы клиринга нет. **Понятия:** [[Клиринг]], [[Зачёт по группам металла]],
[[Торговля с заграницей]], [[Сила валюты]], [[Вклады нерезидентов]], [[Биржа]], [[Денежная власть]]. **Решения:**
[[ADR-0019 — Торговля — одна проводка для сверки и клиринга|ADR-0019]], [[ADR-0052 — Торговый рычаг — от перекоса реального курса к эталону, потолок ±50 %|ADR-0052]], [[ADR-0102 — Страны в одном рынке — позиция члена по долям рынка|ADR-0102]], [[ADR-0103 — Зачёт по группам металла|ADR-0103]], [[ADR-0129 — Платежи клиринга|ADR-0129]], [[ADR-0136 — Платёж клиринга — набор|ADR-0136]] (`docs/решения/`).

Форекс E&F (ИИ-сделки и окно обмена игрока) — в `_archive/` (`ef_ai_forex/`, `ef_forex_windows/`); заявки игрока —
биржей (R8б). Валютные запасы ЦБ показываются таблицей и диаграммой держателей. Сила валюты двигает торговлю. E&F
`trade_balance` отключён. Ключи `ld_*` — с префиксом `zz_ef_`. Прежняя палата клиринга (общая касса, глава, окно с
множителями) — `_archive/ld_clearing_house/`.

## Файлы
- `common/scripted_effects/ld_clearing.txt` (рукописный): `zz_ef_clr_step` (страна, недельный: позиция
  `var:zz_ef_clr_pos` в золоте = поток × `zz_ef_clr_gpm_own`, группа `zz_ef_clr_group_set`, в список
  `global_list:zz_ef_clr_list`; без своих денег — мировая строка `global_var:zz_ef_clr_wl`), `zz_ef_clr_settle` (мир,
  конец недели: группы — первая страна группы держит её суммы `var:zz_ef_clr_gp` / `_gm`. Участники валютного союза находят группу через главу, прочие — по ограниченному набору кодов металла.
  `zz_ef_clr_round` распределяет минимум двух сумм пропорционально остаткам каждой стороны. Последняя квота забирает остаток округления.
  Стек получателей `zz_ef_clr_top` / `_next` расходуется с конца. Каждая пара закрывает хотя бы одну квоту, до P + R − 1 платежей при P плательщиках и R получателях.
  Те же два прохода повторяются для остатков мира на стране планировщика. Пул не владеет активами. Состав контрагентов зависит от порядка стран, меняя доли металла и требований.
  Сначала пары внутри группы, затем между группами за вычетом комиссии биржи плательщика `zz_ef_xch_fee_v`),
  `zz_ef_clr_pair` (платёж-набор), `zz_ef_clr_give_claim` (требование получателя на плательщика: `zz_ef_rq_add`,
  держатель cb / bk), `zz_ef_clr_give_metal`: `zz_ef_clr_metal_out` у плательщика (ЦБ — металл своего стандарта из
  столичного штата ЦБ; без ЦБ — банки, сначала золото, потом серебро; что ушло золотом / серебром —
  `var:zz_ef_clr_out_g` / `_s`) и `zz_ef_clr_metal_in` у получателя — тот же металл, без перевода серебра в золото
  ([[ADR-0163 — Металл клиринга|ADR-0163]]; ЦБ — `zz_ef_clr_cb_metal_add` в столичный штат ЦБ, банки — `var:zz_ef_bankm_gold` / `_silver`),
  `zz_ef_clr_give_back` (валюта получателя из резервов плательщика возвращается эмитенту), `zz_ef_clr_need_add` (долг
  недели в валюте получателя — карта `zz_ef_clr_need`), `zz_ef_clr_post_needs` (на шаге биржи плательщика — заявка на
  покупку этой валюты по верхнему шагу, `zz_ef_xch_order_put`), `zz_ef_clr_take_acc` / `zz_ef_clr_take_hume` (итоги
  расчёта — в недельные `zz_ef_f_clr_*`, металл ЦБ — до сверки металла), `zz_ef_cbfx_week_step` (недельное изменение
  чужих денег ЦБ по эмитентам — карты `zz_ef_cbfx_d`, `zz_ef_cbfx_p`).
- `common/script_values/ld_clearing_values.txt` (рукописный) — спрос получателя по доверию к деньгам плательщика
  `zz_ef_clr_metal_share` (сила 0,75…1,25 → 100 %…30 %, эталон — 15 %), его рост у ЦБ металлического стандарта ниже цели
  покрытия `zz_ef_clr_recv_boost` (до ×2 при нуле), предложение плательщика по покрытию `zz_ef_clr_cover_keep` (вся доля
  0 на цели, вся при двойной цели; [[ADR-0163 — Металл клиринга|ADR-0163]], [[ADR-0164 — Доля платежа клиринга не в деньгах плательщика — баланс|ADR-0164]]), взгляд плательщика для лога `zz_ef_clr_own_share` = 1 − спрос ×
  предложение, золото за единицу денег `zz_ef_clr_gold_per_money` (своё, без своих денег — среднее мира) и
  `zz_ef_clr_gpm_own`, металл к оплате `zz_ef_clr_metal_av_g` (у ЦБ — только сверх пола покрытия `zz_ef_clr_cover_floor`
  = половина цели, доля `zz_ef_clr_over_floor`; [[ADR-0165 — Пол покрытия в клиринге|ADR-0165]]), итоги недели `zz_ef_v_f_clr_*` (карточка заграницы), мировые
  суммы `zz_ef_clr_w_*_v` (лог `EFN`), `zz_ef_cbfx_g_v` (порядок строк таблицы).
- `common/scripted_triggers/ld_clearing_triggers.txt` — `zz_ef_clr_cb_ok` (денежная власть держит резервы — ЦБ или казна,
  `zz_ef_am_holder`, [[ADR-0169 — Денежная власть без ЦБ|ADR-0169]]; иначе — банки), `zz_ef_clr_wants_metal` (металлический стандарт, не обменный).
- `common/scripted_guis/ld_cbfx.txt` — `zz_ef_cbfx_update_sorted` (таблица чужих денег ЦБ по эмитентам: список
  `zz_ef_cbfx_list`, строка — переменные эмитента `zz_ef_cbfx_u/_g/_mn/_dd`), `zz_ef_holders_update` (какие ЦБ держат
  наши деньги: `zz_ef_holds_pc`, `zz_ef_holders_list`).
- `common/script_values/ld_fx_reserves_values.txt` — `zz_ef_fx_reserves_metal` (чужие деньги в резервах ЦБ, которые идут
  в покрытие, в золоте: `var:zz_ef_fx_res_gold`, `zz_ef_fx_metal_update`).
  Остальные чужие деньги, которыми платит клиринг (`zz_ef_clr_give_claim`): требования ЦБ к эмитентам без размена на
  металл и требования банков — `var:zz_ef_abr_rq_gold` (тот же `zz_ef_fx_metal_update`), в наших деньгах
  `zz_ef_abr_rq_money_v`; входят в запас счёта «Внешний сектор» (`zz_ef_abroad_net`), в покрытие — нет.
  Их движение мимо клиринга — статьи той же карточки: сделки ЦБ и банков с чужой валютой на бирже (`zz_ef_xch_deal` →
  `zz_ef_xch_abr_track_<T>_<K>`, `var:zz_ef_f_xch_abr`, окно `zz_ef_v_w_xch_abr`) и проценты по ней
  (`zz_ef_rq_interest_step` → `zz_ef_rq_int_abr_<H>`, `var:zz_ef_f_fxint_abr`, окно `zz_ef_v_w_fxint_abr`).
- `common/scripted_effects/ld_stockpile_state_var_seed.txt` — смежный учётный файл.
- `common/scripted_effects/ld_reference_strength.txt` — `zz_ef_currency_trade_step` (месяц: накладывает
  `zz_ef_currency_trade` по силе валюты), `zz_ef_reference_strength_step`.
- `common/static_modifiers/ld_currency_trade.txt` — `zz_ef_currency_trade` (импорт / экспорт от реального перекоса курса
  к эталону, ±50 % потолок, R3.4), плюс E&F `strong_currency`/`weak_currency` без торговых полей.
- `common/static_modifiers/ld_fx_holders_demand.txt` — экспортное преимущество от валюты за рубежом (см. `banks.md`).
- `common/modifier_type_definitions/ld_liquidity_currency_sell_orders.txt` — объявляет
  `state_sell_orders_liquidity_currency_add` (модификатора с ним больше нет).
- `common/production_methods/00_ef_market_liquidity.txt` — `pm_no_market_liquidity` (по закону «без денежной системы»,
  [[ADR-0072 — Без денежной системы — своей валюты нет|ADR-0072]]), `pm_market_liquidity_currency` (вход `goods_input_liquidity_currency_add = 28` — бизнесы покупают услугу
  расчётов у банков), далее методы военных заказов (`pm_government_aid_*`).
- E&F, форекс:
  - ИИ-форекс E&F (`ai_buy_sell_currency` → `buy_/sell_<cur>_currency`) — в `_archive/ef_ai_forex/` (R2, [[ADR-0042 — ИИ-форекс E&F — в архив|ADR-0042]]; форекс
    ЦБ сделками — R8); выбор закона — [[currencies]]; арбитражи —
    см. поток.
  - `common/scripted_effects/01_economic_scripted_effects.txt`: `trade_balance` (:11204).
  - Окно обмена валют игрока (вкладка рынка «global», кнопки `<cur>_buy_in_gold` / `<cur>_sell_in_gold`, проводка
    `zz_ef_fxb_*`) — в `_archive/ef_forex_windows/` (Д.R8а, п. 8).
  - `common/scripted_guis/09_ef_other.txt`: `trade_balance_actualized`.
  - `common/script_values/00_economic_scripted_value.txt:5661-5913` — `trade_balance_*` значения;
    `01_economic_currency_scripted_value.txt:285996…` — `trade_balance_in_gold*`.

## Поток / порядок

Страна участвует в клиринге только пока жива. Проверка при формировании групп исключает выбывших
между постановкой в очередь и расчётом. Выкуп валюты в кризис требует живых эмитента и продавца.
- Неделя страны (`zz_ef_money_model_step`): `zz_ef_clr_take_hume` перед `zz_ef_metal_week_step` (металл ЦБ, сдвинутый
  расчётом, — `var:zz_ef_f_hume`, его сверка видит), затем `zz_ef_cb_hume_step` → `zz_ef_clr_step`: итоги прошлого
  расчёта (`zz_ef_clr_take_acc`) и позиция недели. В шаге биржи (`zz_ef_xch_step`) — `zz_ef_clr_post_needs`.
- Конец недели планировщика (`zz_ef_world_week_close`, `ld_scheduler.txt`): `zz_ef_clr_settle` — все позиции недели.
  Сначала позиции переводятся на масштабы мировых пулов этой же недели (Ч4): торговля и комиссии рынков (`zz_ef_wtr_kr`
  / `_kp`) и дивиденды (`zz_ef_wdv_r`) — шаги стран брали прошлое окно (`global_var:zz_ef_wtr_kr_used` и т. п.),
  поправка — части позиции `var:zz_ef_clr_ce` (экспорт + комиссии), `_ci` (импорт), `_ca` (владение за рубежом) ×
  разница масштабов. Что пул отнимает у экспортёров (экспорт + комиссии − импорт мира, «рынок-посредник») — строка `mid`
  лога `EFN` (`global_var:zz_ef_wld_mid`). Внутри группы металла (золото 1, серебро 2, фиат 4, биметалл — 100 + 10 ×
  законное соотношение; обменный — группа своего металла, внешневалютный — якоря) сводится min(получить, заплатить):
  плательщик i платит получателю j группы
  |pos_i| × kp × pos_j / gp. Остатки групп — между группами, насколько остатки мира совпадают: d_i × xp × res_j / rp,
  минус комиссия биржи плательщика (не доходит до получателя, `f_clr_fee`). Не совпавшее миром — не сведено
  (`f_clr_unm`: + не получено, − не заплачено).
- Платёж-набор ([[ADR-0136 — Платёж клиринга — набор|ADR-0136]], [[ADR-0164 — Доля платежа клиринга не в деньгах плательщика — баланс|ADR-0164]]): доля 1 − m — требованием получателя на плательщика, m — баланс спроса получателя
  (`zz_ef_clr_metal_share` плательщика × `zz_ef_clr_recv_boost` получателя, не больше 1) и предложения плательщика
  (`zz_ef_clr_cover_keep`) с весом w = ВВП получателя / сумма ВВП обоих (`zz_ef_clr_pair`) (его деньги во вкладах в
  банках плательщика, `vklady` — `banks.md`); остаток металлическому стандарту — металлом из резервов плательщика (по
  мировой цене; получатель держит тот же металл, [[ADR-0163 — Металл клиринга|ADR-0163]]); затем валютой получателя из резервов плательщика (требование
  гасится у эмитента — «своя вернулась»); остаток — долг недели: тоже требование на плательщика, и плательщик на
  следующем шаге выставляет заявку на покупку валюты получателя (по верхнему шагу стакана своей биржи). Ненужные
  требования получатель продаёт на бирже (R8б).
- Месяц (`zz_ef_money_model_monthly_step`, `ld_money_model.txt:1002`): `zz_ef_currency_trade_step` (:1011).
- Арбитраж биметаллизма (до 1873; перекос `misalignment_rate_*_drain` =
  0, не срабатывал) — в `_archive/ef_bimetallic_arbitrage/` (R2, шаг 3).
- При победе восстания до наследования отсутствующие накопители Юма и известных движений металла победителя
  получают нули. Его собственные незавершённые расчёты сохраняются. [[Металл]] проигравшего поступает с наследством.
- Метал-сверка: `zz_ef_metal_reconcile` (`ld_metal_accounts.txt:149`) относит движение металла ЦБ, не покрытое нашими
  парами (смена стандарта), в «oth» (лог `EFQ`).

## Переменные
| имя | смысл | пишет | читает |
|---|---|---|---|
| `zz_ef_f_ext_net` | чистый внешний поток недели, деньги | `zz_ef_cb_hume_step` | `zz_ef_clr_step` |
| `zz_ef_f_clr_net` | поток недели к расчёту, деньги | `zz_ef_clr_step` | позиция |
| `zz_ef_clr_pos`, `zz_ef_clr_gpm`, `zz_ef_clr_gc` (страна) | позиция недели в золоте (+ получить / − заплатить), золото за единицу денег, группа металла | `zz_ef_clr_step` | `zz_ef_clr_settle` (позиция снимается после расчёта) |
| `zz_ef_clr_rep`, `zz_ef_clr_gp`, `_gm`, `_qp`, `_qm`, `zz_ef_clr_top` | группа страны и суммы группы (на первой стране группы) | `zz_ef_clr_settle` | он же |
| глобальные `zz_ef_clr_list`, `zz_ef_clr_reps`, `zz_ef_clr_metals`, `zz_ef_clr_rp`, `_rm` | участники недели, группы, группы металла, остатки мира | `zz_ef_clr_step`, `zz_ef_clr_settle` | `zz_ef_clr_settle` |
| `zz_ef_clr_a_<n>` → `zz_ef_f_clr_<n>` (n: `cur_out`, `fx_in`, `own_back`, `fx_out`, `metal_g`, `paid`, `got`, `debt`, `unm`, `fee`) | итоги расчёта с прошлого шага: наша валюта за границу (ед.), чужая получена (золото), своя вернулась (ед.), чужая отдана (золото), металл (золото, ±), заплачено, получено, долг недели, не сведено миром (±), комиссия (золото) | `zz_ef_clr_settle` → `zz_ef_clr_take_acc` | `zz_ef_v_f_clr_*`, карточка заграницы, лог `EFX` |
| `zz_ef_clr_a_hume` → `zz_ef_f_hume` | металл ЦБ, сдвинутый расчётом, в металле стандарта (+ вход / − выход) | `zz_ef_clr_cb_metal_add` → `zz_ef_clr_take_hume` | проводка денег ЦБ, мировая строка |
| `zz_ef_clr_a_hume_g` / `_s` → `zz_ef_f_clr_hume_g` / `_s` | то же по металлам, в их единицах | `zz_ef_clr_cb_metal_add` → `zz_ef_clr_take_hume` | `zz_ef_metal_reconcile` |
| карта `zz_ef_clr_need` (плательщик) | долг недели в валюте получателя, ед. | `zz_ef_clr_need_add` | `zz_ef_clr_post_needs` (заявка на бирже, карта очищается) |
| `global_var:zz_ef_clr_wl` | мировая строка: поток стран без своих денег за неделю, золото | `zz_ef_clr_step` | лог `EFN` (обнуляется в расчёте) |
| `zz_ef_am_gold`, `zz_ef_am_silver` (страна) | металл денежной власти ([[ADR-0148 — Счета денежной власти\|ADR-0148]]) | клиринг, `ld_metal_accounts.txt` | вся модель металла |
| карты `zz_ef_rq_cb_m`, `zz_ef_rq_bk_m` (страна) | чужие деньги ЦБ / банков по эмитентам, в их деньгах (`claims.md`) | `zz_ef_clr_give_claim`, `zz_ef_clr_give_back`, `zz_ef_rq_interest_step`, `zz_ef_rq_crisis_resell`, биржа | таблица ЦБ, `zz_ef_fx_metal_update` |
| `stockpiling_<cur>_state_1` (штат ЦБ) | E&F: собственный запас валюты ЦБ (невыпущенные деньги); чужих денег здесь больше нет; на старте 0: история его не ставит, стартовый металл ЦБ в истории считает его прежнюю долю прямо (0,1 обращения) | никто (перенос при переезде и оккупации столицы — в `_archive/ef_currency_stockpiles/`, R9б.5б); остались кнопка E&F перевода в пул и покупка облигаций за валюту — окно E&F, R10 | значения E&F (`money_supply_state` = 0 и др.; окна E&F — R10); модель форка и сверка не читают |
| карты `zz_ef_cbfx_d`, `zz_ef_cbfx_p` (игрок) | изменение за неделю и прошлое значение по эмитентам | `zz_ef_cbfx_week_step` | таблица ЦБ |
| `zz_ef_holds_pc`, список `zz_ef_holders_list` | сколько нашей валюты у держателя | `zz_ef_holders_update` | GUI |
| `trade_balance_in_gold_fixe` | счётчик торгового баланса E&F (держится 0) | `trade_balance`, кнопка `trade_balance_actualized` | `central_bank_reserves_*` E&F |

## Вызовы и связи
- `zz_ef_clr_gold_per_money` (золото на единицу денег: своя — `zz_ef_clr_gpm_own` = `zz_ef_value_to_parity`, [[ADR-0074 — Курс по стандарту|ADR-0074]];
  без денежной системы — среднее мира по ВВП `global_var:zz_ef_wld_gpm_avg`) читают клиринг, таблицы облигаций
  (`ld_bond_tables.txt`), модель денег.
- `zz_ef_fx_liab_all` = `zz_ef_nr_dep_v` — наши деньги за границей (`banks.md`).
- Интерфейс: `gui/ld_economy_panel.gui` (кнопки `zz_ef_cbfx_update_sorted`, `zz_ef_holders_update` :2971-3012, диаграммы
  :9754, :9796; кнопка `trade_balance_actualized` :2768, :2976); `gui/00_ef_deported_gui_1.gui` — окно покупки/продажи
  валют и облигаций E&F.
- Модификатор `zz_ef_currency_trade` — на стране (преимущество экспорта / импорта её штатов): у всякой страны со своими
  деньгами (`zz_ef_has_currency_value`), кроме эталона, — и у члена чужого рынка.

## Логи
- `EFX|` — месячная строка по валютам/стандарту (`ld_money_model.txt:1033`).
- `EFR|` — недельное состояние внешних счетов страны (клиринг, вклады: `ld_money_model.txt:540`).
- `EFQ` — «oth» сверки металла ЦБ (`ld_metal_accounts.txt`).
- `EFN|дата|WORLD|n|groups|grp|x|fee|unpaid|unrec|metal|debt|wl|rp|rm|corr|mid` — расчёт недели (`zz_ef_clr_settle`):
  участников, групп; сведено внутри групп и между группами, комиссия, не заплачено и не получено (мир не совпал),
  металлом, долгом недели; мировая строка; остатки групп к получению / к оплате (золото).
