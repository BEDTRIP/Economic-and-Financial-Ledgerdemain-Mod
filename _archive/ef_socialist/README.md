---
type: reference
description: "Оценки денежных законов для удалённой ванильной идеологии профсоюзов"
project: vic3
tags: [форк, архив]
---
# Денежные позиции социалистов

Из `common/ideologies/00_ef_ig_ideologies.txt` вынесен только `INJECT:ideology_socialist` с оценками
`lawgroup_monetary_system` и `lawgroup_monetary_policy`. В 1.13 идеологию получали профсоюзы при социализме
(`common/interest_groups/00_trade_unions.txt`). В 1.15.3 нет ни выдачи, ни определения.
Вызовов форка, переменных и GUI нет. Возвращать блок по исходному пути только при наличии целевой идеологии.
