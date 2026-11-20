---
type: reference
description: "Папка ADR форка: файл на принятое решение, таблица по шапкам"
project: vic3
tags: [форк, решения]
---
# Решения форка

ADR форка — `ADR-NNNN — <тема>.md`, номер сквозной по проекту ([[Решение (ADR)]], [[Проект из нескольких репо (polyrepo)]]);
прежний номер (`Д.R8б.31`, `Д3.1`) — в `aliases`. Заменённые — `история/решения/`. Решения до 29.10 разложены из
реестра одной таблицей скриптом, 20.11 переведены в ADR ([[DOCS-1 — Перевод документов на метод ca31a1d|DOCS-1]]): «Контекст» — откуда строка реестра и его пометка,
«Решили» — текст строки, «Последствия» — понятие, где живёт правило; вопрос в заголовке и полный контекст — при
следующей правке решения.

```base
filters:
  and:
    - file.inFolder(this.file.folder)
    - type == "adr"
views:
  - type: table
    name: ADR
    order:
      - file.name
      - aliases
      - status
      - description
    sort:
      - property: file.name
        direction: DESC
    rowHeight: tall
    columnSize:
      file.name: 230
      note.aliases: 90
      note.status: 80
      note.description: 300
```
