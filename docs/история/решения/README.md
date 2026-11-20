---
type: reference
description: "Заменённые и отменённые ADR форка — номера и ссылки те же"
project: vic3
tags: [форк, решения]
---
# Заменённые решения форка

ADR, заменённый другим целиком (`superseded`, `superseded_by`) или отменённый (`deprecated`); читать по ссылке.

```base
filters:
  and:
    - file.inFolder(this.file.folder)
    - type == "adr"
views:
  - type: table
    name: Заменённые
    order:
      - file.name
      - status
      - superseded_by
      - description
    sort:
      - property: file.name
        direction: DESC
    rowHeight: tall
    columnSize:
      file.name: 220
      note.status: 90
      note.superseded_by: 190
      note.description: 200
```
