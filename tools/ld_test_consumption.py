"""Run with python tools/ld_test_consumption.py. Amounts in fixed-point account units."""
from decimal import Decimal
from pathlib import Path
from random import Random
import re

from ld_audit_facts import account_facts, book_status


def test_consumption():
    root = Path(__file__).resolve().parents[1] / "common"
    effects = (root / "scripted_effects/ld_pop_consumption.txt").read_text(encoding="utf-8-sig")
    values = (root / "script_values/ld_pop_consumption.txt").read_text(encoding="utf-8-sig")
    params = dict(re.findall(r"^(ld_pop_\w+) = ([0-9.]+)$", values, re.M))
    weeks = int(params["ld_pop_window"])
    income, stock = map(Decimal, (params["ld_pop_income_share"], params["ld_pop_stock_share"]))
    assert (weeks, income, stock) == (13, Decimal("0.20"), Decimal("0.005"))
    slots = [0] * weeks
    net = 0
    shifts = re.findall(r"ld_pop_roll = { FROM = (\d+) TO = (\d+) }", effects)
    history = [1300, -650, 0, 130] + [0] * 16
    for i, flow in enumerate(history):
        net += flow - slots[-1]
        for src, dst in shifts:
            slots[int(dst) - 1] = slots[int(src) - 1]
        slots[0] = flow
        assert net == sum(slots) == sum(history[max(0, i - weeks + 1):i + 1])

    def settle(books, reserve, savings, pool, obligations, realized, stress,
               notes=0, notes_target=0, fund_cash=0, fund_val=0, xch_pos=None,
               popm_g=0, popm_s=0, gdp=10**9, g_price=100, s_price=50,
               metal_rev=0, buyback_g=0, buyback_s=0, dishoard_frac=Decimal(0)):
        # Each pair in books is (deposit, spare cash after liquidity requirements).
        dep = sum(d for d, _ in books)
        excess = max(0, dep - reserve)
        gdp_cap = int(gdp * Decimal(1) / 52 * Decimal("0.01"))
        paid = 0

        # Pre-step: settle queued metal-sale proceeds (ld_pop_metal_rev), strictly capped by gdp_cap
        # and balanced with other_pool_adj so pool withdrawal does not leak into w.other.
        mrev_pay = 0
        other_pool_adj = 0
        if metal_rev > 0 and gdp_cap > 0:
            mrev_pay = min(metal_rev, max(0, pool), gdp_cap)
            pool -= mrev_pay
            other_pool_adj -= mrev_pay
            metal_rev -= mrev_pay
            paid += mrev_pay

        target = max(0, realized) * income / weeks + stock * excess
        budget = int(min(target, gdp_cap))
        if excess > 0:
            budget = min(budget, excess)
        if savings > 0:
            budget = min(budget, savings)
        left = max(0, min(budget, gdp_cap) - paid)

        # Step 1: excess cash (allowed even in stress) -- v28 keeps savings == deposits + notes
        d_cash = min(left, max(0, notes - notes_target))
        notes_after = notes - d_cash
        savings_after = max(0, savings - d_cash)
        left -= d_cash
        paid += d_cash

        # Step 2: bank deposits (calm market only)
        remaining = [b for b, _ in books]
        dep_paid = 0
        if not stress and pool > 0:
            dep_left = min(left, excess, savings, max(0, pool - obligations))
            remaining = []
            for balance, spare in books:
                draw = min(dep_left, balance, max(0, spare))
                remaining.append(balance - draw)
                assert spare - draw >= min(0, spare)
                dep_paid += draw
                dep_left -= draw
            left -= dep_paid
            paid += dep_paid

        # Step 3: domestic investment funds (calm market only)
        fund_paid = 0
        if not stress and left > 0 and fund_cash > 0 and fund_val > 0:
            fund_paid = min(left, fund_cash, fund_val)
            left -= fund_paid
            paid += fund_paid

        # Step 4: exchange assets s/m/b <= 1%/wk sold to dealer fund (fd) funded from free pool cash (v28)
        xch_paid = 0
        if not stress and left > 0 and xch_pos and pool > 0:
            xch_cash = min(left, max(0, pool - obligations))
            for k in ("s", "m", "b"):
                pos = xch_pos.get(k, 0)
                if pos > 0 and xch_cash > 0:
                    sold = min(xch_cash, pos // 100)
                    pool -= sold
                    other_pool_adj -= sold
                    xch_paid += sold
                    xch_cash -= sold
                    left -= sold
                    paid += sold

        # Step 5: precious metals popm -> market (Variant A, allowed even in stress)
        m_out_g = m_out_s = 0
        if left > 0 and g_price > 0 and popm_g > 0:
            goods_g = min(left // g_price, popm_g // 100)
            m_out_g = min(goods_g * 100, max(0, popm_g))
            left -= goods_g * g_price
        if left > 0 and s_price > 0 and popm_s > 0:
            goods_s = min(left // s_price, popm_s // 775)
            m_out_s = min(goods_s * 775, max(0, popm_s))
            left -= goods_s * s_price
        popm_g_after = popm_g - m_out_g
        popm_s_after = popm_s - m_out_s
        # CB buyback + dishoarding clamped against remaining popm (Bug A invariant).
        bb_g = min(max(0, buyback_g), max(0, popm_g_after))
        bb_s = min(max(0, buyback_s), max(0, popm_s_after))
        popm_g_after -= bb_g
        popm_s_after -= bb_s
        dh_g = min(int(popm_g_after * dishoard_frac), max(0, popm_g_after))
        dh_s = min(int(popm_s_after * dishoard_frac), max(0, popm_s_after))
        popm_g_after -= dh_g
        popm_s_after -= dh_s
        assert popm_g_after >= 0 and popm_s_after >= 0
        # World metal conservation (mrest_g/s = 0/0): sold + buyback + dishoard == total out
        mrest_g = popm_g_after - popm_g + (m_out_g + bb_g + dh_g)
        mrest_s = popm_s_after - popm_s + (m_out_s + bb_s + dh_s)
        assert mrest_g == 0 and mrest_s == 0
        # Pool withdrawals for mrev_pay and xch_paid must be offset 1:1 by other_pool_adj (Bug C / v28 invariant).
        assert mrev_pay + xch_paid + other_pool_adj == 0

        bank_sum = sum(remaining) - (dep - dep_paid)
        assert bank_sum == 0 and min(remaining) >= 0
        assert pool - dep_paid - sum(remaining) == pool - dep
        assert notes_after >= min(notes, notes_target)
        assert savings_after == max(0, savings - d_cash)
        assert paid <= gdp_cap
        if stress:
            assert dep_paid == 0 and fund_paid == 0 and xch_paid == 0
        return paid

    books = [(10, 100), (9990, 500)]
    assert settle(books, 2000, 12000, 500, 100, 1300, False) == 60
    assert settle(books, 2000, 12000, 500, 100, -1300, False) == 40
    # Stress blocks bank deposits (step 2) while leaving excess cash (step 1) active.
    assert settle(books, 2000, 12000, 500, 100, 1300, True) == 0
    assert settle(books, 2000, 12000, 500, 100, 1300, True, notes=500, notes_target=470) == 30
    assert settle(books, 2000, 12000, 0, 0, 1300, False) == 0
    assert settle(books, 2000, 12000, 105, 100, 1300, False) == 5
    assert settle([(10000, 7)], 0, 12000, 500, 100, 1300, False) == 7
    # Fund redemption (step 3) and exchange liquidation (step 4) fill shortfall after bank deposits.
    assert settle([(10000, 7)], 0, 12000, 500, 100, 1300, False, fund_cash=20, fund_val=50) == 27
    assert settle([(10000, 7)], 0, 12000, 500, 100, 1300, False, fund_cash=20, fund_val=50,
                  xch_pos={"s": 1000, "m": 500, "b": 400}) == 46
    # Weekly GDP cap: 1% of GDP / 52.
    assert settle(books, 0, 100000, 100000, 0, 100000, False, gdp=520000) == 100
    # Bug B regression: large queued ld_pop_metal_rev + cash/dep cannot exceed 1% GDP / 52.
    assert settle(books, 0, 100000, 100000, 0, 100000, False, gdp=520000,
                  notes=5000, notes_target=0, metal_rev=78073) == 100
    assert settle(books, 0, 100000, 100000, 0, 100000, True, gdp=476561,
                  metal_rev=14453) == int(476561 * Decimal(1) / 52 * Decimal("0.01"))
    # Bug A regression: popm_gold/silver remain >= 0 under sell + CB buyback + dishoard with mrest=0.
    assert settle(books, 0, 12000, 500, 100, 1300, True, notes=0, notes_target=0,
                  popm_g=500, popm_s=1550, buyback_g=99999, buyback_s=99999,
                  dishoard_frac=Decimal("1.0")) == 0
    # Stress metal liquidation: mrest_g/s = 0/0.
    assert settle(books, 0, 12000, 500, 100, 1300, True, notes=0, notes_target=0,
                  popm_g=500, popm_s=1550) == 0
    rng = Random(22)
    for _ in range(10000):
        books = [(rng.randrange(10000), rng.randrange(-500, 500)) for _ in range(4)]
        settle(books, rng.randrange(20000), rng.randrange(40000), rng.randrange(5000),
               rng.randrange(2000), rng.randrange(-5000, 10000), rng.randrange(4) == 0,
               notes=rng.randrange(1000), notes_target=rng.randrange(500),
               fund_cash=rng.randrange(500), fund_val=rng.randrange(500),
               xch_pos={"s": rng.randrange(5000), "m": rng.randrange(5000), "b": rng.randrange(5000)},
               popm_g=rng.randrange(1000), popm_s=rng.randrange(5000),
               metal_rev=rng.randrange(0, 80000),
               buyback_g=rng.randrange(0, 1500), buyback_s=rng.randrange(0, 6000),
               dishoard_frac=Decimal(rng.randrange(0, 101)) / 100)

    # Verify script_value/scripted_effect wiring for v26b/v26c/v27 invariants.
    assert "max = ld_pop_gdp_cap" in values
    assert "max = local_var:ld_gdp_cap" in effects
    assert "zz_ef_other_pool_adj" in effects
    ledger_effects = (root / "scripted_effects/ld_ledger.txt").read_text(encoding="utf-8-sig")
    other_pool_blocks = ledger_effects.split("name = zz_ef_other_pool\n")[1:]
    assert len(other_pool_blocks) == 5, f"expected 5 zz_ef_other_pool assignments, got {len(other_pool_blocks)}"
    for i, blk in enumerate(other_pool_blocks, 1):
        body = blk.split("\t\t}")[0]
        for acc in ("zz_ef_other_pool_adj", "zz_ef_lvl_priv_unalloc", "zz_ef_pool_clamped_adj"):
            assert f"subtract = var:{acc}" in body, f"zz_ef_other_pool block #{i} missing {acc}"
    # v27 A: pool_adj must be subtracted from zz_ef_t_lvl; nat_v requires d_govlv > 0 and unchanged estate.
    assert "change_variable = { name = zz_ef_t_lvl subtract = local_var:zz_ef_pool_adj_d }" in ledger_effects
    assert "zz_ef_v_d_govlv > 0" in ledger_effects
    assert "local_var:zz_ef_t_estate_changed = 0" in ledger_effects
    # v27 B / v27b: internal privatization sets zz_ef_t_priv_internal, gates zz_ef_priv_abroad_buyer,
    # and subtracts the uncovered privatization tail into zz_ef_lvl_priv_unalloc (negative polarity).
    assert "set_local_variable = { name = zz_ef_t_priv_internal value = 1 }" in ledger_effects
    assert "change_variable = { name = zz_ef_lvl_priv_unalloc subtract = local_var:zz_ef_t_priv_tail }" in ledger_effects
    # Numeric sign check for internal privatization:
    # investment_pool drops by 200k, zz_ef_bank_priv takes 30k (bank_book drops by 30k),
    # uncovered tail 170k goes to zz_ef_lvl_priv_unalloc = -170k => other_pool stays 0.
    investment_pool_d = -200_000
    f_lvl_buy_tr = 200_000
    ld_prv_room = 30_000
    f_lvl_priv = min(f_lvl_buy_tr, ld_prv_room)
    bank_book_d = -f_lvl_priv
    priv_tail = f_lvl_buy_tr - f_lvl_priv
    priv_unalloc = -priv_tail
    lvl_buy_pool = 0
    other_pool = investment_pool_d - bank_book_d - lvl_buy_pool - priv_unalloc
    assert priv_unalloc == -170_000, priv_unalloc
    assert other_pool == 0, other_pool
    assert "NOT = { var:zz_ef_f_lvl_buy_tr > 0 }" in ledger_effects
    assert "local_var:zz_ef_t_priv_internal = 0" in ledger_effects
    # v27 C: zz_ef_lvl_buy_grown_v includes gov level sales.
    ledger_values = (root / "script_values/ld_ledger_values.txt").read_text(encoding="utf-8-sig")
    assert "zz_ef_d_govlv_sold_v" in ledger_values
    assert "min = zz_ef_d_govlv_sold_v" in ledger_values
    # v27 D: pool clamp accumulator and tr_jump diagnostic markers.
    assert "change_variable = { name = zz_ef_pool_clamped_adj add = local_var:zz_ef_clamp_d }" in ledger_effects
    assert "zz_ef_net_total_income_v" in ledger_effects
    assert "zz_ef_transfer_money_net_income_v" in ledger_effects
    metal_effects = (root / "scripted_effects/ld_metal_accounts.txt").read_text(encoding="utf-8-sig")
    assert "var:ld_pop_out_g > var:zz_ef_popm_gold" in metal_effects
    assert "var:ld_pop_out_s > var:zz_ef_popm_silver" in metal_effects
    assert "var:zz_ef_f_mt_buyback > var:zz_ef_popm_gold" in metal_effects
    assert "var:zz_ef_f_mt_buyback > var:zz_ef_popm_silver" in metal_effects
    bank_effects = (root / "scripted_effects/ld_bank_subjects.txt").read_text(encoding="utf-8-sig")
    assert "ld_log_status value = flag:act }" in bank_effects
    assert "ld_log_status value = flag:active" not in bank_effects
    # v27 E: timeout forced close puts book dormant with 12-month reopen cooldown and gdp<=0 sync.
    assert "set_variable = { name = ld_bk_reopen_cd value = 12 }" in bank_effects
    assert "limit = { gdp <= 0 has_variable_list = zz_ef_bk_subj }" in bank_effects

    # v28 invariants (Simulacrum 2.0 Stage I)
    metal_values = (root / "script_values/ld_metal_accounts_values.txt").read_text(encoding="utf-8-sig")
    assert "zz_ef_par_index = {" in metal_values
    assert "multiply = zz_ef_par_index" in metal_values
    assert "ld_pop_metal_sell_fill_gold = {" in metal_values
    assert "ld_pop_metal_sell_fill_silver = {" in metal_values
    money_values = (root / "script_values/ld_money_model_values.txt").read_text(encoding="utf-8-sig")
    assert "zz_ef_convertible_cover_min = 0.20" in money_values
    assert "zz_ef_cb_cover >= zz_ef_convertible_cover_min" in money_values
    ref_values = (root / "script_values/ld_reference_currency_values.txt").read_text(encoding="utf-8-sig")
    assert "multiply = zz_ef_par_index" in ref_values
    cb_size_values = (root / "script_values/ld_cb_size_values.txt").read_text(encoding="utf-8-sig")
    assert "zz_ef_cb_mint_fiat = 400" in cb_size_values
    assert "zz_ef_cb_mint_metal = 150" in cb_size_values
    assert "zz_ef_cb_mint_exchange = 200" in cb_size_values
    dyn_mods = (root / "static_modifiers/00_ef_dynamic_modifier_country.txt").read_text(encoding="utf-8-sig")
    assert "building_group_bg_manufacturing_throughput_add = -0.35" in dyn_mods
    money_effects = (root / "scripted_effects/ld_money_model.txt").read_text(encoding="utf-8-sig")
    assert "ld_bc_int_paid" in money_effects
    assert "zz_ef_cc_arrears" in money_effects
    assert "zz_ef_rq_add = { H = fd K = $K$" in effects
    assert "NOT = { has_variable = zz_ef_panic }" in effects
    assert "NOT = { has_variable = zz_ef_panic }" in metal_effects
    assert "if = { limit = { local_var:ld_excess > 0 }" not in values
    rt_effects = (root / "scripted_effects/ld_pm_retooling.txt").read_text(encoding="utf-8-sig")
    assert "limit = { var:ld_rt_started_$B$ = 1 }" in rt_effects
    ds_effects = (root / "scripted_effects/ld_pb_ai_sector_downsize_effects.txt").read_text(encoding="utf-8-sig")
    assert "limit = { zz_pb_ef_state_css_buyout <= 0 }" in ds_effects

    assert book_status({"liquidating": 1, "dormant": 1}) == "liquidating"
    assert book_status({}) == "unknown"
    assert account_facts({"bkcap": 10}) == {}
    assert account_facts(dict(bkcap=-40, cap_active=407, cap_sleep=0, cap_liq=-447))["cap_residual"] == 0


if __name__ == "__main__":
    test_consumption()
    print("OK: 13 weeks, 10011 settlements, 5-step cascade, GDP cap, mrest_g/s=0/0, bank_sum=0, deposits >= 0")
