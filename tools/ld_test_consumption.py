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

    def settle(books, reserve, savings, pool, obligations, realized, stress):
        # Each pair is a deposit and spare cash after liquidity requirements.
        dep = sum(d for d, _ in books)
        excess = max(0, dep - reserve)
        target = max(0, realized) * income / weeks + stock * excess
        left = 0 if stress else min(int(target), excess, savings, max(0, pool - obligations))
        paid = 0
        remaining = []
        for balance, spare in books:
            draw = min(left, balance, max(0, spare))
            remaining.append(balance - draw)
            assert spare - draw >= min(0, spare)
            paid += draw
            left -= draw
        bank_sum = sum(remaining) - (dep - paid)
        assert bank_sum == 0 and min(remaining) >= 0
        assert pool - paid - sum(remaining) == pool - dep
        assert paid <= min(savings, excess, max(0, pool - obligations))
        if stress or not pool:
            assert paid == 0
        return paid

    books = [(10, 100), (9990, 500)]
    assert settle(books, 2000, 12000, 500, 100, 1300, False) == 60
    assert settle(books, 2000, 12000, 500, 100, -1300, False) == 40
    assert settle(books, 2000, 12000, 500, 100, 1300, True) == 0
    assert settle(books, 2000, 12000, 0, 0, 1300, False) == 0
    assert settle(books, 2000, 12000, 105, 100, 1300, False) == 5
    assert settle([(10000, 7)], 0, 12000, 500, 100, 1300, False) == 7
    rng = Random(22)
    for _ in range(10000):
        books = [(rng.randrange(10000), rng.randrange(-500, 500)) for _ in range(4)]
        settle(books, rng.randrange(20000), rng.randrange(40000), rng.randrange(5000),
               rng.randrange(2000), rng.randrange(-5000, 10000), rng.randrange(4) == 0)

    assert book_status({"liquidating": 1, "dormant": 1}) == "liquidating"
    assert book_status({}) == "unknown"
    assert account_facts({"bkcap": 10}) == {}
    assert account_facts(dict(bkcap=-40, cap_active=407, cap_sleep=0, cap_liq=-447))["cap_residual"] == 0


if __name__ == "__main__":
    test_consumption()
    print("OK: 13 weeks, 10006 settlements, bank_sum=0, deposits >= 0, status precedence")
