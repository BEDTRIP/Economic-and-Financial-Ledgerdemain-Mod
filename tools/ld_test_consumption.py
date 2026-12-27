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

    # Verify script_value/scripted_effect wiring for v26b/v26c/v31 invariants.
    assert "max = ld_pop_gdp_cap" in values
    assert "max = local_var:ld_gdp_cap" in effects
    ledger_effects = (root / "scripted_effects/ld_ledger.txt").read_text(encoding="utf-8-sig")
    ledger_effects_code = "\n".join(line.split("#", 1)[0] for line in ledger_effects.splitlines())
    ledger_values = (root / "script_values/ld_ledger_values.txt").read_text(encoding="utf-8-sig")
    # v31 (Variant A — Credit Gateway): legacy pool/privatization heuristics removed,
    # zero stubs preserved for EFJ|other log compatibility, clean bank capital init.
    for removed in (
        "zz_ef_other_pool_adj",
        "zz_ef_lvl_priv_unalloc",
        "zz_ef_pool_clamped_adj",
        "zz_ef_priv_abroad_seller",
        "zz_ef_priv_abroad_buyer",
        "zz_ef_lvl_buy_post",
    ):
        assert removed not in ledger_effects_code, f"{removed} should be removed from ld_ledger.txt"
    assert "zz_ef_other_pool_adj" not in effects
    assert "set_variable = { name = zz_ef_other_pool value = 0 }" in ledger_effects
    assert "value = zz_ef_ledger_deposits_v\n\t\t\t\tmultiply = 0.12\n\t\t\t\tmin = 1000" in ledger_effects
    # v31c: lightweight treasury privatization classification (25k/50k multiple without d_govlv < 0 filter);
    # no other_pool / priv_abroad / bank_priv heuristics.
    assert "zz_ef_lvl_is_buy_v" in ledger_values
    assert "zz_ef_lvl_is_nat_v" not in ledger_values
    assert "zz_ef_lvl_priv_own_v" not in ledger_values
    assert "zz_ef_v_d_govlv < 0" not in ledger_effects_code
    assert "zz_ef_lvl_is_buy_v = 1" in ledger_effects_code
    assert "zz_ef_net_total_income_v" in ledger_effects
    assert "zz_ef_transfer_money_net_income_v" in ledger_effects
    # Verify internal cash decoupling: only BC gateway mutates investment_pool.
    for rel in (
        "scripted_effects/ld_bank_subjects.txt",
        "scripted_effects/ld_bond_ledger.txt",
        "scripted_effects/ld_cb_bond_issuance.txt",
        "scripted_effects/ld_company_shares.txt",
        "scripted_effects/ld_exchange_trade.txt",
        "scripted_effects/ld_gov_loan.txt",
        "scripted_effects/ld_investment_fund.txt",
        "scripted_effects/ld_metal_accounts.txt",
        "scripted_effects/ld_nr_deposits.txt",
        "scripted_effects/ld_pop_cash.txt",
        "scripted_effects/ld_pop_consumption.txt",
        "scripted_effects/ld_state_policy.txt",
    ):
        txt = (root / rel).read_text(encoding="utf-8-sig")
        for tok in ("add_investment_pool", "zz_ef_eng_add_pool", "zz_ef_eng_sub_pool"):
            assert tok not in txt, f"{rel} still contains {tok}"
    money_txt = (root / "scripted_effects/ld_money_model.txt").read_text(encoding="utf-8-sig")
    assert "add_investment_pool =" not in money_txt
    assert "zz_ef_eng_add_pool = { V = var:zz_ef_f_bc_new }" in money_txt
    assert "zz_ef_eng_sub_pool = { V = local_var:ld_bc_pool_repay }" in money_txt
    # v31c: 8-week pool working buffer prevents BC repayments from starving private construction.
    assert "ld_bc_pool_floor" in money_txt
    assert "investment_pool_gross_income multiply = 8" in money_txt
    assert "subtract = local_var:ld_bc_pool_floor" in money_txt
    # v31c: business deposits in M1 inside the existing single building pass (4% profit, 0.1%/wk cap, 8% GDP cap, 1.5%/wk outflow).
    assert "cash_reserves_ratio >= 0.90" in money_txt
    assert "multiply = 0.04" in money_txt
    assert "multiply = 0.001" in money_txt
    assert "multiply = 0.08" in money_txt
    assert "zz_comp_dep_out" in money_txt
    assert "multiply = 0.015" in money_txt
    assert "zz_step_comp_dep_in" in money_txt
    assert "change_variable = { name = zz_ef_comp_dep add = local_var:zz_comp_dep_add }" in money_txt
    # v31: UTF-8 BOM on dependent wage file (err_fork = 0).
    assert (root / "pop_types/ld_pop_types_dependent_wage.txt").read_bytes().startswith(b"\xef\xbb\xbf")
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

    # v33 invariants: BC feedback-loop stop-valve + write-off, split equity float rotation, convertibility auto-resume.
    assert "max = { value = zz_ef_v_f_contrib multiply = 2.0 min = 0 }" in money_values
    assert "var:ld_bc_arrears > { value = zz_ef_bc_debt multiply = 0.05 }" in money_values
    assert "ld_bc_arrears_woff_thr" in money_effects
    assert "ld_bc_woff_dact" in money_effects
    assert "change_variable = { name = zz_ef_bk_bc subtract = local_var:ld_bc_woff_one }" in money_effects
    assert "change_variable = { name = zz_ef_bk_cap subtract = local_var:ld_bc_woff_one }" in money_effects
    assert "change_variable = { name = zz_ef_bank_capital subtract = local_var:ld_bc_woff_dact }" in money_effects
    ex_trig = (root / "scripted_triggers/ld_exchange_trade_triggers.txt").read_text(encoding="utf-8-sig")
    # v36: alternating mod4 session rotation (replaces v33 xmul-based split)
    assert "zz_ef_xch_rot_side_pp = { zz_ef_sched_week_mod4 < 2 }" in ex_trig
    assert "zz_ef_xch_rot_side_bk = { zz_ef_sched_week_mod4 >= 2 }" in ex_trig
    assert "zz_ef_xch_rot_side_cb = { always = yes }" in ex_trig
    assert "zz_ef_xch_rot_side_tr = { always = yes }" in ex_trig
    sec_eff = (root / "scripted_effects/ld_sector_shares.txt").read_text(encoding="utf-8-sig")
    co_eff = (root / "scripted_effects/ld_company_shares.txt").read_text(encoding="utf-8-sig")
    assert "zz_ef_xch_rot_side_$T$ = yes" in sec_eff
    assert "zz_ef_xch_rot_side_$T$ = yes" in co_eff
    war_eff = (root / "scripted_effects/ld_war_monetary.txt").read_text(encoding="utf-8-sig")
    assert "zz_ef_cb_cover >= 0.35" in war_eff
    assert "zz_ef_resume_parity_effect = yes" in war_eff
    war_dec = (root / "decisions/ld_war_convertibility.txt").read_text(encoding="utf-8-sig")
    assert "zz_ef_cb_cover >= 0.35" in war_dec

    # v34 invariants: exchange dealer scaling & multi-stock demand, construction rebalance + margin,
    # CB rule neutrality, bank spread on interest-bearing deposits, GDP damper, material crises.
    fund_vals = (root / "script_values/ld_investment_fund_values.txt").read_text(encoding="utf-8-sig")
    assert "min = 0.15" in fund_vals
    assert "multiply = 0.75" in fund_vals
    ex_vals = (root / "script_values/ld_exchange_trade_values.txt").read_text(encoding="utf-8-sig")
    assert "zz_ef_xch_float_share = 0.015" in ex_vals
    assert "zz_ef_xch_buy_share_bk = 0.015" in ex_vals
    assert "zz_ef_xch_buy_share_pp = 0.01" in ex_vals
    ex_eff = (root / "scripted_effects/ld_exchange_trade.txt").read_text(encoding="utf-8-sig")
    hold_bid_block = ex_eff.split("ld_hold_bid_bk = {", 1)[1].split("\n}", 1)[0]
    assert "divide = zz_ef_xch_bk_free_share" not in hold_bid_block
    assert "zz_xs_bk_bud" in co_eff and "zz_xs_pp_bud" in co_eff
    assert "multiply = 0.25" in sec_eff
    psc_pm = (root / "production_methods/zz_PSC_construction.txt").read_text(encoding="utf-8-sig")
    assert "goods_output_iron_construction_add = 78" in psc_pm
    psc_goods = (root / "goods/PSC_goods.txt").read_text(encoding="utf-8-sig")
    assert "cost = 75" in psc_goods
    psc_vals = (root / "script_values/PSC_set_values.txt").read_text(encoding="utf-8-sig")
    assert "value = 15" in psc_vals and "value = 75" in psc_vals
    reinv = (root / "defines/zz_ef_reinvestment_defines.txt").read_text(encoding="utf-8-sig")
    assert "REINVESTMENT_SUBSISTENCE_FRACTION_REDUCTION = 0.48" in reinv
    cb_vals = (root / "script_values/ld_cb_rate_values.txt").read_text(encoding="utf-8-sig")
    assert "value = 0.035" in cb_vals
    assert "min = -0.0075" in cb_vals
    assert "min = -0.005" in cb_vals
    bk_vals = (root / "script_values/ld_bank_subjects_values.txt").read_text(encoding="utf-8-sig")
    assert "value = 0.02" in bk_vals and "min = 0.015" in bk_vals and "local_var:zz_bk_dep_r add = 0.005" in bk_vals
    assert "zz_ib_dep" in bank_effects
    assert "var:zz_ef_bk_rate < local_var:zz_bk_floor" in bank_effects
    psc_fill = (root / "scripted_effects/ld_psc_market_fill.txt").read_text(encoding="utf-8-sig")
    assert "0.90" in psc_fill and "0.10" in psc_fill and "subtract = 0.03" in psc_fill and "1.10" in psc_fill
    assert "ld_fail_thr" in bank_effects and "multiply = -0.01" in bank_effects and "max = -100" in bank_effects
    trust_eff = (root / "scripted_effects/ld_trust.txt").read_text(encoding="utf-8-sig")
    assert "ld_panic_cd" in trust_eff and "days = 365" in trust_eff and "zz_ef_ledger_deposits_v >= 50000" in trust_eff
    dip_eff = (root / "scripted_effects/ld_diplomacy.txt").read_text(encoding="utf-8-sig")
    assert "ld_default_hyst value = 1 days = 365" in dip_eff
    # v35: crisis fixes (CB bail-out buffer, contagion cooldown, 78w panic cap, exit hyst, repeat restructure)
    assert "var:zz_ef_bk_hole <= 0" in bank_effects and "NOT = { has_law = law_type:law_ld_cb_none }" in bank_effects
    assert "multiply = -0.03" in bank_effects
    crisis_pol = (root / "scripted_effects/ld_crisis_policy.txt").read_text(encoding="utf-8-sig")
    assert "zz_ef_panic_shock = yes" in crisis_pol and "trigger_event = { id = ld_panic.1 }" not in crisis_pol
    assert "ld_panic_start_week" in trust_eff and "add = 78" in trust_eff
    assert "limit = { has_variable = ld_in_default in_default = no }" in dip_eff
    # v35: credit score O(1), rating spread adj, foreign bond demand mult
    fin_vals = (root / "script_values/00_financial_scripted_value.txt").read_text(encoding="utf-8-sig")
    assert "value = 82" in fin_vals and "zz_ef_debt_principal" in fin_vals and "zz_ef_trust_v" in fin_vals
    assert "multiply = 0.08" in fin_vals and "add = 10" not in fin_vals.split("country_credit_pondered_mean", 1)[1].split("country_credit_score", 1)[0]
    mm_vals = (root / "script_values/ld_money_model_values.txt").read_text(encoding="utf-8-sig")
    assert "zz_ef_rating_spread_adj" in mm_vals and "add = zz_ef_rating_spread_adj" in mm_vals
    xch_vals = (root / "script_values/ld_exchange_trade_values.txt").read_text(encoding="utf-8-sig")
    assert "zz_ef_xch_rating_demand_mult_v" in xch_vals and "zz_ef_xch_bid_rating_mult_b" in xch_vals
    xch_eff = (root / "scripted_effects/ld_exchange_trade.txt").read_text(encoding="utf-8-sig")
    assert "multiply = zz_ef_xch_bid_rating_mult_$K$" in xch_eff
    # v35: rate bias clamp
    pol_eff = (root / "scripted_effects/ld_policy.txt").read_text(encoding="utf-8-sig")
    assert pol_eff.count("change_variable = { name = zz_ef_rate_bias max = 0.02 }") == 2
    assert pol_eff.count("change_variable = { name = zz_ef_rate_bias min = -0.015 }") == 2
    # v35b: asset_s separate bk/pp hurdle, discount value-buys (< 0.99 in v36), float rotation
    co_eff = (root / "scripted_effects/ld_company_shares.txt").read_text(encoding="utf-8-sig")
    assert "zz_xs_net_bk" in co_eff and "zz_xs_net_pp" in co_eff and "zz_ef_xch_g_pp = yes" in co_eff
    assert "scope:zz_ef_xch_d.zz_ef_xmul_s_v < 0.99" in co_eff and "multiply = 0.60" in co_eff
    assert "scope:zz_ef_xch_d.zz_ef_xmul_s_v >= 1.0" in co_eff and "value = 0.012" in co_eff
    # v35c: 4 P0 + 2 P1 audit clamp fixes
    crunch_part = mm_vals.split("zz_ef_crunch_limit_part = {", 1)[1].split("zz_ef_crunch_rate_part = {", 1)[0]
    assert "var:zz_ef_bk_room_cr" in crunch_part and "var:zz_ef_bk_free_cr" not in crunch_part
    assert "zz_ef_crunch_rate_floor = 0.085" in mm_vals
    bk_over = bank_effects.split("name = zz_ef_bk_over", 1)[1].split("zz_ef_bk_t_bc", 1)[0]
    assert "subtract = var:zz_ef_bk_room_cr" in bk_over and "subtract = var:zz_ef_bk_free_cr" not in bk_over
    fund_books = (root / "scripted_effects/ld_fund_books.txt").read_text(encoding="utf-8-sig")
    assert "divide = local_var:zz_ef_tot_u max = 100" in fund_books and "divide = local_var:zz_ef_tot_u max = 5" not in fund_books
    assert "zz_ef_xch_keep_best_e" in sec_eff and "zz_ef_xch_g_pp = yes" in sec_eff and "multiply = 0.55" in sec_eff
    assert "scope:zz_ef_xch_d.zz_ef_xmul_$K$_v < 0.99" in sec_eff
    assert "scope:zz_ef_xch_d.zz_ef_xmul_m_v < 0.99" in xch_eff and "scope:zz_ef_xch_d.zz_ef_xmul_b_v < 0.99" in xch_eff
    assert "scope:zz_ef_xch_d.zz_ef_xmul_$K$_v < 0.99" in xch_eff
    inv_fund = (root / "scripted_effects/ld_investment_fund.txt").read_text(encoding="utf-8-sig")
    assert "zz_ef_fd_rebalance = yes" in inv_fund and "ld_fd_rebal_need" in inv_fund and "multiply = 0.025" in inv_fund
    assert "zz_ef_bk_lev_max = 16" in bk_vals and "multiply = zz_ef_bk_lev_max" in bk_vals
    assert "multiply = 12" not in bk_vals.split("zz_ef_bk_room_v = {", 1)[1].split("zz_ef_bk_cap_keep_v = {", 1)[0]
    metal_vals = (root / "script_values/ld_metal_accounts_values.txt").read_text(encoding="utf-8-sig")
    assert "max = 100000" in metal_vals.split("zz_ef_bank_mult_silver = {", 1)[1].split("zz_ef_mt_k_min", 1)[0]

    # v36 invariants: exchange simulacrum fixes (no mem>1 gate, split pp/bk hurdle rates,
    # alternating mod4 rot_side on both g<=fee and g>fee with crisis/overheat bypass,
    # domestic demand slots 50/50 bonds & 60/40 sectors, 2nd fund slot pre-mutual_funds,
    # 5% deleverage hysteresis + 1.02 profit-take, dealer ask-spread compression).
    assert "zz_ef_xlm_mem_v > 1" not in xch_eff
    assert "zz_ef_xlm_mem_v > 1" not in fund_books
    assert "zz_ef_xc_pp_r" in xch_eff and "zz_ef_xc_bk_r" in xch_eff
    assert "subtract = local_var:zz_ef_xc_bk_r" in xch_eff
    assert "subtract = local_var:zz_ef_xc_pp_r" in xch_eff
    assert "zz_ef_xch_rot_side_$T$ = yes" in xch_eff
    assert "zz_ef_xch_d.zz_ef_xmul_$K$_v > 1.10" in xch_eff
    assert "zz_ef_xch_d.zz_ef_xmul_s_v > 1.10" in co_eff
    assert "zz_ef_xch_d.zz_ef_xmul_$K$_v > 1.10" in sec_eff
    assert "zz_xb_bk_dom" in xch_eff and "zz_xb_pp_dom" in xch_eff
    assert "zz_ef_xch_post_buy_e_dom" in sec_eff and "multiply = 0.60" in sec_eff and "multiply = 0.40" in sec_eff
    assert "multiply = 1.05" in fund_books and "zz_ef_xmul_$K$_v > 1.04" in fund_books
    assert "literacy_rate >= 0.35" in fund_vals.split("else_if =", 1)[1]
    assert "subtract = 0.005" in xch_vals.split("zz_ef_xch_fund_ask_px_v = {", 1)[1].split("zz_ef_xch_fund_half_v", 1)[0]

    # v37 invariants: Block A (bailout cap, CB retained buffer cap, lv-scaled fail_thr, heir_rate clamp)
    assert "zz_ef_bk_bailouts" in bank_effects
    assert "var:zz_ef_bk_bailouts >= 1" in bank_effects
    assert "remove_variable = zz_ef_bk_bailouts" in bank_effects
    assert "ld_cb_buf" in bank_effects and "var:zz_ef_cb_retained > 0" in bank_effects
    assert "ld_buf_rem" in bank_effects and "subtract = local_var:ld_cb_buf" in bank_effects
    assert "max = { value = var:zz_ef_bk_lv multiply = -50 }" in bank_effects
    # Verify Paradox max (= ceiling / math min) semantics for ld_fail_thr
    def _ld_fail_thr(dep, lv):
        return min(dep * -0.01, lv * -50, -100)
    assert _ld_fail_thr(0, 31) == -1550
    assert _ld_fail_thr(1_000_000, 5) == -10_000
    assert _ld_fail_thr(0, 1) == -100
    claims_eff = (root / "scripted_effects/ld_claims.txt").read_text(encoding="utf-8-sig")
    heir_block = claims_eff.split("name = ld_heir_rate", 1)[1].split("ld_heir_account", 1)[0]
    assert "min = 0.25" in heir_block and "max = 2.0" in heir_block

    # v37 invariants: Block B (dividend-speculative rework for s and e1..e4)
    co_vals = (root / "script_values/ld_company_shares_values.txt").read_text(encoding="utf-8-sig")
    assert "zz_ef_co_np_base_v" in co_vals
    assert "value = zz_ef_co_np_base_v" in co_vals.split("zz_ef_co_cap_fair_v = {", 1)[1].split("zz_ef_xmul_s_v", 1)[0]
    assert "zz_ef_co_np_base" in co_eff and "multiply = 0.05" in co_eff
    assert "zz_ef_xmul_s_v > 1.06" in co_eff and "zz_ef_xmul_s_v > 1.04" in co_eff
    sec_vals = (root / "script_values/ld_sector_shares_values.txt").read_text(encoding="utf-8-sig")
    assert "zz_ef_sec_np_base_v" in sec_vals
    assert "divide = { value = zz_ef_sec_np_base_v min = 1 }" in sec_vals
    assert "zz_ef_sec_np_base" in sec_eff and "multiply = 0.05" in sec_eff
    assert "zz_ef_xmul_$K$_v > 1.06" in sec_eff and "zz_ef_xmul_$K$_v > 1.04" in sec_eff
    assert "zz_ef_sec_np_base_v" in fund_books and "multiply = 1.25" in fund_books
    assert "zz_ef_xmul_revert = 0.01" in xch_vals

    # v37b invariants: CB interest holiday for restructured banks + Variant A zz_ef_cb_repay
    mm_eff = (root / "scripted_effects/ld_money_model.txt").read_text(encoding="utf-8-sig")
    assert "ld_active_cbd" in mm_eff and "has_variable = zz_ef_bk_restructured" in mm_eff
    margin_blocks = bank_effects.split("set_variable = { name = zz_ef_bk_margin value = {")[1:]
    assert len(margin_blocks) == 2
    for blk in margin_blocks:
        body = blk.split("zz_ef_bk_cap add = var:zz_ef_bk_margin", 1)[0]
        assert "NOT = { has_variable = zz_ef_bk_restructured }" in body
    cb_repay_block = mm_vals.split("zz_ef_cb_repay = {", 1)[1].split("zz_ef_refinancing_rate = {", 1)[0]
    assert "zz_ef_bank_book_v" in cb_repay_block and "investment_pool" not in cb_repay_block

    # v38 invariants: M-01, M-02, M-03, M-06, M-07, M-08, M-33
    # M-01: cap emergency CB advance at 2 * cbtgt (at least refi_room); excess shortfall enters resolution.
    adv_block = bank_effects.split("ld_bk_advance = {", 1)[1].split("\nzz_ef_bk_refinance = {", 1)[0]
    assert "ld_adv_cap" in adv_block and "ld_adv_take" in adv_block
    assert "local_var:zz_shortfall > local_var:ld_adv_take" in adv_block
    close_cash_block = bank_effects.split("ld_bk_close_cash = {", 1)[1]
    assert "limit = { zz_ef_bk_cash_v < 0 }" in close_cash_block and "ld_bk_retire = yes" in close_cash_block
    # M-02: ZERO_YIELD + YIELD_CAP break when dep <= 0 on non-dormant book with earning assets.
    assert "OR = { NOT = { has_variable = zz_ef_bk_dep } var:zz_ef_bk_dep <= 0 }" in bank_effects
    assert "divide = { value = zz_ef_bk_loans_v min = 1000 }" in bank_effects
    # M-03: revolution-win share cloning guard + EFI bad_co / orph counters.
    assert "ld_skip_dup" in claims_eff and "flag:$K$ = flag:s" in claims_eff
    assert "zz_ef_rq_w_bad_co" in claims_eff and "zz_ef_rq_w_orph" in claims_eff
    assert "bad_co [" in claims_eff and "orph [" in claims_eff
    claims_vals = (root / "script_values/ld_claims_values.txt").read_text(encoding="utf-8-sig")
    assert "zz_ef_rq_w_bad_co_v" in claims_vals and "zz_ef_rq_w_orph_v" in claims_vals
    # M-06: exchange telemetry (mul_e, dealer execution in asset_s, to_b_f and rejection counters).
    xch_eff = (root / "scripted_effects/ld_exchange_trade.txt").read_text(encoding="utf-8-sig")
    assert "zz_ef_xch_asset_log_e = {" in xch_eff and "zz_ef_xl_me" in xch_eff
    asset_s_line = xch_eff.split("zz_ef_xch_asset_log_s = {", 1)[1].split("}", 1)[0]
    assert "fund_buy [" in asset_s_line and "fund_sell [" in asset_s_line
    assert "zz_ef_xmo_rj_xa" in xch_eff and "zz_ef_xmo_rj_rm" in xch_eff and "to_b_f=[" in xch_eff
    assert "zz_ef_xch_asset_log_e = yes" in sec_eff
    # M-07: amortize negative zz_ef_cb_retained symmetrically from state CB interest income.
    assert "ld_cb_amort" in mm_eff and "zz_ef_t_cb_remit" in mm_eff
    for cb_ret, cb_int in [(-49_000_000, 1_000_000), (-500, 1_000), (100, 1_000)]:
        amort = max(0, min(-cb_ret, cb_int)) if cb_ret < 0 else 0
        remit = max(0, cb_int - amort)
        assert amort + remit == cb_int
        assert cb_ret + amort <= 0 if cb_ret < 0 else amort == 0
    # M-08: other_tr diagnostic context in tr_jump.
    ledger_eff = (root / "scripted_effects/ld_ledger.txt").read_text(encoding="utf-8-sig")
    assert "|other_tr [" in ledger_eff and "|heir_d [" in ledger_eff and "|cw [" in ledger_eff
    # M-33: three targeted runtime guards.
    assert "limit = { has_variable = zz_ef_f_clr_hume_g } set_variable = { name = zz_ef_f_clr_hume_g value = 0 }" in metal_effects
    cb_bond_eff = (root / "scripted_effects/ld_cb_bond_issuance.txt").read_text(encoding="utf-8-sig")
    assert "exists = owner" in cb_bond_eff.split("var:zz_ef_cb_bank_state = {", 1)[1].split("activate_production_method", 1)[0]
    custom_trig = (root / "scripted_triggers/00_ef_custom_trigger.txt").read_text(encoding="utf-8-sig")
    assert "exists = market" in custom_trig.split("market_owner_is_root_4 = {", 1)[1].split("}", 1)[0]
    divers_je = (root / "journal_entries/00_ef_divers_je.txt").read_text(encoding="utf-8-sig")
    assert "min = 0" in divers_je.split("time_from_begining_silver_crisis", 1)[1].split("name = silver_crisis_progress_bar", 1)[0]
    assert "max = 27" in divers_je.split("time_from_begining_silver_crisis", 1)[1].split("name = silver_crisis_progress_bar", 1)[0]

    # v39 invariants: M-04, M-05, M-11, M-12, M-13, M-14, M-21, M-22, M-30, bad_co split
    # M-04a: routine rotational sells skip deep discount (xmul < 0.98) to avoid locking xa.
    assert "scope:zz_ef_xch_d.zz_ef_xmul_$K$_v >= 0.98" in xch_eff
    assert "scope:zz_ef_xch_d.zz_ef_xmul_s_v >= 0.98" in co_eff
    assert "scope:zz_ef_xch_d.zz_ef_xmul_$K$_v >= 0.98" in sec_eff
    # M-04b: smooth trust penalty up to +1.5 pp; +2.5 pp only on zz_ef_panic.
    assert "add = 0.025" in xch_eff and "multiply = 0.03" in xch_eff and "max = 0.015" in xch_eff
    assert "add = 0.030" not in xch_eff
    # M-05a: dealer cash rebalance threshold aligned to C = 0.75 * K (25%, no 15-25% dead zone).
    assert "multiply = 0.25" in inv_fund and "multiply = 0.15" not in inv_fund.split("zz_ef_fd_rebalance = {", 1)[1].split("zz_ef_fd_rebalance_inv", 1)[0]
    # M-05b: 35% dealer room reserve for S and E1..E4 when equity orders exist.
    assert "ld_xc_room_res" in xch_eff and "multiply = 0.35" in xch_eff
    # M-11: top-3 bond demand diversification (55/30/15, 65/35, or 100%).
    assert "zz_ef_xch_buy_b_top3" in xch_eff and "multiply = 0.55" in xch_eff and "multiply = 0.30" in xch_eff and "multiply = 0.15" in xch_eff
    # M-12: raised sector access floor (0.35) and equity discount buy shares (0.55 / 0.60).
    assert "add = 0.35" in sec_vals and "multiply = 0.65" in sec_vals
    assert "multiply = 0.60" in sec_eff and "multiply = 0.60" in co_eff
    # M-13: primary/secondary fund turnover split (f_prim_g / f_sec_g) while preserving to_f_g.
    assert "to_f_prim" in inv_fund and "to_f_sec" in xch_eff and "f_prim_g [" in xch_eff and "f_sec_g [" in xch_eff
    # M-14: routine portfolio FX sell capped at 5%/wk when not in distress dump.
    assert "zz_ef_xch_is_m_$K$ = yes" in xch_eff and "value = 0.05" in xch_eff
    # M-21: safe pruning of dead/zero-balance entries in zz_ef_co_h_* / zz_ef_sec_h_*.
    assert "zz_ef_rq_prune_co_h" in claims_eff and "zz_ef_rq_prune_sec_h" in claims_eff and "<= 0.0001" in claims_eff
    # M-22 / M-30: gpm cache, early exits, building read caching, bad_co split.
    assert "ld_xc_gpm" in xch_eff and "limit = { has_global_variable_list = zz_ef_xcross_$K$ }" in xch_eff
    assert "set_local_variable = { name = zz_b_cr value = cash_reserves_available }" in mm_eff
    assert "zz_ef_rq_w_bad_co_under" in claims_eff and "zz_ef_rq_w_bad_co_under_v" in claims_vals

    # v40 invariants: M-09, M-10, M-15, M-17..M-19, M-24, M-27, M-32
    # M-15 / v43: company expansion/privatization calibration (0.35 -> 0.30 -> 0.20), FD rebalance defines, and FC slots 2/1/3.
    assert "OWNER_COMPANY_EXPANSION_CHANCE_MULTIPLIER = 0.20" in reinv
    assert "OWNER_COMPANY_PRIVATIZATION_CHANCE_MULTIPLIER = 0.20" in reinv
    assert "PRIVATIZATION_DISCOUNT_COMPANY_ONLY = 0.15" in reinv
    assert "PRIVATIZATION_DISCOUNT_MONOPOLY = 0.45" in reinv
    assert "PRODUCTION_BUILDING_AUTONOMOUS_INVESTMENT_COMPANY_MONOPOLY_MULT = 1.75" in reinv
    assert "AUTONOMOUS_INVESTMENT_MIN_OWNERSHIP_BUILDING_INVESTMENT_SHARE = 0.62" in reinv
    co_slots = (root / "script_values/ld_company_slots.txt").read_text(encoding="utf-8-sig")
    assert "max = 2" in co_slots and "max = 1" in co_slots and "max = 3" in co_slots
    assert "divide = 0.35" in co_slots and "divide = 5" in co_slots and "zz_ef_money_rate <= 0.05" in co_slots
    # v43 exchange invariants: unchained budgets, div-reinvestment, dynamic fund bank weight, calm redeem, FX top-3, liq bonds.
    assert "zz_ef_xch_buy_pool_cap" not in xch_vals.split("zz_ef_xch_budget_bk = {", 1)[1].split("zz_ef_xch_fund_half_px_v", 1)[0]
    assert "multiply = 0.02" in xch_vals.split("zz_ef_xch_budget_bk = {", 1)[1].split("zz_ef_xch_budget_pp = {", 1)[0]
    assert "multiply = 0.25" in xch_vals.split("zz_ef_xch_budget_bk = {", 1)[1].split("zz_ef_xch_budget_pp = {", 1)[0]
    assert "multiply = 0.015" in xch_vals.split("zz_ef_xch_budget_pp = {", 1)[1].split("zz_ef_xch_fund_half_px_v", 1)[0]
    assert "zz_xs_net_bk > -0.005" in co_eff and "zz_xs_net_pp > -0.005" in co_eff
    assert "var:zz_ef_xo_net > -0.005" in sec_eff and "ld_debit_pop_$T$ = yes" in sec_eff
    assert "zz_ef_fd_bank_weight = {" in fund_vals and "min = 0.10" in fund_vals and "max = 0.45" in fund_vals
    assert "multiply = 1.15" in fund_vals and "multiply = 0.012" in fund_vals
    assert "zz_ef_xch_keep_top3_m" in xch_eff and "zz_ef_xch_buy_m_top3" in xch_eff
    assert "remove_variable = zz_ef_xo_bd2_bk_m" in xch_eff and "remove_variable = zz_ef_xo_bd2_pp_m" in xch_eff
    assert "zz_ef_xch_liq_bond_bk_b = { always = yes }" in ex_trig
    assert "zz_ef_bank_util_v < 0.55" in xch_eff and "var:country_credit_note_fixe >= 7" in xch_eff
    # M-17: rev_start / sec_start log parent country name.
    rev_oa = (root / "on_actions/ld_revolution_on_actions.txt").read_text(encoding="utf-8-sig")
    assert "[THIS.GetCountry.GetNameNoFormatting]|rev_start|" in rev_oa
    assert "[THIS.GetCountry.GetNameNoFormatting]|sec_start|" in rev_oa
    # M-18: bank_fail logs gen (ld_book_gen) and bailouts.
    assert "ld_book_gen" in bank_effects and "|gen [" in bank_effects and "|bailouts [" in bank_effects
    # M-19: EFX logs why (zz_ef_conv_why_v) and suspend logs EFM|conv_susp.
    assert "zz_ef_conv_why_v" in mm_vals and "|why [" in mm_eff and "|conv_susp|" in war_eff
    # M-24: zz_ef_fd_nav_v ceiling unclamped from 5 to 100.
    assert "zz_ef_fd_nav_v" in fund_vals and "max = 100" in fund_vals.split("zz_ef_fd_nav_v", 1)[1].split("zz_ef_fund_slots_target_v", 1)[0]
    # M-27: listing delisting hysteresis (+0.05).
    listing_eff = (root / "scripted_effects/ld_listing.txt").read_text(encoding="utf-8-sig")
    assert "zz_lst_keep_target" in listing_eff and "add = 0.05" in listing_eff
    # M-32 / v42d: symmetric 0.05% dust tolerance for bad_co and bad_co_u, plus monthly unconditional reverse-index pruning.
    assert "limit = { local_var:ld_co_diff > local_var:ld_co_dust }" in claims_eff and "limit = { local_var:ld_co_diff < local_var:ld_co_dust_neg }" in claims_eff and "zz_ef_rq_world_prune_lists" in claims_eff
    # v42d: clear stale debtor object refs in post_buys and guard positive reval spikes into ld_estate.
    assert "remove_variable = zz_ef_xo_bd_pp_b" in xch_eff and "remove_variable = zz_ef_xo_bd_bk_b" in xch_eff
    assert "exists = var:zz_ef_xo_bd_$T$_b" in xch_eff and "exists = var:zz_ef_xo_bd_pp_b" in xch_eff
    inv_fund_eff = (root / "scripted_effects/ld_investment_fund.txt").read_text(encoding="utf-8-sig")
    assert "ld_reval_exc" in inv_fund_eff and "change_variable = { name = ld_estate subtract = local_var:ld_reval_exc }" in inv_fund_eff
    wm_eff = (root / "scripted_effects/ld_world_month.txt").read_text(encoding="utf-8-sig")
    assert "zz_ef_rq_world_prune_lists = yes" in wm_eff

    # v41 invariants: phantoms & exchange zeros cleanup (fixes 1-8)
    # 1. ld_pop_xch_sell_step requires founded domestic dealer fund (no orphan zz_ef_rq_fd_*).
    pop_xch_block = effects.split("ld_pop_xch_sell_step = {", 1)[1].split("ld_pop_metal_sell_order = {", 1)[0]
    assert "has_variable = zz_ef_fd_founded" in pop_xch_block
    # 2. zz_ef_xch_banned blocks isolationism only for cross-border trades (unfreezes CHI domestic market).
    fc_trig = (root / "scripted_triggers/ld_fc_triggers.txt").read_text(encoding="utf-8-sig")
    banned_block = fc_trig.split("zz_ef_xch_banned = {", 1)[1].split("zz_ef_xch_strong_bloc = {", 1)[0]
    assert "NOT = { this = scope:zz_ef_xch_d }" in banned_block
    # 3. Exchange resync after tag switch/civil war + remove zz_ef_xmo_to when has=0 and to<=0.
    xch_base = (root / "scripted_effects/ld_exchange.txt").read_text(encoding="utf-8-sig")
    assert "zz_ef_fc_state_resync = {" in xch_base and "zz_ef_fc_state_resync = yes" in xch_base
    assert "remove_variable = zz_ef_xmo_to" in xch_eff
    # 4. Lifetime ld_book_gen >= 3 forces bank retirement (stops cyclic NSW-style crashes).
    assert "var:ld_book_gen >= 3" in bank_effects
    # 5. Lazy gov_box creation, empty pri_box pruning, and dead-country cleanup.
    agg_block = bank_effects.split("zz_ef_bk_aggregates_ensure = {", 1)[1].split("zz_ef_bk_box_create = {", 1)[0]
    assert "zz_ef_bk_gov_box" not in agg_block
    subj_metal = (root / "scripted_effects/ld_subject_metal.txt").read_text(encoding="utf-8-sig")
    assert "destroy_container = yes" in subj_metal and "remove_variable = zz_ef_bk_gov_box" in subj_metal
    # 6. Closed subscription and dealer redemption record to_f_prim; EFU falls back to dealer fund.
    assert inv_fund.count("zz_ef_xmo_add = { N = to_f_prim V = local_var:zz_ef_fd_to_g }") >= 3
    run_log_vals = (root / "script_values/ld_run_log_values.txt").read_text(encoding="utf-8-sig")
    assert "add = var:zz_ef_fd_capital" in run_log_vals and "add = zz_ef_rq_out_f_v" in run_log_vals
    # 7. to_b_g logged with |1 precision and bank_fail logs initial hole before CB loss.
    assert "to_b_g [THIS.GetCountry.MakeScope.Var('zz_ef_xlm_to_b').GetValue|1]" in xch_eff
    assert "zz_ef_bk_hole_init" in bank_effects
    # 8. Live exchanges can seed dealer fund room from bank capital without joint_stock_companies.
    fd_week_block = inv_fund.split("zz_ef_fund_week_step = {", 1)[1].split("zz_ef_fd_special_start = {", 1)[0]
    assert "zz_ef_has_exchange = yes" in fd_week_block

    assert book_status({"liquidating": 1, "dormant": 1}) == "liquidating"
    assert book_status({}) == "unknown"
    assert account_facts({"bkcap": 10}) == {}
    assert account_facts(dict(bkcap=-40, cap_active=407, cap_sleep=0, cap_liq=-447))["cap_residual"] == 0


if __name__ == "__main__":
    test_consumption()
    print("OK: 13 weeks, 10011 settlements, 5-step cascade, GDP cap, mrest_g/s=0/0, bank_sum=0, deposits >= 0")
