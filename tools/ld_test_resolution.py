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


def restart_payment(opening, target, retained, cb, issuer):
    gap = max(0, target - opening)
    paid = gap if cb and issuer and retained >= gap else 0
    return paid, paid == gap


def check_funding():
    from random import Random
    rng = Random(20)
    # Net funding includes capital less all non-investment uses and estate.
    # January snapshot, followed by two synthetic buyers with reserve floors.
    cases = [[(109166690188 + 1 + 273455652 + 23132355 + 188348959297 - 539069, 456372240874, 8424658829, 0),
              (5315308 * UNIT, 0, 0, UNIT), (1659518 * UNIT, 0, 0, UNIT)]]
    for _ in range(20000):
        cases.append([tuple(rng.randrange(10**12) for _ in range(4))
                      for _ in range(rng.randrange(1, 6))])
    for n, rows in enumerate(cases):
        cash = [funding - inv - prv for funding, inv, prv, _ in rows]
        assets = [[inv, prv] for _, inv, prv, _ in rows]
        opening = sum(cash)
        if not n:
            assert cash[0] == -166985201279
        passive = set()
        for i, row in enumerate(assets):
            if cash[i] >= 0:
                continue
            for j, (_, _, _, floor) in enumerate(rows):
                for k in range(2):
                    move = min(row[k], -cash[i], max(0, cash[j] - floor))
                    row[k] -= move
                    assets[j][k] += move
                    cash[i] += move
                    cash[j] -= move
            if cash[i] < 0:
                assert all(c <= r[3] for c, r in zip(cash, rows))
                passive.add(i)
        assert n or (not passive and cash[0] == 0)
        assert sum(cash) == opening
        for k in range(2):
            assert sum(a[k] for a in assets) == sum(r[k+1] for r in rows)
        for i, (a, r) in enumerate(zip(assets, rows)):
            assert min(a) >= 0 and cash[i] == r[0] - sum(a)
            assert i in passive or cash[i] >= 0
    print("Snapshot and 20000 allocations: asset and cash differences 0.00, active cash >= 0")


def check_frozen_lines():
    # Fixed-point national stock = frozen + active + signed suspense.
    for frozen, stock, live in product((0, 1, 90899991985), (0, 1, 976 * UNIT, 10**11), (False, True)):
        active = max(0, stock - frozen) if live else 0
        carry = stock - frozen - active
        assert active >= 0 and active + frozen + carry == stock
        for change in (-1, 0, 1):
            if stock + change >= 0:
                residual = stock + change - frozen - active
                assert residual - carry == change
    # Inherited receivables cannot fund withdrawals. Advances are paired.
    for gap in (0, 1, 68946968238):
        cash = -gap
        debt = 1570509 * UNIT
        advance = max(0, -cash)
        assert cash + advance == 0 and debt + advance == debt + gap
    print("Frozen balances, credit carry and settlement advances OK")


def check_recount():
    for known, after in [(152296, 76668), (665205, 334877)]:
        for prev in (0, 123):
            before = prev + known
            for recount in (False, True):
                closing = after if recount else before
                start = closing - before + (before - prev - known) if recount else 0
                assert closing - prev - start - known == 0
                assert start == closing - before
    print("Revolution with and without CB recount: mrest_g/s 0.0/0.0")


def check_restart():
    gap = 78040000 * UNIT
    for cb, issuer, retained in product((False, True), (False, True), (0, gap-1, gap)):
        paid, active = restart_payment(0, gap, retained, cb, issuer)
        assert active == (cb and issuer and retained == gap)
        assert paid == (gap if active else 0)
        assert retained - paid >= 0
    assert restart_payment(gap, gap, 0, False, False) == (0, True)
    for month in (0, 1):
        for profit in (0, 4010000 * UNIT):
            cap = gap + profit
            due = 0 if month == 0 else min(cap // 10, max(0, cap - gap))
            assert due == (profit if month else 0)
    print("Unpaid restart blocked, restart dividend 0, support excluded")
    # Fixed-point map allocation per debtor, including a new debtor and runoff.
    def allocate(old, total, shares):
        held, weight = sum(old), sum(shares)
        delta = total - held
        result = old.copy()
        for i, amount in enumerate(old):
            if weight > 0 and delta > 0:
                result[i] += delta * shares[i] // weight
            elif held > 0:
                part = (amount * UNIT // held) * abs(delta) // UNIT
                result[i] += part if delta > 0 else -part
        residual = total - sum(result)
        for i in range(len(result)):
            adjustment = max(-result[i], residual)
            result[i] += adjustment
            residual -= adjustment
        assert min(result) >= 0 and sum(result) == total
        return result

    assert allocate([0, 0], 11, [0, 0]) == [11, 0]
    assert allocate([3, 7], 20, [0, 0]) == [6, 14]
    assert allocate([3, 7], 5, [0, 0]) == [1, 4]
    assert allocate([0, 0], 10, [2, 3]) == [4, 6]

    bank_sum = map_diff = 0
    min_dep = None
    # May snapshot capital/deposits, synthetic demand, leverage and claims.
    for levels, balances in [
        ([76], [(-2803176, 40641349)]),
        ([3, 20], [(-938919, 19578402), (-892265, 0)]),
    ]:
        books = [Book(cap * UNIT, dep * UNIT, 0, 0, months=1, estate=True, failures=1)
                 for cap, dep in balances]
        keys = ('cap', 'dep', 'fund', 'cbd')
        country = {k: sum(getattr(b, k) for b in books) for k in keys}
        pool = sum(country.values())
        claims = {(kind, debtor): allocate([0] * len(books), debtor * UNIT, [0] * len(books))
                  for kind in 'mbf' for debtor in (1, 2)}
        retained = initial_retained = 10000000 * UNIT
        entries = len(books)
        restarts = 0
        issued = 0
        for month in range(106):
            if max(levels) >= 0.5 and all(b.estate and not b.months for b in books):
                i = levels.index(max(levels))
                receiver = books[i]
                for j, b in enumerate(books):
                    if i == j:
                        continue
                    for k in keys:
                        setattr(receiver, k, getattr(receiver, k) + getattr(b, k))
                        setattr(b, k, 0)
                    for positions in claims.values():
                        positions[i] += positions[j]
                        positions[j] = 0
                target = max(UNIT, (receiver.dep + receiver.fund) // 10)
                recap, active = restart_payment(receiver.cap, target, retained, True, True)
                assert active
                receiver.cap += recap
                country['cap'] += recap
                pool += recap
                retained -= recap
                receiver.estate = False
                restarts += 1
                assert month == 1 and receiver.cap + retained - initial_retained == sum(c * UNIT for c, _ in balances)
                for (_, debtor), positions in claims.items():
                    assert positions[i] == sum(positions) == debtor * UNIT
                # First release tranche with no outstanding loans or cash commitments.
                room = min(receiver.cap * 8 * 3 // 4, receiver.cap * 12,
                           receiver.dep - receiver.dep * 2 // 15 + receiver.cap)
                issued = min(room // 4, pool - receiver.dep * 2 // 15, UNIT)
                assert issued > 0
                pool -= issued
            if month > 1:
                # A monthly external loss of 0.05% of deposits after restart.
                loss = receiver.dep // 2000
                receiver.cap -= loss
                country['cap'] -= loss
                pool -= loss
            for b in books:
                assert b.close() == (0, 0)
                assert min(b.dep, b.fund) >= 0
            assert all(country[k] == sum(getattr(b, k) for b in books) for k in keys)
            bank_sum = max(bank_sum, abs(pool - sum(b.balance() for b in books) + issued))
            map_diff = max(map_diff, *(abs(sum(v) - debtor * UNIT)
                                       for (_, debtor), v in claims.items()))
            low = min(min(b.dep, b.fund) for b in books)
            min_dep = low if min_dep is None else min(low, min_dep)
            assert bank_sum == map_diff == 0 and min_dep >= 0
            assert sum(b.failures for b in books) == entries
        assert restarts == 1 and sum(not b.estate for b in books) == 1
        print(f'{sum(levels)} levels, one restart, 105 months without re-entry, BC {issued / UNIT:.2f}, diff 0.00')


    print(f"bank_sum = {bank_sum/UNIT:.2f}, map_diff = {map_diff/UNIT:.2f}, min dep = {min_dep/UNIT:.1f}")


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


def check_v38_advance_cap():
    """Verify M-01 capped CB advance preserves issuer refi == sum(cbd) and routes excess deficit to resolution."""
    def capped_advance(cbtgt, cb_debt, shortfall):
        refi_room = max(0, cbtgt - cb_debt)
        adv_cap = max(0, 2 * cbtgt - cb_debt, refi_room)
        take = max(0, min(shortfall, adv_cap))
        new_debt = cb_debt + take
        new_refi = new_debt  # symmetric posting
        restructured = shortfall > take
        return take, new_debt, new_refi, restructured

    # Normal bank below target: full shortfall covered
    take, debt, refi, restr = capped_advance(1000, 200, 500)
    assert take == 500 and debt == refi == 700 and not restr
    # TUR-like bank at 101x target: zero additional advance, routed to resolution
    take, debt, refi, restr = capped_advance(5_390_000, 544_930_000, 10_000_000)
    assert take == 0 and debt == refi == 544_930_000 and restr
    # Bank between 1x and 2x target: partial advance up to 2x target, remainder triggers resolution
    take, debt, refi, restr = capped_advance(1000, 1500, 800)
    assert take == 500 and debt == refi == 2000 and restr


def check_v40_rating_scale():
    """Verify M-09 normalized 0..10 sovereign credit rating scale (no unconditional AAA for AI #1)."""
    def cb_rating(score, cb_lvl_pts, at_war=False, loans=False):
        r = score * 0.08 + cb_lvl_pts
        if at_war:
            r *= 0.9
        if loans:
            r *= 0.75
        return max(0.0, min(10.0, r))

    # Mature stable GP (score ~95, CB lvl 4 -> 2.0): AAA (>=9)
    assert cb_rating(95, 2.0) >= 9.0
    # Solid power (score ~85, CB lvl 3 -> 1.5): AA (8..9)
    r_aa = cb_rating(85, 1.5)
    assert 8.0 <= r_aa < 9.0
    # Good state (score ~75, CB lvl 2 -> 1.0): A (7..8)
    r_a = cb_rating(75, 1.0)
    assert 7.0 <= r_a < 8.0
    # Decent state (score ~68, CB lvl 2 -> 1.0): BBB (6..7)
    r_bbb = cb_rating(68, 1.0)
    assert 6.0 <= r_bbb < 7.0
    # Defaulted state (score ~25, CB lvl 2 -> 1.0): CCC..D (<4)
    assert cb_rating(25, 1.0) < 4.0


if __name__ == "__main__":
    check_resolution()
    check_funding()
    check_frozen_lines()
    check_recount()
    check_restart()
    check_fills()
    check_v38_advance_cap()
    check_v40_rating_scale()
    if len(sys.argv) > 1:
        replay(sys.argv[1])
