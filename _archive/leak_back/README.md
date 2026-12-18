---
type: reference
description: "Возврат остатка сверки — архив механизма и вызовов"
project: vic3
tags: [форк, архив]
---
# Возврат остатка сверки

В `ld_money_model.txt` после `zz_ef_bridge_apply` внутри эффекта вызывался `zz_ef_leak_back_step = yes`.
Доли шли на вклады и в пул, компаниям через `zz_ef_co_leak_back` в `ld_company_accounts.txt`.
Окна `leak_back` и `leak_back_pop` переносились через `zz_ef_money_window_roll`.
Точные вызовы, формулы, логи и строки карточек банков и вкладов в генераторе сохранены в calls.patch.
