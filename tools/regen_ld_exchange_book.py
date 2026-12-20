#!/usr/bin/env python3
"""Агрегатный O(1) стакан биржи форка «E&F: Ledgerdemain» (ADR-0345, 4Б, FORK-22):
повторяющаяся часть — агрегатные карты спроса/предложения, их читатели и O(1) сведение актива без 11 ценовых шагов.

    python3 tools/regen_ld_exchange_book.py [--check]

Пишет `common/scripted_effects/ld_exchange_book.txt` форка целиком (рукописных записей в нём нет). Логика заявок,
расчёта сделок и логов — рукописная, `common/scripted_effects/ld_exchange_trade.txt`.

На стране биржи хранятся всего 2 агрегатные карты на вид актива (ключ — должник: страна, у акций — компания):
- `zz_ef_xs_<вид>` — суммарный объём предложения (`ask`) за неделю;
- `zz_ef_xb_<вид>` — суммарный объём спроса (`bid`) за неделю;
- итог сведения (`zz_ef_xr_<вид>_*`):
  - `_px` — клиринговый коэффициент цены к справедливой (`1 + 0.03 * (bid - ask) / (bid + ask)`, в `[0.97, 1.03]`);
  - `_c`  — виртуальный шаг `1..9` (`5` = справедливая, `0` = нет аукциона) для окна игрока и лога `EFD|asset`;
  - `_ps` / `_pb` — пропорциональная доля исполнения продавцов / покупателей в аукционе (`min(ask, bid) / side`);
  - `_fs` / `_fb` — доля неисполненного остатка, которую выкупил / продал дилер биржи;
  - `_is` / `_ib` — доля остатка после дилера, которую принял / продал ЦБ-эмитент в золотых/серебряных точках (ADR-0121);
  - `_ls` / `_lb` / `_lc` — остаток для межбиржевого клиринга;
  - `_xs` / `_xb` — доля остатка, сведённая с другими биржами;
  - `_xl` — её часть со связанными биржами без второй комиссии (ADR-0266);
  - `_xf` — доля остатка, выкупленная дилером другой биржи (ADR-0123).
Заявки держателя (на его стране): `zz_ef_xa_<держатель>_<вид>` — объём, `zz_ef_xp_<держатель>_<вид>` — сторона
(1 — продажа, 2 — дистресс-продажа, 11 — покупка).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ld_gen  # noqa: E402

OUT = "common/scripted_effects/ld_exchange_book.txt"
KINDS = ("m", "b", "s", "e1", "e2", "e3", "e4")
# (holder, kind) pairs that post orders: the maps of the register of claims (ld_claims.txt);
# pp+b added in ADR-0345 (4B) for secondary bond market (consols/rentes);
# s -- companies' shares (co -- IPO offer, ob -- banks' domestic gov loan offer);
# e1..e4 -- 4 universal SME sector indices (ADR-0346: mining/extraction, agri, mfg, infra).
ORDERS = (
    ("cb", "m"), ("bk", "m"), ("pp", "m"),
    ("tr", "b"), ("bk", "b"), ("pp", "b"), ("ob", "b"),
    ("pp", "s"), ("bk", "s"), ("co", "s"),
    ("pp", "e1"), ("bk", "e1"),
    ("pp", "e2"), ("bk", "e2"),
    ("pp", "e3"), ("bk", "e3"),
    ("pp", "e4"), ("bk", "e4"),
)
RESULTS = ("px", "c", "ps", "pb", "fs", "fb", "is", "ib", "ls", "lb", "lc", "xs", "xb", "xl", "xf", "xpx")
# results no code writes: company shares trade on own exchange only (no cross), other exchange's dealer buys cheap money only
UNSET = {
    "zz_ef_xr_s_xs", "zz_ef_xr_s_xb", "zz_ef_xr_s_xl", "zz_ef_xr_s_xf", "zz_ef_xr_s_xpx",
    "zz_ef_xr_b_xf",
    "zz_ef_xr_e1_xf", "zz_ef_xr_e2_xf", "zz_ef_xr_e3_xf", "zz_ef_xr_e4_xf",
}


def reader(name):
    if name in UNSET:
        return f"{name}_read = {{ set_variable = {{ name = zz_ef_rq_h value = 0 }} }}\n"
    return (f"{name}_read = {{\n"
            f"\tset_variable = {{ name = zz_ef_rq_h value = 0 }}\n"
            f"\tif = {{\n"
            f"\t\tlimit = {{ is_key_in_variable_map = {{ name = {name} target = scope:zz_ef_rq_key }} }}\n"
            f"\t\tset_variable = {{ name = zz_ef_rq_h value = \"variable_map({name}|scope:zz_ef_rq_key)\" }}\n"
            f"\t}}\n"
            f"}}\n")


def maps():
    out = []
    for k in KINDS:
        out += [f"zz_ef_xs_{k}", f"zz_ef_xb_{k}"]
        out += [f"zz_ef_xr_{k}_{r}" for r in RESULTS]
    for h, k in ORDERS:
        out += [f"zz_ef_xa_{h}_{k}", f"zz_ef_xp_{h}_{k}"]
    return out


def book_add(k, side):
    """Exchange scope, key scope:zz_ef_rq_key: O(1) add var:zz_ef_xm_v to aggregate ask/bid map."""
    m = "zz_ef_xs" if side == "s" else "zz_ef_xb"
    return f"zz_ef_xch_book_add_{k}_{side} = {{\n\tzz_ef_xmap_add = {{ MAP = {m}_{k} }}\n}}\n"


def clear_asset(k):
    """Exchange scope, scope:zz_ef_rq_key = the debtor: O(1) aggregate clearing of (k, debtor)."""
    L = [
        f"zz_ef_xch_clear_asset_{k} = {{",
        f"\tzz_ef_xs_{k}_read = yes",
        "\tset_variable = { name = zz_ef_t_ask value = var:zz_ef_rq_h }",
        f"\tzz_ef_xb_{k}_read = yes",
        "\tset_variable = { name = zz_ef_t_bid value = var:zz_ef_rq_h }",
        "\tif = {",
        "\t\tlimit = {",
        "\t\t\tOR = {",
        "\t\t\t\tvar:zz_ef_t_ask > 0",
        "\t\t\t\tvar:zz_ef_t_bid > 0",
        "\t\t\t}",
        "\t\t}",
        "\t\t# O(1) matched volume: min(ask, bid) -- in Vic3 script 'max' is upper bound (min(a, b))",
        "\t\tset_variable = { name = zz_ef_t_m value = { value = var:zz_ef_t_ask max = var:zz_ef_t_bid min = 0 } }",
        "\t\tset_variable = { name = zz_ef_t_sum value = { value = var:zz_ef_t_ask add = var:zz_ef_t_bid min = 0.001 } }",
        "\t\tset_variable = { name = zz_ef_t_imb value = { value = var:zz_ef_t_bid subtract = var:zz_ef_t_ask divide = var:zz_ef_t_sum min = -1 max = 1 } }",
        "\t\tset_variable = { name = zz_ef_t_px value = { value = var:zz_ef_t_imb multiply = zz_ef_xch_px_impact add = 1 min = zz_ef_xch_px_lo max = zz_ef_xch_px_hi } }",
        "\t\tset_variable = { name = zz_ef_t_c value = 0 }",
        "\t\tset_variable = { name = zz_ef_t_ps value = 0 }",
        "\t\tset_variable = { name = zz_ef_t_pb value = 0 }",
        "\t\tif = {",
        "\t\t\tlimit = { var:zz_ef_t_m > 0 }",
        "\t\t\tset_variable = { name = zz_ef_t_c value = { value = var:zz_ef_t_px subtract = 1 divide = zz_ef_xq_w add = zz_ef_xq_mid round = yes min = 1 max = zz_ef_xq_top } }",
        "\t\t\tif = { limit = { var:zz_ef_t_ask > 0 } set_variable = { name = zz_ef_t_ps value = { value = var:zz_ef_t_m divide = var:zz_ef_t_ask min = 0 max = 1 } } }",
        "\t\t\tif = { limit = { var:zz_ef_t_bid > 0 } set_variable = { name = zz_ef_t_pb value = { value = var:zz_ef_t_m divide = var:zz_ef_t_bid min = 0 max = 1 } } }",
        "\t\t}",
        "\t\t# Unfilled rests after the auction go to dealer, CB points (m), and cross-exchange clearing",
        "\t\tset_variable = { name = zz_ef_t_rs value = { value = var:zz_ef_t_ask subtract = var:zz_ef_t_m min = 0 } }",
        "\t\tset_variable = { name = zz_ef_t_rb value = { value = var:zz_ef_t_bid subtract = var:zz_ef_t_m min = 0 } }",
        f"\t\tzz_ef_xch_fund_rest = {{ K = {k} }}",
        f"\t\tzz_ef_xch_points_set = {{ K = {k} }}",
        "\t\tset_variable = { name = zz_ef_t_r2s value = var:zz_ef_t_rs }",
        "\t\tset_variable = { name = zz_ef_t_r2b value = var:zz_ef_t_rb }",
        "\t\tset_variable = { name = zz_ef_t_r3s value = var:zz_ef_t_rs }",
        "\t\tset_variable = { name = zz_ef_t_r3b value = var:zz_ef_t_rb }",
        f"\t\tzz_ef_xch_issuer_rest = {{ K = {k} }}",
        f"\t\tzz_ef_xch_left_set = {{ K = {k} }}",
        f"\t\tzz_ef_xch_results_set = {{ K = {k} }}",
        "\t\tremove_variable = zz_ef_t_sum",
        "\t\tremove_variable = zz_ef_t_imb",
        "\t}",
        "\tremove_variable = zz_ef_t_ask",
        "\tremove_variable = zz_ef_t_bid",
        "}",
    ]
    return "\n".join(L) + "\n"


def clear_maps():
    """Exchange scope: the book and the results emptied (zz_ef_xch_clear_exchange); holder scope: its orders."""
    L = ["zz_ef_xch_book_empty = {"]
    for k in KINDS:
        L.append(f"\tclear_variable_map = zz_ef_xs_{k}")
        L.append(f"\tclear_variable_map = zz_ef_xb_{k}")
    L.append("}")
    L.append("zz_ef_xch_results_empty = {")
    for k in KINDS:
        for r in RESULTS:
            if f"zz_ef_xr_{k}_{r}" not in UNSET:
                L.append(f"\tclear_variable_map = zz_ef_xr_{k}_{r}")
    L.append("}")
    L.append("zz_ef_xch_orders_empty = {")
    for h, k in ORDERS:
        L.append(f"\tclear_variable_map = zz_ef_xa_{h}_{k}")
        L.append(f"\tclear_variable_map = zz_ef_xp_{h}_{k}")
    L.append("}")
    return "\n".join(L) + "\n"


def text():
    head = ("# GENERATED by tools/regen_ld_exchange_book.py -- do not edit by hand.\n"
            "# O(1) aggregate exchange book (ADR-0345, 4B, FORK-22): 2 maps per asset kind (ask/bid) on the\n"
            "# exchange country keyed by the debtor; O(1) clearing with proportional fills and continuous price.\n"
            "# Order logic, settlement and logs -- scripted_effects/ld_exchange_trade.txt.\n\n"
            "# The readers, one per map: the scope's holding of scope:zz_ef_rq_key into var:zz_ef_rq_h (0 if none); the map's\n"
            "# name written out -- a parameter inside the quoted «variable_map(…|…)» is mangled by the engine.\n")
    parts = [head] + [reader(m) for m in maps()]
    parts.append("\n# Exchange scope, key scope:zz_ef_rq_key: O(1) add var:zz_ef_xm_v to ask/bid map.\n")
    for k in KINDS:
        for side in ("s", "b"):
            parts.append(book_add(k, side))
    parts.append("\n")
    for k in KINDS:
        parts.append(clear_asset(k))
    parts.append("\n")
    parts.append(clear_maps())
    return "".join(parts)


_changed = []


def _put(rel, t):
    from vic3tools.legacy import ld_pdx
    dst = os.path.join(ld_gen.FORK, rel)
    old, bom, eol = ld_pdx.read(dst) if os.path.exists(dst) else (None, True, "\n")
    if old is not None and old.replace("\r\n", "\n").lstrip("\ufeff") == t:
        return
    _changed.append(rel)
    print(f"  {'differs' if ld_gen.CHECK else 'written'}: {rel}")
    if not ld_gen.CHECK:
        ld_pdx.write(dst, t, bom=True if old is None else bom, eol=eol)


def main():
    t = text()
    assert t.count("{") == t.count("}")
    _put(OUT, t)
    print(f"regen_ld_exchange_book: {'расходится' if _changed else 'совпало'}")
    if ld_gen.CHECK and _changed:
        sys.exit(1)


if __name__ == "__main__":
    main()
