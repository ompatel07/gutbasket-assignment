"""The offer planner against a dumb oracle that tries every assignment of every unit."""
import random
import time
from itertools import combinations

import pytest

from shop import deals
from shop.deals import plan
from shop.money import percent_of
from shop.pricing import Offer


# --- the oracle: individual units, every subset, no memory, no ordering tricks -------------------
def oracle(units, offers, bonus=None):
    """The largest total saving over every way of giving each unit at most one offer."""
    bonus = bonus or {}
    flat = [(sku, price, cat) for sku, (qty, price, cat) in sorted(units.items()) for _ in range(qty)]

    def alone(unit):
        sku, price, cat = unit
        best = max([percent_of(price, o.basis_points) for o in offers if o.kind == "percent" and covered(o, sku, cat)],
                   default=0)
        return max(best, bonus.get(sku, 0))

    def best(rest):
        if not rest:
            return 0
        first, others = rest[0], rest[1:]
        value = alone(first) + best(others)
        for offer in offers:
            if offer.kind == "percent" or not covered(offer, first[0], first[2]):
                continue
            size = sum(q for _, q in offer.parts) if offer.kind == "package" else (
                offer.buy + offer.get if offer.kind == "bxgy" else offer.size)
            for picked in combinations(range(len(others)), size - 1):
                group = [first] + [others[i] for i in picked]
                saving = group_saving(offer, group)
                if saving is not None and saving > 0:
                    left = [u for i, u in enumerate(others) if i not in picked]
                    value = max(value, saving + best(left))
        return value

    return best(flat)


def covered(offer, sku, cat):
    if offer.kind == "package":
        return any(s == sku for s, _ in offer.parts)
    return sku in offer.skus or (offer.category is not None and cat == offer.category)


def group_saving(offer, group):
    if not all(covered(offer, sku, cat) for sku, _, cat in group):
        return None
    prices = sorted(p for _, p, _ in group)
    if offer.kind == "package":
        need = dict(offer.parts)
        have = {}
        for sku, _, _ in group:
            have[sku] = have.get(sku, 0) + 1
        return sum(prices) - offer.price if have == need else None
    if offer.kind == "bxgy":
        return sum(prices[:offer.get])
    return sum(prices) - offer.price


def total(uses):
    return sum(u.saving for u in uses)


def valid(units, uses):
    """Every use takes units that exist, no unit twice, and its saving is right."""
    taken = {}
    for use in uses:
        for sku, n in use.take:
            taken[sku] = taken.get(sku, 0) + n
        if use.offer.kind != "percent":
            group = [(sku, units[sku][1], units[sku][2]) for sku, n in use.take for _ in range(n)]
            assert group_saving(use.offer, group) == use.saving
    return all(n <= units[sku][0] for sku, n in taken.items())


# --- random shops and carts ---------------------------------------------------------------------
def random_case(rng):
    skus = [f"S{i}" for i in range(rng.randint(2, 5))]
    cats = {s: rng.choice("ab") for s in skus}
    prices = {s: rng.choice([9_900, 24_900, 39_900, 54_000, 60_000, 1_19_900]) for s in skus}
    offers = []
    for n in range(rng.randint(1, 4)):
        kind = rng.choice(["bxgy", "mix", "percent", "package"])
        some = frozenset(rng.sample(skus, rng.randint(1, len(skus))))
        if kind == "bxgy":
            offers.append(Offer(f"O{n}", "bxgy", "bxgy", some, buy=rng.randint(1, 2), get=1))
        elif kind == "mix":
            size = rng.randint(2, 3)
            offers.append(Offer(f"O{n}", "mix", "mix", some, size=size, price=rng.randint(size * 15_000, size * 50_000)))
        elif kind == "percent":
            offers.append(Offer(f"O{n}", "pct", "percent", category=rng.choice("ab"), basis_points=rng.choice([500, 1000, 2000])))
        else:
            parts = tuple(sorted((s, rng.randint(1, 2)) for s in rng.sample(skus, rng.randint(1, min(3, len(skus))))))
            full = sum(prices[s] * q for s, q in parts)
            offers.append(Offer(f"PK{n}", "pack", "package", frozenset(s for s, _ in parts), price=full * rng.randint(70, 99) // 100,
                                parts=parts))
    units, room = {}, rng.randint(1, 8)
    for s in rng.sample(skus, rng.randint(1, len(skus))):
        if room:
            qty = rng.randint(1, room)
            units[s] = (qty, prices[s], cats[s])
            room -= qty
    bonus = {s: percent_of(prices[s], 1500) for s in units} if rng.random() < 0.3 else None
    return units, offers, bonus


def test_planner_matches_trying_everything_on_2000_random_carts():
    rng = random.Random(2026)
    for _ in range(2000):
        units, offers, bonus = random_case(rng)
        uses, exact = plan(units, offers, bonus)
        leftover_bonus = sum((bonus or {}).get(s, 0) * (units[s][0] - taken(uses, s)) for s in units
                             if not any(u.offer.kind == "percent" and u.take[0][0] == s for u in uses))
        assert exact and valid(units, uses)
        assert total(uses) + leftover_bonus == oracle(units, offers, bonus), (units, offers, bonus, uses)


def taken(uses, sku):
    return sum(n for u in uses for s, n in u.take if s == sku)


# --- known cases, spelled out -------------------------------------------------------------------------
CB = frozenset({"HZL", "CLS"})
MIX = Offer("ANY3", "any 3 for ₹1,499", "mix", CB, size=3, price=1_49_900)
PARTY = Offer("PARTY", "2 Hazelnut", "package", frozenset({"HZL"}), price=1_07_900, parts=(("HZL", 2),))


def test_the_best_mix_is_not_the_biggest_offer_first():
    uses, _ = plan({"HZL": (5, 60_000, "cb")}, [MIX, PARTY])
    assert total(uses) == 30_100 + 12_100 and sorted(u.offer.id for u in uses) == ["ANY3", "PARTY"]


def test_no_offer_when_it_would_cost_more():
    cheap_mix = Offer("ANY3", "any 3", "mix", CB, size=3, price=2_00_000)
    assert plan({"HZL": (3, 60_000, "cb")}, [cheap_mix])[0] == []


def test_a_waiting_coupon_keeps_units_free_when_it_is_worth_more():
    pct = Offer("P", "10%", "percent", category="beans", basis_points=1000)
    uses, _ = plan({"BN": (2, 39_900, "beans")}, [pct], bonus={"BN": 7_980})
    assert uses == []
    uses, _ = plan({"BN": (2, 39_900, "beans")}, [pct], bonus={"BN": 1_000})
    assert total(uses) == 7_980


def test_huge_carts_fall_back_to_the_simple_rule_and_stay_valid(monkeypatch):
    units = {f"C{i}": (2, 50_000 + i * 1_000, "cb") for i in range(40)}  # 80 units on offer: past UNIT_LIMIT
    mix = Offer("ANY3", "any 3", "mix", frozenset(units), size=3, price=1_20_000)
    started = time.perf_counter()
    uses, exact = plan(units, [mix])
    assert not exact and valid(units, uses) and total(uses) > 0 and time.perf_counter() - started < 0.5


def test_step_limit_also_falls_back(monkeypatch):
    monkeypatch.setattr(deals, "STEP_LIMIT", 5)
    units = {"HZL": (5, 60_000, "cb"), "CLS": (4, 54_000, "cb")}
    uses, exact = plan(units, [MIX, PARTY])
    assert not exact and valid(units, uses)


@pytest.mark.parametrize("lines", [10, 20])
def test_ordinary_carts_are_planned_in_milliseconds(lines):
    rng = random.Random(lines)
    units = {f"J{i}": (rng.randint(1, 3), rng.choice([24_900, 27_900, 19_900]), "instant") for i in range(lines)}
    b2g1 = Offer("B2G1", "b2g1", "bxgy", frozenset(list(units)[: lines // 2]), buy=2, get=1)
    started = time.perf_counter()
    uses, _ = plan(units, [b2g1])
    assert time.perf_counter() - started < 0.2 and valid(units, uses)
