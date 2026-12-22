"""Fixed-point boundary tests for bank resolution and household settlement.

Run with python tools/ld_test_resolution.py. All amounts are 1/100000.
This is a posting model, not an engine or a forecast of failure frequency.
"""
from dataclasses import dataclass
from itertools import product
from decimal import Decimal
import sys

UNIT = 100_000


@dataclass
class Book:
    cap: int
    dep: int
    fund: int
    cbd: int
    months: int = 0
    estate: bool = False
    failures: int = 0

    def balance(self):
        return self.dep + self.fund + self.cbd + self.cap

    def close(self):
        if self.estate or self.months:
            self.estate |= self.cap <= 0
            self.months = max(0, self.months - 1)
            return 0, 0
        if self.cap > 0:
            return 0, 0
        self.months = 36
        self.failures += 1
        cb = min(-self.cap, self.cbd)
        hole = -self.cap - cb
        total = self.dep + self.fund
        buffer = max(UNIT, (total - hole) // 20)
        loss = min(total, hole + buffer)
        pop = self.dep * UNIT // total * loss // UNIT if total else 0
        fund = min(self.fund, loss - pop)
        rescue = max(0, hole + UNIT - pop - fund)
        self.cap += cb + pop + fund + rescue
        self.dep -= pop
        self.fund -= fund
        self.cbd -= cb
        return cb, rescue


def check_resolution():
    cases = 0
    for hole, dep, fund, cbd in product((0, 1, UNIT, 10**10), repeat=4):
        b = Book(-hole, dep, fund, cbd)
        opening = b.balance()
        cb, treasury = b.close()
        assert b.balance() - treasury == opening
        assert b.cap >= UNIT and min(b.dep, b.fund, b.cbd) >= 0
        assert cbd - b.cbd == cb
        assert b.cap + hole == cb + treasury + dep - b.dep + fund - b.fund
        cases += 1

    # Large gap with a tiny fund balance, reproducing the observed rescue.
    b = Book(-12357112843864, 568231414279, 2, 76850310326)
    assert b.close() == (76850310326, 11712036901570)
    assert b.cap == UNIT

    # A solvent receiver takes every signed account, including a loss.
    for deficit in (0, 1, UNIT, 2 * UNIT):
        b = Book(-deficit, 7, 9, 3, months=1)
        survivor = Book(UNIT, 11, 5, 0)
        keys = ("cap", "dep", "fund", "cbd")
        country = [getattr(b, k) + getattr(survivor, k) for k in keys]
        assert b.close() == (0, 0) and b.estate
        if survivor.cap + b.cap > 0:
            for k, amount in zip(keys, country):
                setattr(survivor, k, amount)
                setattr(b, k, 0)
        assert survivor.cap > 0
        assert country == [getattr(b, k) + getattr(survivor, k) for k in keys]

    # Repeated losses in an isolated book. No second charge, even at zero.
    for loss in (0, 20701178, 10261382, 7502296):
        b = Book(0, 0, 0, 1000 * UNIT)
        assert b.close() == (0, UNIT)
        for month in range(1, 106):
            # Apply signed external revaluations even to a passive estate.
            b.cap -= UNIT + loss
            before = b.balance()
            assert b.close() == (0, 0)
            assert b.estate and b.balance() == before and b.failures == 1
            assert b.months == max(0, 36 - month)
    print(f"{cases} resolutions, large rescue, 4 transfers/estates, 4 x 105 months OK")


def check_fills():
    def cost(q, price, fee, extra, fx):
        gold = q * price // UNIT
        return (gold + gold * fee // UNIT + gold * extra // UNIT) * UNIT // fx

    for balance, excess, price, fee, extra, fx in product(
            (0, 1, 10 * UNIT, 10**10), (5 * UNIT, 847 * UNIT, 2152178),
            (1, UNIT, 3 * UNIT), (0, 3000), (0, 1000), (12345, UNIT)):
        opening = balance
        proceeds = 0
        for q in (balance + excess, excess, UNIT):
            requested = cost(q, price, fee, extra, fx)
            if requested > balance:
                q = q * (balance * UNIT // requested) // UNIT
            paid = cost(q, price, fee, extra, fx)
            if paid > balance or not paid:
                q = paid = 0
            balance -= paid
            proceeds += paid
            assert balance >= 0 and balance + proceeds == opening
            assert paid == cost(q, price, fee, extra, fx)
    print("Sequential household settlements OK, maximum balance difference 0.00")


def replay(path):
    """Stress proxy only. Group by country/kind because v15 lacks book IDs.

    Each reported gap is a new adverse observation. No positive recoveries or
    replacement owners can be inferred from those rows. Expire the clock over
    quiet months and keep an insolvent estate passive thereafter.
    """
    from ld_run_report import ym, parse_kv

    slots = {}
    seen = 0
    with open(path, encoding="utf-8") as log:
        for line in log:
            if "|bank_fail|" not in line:
                continue
            fields = line.strip().split("|")
            values, labels = parse_kv(fields[4:])
            year, month = ym(fields[1])
            now = year * 12 + month
            key = fields[2], labels["kind"]
            book, last = slots.get(key, (Book(0, 0, 0, 0), now))
            for _ in range(max(0, now - last - 1)):
                if not book.months:
                    break
                book.close()
            if (now != last or key not in slots) and not book.estate:
                def amount(name):
                    return int(Decimal(str(values[name])) * UNIT)

                book.cbd = amount("cb_loss")
                book.cap = -amount("hole") - book.cbd
                book.dep = amount("pop_loss")  # only the observed convertible tranche
                book.fund = amount("fund_loss")
                before = book.balance()
                _, rescue = book.close()
                assert book.balance() - rescue == before
                assert book.estate or book.cap > 0
            slots[key] = book, now
            seen += 1
    assert seen
    print(f"{seen} observations, {len(slots)} country/kind groups,"
          f" {sum(b.failures for b, _ in slots.values())} synthetic entries")


if __name__ == "__main__":
    check_resolution()
    check_fills()
    if len(sys.argv) > 1:
        replay(sys.argv[1])
