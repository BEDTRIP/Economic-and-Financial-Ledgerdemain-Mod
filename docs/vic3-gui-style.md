---
type: reference
description: "Стиль ванильного интерфейса Victoria 3 (подсчёт по 208 .gui-файлам) и проектные решения Ledgerdemain (R10) для заголовков, списков, чисел, графиков и запретов"
project: vic3
tags: [форк, gui, стиль]
---
# Стиль интерфейса Victoria 3 и решения Ledgerdemain (R10)

## Решения проекта Ledgerdemain (R10)

Базовый принцип: интерфейс форка выглядит и читается как родные окна Victoria 3 (`budget_panel`, `market_panel`, `companies_panel`, `country_panel`, `population_panel`), а не как внешний дашборд. Все выборы ниже опираются на реальный подсчёт ванильных `.gui`-файлов в таблицах ниже.

### Заголовки окна, секций и навигация
- **Заголовок окна / панели:** `default_header` (114 в ванили) с `default_format = "#header"` (48) или `#title` (170) и шаблоном размера `using = fontsize_large` (534) либо `using = fontsize_xl` (73).
- **Заголовок сворачиваемой секции:** `section_header_button` (122 в ванили). Флаг состояния для открытой по умолчанию секции всегда именуется `*_closed` (не `*_open`, так как система переменных на старте пуста).
- **Разделители и сортировка:** горизонтальный разделитель — `divider_clean` (193), вертикальный — `vertical_divider` (122), заголовки колонок таблиц — `sort_button` (341), пустые списки и недоступные институты — `empty_state` (95).

### Фон строк, отступы, числа и графики
- **Фон строк списков и контейнеров:** `using = entry_bg_simple` (229) для обычных строк списков; `using = entry_bg` (85) для кликабельных/выделяемых строк; `using = dark_area` (204) для вложенных рабочих областей; `using = paper_bg` (113) для финансовых/бюджетных сводок по образцу `budget_panel.gui`.
- **Типографика и ритм отступов:** только ванильная лестница шаблонов (`fontsize_small` — 142, базовый `textbox` 17 EBGaramond, `fontsize_large` — 534, `fontsize_xl` — 73) и `using = elide_fontsize_min` (504) на узких ячейках. `spacing` берём из ванильной шкалы (`2`, `5`, `10`, `20`; база — `5` и `10`), `margin` — из `{ 10 0 }`, `{ 10 10 }`, `{ 5 5 }`, `{ 10 5 }`.
- **Формат чисел:** все значения выравниваются по правому краю и форматируются ванильными средствами — `|v` (`#v`/`#variable` — 68/38) для нейтральных величин, `|+`/`|-` для дельт со знаком, `#P` (`positive_value`) и `#N` (`negative_value`) для знаковой оценки, `#Y`/`#Z` для нуля, `#low`/`#weak` для второстепенного контекста.
- **Графики:** только нативный `v3_plotline` (58 в ванили, напр. `gui/battle.gui:1596`). Самодельные «спарклайны», декоративные столбики и кольца прогресса без игровой функции запрещены.

### 3-уровневое раскрытие информации
1. **Уровень 1 — 2-секундный ответ:** одна ясная строка статуса / итога в верхней части панели — игрок за 2 секунды понимает состояние системы (норма, перегрев, кризис, институт не открыт) и нужно ли действовать сейчас.
2. **Уровень 2 — Таблицы и сворачиваемые секции:** структурированные группы по ≤4 ключевых элементов в блоке (`section_header_button` + `entry_bg_simple` + `sort_button`), без «стены из 20+ чисел».
3. **Уровень 3 — Вложенный тултип с формулой:** вся арифметика, разбивки по факторам, причины блокировок и ссылки на игровые понятия уходят в `custom_tooltip_textbox` (592) / `FancyTooltipWidgetType` (`using = tooltip_above` / `tooltip_se` / `tooltip_ne`).

### Жёсткие запреты (`vic3-gui` + `ADR-0294`)
- **Никакого SaaS / «obsidian»-стиля:** запрещены карточки внутри карточек, сетки однотипных плиток-метрик (hero-metric), выдуманные RGBA-цвета вместо форматов `textformatting.gui`, декоративные графики и произвольные `fontsize`.
- **Никаких старых нейросетевых картинок E&F как образца стиля:** по [[ADR-0294 — Источник стиля графики — ваниль Victoria 3|ADR-0294]] единственный источник визуального стиля — ваниль Victoria 3 (сверка с 4–8 ванильными образцами того же класса); графика E&F допускается только как подсказка содержания.
- **Технические запреты (`vic3-gui`):** никаких устаревших копий ванильных `.gui` без всех именованных виджетов; никакой перезаписи `journal_entry.gui` поверх CMF; никаких фиксированных ширин «под английский» (запас +30–40% под RU/DE); никакого нелокализованного `raw_text` в видимых игроку метках; никаких `ScriptedProgressBar`-тултипов в кастомных прогресс-барах; никаких `@constant`, не объявленных в том же файле; никаких свободных top-level виджетов.

---

## Vanilla GUI style — counted from 208 files of c:\games\steam\steamapps\common\Victoria 3\game

Made by `v3 gui style`. Counts of use; one example `file:line` each. Prefer the most used for a role — players read them as "the game's own".

## Types instantiated

Headers, buttons, backgrounds, list entries: reuse the type instead of rebuilding it (`v3 gui types NAME` — its blocks to override).

| value | uses | example |
| --- | --- | --- |
| `custom_tooltip_textbox` | 592 | gui/add_wargoal_panel.gui:55 — type = DefaultTooltipTextBox |
| `sort_button` | 341 | gui/budget_panel.gui:1061 — type = button |
| `expand` | 339 | gui/achievements/jomini_achievements_types.gui:41 — type = widget |
| `text_single` | 194 | gui/achievements/jomini_achievements_types.gui:32 — type = textbox |
| `divider_clean` | 193 | gui/battle.gui:422 — type = icon |
| `ui_guide_component_area` | 150 | gui/window_component_library.gui:240 — type = vbox |
| `right_click_menu_item` | 144 | gui/add_consumption_tax_menu.gui:15 — type = button |
| `custom_tooltip_textbox_with_empty_line` | 143 | gui/add_wargoal_panel.gui:70 — type = custom_tooltip_textbox |
| `section_header_button` | 122 | gui/battle.gui:1403 — type = button |
| `vertical_divider` | 122 | gui/building_browser_panel.gui:3393 — type = widget |
| `default_header` | 114 | gui/battle.gui:1149 — type = default_header_properties |
| `button_icon_goto` | 98 | gui/battle.gui:38 — type = button_icon_round |
| `empty_state` | 95 | gui/add_wargoal_panel.gui:123 — type = flowcontainer |
| `custom_tooltip_newline` | 95 | gui/custom_tooltip.gui:1056 — type = widget |
| `building_browser_filter_line_button` | 90 | gui/building_browser_panel.gui:365 — type = button |
| `right_click_menu` | 84 | gui/add_consumption_tax_menu.gui:1 — type = right_click_menu_widget |
| `button_icon_round_action` | 81 | gui/budget_panel.gui:516 — type = button_icon_round |
| `button_icon_round` | 67 | gui/battle.gui:780 — type = button |
| `tiny_flag` | 66 | gui/add_wargoal_panel.gui:406 — type = widget |
| `debug_menu_button` | 65 | gui/debug_menues.gui:1540 — type = button |
| `tiny_flag_no_interact` | 61 | gui/add_wargoal_panel.gui:254 — type = widget |
| `v3_plotline` | 58 | gui/battle.gui:1596 — type = flowcontainer |
| `FancyTooltip_MilitaryFormation` | 57 | gui/battle.gui:784 — type = FancyTooltipWidgetType |
| `DefaultTooltipTextBox` | 57 | gui/custom_tooltip.gui:4587 — type = textbox |
| `custom_tooltip_textbox_fixed_width` | 50 | gui/custom_tooltip.gui:3301 — type = custom_tooltip_textbox |

## Templates (`using`)

Fonts, sizes, backgrounds, sounds and tooltips come as templates more often than as literal properties.

| value | uses | example |
| --- | --- | --- |
| `fontsize_large` | 534 | gui/achievements/popup.gui:110 |
| `default_button` | 518 | gui/achievements/popup.gui:33 |
| `elide_fontsize_min` | 504 | gui/add_wargoal_panel.gui:565 |
| `Animation_Curve_Default` | 394 | gui/achievements/popup.gui:71 |
| `default_list_position` | 305 | gui/add_wargoal_panel.gui:30 |
| `entry_bg_simple` | 229 | gui/add_wargoal_panel.gui:392 |
| `tooltip_above` | 226 | gui/budget_panel.gui:487 |
| `tooltip_se` | 223 | gui/budget_panel.gui:299 |
| `tooltip_ne` | 222 | gui/battle.gui:838 |
| `highlighted_square_selection` | 213 | gui/add_wargoal_panel.gui:240 |
| `dark_area` | 204 | gui/battle.gui:440 |
| `fontsize_small` | 142 | gui/battle.gui:1369 |
| `default_content_fade` | 135 | gui/battle.gui:110 |
| `ui_pointer_over` | 133 | gui/invasion_planner.gui:431 |
| `default_button_action` | 118 | gui/add_wargoal_panel.gui:461 |
| `paper_bg` | 113 | gui/budget_panel.gui:1437 |
| `frame_by_frame_default_duration` | 111 | gui/shared/animations_frame_by_frame.gui:25 |
| `Animation_Curve_EaseOut` | 92 | gui/achievements/popup.gui:78 |
| `default_fade_in_out` | 90 | gui/budget_panel.gui:535 |
| `entry_bg` | 85 | gui/add_wargoal_panel.gui:227 |
| `fontsize_xl` | 73 | gui/companies_panel.gui:274 |
| `clickthrough_blocker` | 71 | gui/block_windows.gui:39 |
| `tooltip_below` | 65 | gui/budget_panel.gui:1424 |
| `button_animation_duration` | 65 | gui/frontend/shared/buttons.gui:690 |
| `select_button_sound` | 62 | gui/building_browser_panel.gui:3803 |

## Text formats (`default_format`)

| value | uses | example |
| --- | --- | --- |
| `#title` | 170 | gui/building_details_panel.gui:1217 |
| `#v` | 68 | gui/achievements/popup.gui:118 |
| `#lore` | 55 | gui/custom_tooltip.gui:160 |
| `#header` | 48 | gui/block_windows.gui:163 |
| `#low` | 43 | gui/achievements/jomini_achievements_types.gui:35 |
| `#black` | 41 | gui/treaty_draft_panel.gui:401 |
| `#variable` | 38 | gui/battle.gui:673 |
| `#clickable` | 27 | gui/frontend/frontend_ingame_menu.gui:343 |
| `#high` | 23 | gui/achievements/jomini_achievements_types.gui:133 |
| `#b` | 18 | gui/company_panel.gui:2151 |
| `#i` | 18 | gui/custom_tooltip.gui:2077 |
| `#n` | 16 | gui/battle.gui:342 |
| `#tooltippable` | 15 | gui/custom_tooltip.gui:3426 |
| `#medium` | 15 | gui/frontend/shared/labels.gui:17 |
| `#weak` | 12 | gui/frontend/frontend_ingame_menu.gui:230 |
| `#p` | 7 | gui/battle.gui:335 |
| `#white` | 7 | gui/journal.gui:322 |
| `#tooltippable_name` | 4 | gui/battle.gui:254 |
| `#tooltip_header` | 4 | gui/frontend_ingame_loadingscreen.gui:41 |
| `#negative_value` | 4 | gui/military_formation_panel.gui:4156 |
| `#clickable;strikethrough` | 4 | gui/theme_selector_window.gui:363 |
| `#clickable;glow_color:{0.1,0.1,0.1,1}` | 3 | gui/frontend/frontend_main.gui:595 |
| `#instruction` | 3 | gui/objective_types.gui:236 |
| `#N` | 2 | gui/error_deer.gui:129 |
| `#medium;glow_color:{0.2,0.2,0.2,1}` | 2 | gui/frontend/frontend_loadingscreen.gui:184 |

### What the formats are (`gui/textformatting.gui`)

| format | is |
| --- | --- |
| `#BER` | `bold;italic` |
| `#BOL` | `bold` |
| `#D` | `debug` |
| `#DIE1` | `size:14` |
| `#DIE2` | `italic;size:12` |
| `#E` | `explanation_link` |
| `#EMP` | `emphasis` |
| `#F` | `flavor` |
| `#G` | `positive_value` |
| `#I` | `instruction` |
| `#L` | `game_link` |
| `#N` | `negative_value` |
| `#O` | `gold` |
| `#P` | `positive_value` |
| `#R` | `negative_value` |
| `#S` | `tooltip_sub_header` |
| `#T` | `tooltip_header` |
| `#TUT` | `low` |
| `#TUT_KW` | `color_white` |
| `#U` | `blue` |
| `#V` | `variable` |
| `#X` | `warning` |
| `#Y` | `zero_value` |
| `#Z` | `zero_value` |
| `#active` | `extrabold` |
| `#attacker_color` | `color:{0.85,0.30,0.25}` |
| `#b` | `bold;shadow` |
| `#black` | `color:{ 0.25, 0.24, 0.22, 0.80 }` |
| `#blue` | `shadow;color:{ 0.41, 0.67, 0.74 }` |
| `#blue_value` | `blue;bold;shadow` |
| `#bold_black` | `bold;black` |
| `#broken` | `italic;color:{1,0,0};underline` |
| `#clickable` | `darker_white;shadow` |
| `#clickable_link` | `blue` |
| `#clickable_link_hover` | `game_link;shadow;color:{ 0.41, 0.67, 0.94 }` |
| `#color_black` | `color:{ 0.1, 0.1, 0.03 }` |
| `#color_blue_gray` | `color:{0.45, 0.45, 0.5}` |
| `#color_dark_blue` | `color:{0.16, 0.26, 0.45}` |
| `#color_dark_gray` | `color:{0.4, 0.39, 0.37}` |
| `#color_goldy_yellow` | `color:{0.68, 0.56, 0.41}` |
| `#color_gray` | `color:{0.61, 0.6, 0.56}` |
| `#color_green` | `color:{0.4,0.61,0.3}` |
| `#color_light_blue` | `color:{0.51, 0.61, 0.65}` |
| `#color_red` | `color:{0.80,0.3,0.3}` |
| `#color_white` | `color:{0.87, 0.84, 0.75 }` |
| `#color_yellow` | `color:{0.82, 0.77, 0.5}` |
| `#concept` | `darker_white;shadow` |
| `#credits_entries` | `true_white;SIZE:15;glow_color:{0,0,0,1}` |
| `#credits_header` | `color:{0.8, 0.8, 0.8};SIZE:30;glow_color:{0,0,0,1};FONT:MapFont` |
| `#credits_subheader` | `color:{0.5, 0.5, 0.5};bold;SIZE:18;glow_color:{0,0,0,1}` |
| `#credits_title` | `color:{0.8, 0.8, 0.8};SIZE:70;FONT:MapFont` |
| `#cyan` | `color:{0.04, 0.74, 0.81}` |
| `#darker_white` | `color:{0.76, 0.74, 0.72}` |
| `#date` | `color:{0.65, 0.64, 0.6};glow_color:{0.1,0.1,0.1,1}` |
| `#debug` | `color:{0.8,0.2,0.7}` |
| `#default_text` | `darker_white;shadow` |
| `#defender_color` | `color:{0.45,0.55,0.65}` |
| `#difficulty_easy` | `bold;color:{0.55,0.8,0.55};glow_color:{0,0,0,1}` |
| `#difficulty_hard` | `bold;color:{1,0.61,0.61};glow_color:{0,0,0,1}` |
| `#difficulty_medium` | `bold;color:{0.8,0.73,0.5};glow_color:{0,0,0,1}` |
| `#emphasis` | `italic` |
| `#explanation_link` | `default_text` |
| `#explanation_link_light_background` | `default_text` |
| `#flavor` | `lore` |
| `#game_link` | `UNDERLINE` |
| `#glossary` | `darker_white;shadow` |
| `#gold` | `shadow;color:{ 1, 0.674, 0.454 }` |
| `#gold_value` | `gold;bold;shadow` |
| `#green` | `color:{0.39,0.67,0.33}` |
| `#grey` | `color:{0.6, 0.57, 0.55}` |
| `#h1` | `header` |
| `#header` | `white;bold;shadow` |
| `#help` | `default_text` |
| `#high` | `default_text` |
| `#highlight` | `color:{0.82, 0.77, 0.5}` |
| `#inactive` | `italic` |
| `#instruction` | `light_green;bold;italic;shadow` |
| `#light_background` | `default_text` |
| `#light_green` | `color:{0.25,0.57,0.45}` |
| `#lore` | `grey;shadow` |
| `#low` | `default_text` |
| `#maximum` | `grey;bold;shadow` |
| `#medium` | `default_text` |
| `#negative_value` | `red;bold;shadow` |
| `#outliner_header` | `white;bold;shadow` |
| `#positive_value` | `green;bold;shadow` |
| `#purple` | `color:{0.71, 0.54, 1.00}` |
| `#red` | `color:{0.88,0.34,0.34}` |
| `#regular_size` | `size:17` |
| `#same` | `` |
| `#shadow` | `glow_color:{0.0,0.0,0.0,1.0}` |
| `#title` | `grey;shadow` |
| `#todo` | `italic;color:{1,0.4,0.6}` |
| `#todo_in_tooltip` | `color:{0.5,0.5,1}` |
| `#tooltip_header` | `white;bold;shadow` |
| `#tooltip_heading` | `tooltip_header` |
| `#tooltip_sub_header` | `darker_white;shadow` |
| `#tooltip_subheading` | `tooltip_sub_header` |
| `#tooltippable` | `bold;shadow;underline` |
| `#tooltippable_concept` | `gold;shadow` |
| `#tooltippable_glossary` | `cyan;shadow` |
| `#tooltippable_name` | `yellow;shadow` |
| `#tooltippable_no_shadow` | `bold;underline` |
| `#trigger_inactive` | `low` |
| `#true_white` | `color:{ 1.0, 1.0, 1.0 }` |
| `#value` | `variable` |
| `#variable` | `white;bold;shadow` |
| `#warning` | `negative_value` |
| `#weak` | `low;italic` |
| `#white` | `color:{ 0.94, 0.95, 0.88}` |
| `#yellow` | `color:{ 1, 0.97, 0.66}` |
| `#zero_value` | `white;bold;shadow` |

## Font sizes (literal `fontsize`)

Sizes set by templates (`fontsize_large` = 20…) are counted under Templates.

| value | uses | example |
| --- | --- | --- |
| `18` | 131 | gui/debug_menues.gui:409 |
| `14` | 46 | gui/building_details_panel.gui:1136 |
| `100` | 37 | gui/texticons.gui:394 |
| `80` | 30 | gui/ingame_hud.gui:625 |
| `15` | 24 | gui/console.gui:4 |
| `11` | 24 | gui/debug_menues.gui:1555 |
| `30` | 24 | gui/shared/defaults.gui:30 |
| `22` | 23 | gui/shared/defaults.gui:20 |
| `20` | 18 | gui/frontend/frontend_loadingscreen.gui:182 |
| `13` | 17 | gui/building_details_panel.gui:4566 |
| `150` | 17 | gui/texticons.gui:1207 |
| `120` | 14 | gui/gameover_screen.gui:129 |
| `82` | 14 | gui/texticons.gui:324 |
| `250` | 14 | gui/texticons.gui:2234 |
| `84` | 13 | gui/texticons.gui:1219 |

## Fonts (literal `font`)

A textbox without `font` gets EBGaramond 17 from vanilla's `type textbox = textbox { using = regular_font }`.

| value | uses | example |
| --- | --- | --- |
| `standard_font` | 47 | gui/console.gui:3 |
| `tools_font` | 4 | gui/modifier_debugger.gui:415 |
| `PlayfairDisplay` | 2 | gui/map_markers.gui:1979 |
| `EBGaramond` | 1 | gui/shared/defaults.gui:3 |
| `OpenSans` | 1 | gui/shared/defaults.gui:9 |
| `Fancy` | 1 | gui/shared/defaults.gui:63 |

## Container spacing

| value | uses | example |
| --- | --- | --- |
| `5` | 923 | gui/achievements/jomini_achievements_window.gui:62 |
| `10` | 493 | gui/achievements/jomini_achievements_types.gui:19 |
| `2` | 298 | gui/building_browser_panel.gui:4148 |
| `20` | 87 | gui/budget_panel.gui:471 |
| `3` | 72 | gui/building_browser_panel.gui:2168 |
| `4` | 65 | gui/battle.gui:1576 |
| `7` | 47 | gui/building_browser_panel.gui:925 |
| `8` | 33 | gui/battle.gui:708 |
| `15` | 33 | gui/company_panel.gui:1444 |
| `1` | 18 | gui/battle.gui:329 |
| `6` | 11 | gui/country_formation_panel.gui:140 |
| `30` | 8 | gui/battle.gui:1282 |

## Container margins

| value | uses | example |
| --- | --- | --- |
| `{ 10 0 }` | 77 | gui/achievements/jomini_achievements_types.gui:18 |
| `{ 10 10 }` | 70 | gui/building_browser_panel.gui:189 |
| `{ 5 5 }` | 44 | gui/combat_unit_types.gui:760 |
| `{ 0 5 }` | 42 | gui/achievements/jomini_achievements_types.gui:69 |
| `{ 5 0 }` | 40 | gui/building_details_panel.gui:2654 |
| `{ 0 10 }` | 35 | gui/achievements/jomini_achievements_window.gui:61 |
| `{ 10 5 }` | 33 | gui/combat_unit_types.gui:1138 |
| `{ 15 10 }` | 15 | gui/custom_tooltip.gui:11617 |
| `{ 2 10 }` | 14 | gui/debug_menues.gui:1525 |
| `{ 2 2 }` | 13 | gui/building_browser_panel.gui:4147 |
| `{ 20 10 }` | 13 | gui/notifications/jomini_message.gui:47 |
| `{ 15 5 }` | 12 | gui/custom_tooltip.gui:2420 |

## Textures

| value | uses | example |
| --- | --- | --- |
| `gfx/interface/backgrounds/round_button_bg.dds` | 73 | gui/block_windows.gui:182 |
| `[Goods.GetTexture]` | 45 | gui/add_consumption_tax_menu.gui:35 |
| `gfx/interface/buttons/button_icons/plus.dds` | 41 | gui/building_browser_panel.gui:3799 |
| `gfx/interface/masks/fade_horizontal_center.dds` | 36 | gui/company_panel.gui:422 |
| `[MilitaryFormation.GetFlag]` | 35 | gui/battle.gui:800 |
| `[BuildingType.GetIcon]` | 34 | gui/building_browser_panel.gui:1015 |
| `gfx/interface/icons/generic_icons/battalions.dds` | 33 | gui/battle.gui:881 |
| `gfx/interface/icons/generic_icons/approval_icon.dds` | 33 | gui/console.gui:207 |
| `gfx/interface/masks/fade_vertical_center.dds` | 32 | gui/company_panel.gui:415 |
| `gfx/interface/icons/generic_icons/disapproval_icon.dds` | 32 | gui/country_panel.gui:2885 |
| `gfx/interface/masks/fade_horizontal_right.dds` | 32 | gui/eventwindow.gui:142 |
| `gfx/interface/tooltip/tooltip_title_bg.dds` | 30 | gui/custom_tooltip.gui:3896 |
| `gfx/interface/icons/generic_icons/goods_shortage.dds` | 29 | gui/building_details_panel.gui:777 |
| `gfx/interface/icons/generic_icons/warning.dds` | 29 | gui/combat_unit_types.gui:504 |
| `gfx/interface/backgrounds/default_bg_shading.dds` | 28 | gui/block_windows.gui:50 |
| `[Building.GetIcon]` | 27 | gui/build_urban_buildings_menu.gui:37 |
| `gfx/interface/backgrounds/round_frame_dec.dds` | 26 | gui/company_panel.gui:2207 |
| `gfx/interface/icons/building_icons/building_browser_filter_icons/filter_icons_all.dds` | 25 | gui/building_browser_panel.gui:473 |
| `gfx/interface/icons/generic_icons/population.dds` | 24 | gui/building_workforce_panel.gui:73 |
| `[Ideology.GetTexture]` | 24 | gui/character_panel.gui:624 |
| `gfx/interface/icons/generic_icons/flotillas.dds` | 23 | gui/battle.gui:1326 |
| `[ShipModificationType.GetIcon]` | 22 | gui/combat_unit_types.gui:1600 |
| `gfx/interface/war/war_popup_smoke_mask_01.dds` | 22 | gui/popups.gui:4335 |
| `gfx/interface/icons/generic_icons/red_cross.dds` | 21 | gui/country_formation_panel.gui:402 |
| `gfx/interface/animation/shimmer.dds` | 21 | gui/diplomatic_play_panel.gui:33 |

