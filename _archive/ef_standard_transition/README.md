---
type: reference
description: "Выбор стандарта по тегам и датам в E&F, снятый с годового шага"
project: vic3
tags: [форк, архив]
---
# Переходы по календарю E&F

Владелец рынка с ЦБ раз в год принудительно менял закон. Восстановление по исходным путям и строкам в шапках копий
относительно e5e63b69. Вернуть триггеры страны и дат в `00_ef_custom_trigger.txt`, эффект
`monetary_systeme_transition` в `01_economic_scripted_effects.txt` и блок вызова
`monetary_systeme_transition = yes` в `00_on_action_main.txt`. Своего GUI нет. Расчёт
`reference_currency_owned_by_the_country_fixe` остался для панели. Новые веса законов описаны в [[currencies]].
