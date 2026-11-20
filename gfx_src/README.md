---
type: code
description: "Исходники графики мода: карточка и выбранный исходник на картинку, варианты вне git; сборка — v3 gfx"
project: vic3
tags: [форк, графика]
paths: ["gfx_src"]
---
# gfx_src — исходники графики мода

Одна картинка мода — карточка `<вид>/<имя>.toml` и выбранный исходник `<вид>/<имя>.png` в полном размере ([[ADR-0297 — Исходники графики|ADR-0297]]).
Варианты, из которых выбирали, — `<имя>.variants/`, вне git. Источник стиля — ваниль ([[ADR-0294 — Источник стиля графики — ваниль Victoria 3|ADR-0294]]); значки — по одному
вместе с пользователем ([[ADR-0296 — Значки|ADR-0296]]).

```
v3 gfx new  gfx_src/goods/<имя>.toml --kind goods --target gfx/interface/icons/goods_icons/<имя>.dds --prompt "..."
v3 gfx gen  gfx_src/goods/<имя>.toml --repeat 4    # варианты Q1…Q4 (Qwen 2.1), K1…K4 (FLUX.2 klein) + лист
v3 gfx pick gfx_src/goods/<имя>.toml Q3            # выбранный → <имя>.png (с прозрачностью, если вид требует)
v3 gfx build --mod .                               # все карточки → DDS в gfx/ (как у ванили: BGRA8 с мипами)
v3 gfx check gfx/interface/icons/goods_icons/<имя>.dds
```

Виды, их размеры и доводка — `vic3_tools/vic3tools/gfx/cards.py`; разбор ванили — [[Этап R10. Интерфейс и графика|этап R10]] в узле ([[Этап R10. Интерфейс и графика]]), «Виды графики».
