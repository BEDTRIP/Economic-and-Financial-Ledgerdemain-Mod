"""Generate event-driven retooling from the effective vanilla + fork PM lists."""
import argparse
import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT.parent / "vic3_mods_out/.vanillaVIC3/common"
COMMON = ROOT / "common"
NAME = "ld_pm_retooling"
DAYS, SHARE, LOSS = 180, 0.16, 0.10
GOODS = {"wood": 130, "iron": 92, "steel": 70, "arc_welded": 70}


def records(folder, field):
    result, origins, costs = {}, {}, {}
    local = COMMON / folder
    for directory in (BASE / folder, local):
        for path in sorted(directory.glob("*.txt")):
            if path.stem == NAME or (directory != local and (local / path.name).exists()):
                continue
            body = re.sub(r'#.*', '', path.read_text(encoding="utf-8-sig"))
            tokens = re.findall(r'"[^"]*"|[{}=]|[^\s{}=]+', body)
            depth = 0
            for i, t in enumerate(tokens):
                if t == "{":
                    if not depth:
                        start = i
                    depth += 1
                elif t == "}":
                    depth -= 1
                    if depth:
                        continue
                    op, _, key = tokens[start-2].rpartition(":")
                    block = tokens[start+1:i]
                    if not op.startswith("INJECT") or key not in result:
                        result[key] = []
                        origins[key] = path.name[:2]
                    if field in block:
                        j = block.index(field) + 3
                        result[key].extend(block[j:block.index("}", j)])
                    if "required_construction" in block:
                        costs[key] = block[block.index("required_construction")+2]
            assert depth == 0, path
    return result, origins, costs


def selected(groups):
    for i, g in enumerate(groups):
        if (not i or g.startswith(("pmg_automation_", "pmg_train_automation_",
                                   "pmg_steam_automation_", "pmg_harvesting_process_"))
                or g in {"pmg_glassblowing", "pmg_equipment"}):
            yield g


buildings, source, costs = records("buildings", "production_method_groups")
groups, _, _ = records("production_method_groups", "production_methods")
B = {b: list(selected(gs)) for b, gs in sorted(buildings.items())
     if b != "building_gold_field" and (source[b] in {"01", "02", "03", "04", "09", "10"}
     or b in {"building_silver_mine", "building_power_plant", "building_port", "building_railway"})}
G = {g: groups[g] for g in sorted({g for gs in B.values() for g in gs})}

# Pin the reviewed group membership and order, including alternative recipes.
if hashlib.sha256(repr((B, G)).encode()).hexdigest() != (
        "39418dcf6d9619ec6cccfd92e698a6e34cc590cf9fe5ef19ab55f5040c8f4ed0"):
    raise ValueError("Review ranks: building or PM lists changed")
COST = {"low": 200, "medium": 400, "high": 600, "very_high": 800}
BANDS = (10, 25, 50, 100, 150, 200, 300, 400, 500, 600, 700, 800)
RANK = {"pmg_base_building_railway": "1223344", "pmg_foundries": "112234",
        "pmg_base_building_wheat_farm": "12234", "pmg_base_building_rice_farm": "12234"}
AUTO = re.compile("automation|harvesting_process|glassblowing|^pmg_equipment$")
MACHINE = re.compile("steam|mechan|electric|industrial|modern_port|irrigation|engine|derrick|"
                     "trains|saw_mills|sewing|lathe|plant$|shipbuilding|slaughterhouses")
ICON = 'texture = "gfx/interface/icons/production_method_icons/wooden_buildings.dds"'


def validate_inputs():
    methods, _, _ = records("production_methods", "unused_field")
    missing = {pm for choices in G.values() for pm in choices} - methods.keys()
    if missing:
        raise ValueError(f"Unknown production methods: {sorted(missing)}")
    values = (BASE / "script_values/building_values.txt").read_text(encoding="utf-8-sig")
    for key, amount in COST.items():
        if not re.search(rf"(?m)^construction_cost_{key}\s*=\s*{amount}\b", values):
            raise ValueError(f"Review cost band: {key}")


def ranks():
    for g, methods in G.items():
        if len(methods) == 1:
            continue
        auto = AUTO.search(g)
        yield f"ld_rt_{g} = {{\n value = -1"
        for i, method in enumerate(methods):
            rank = int(RANK[g][i]) if g in RANK else i + (not auto)
            machine = auto or MACHINE.search(method) or g in {
                "pmg_steelmaking_process", "pmg_foundries", "pmg_automobile_production",
                "pmg_firearms_manufacturing", "pmg_base_building_munition_plant",
                "pmg_explosives_building_chemical_plant", "pmg_base_building_paper_mill",
                "pmg_base_building_tooling_workshop", "pmg_fertilizer_production"}
            # Low bit records equipment, stripped before comparing generations.
            yield (f" {'else_if' if i else 'if'} = {{ limit = {{ has_active_production_method = {method} }}"
                   f" value = {2*rank + int(bool(machine))} }}")
        yield "}"


def dispatch():
    yield "ld_rt_visit = {"
    for i, (b, gs) in enumerate(B.items()):
        if not any(len(G[g]) > 1 for g in gs):
            continue
        yield f" {'else_if' if i else 'if'} = {{ limit = {{ is_building_type = {b} }}"
        yield f"  ld_rt_begin = {{ B = {b} MODE = $MODE$ }}"
        for g in gs:
            if len(G[g]) > 1:
                yield f"  ld_rt_read = {{ B = {b} G = {g} }}"
        c = COST[costs[b].removeprefix("construction_cost_")]
        yield f"  ld_rt_end = {{ B = {b} C = {c} }}\n }}"
    yield "}"


ACTIONS = """
on_monthly_pulse = { on_actions = { ld_rt_init } }
on_game_started_after_lobby = { on_actions = { ld_rt_init } }
ld_rt_init = {
 trigger = { NOT = { has_global_variable = ld_rt_v1 } }
 effect = {
  every_country = { every_scope_building = { ld_rt_visit = { MODE = 0 } } }
  set_global_variable = ld_rt_v1
 }
}
on_building_built = { on_actions = { ld_rt_new } }
ld_rt_new = {
 trigger = { has_global_variable = ld_rt_v1 level = 1 }
 effect = { ld_rt_visit = { MODE = 1 } }
}
on_building_expanded = { on_actions = { ld_rt_expand } }
ld_rt_expand = {
 trigger = { has_global_variable = ld_rt_v1 level > 1 }
 effect = { ld_rt_visit = { MODE = 2 } }
}
on_production_method_changed = { on_actions = { ld_rt_change } }
ld_rt_change = {
 trigger = { has_global_variable = ld_rt_v1 level > 0 }
 effect = { ld_rt_visit = { MODE = 3 } }
}
ld_rt_mature = { trigger = { level > 0 } effect = { ld_rt_visit = { MODE = 5 } } }
"""

EFFECTS = """
ld_rt_begin = {
 set_local_variable = { name = ld_rt_mode value = $MODE$ }
 set_local_variable = { name = ld_rt_peak value = 0 }
 set_local_variable = { name = ld_rt_machine value = 0 }
 set_local_variable = { name = ld_rt_size value = level }
 state = {
  if = {
   limit = { NOT = { has_variable = ld_rt_old_$B$ } }
   set_variable = { name = ld_rt_old_$B$ value = 0 }
  }
  set_variable = { name = ld_rt_old_$B$ value = { value = var:ld_rt_old_$B$ max = local_var:ld_rt_size } }
  if = {
   limit = { local_var:ld_rt_mode <= 1 }
   set_variable = { name = ld_rt_old_$B$ value = local_var:ld_rt_size }
   if = { limit = { has_variable = ld_rt_days_$B$ } ld_rt_clear = { B = $B$ } }
   if = { limit = { local_var:ld_rt_mode = 1 } set_variable = { name = ld_rt_old_$B$ value = 0 } }
  }
  else_if = {
   limit = { local_var:ld_rt_mode = 5 }
   change_variable = { name = ld_rt_old_$B$ add = 1 }
   set_variable = { name = ld_rt_old_$B$ value = { value = var:ld_rt_old_$B$ max = local_var:ld_rt_size } }
  }
 }
 if = {
  limit = { OR = { local_var:ld_rt_mode = 1 local_var:ld_rt_mode = 2 } }
  trigger_event = { on_action = ld_rt_mature days = 90 }
 }
}
ld_rt_read = {
 if = {
  limit = { local_var:ld_rt_mode <= 3 }
  set_local_variable = { name = ld_rt_code value = ld_rt_$G$ }
  if = {
   limit = { local_var:ld_rt_code >= 0 }
   set_local_variable = { name = ld_rt_rank value = { value = local_var:ld_rt_code divide = 2 floor = yes } }
   state = {
    if = {
     limit = { OR = { local_var:ld_rt_mode <= 1 NOT = { has_variable = ld_rt_$B$_$G$ } } }
     set_variable = { name = ld_rt_$B$_$G$ value = local_var:ld_rt_rank }
    }
    else_if = {
     limit = { game_date < 1836.3.1 var:ld_rt_$B$_$G$ < local_var:ld_rt_rank }
     set_variable = { name = ld_rt_$B$_$G$ value = local_var:ld_rt_rank }
    }
    else_if = {
     limit = { var:ld_rt_$B$_$G$ < local_var:ld_rt_rank }
     set_variable = { name = ld_rt_$B$_$G$ value = local_var:ld_rt_rank }
     if = {
      limit = { NOT = { has_variable = ld_rt_days_$B$ } var:ld_rt_old_$B$ > 0 }
      set_variable = { name = ld_rt_pending_$B$ value = flag:$G$ }
     }
     if = {
      limit = { local_var:ld_rt_rank > local_var:ld_rt_peak }
      set_local_variable = { name = ld_rt_peak value = local_var:ld_rt_rank }
     }
     if = {
      limit = { local_var:ld_rt_code > { value = local_var:ld_rt_rank multiply = 2 } }
      set_local_variable = { name = ld_rt_machine value = 1 }
     }
    }
    else_if = {
     limit = {
      has_variable = ld_rt_days_$B$ var:ld_rt_started_$B$ = 0
      var:ld_rt_pending_$B$ ?= flag:$G$ var:ld_rt_$B$_$G$ > local_var:ld_rt_rank
     }
     set_variable = { name = ld_rt_days_$B$ value = 0 }
    }
   }
  }
 }
}
ld_rt_end = {
 if = {
  limit = { state = { NOT = { has_variable = ld_rt_lock_$B$ } } local_var:ld_rt_mode < 5 }
  state = {
   if = {
    limit = { local_var:ld_rt_peak > 0 var:ld_rt_old_$B$ > 0 NOT = { has_variable = ld_rt_days_$B$ } }
    set_variable = { name = ld_rt_days_$B$ value = @term }
    set_variable = { name = ld_rt_last_$B$ value = 0 }
    set_variable = { name = ld_rt_qty_$B$ value = 0 }
    set_variable = { name = ld_rt_gen_$B$ value = local_var:ld_rt_peak }
    set_variable = { name = ld_rt_eng_$B$ value = local_var:ld_rt_machine }
    set_variable = { name = ld_rt_bill_$B$ value = { value = var:ld_rt_old_$B$ max = local_var:ld_rt_size } }
    set_variable = { name = ld_rt_started_$B$ value = 0 }
    set_local_variable = { name = ld_rt_mode value = 4 }
   }
   set_variable = ld_rt_lock_$B$
   if = {
    limit = { has_variable = ld_rt_days_$B$ }
    if = {
     limit = { local_var:ld_rt_mode = 4 }
     ld_rt_order = { B = $B$ C = $C$ }
    }
    # Restore the booked PM on AI or player changes under the same lock as the weekly tick.
    else_if = { limit = { local_var:ld_rt_mode = 3 } ld_rt_restore = { B = $B$ } }
   }
   else_if = {
    limit = { b:$B$ = { NOT = { has_active_production_method = pm_ld_rt_idle } } }
    activate_production_method = { building_type = $B$ production_method = pm_ld_rt_idle }
   }
   remove_variable = ld_rt_lock_$B$
  }
 }
}
ld_rt_order = {
 set_variable = { name = ld_rt_pm_$B$ value = 0 }
 if = {
  limit = { var:ld_rt_days_$B$ > 0 exists = owner.market }
  set_variable = { name = ld_rt_bill_$B$ value = { value = var:ld_rt_bill_$B$ max = local_var:ld_rt_size } }
  set_local_variable = { name = ld_rt_cost value = { value = $C$ multiply = var:ld_rt_bill_$B$ divide = local_var:ld_rt_size max = $C$ } }
  set_local_variable = { name = ld_rt_gen value = var:ld_rt_gen_$B$ }
  set_local_variable = { name = ld_rt_use value = var:ld_rt_eng_$B$ }
  set_local_variable = { name = ld_rt_last value = var:ld_rt_last_$B$ }
  set_local_variable = { name = ld_rt_qty value = var:ld_rt_qty_$B$ }
  owner = { ld_rt_market = yes }
  set_variable = { name = ld_rt_last_$B$ value = local_var:ld_rt_next }
  set_variable = { name = ld_rt_qty_$B$ value = local_var:ld_rt_new_qty }
  set_variable = { name = ld_rt_pm_$B$ value = local_var:ld_rt_choice }
 }
 if = {
  limit = {
   zz_ef_logs_on = yes exists = owner.market
   OR = {
    AND = { var:ld_rt_days_$B$ = @term NOT = { has_variable = ld_rt_wait_logged_$B$ } }
    var:ld_rt_days_$B$ = @week
    var:ld_rt_days_$B$ = 0
    AND = { var:ld_rt_started_$B$ = 0 var:ld_rt_pm_$B$ > 0 }
   }
  }
  if = {
   limit = { var:ld_rt_days_$B$ = @term var:ld_rt_started_$B$ = 0 var:ld_rt_pm_$B$ <= 0 }
   set_variable = ld_rt_wait_logged_$B$
  }
  owner = {
   set_variable = { name = ld_rt_log_pm value = prev.var:ld_rt_pm_$B$ }
   set_variable = { name = ld_rt_log_days value = prev.var:ld_rt_days_$B$ }
   set_variable = { name = ld_rt_log_type value = flag:$B$ }
   set_variable = { name = ld_rt_log_started value = prev.var:ld_rt_started_$B$ }
   set_variable = { name = ld_rt_log_overdue value = 0 }
   if = { limit = { prev = { var:ld_rt_days_$B$ < 0 } } set_variable = { name = ld_rt_log_overdue value = 1 } }
   ld_rt_snapshot = yes
  }
 }
 ld_rt_restore = { B = $B$ }
 if = {
  limit = { var:ld_rt_days_$B$ > 0 }
  if = {
   limit = { var:ld_rt_pm_$B$ > 0 var:ld_rt_started_$B$ = 0 }
   # Waiting for supply does not consume any of the paid term.
   set_variable = { name = ld_rt_days_$B$ value = @term }
   set_variable = { name = ld_rt_started_$B$ value = 1 }
   if = { limit = { has_variable = ld_rt_wait_logged_$B$ } remove_variable = ld_rt_wait_logged_$B$ }
   set_local_variable = { name = ld_rt_paid value = var:ld_rt_bill_$B$ }
   owner = {
    if = {
     limit = { NOT = { has_variable = retool_n } }
     set_variable = { name = retool_n value = 0 }
     set_variable = { name = retool_lvl value = 0 }
    }
    change_variable = { name = retool_n add = 1 }
    change_variable = { name = retool_lvl add = local_var:ld_rt_paid }
   }
  }
  set_variable = ld_rt_active
  if = {
   limit = { var:ld_rt_started_$B$ = 1 }
   if = {
    limit = { var:ld_rt_days_$B$ > 7 }
    change_variable = { name = ld_rt_days_$B$ subtract = 7 }
    set_variable = { name = ld_rt_wait_$B$ value = yes days = 7 }
   }
   else = {
    set_variable = { name = ld_rt_days_$B$ value = 0 }
    set_variable = { name = ld_rt_wait_$B$ value = yes days = @tail }
   }
  }
  else = {
   # Waiting for construction-goods surplus: do not decrement term for free.
   set_variable = { name = ld_rt_wait_$B$ value = yes days = 7 }
  }
 }
 else = {
  ld_rt_clear = { B = $B$ }
 }
}
ld_rt_clear = {
 if = { limit = { has_variable = ld_rt_wait_$B$ } remove_variable = ld_rt_wait_$B$ }
 remove_variable = ld_rt_days_$B$
 remove_variable = ld_rt_pending_$B$
 remove_variable = ld_rt_last_$B$
 remove_variable = ld_rt_qty_$B$
 remove_variable = ld_rt_gen_$B$
 remove_variable = ld_rt_eng_$B$
 remove_variable = ld_rt_bill_$B$
 remove_variable = ld_rt_started_$B$
 remove_variable = ld_rt_pm_$B$
}
# Daily scheduler, state scope. Keep the state marked while any order is waiting.
ld_rt_due = {
 if = {
  limit = { has_variable = ld_rt_days_$B$ }
  if = {
   limit = { has_variable = ld_rt_wait_$B$ }
   set_variable = ld_rt_active
  }
  else_if = {
   limit = { exists = b:$B$ b:$B$ = { level > 0 } }
   b:$B$ = { set_local_variable = { name = ld_rt_size value = level } }
   set_variable = ld_rt_lock_$B$
   ld_rt_order = { B = $B$ C = $C$ }
   remove_variable = ld_rt_lock_$B$
  }
  else = { ld_rt_clear = { B = $B$ } }
 }
}
"""

def switch(code, pm):
    return f""" {'else_if' if code else 'if'} = {{
  limit = {{ var:ld_rt_pm_$B$ = {code} }}
  if = {{
   limit = {{ b:$B$ = {{ NOT = {{ has_active_production_method = {pm} }} }} }}
   activate_production_method = {{ building_type = $B$ production_method = {pm} }}
  }}
 }}"""


def generate():
    methods = {"pm_ld_rt_idle": f"pm_ld_rt_idle = {{ {ICON} is_default = yes }}"}
    labels = {"pmg_ld_rt": ("Retooling", "Переоснащение"), "pm_ld_rt_idle": ("Normal operation", "Обычная работа")}
    market = ["ld_rt_market = {", " set_local_variable = { name = ld_rt_choice value = 0 }",
              " set_local_variable = { name = ld_rt_next value = 0 }",
              " set_local_variable = { name = ld_rt_new_qty value = 0 }"]
    for gen, (good, price) in reversed(list(enumerate(GOODS.items(), 1))):
        item = good + "_construction"
        market.append(f""" if = {{
  limit = {{ local_var:ld_rt_choice = 0 local_var:ld_rt_gen >= {gen} market.mg:{item}.market_goods_sell_orders > 0 }}
  set_local_variable = {{ name = ld_rt_room value = {{
   value = market.mg:{item}.market_goods_sell_orders
   subtract = market.mg:{item}.market_goods_buy_orders
   if = {{ limit = {{ local_var:ld_rt_last = {gen} }} add = local_var:ld_rt_qty }}
   max = {{ value = market.mg:{item}.market_goods_sell_orders multiply = 0.05 }}
   if = {{ limit = {{ market.owner = {{ has_variable = ld_rt_hold_{good} }} }} subtract = market.owner.var:ld_rt_hold_{good} }}
   divide = local_var:ld_rt_size
  }} }}""")
        for band in reversed(BANDS):
            weekly = band * SHARE * 10 * 7 / DAYS / (1 - LOSS)
            psc = round(weekly * .80, 3)
            market.append(f"""  if = {{
   limit = {{ local_var:ld_rt_choice = 0 local_var:ld_rt_cost >= {band} local_var:ld_rt_room >= {psc} }}""")
            for eng in (True, False):
                pm = f"pm_ld_rt_{good}_{band}" + ("_eng" if eng else "")
                tools = round(weekly * price * (.10 if eng else .20) / 40, 3)
                engines = round(weekly * price * .10 / 60, 3)
                extra = f"\n   goods_input_engines_add = {engines}" if eng else ""
                code = len(methods)
                methods[pm] = f"""{pm} = {{
 {ICON}
 building_modifiers = {{
  level_scaled = {{
   goods_input_{item}_add = {psc}
   goods_input_tools_add = {tools}{extra}
  }}
  unscaled = {{ building_throughput_add = -{LOSS} }}
 }}
}}"""
                suffix = " $" + item + f"$ · {band}" + (" + $engines$" if eng else " + $tools$")
                labels[pm] = ("Retooling" + suffix, "Переоснащение" + suffix)
                if eng:
                    market.append("   if = { limit = { local_var:ld_rt_use = 1 market.mg:engines.market_goods_sell_orders > 0 }")
                else:
                    market.append("   else = {")
                market.append(f"    set_local_variable = {{ name = ld_rt_choice value = {code} }}\n   }}")
            market.append(f"""   set_local_variable = {{ name = ld_rt_next value = {gen} }}
   set_local_variable = {{ name = ld_rt_new_qty value = {{ value = local_var:ld_rt_size multiply = {psc} multiply = {1-LOSS} }} }}
   market.owner = {{
    if = {{ limit = {{ NOT = {{ has_variable = ld_rt_hold_{good} }} }} set_variable = {{ name = ld_rt_hold_{good} value = 0 days = 1 }} }}
    change_variable = {{ name = ld_rt_hold_{good} add = {{ value = local_var:ld_rt_size multiply = {psc} }} }}
   }}
  }}""")
        market.append(" }")
    market.append("}")
    restore = ["ld_rt_restore = {", *(switch(i, p) for i, p in enumerate(methods)), "}"]
    yield "buildings", "\n".join(f"INJECT:{b} = {{ production_method_groups = {{ pmg_ld_rt }} }}" for b in B)
    yield "production_method_groups", "pmg_ld_rt = {\n " + ICON + "\n production_methods = {\n  " + "\n  ".join(methods) + "\n }\n}"
    yield "production_methods", "\n".join(methods.values())
    goods = [g + "_construction" for g in GOODS] + ["tools", "engines"]
    samples = [f"ld_rt_buy_{g} = {{ value = market.mg:{g}.market_goods_buy_orders }}" for g in goods]
    fields = "|".join(f"{g} [THIS.GetCountry.MakeScope.ScriptValue('ld_rt_buy_{g}')|3]" for g in goods)
    snapshot = """ld_rt_snapshot = {
 debug_log = "EFK|[TimeKeeper.GetCurrentDate.GetString]|[THIS.GetCountry.GetNameNoFormatting]|retool|type [THIS.GetCountry.MakeScope.Var('ld_rt_log_type').GetFlagName]|days [THIS.GetCountry.MakeScope.Var('ld_rt_log_days').GetValue|0]|pm [THIS.GetCountry.MakeScope.Var('ld_rt_log_pm').GetValue|0]|""" + fields + """|started [THIS.GetCountry.MakeScope.Var('ld_rt_log_started').GetValue|0]|overdue [THIS.GetCountry.MakeScope.Var('ld_rt_log_overdue').GetValue|0]"\n}"""
    yield "script_values", "\n".join([*ranks(), *samples])
    yield "on_actions", ACTIONS
    effects = EFFECTS.replace("@term", str(DAYS)).replace("@tail", str(DAYS % 7 or 7))
    effects = effects.replace("@week", str(DAYS - 7))
    # First pass also picks up orders saved without a scheduler marker.
    daily = """ld_rt_daily = {
 every_state = {
  limit = { OR = { has_variable = ld_rt_active NOT = { has_global_variable = ld_rt_scheduler } } }
  if = { limit = { has_variable = ld_rt_active } remove_variable = ld_rt_active }
"""
    for b, gs in B.items():
        if not any(len(G[g]) > 1 for g in gs):
            continue
        cost = COST[costs[b].removeprefix("construction_cost_")]
        daily += f"  ld_rt_due = {{ B = {b} C = {cost} }}\n"
    daily += " }\n set_global_variable = ld_rt_scheduler\n}"
    yield "scripted_effects", "\n".join([effects, daily, snapshot, *dispatch(), *market, *restore])
    for i, lang in enumerate(("english", "russian")):
        yield lang, f"l_{lang}:\n" + "\n".join(f' {k}:0 "{v[i]}"' for k, v in labels.items())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    check = parser.parse_args().check
    validate_inputs()
    drift = False
    for folder, body in generate():
        loc = folder in ("english", "russian")
        path = (ROOT / "localization" / folder / f"{NAME}_l_{folder}.yml" if loc
                else COMMON / folder / f"{NAME}.txt")
        if not loc:
            assert body.count("{") == body.count("}")
            body = "# Generated by tools/regen_ld_pm_retooling.py\n" + body.strip()
        data = (body.rstrip() + "\n").encode("utf-8-sig")
        if not path.exists() or path.read_bytes().replace(b"\r\n", b"\n") != data:
            print(path)
            drift = True
            if not check:
                tmp = path.with_suffix(".tmp")
                tmp.write_bytes(data)
                tmp.replace(path)
    return int(check and drift)


if __name__ == "__main__":
    raise SystemExit(main())
