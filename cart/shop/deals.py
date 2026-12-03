"""Chooses the automatic offers for a cart. Pure functions: no database, no clock.

The rule the customer sees: each unit gets at most one automatic offer, and the cart picks the mix
that saves the most. Offers compete for the same units: two Hazelnut 6-packs can be a Party Pack, or
two of "any 3 cold brew 6-packs for ₹1,499". Picking the biggest offer first is not always best, so
the planner searches:

    take the most expensive unit still undecided, and try every way to use it: in each offer it
    fits, with every possible set of partner units, or in no group offer at all (it may still get a
    percentage offer). Remember the best answer for every cart state already seen.

That is exact (tests/test_deals.py checks it against trying every assignment of every unit). Items
that behave the same (same price, same offers) are searched as one group, so ten flavours of a ₹249
jar cost no more to plan than one. A cart can still be built that would take too long to search;
past UNIT_LIMIT units or STEP_LIMIT steps the planner uses a simple rule instead (packages first,
then complete sets from the most expensive units), which is always valid, just not always the best.
Ordinary carts never get near the limits.

Offer kinds, from shop/pricing.py's Offer:
    package  a fixed set of SKUs (the parts of a package) costs the package price
    bxgy     in every set of buy + get units, the cheapest `get` units are free
    mix      any `size` units for a fixed price
    percent  a percentage off each unit; it never groups units, so it is decided last, per unit
"""
from collections import Counter
from dataclasses import dataclass
from itertools import combinations_with_replacement

from shop.money import percent_of

UNIT_LIMIT = 60       # units that group offers could use
STEP_LIMIT = 10_000   # ways of using a unit the search may try (about 20 ms at most)
GROUP_KINDS = ("package", "bxgy", "mix")


@dataclass(frozen=True)
class Use:
    """One application of one offer: the units it takes, ((sku, n), ...), and what it saves in paise."""
    offer: object
    take: tuple
    saving: int


class TooBig(Exception):
    pass


def covers(offer, sku, category):
    if offer.kind == "package":
        return any(part == sku for part, _ in offer.parts)
    return sku in offer.skus or (offer.category is not None and category == offer.category)


def set_size(offer):
    return offer.buy + offer.get if offer.kind == "bxgy" else offer.size


def plan(units, offers, bonus=None):
    """The best uses of `offers` for `units` = {sku: (qty, unit price, category)}, products only.
    bonus = {sku: paise}: what a unit is worth when it gets no offer at all (a coupon that does not
    combine with offers); such a unit is left free when the coupon is worth more than its offers.
    Returns ([Use], exact)."""
    bonus = bonus or {}
    groups = [o for o in offers if o.kind in GROUP_KINDS and possible(o, units)]
    alone = {sku: best_alone(sku, units[sku], offers, bonus) for sku in units}
    order = sorted((s for s in units if any(covers(o, s, units[s][2]) for o in groups)), key=lambda s: (-units[s][1], s))
    try:
        if sum(units[s][0] for s in order) > UNIT_LIMIT:
            raise TooBig
        uses, exact = search(alike(order, units, groups, alone), units, groups, alone), True
    except TooBig:
        uses, exact = simple(order, units, groups, alone), False
    taken = Counter()
    for use in uses:
        for sku, n in use.take:
            taken[sku] += n
    for sku in sorted(units):  # every unit no group offer took gets its best percentage offer, if any
        value, offer = alone[sku]
        left = units[sku][0] - taken[sku]
        if offer is not None and left:
            uses.append(Use(offer, ((sku, left),), value * left))
    return uses, exact


def possible(offer, units):
    """Could this group offer apply at all? Packages need every part in the cart."""
    if offer.kind == "package":
        return all(sku in units and units[sku][0] >= qty for sku, qty in offer.parts)
    return sum(qty for sku, (qty, _, cat) in units.items() if covers(offer, sku, cat)) >= set_size(offer)


def best_alone(sku, unit, offers, bonus):
    """(paise, offer) for one unit that is in no group offer: its best percentage offer, or nothing if
    the bonus (a coupon waiting for it) is worth more."""
    _, price, category = unit
    value, best = 0, None
    for offer in offers:
        if offer.kind == "percent" and covers(offer, sku, category):
            saving = percent_of(price, offer.basis_points)
            if saving > value:
                value, best = saving, offer
    if bonus.get(sku, 0) > value:
        return bonus[sku], None
    return value, best


# --- the exact search ------------------------------------------------------------------------------
def alike(order, units, groups, alone):
    """Groups of interchangeable SKUs, most expensive first: same price, same offers, same value alone.
    A package's parts stay on their own, because a package needs those exact SKUs."""
    in_package = {sku for o in groups if o.kind == "package" for sku, _ in o.parts}
    classes = {}
    for sku in order:
        value, offer = alone[sku]
        key = (sku,) if sku in in_package else (
            units[sku][1], value, offer.id if offer else None, tuple(o.id for o in groups if covers(o, sku, units[sku][2])))
        classes.setdefault(key, []).append(sku)
    return list(classes.values())


def search(classes, units, groups, alone):
    """classes: lists of interchangeable SKUs, most expensive first. Returns [Use] in SKUs."""
    n = len(classes)
    price = [units[c[0]][1] for c in classes]
    worth = [alone[c[0]][0] for c in classes]
    where = {sku: i for i, c in enumerate(classes) for sku in c}
    fits = [[o for o in groups if covers(o, c[0], units[c[0]][2])] for c in classes]
    members = {o.id: [j for j in range(n) if o in fits[j]] for o in groups}
    memo, steps = {}, [0]

    def options(offer, state, i):
        """Every way `offer` can use one unit of group i plus partners from groups i..n-1 (the earlier
        ones are already decided): yields (take, saving)."""
        if offer.kind == "package":
            take = tuple(sorted((where[s], q) for s, q in offer.parts))
            if all(state[j] >= q for j, q in take):
                saving = sum(price[j] * q for j, q in take) - offer.price
                if saving > 0:
                    yield take, saving
            return
        pool = [j for j in members[offer.id] if j >= i and state[j]]
        for rest in combinations_with_replacement(pool, set_size(offer) - 1):
            steps[0] += 1
            if steps[0] > STEP_LIMIT:
                raise TooBig
            units_in = (i,) + rest  # ascending groups, so prices run from dearest to cheapest
            take = {}
            for j in units_in:
                take[j] = take.get(j, 0) + 1
            if any(state[j] < c for j, c in take.items()):
                continue
            if offer.kind == "bxgy":
                saving = sum(price[j] for j in units_in[-offer.get:])  # the cheapest `get` are free
            else:
                saving = sum(price[j] for j in units_in) - offer.price
            if saving > 0:
                yield tuple(take.items()), saving

    def best(state):
        if state in memo:
            return memo[state][0]
        steps[0] += 1
        if steps[0] > STEP_LIMIT:
            raise TooBig
        i = next((j for j, c in enumerate(state) if c), None)
        if i is None:
            memo[state] = (0, None)
            return 0
        value, move = worth[i] + best(minus(state, ((i, 1),))), None  # this unit joins no group offer
        for offer in fits[i]:
            for take, saving in options(offer, state, i):
                total = saving + best(minus(state, take))
                if total > value:
                    value, move = total, (offer, take, saving)
        memo[state] = (value, move)
        return value

    state = tuple(sum(units[s][0] for s in c) for c in classes)
    best(state)
    left = {s: units[s][0] for c in classes for s in c}
    uses = []
    while any(state):
        _, move = memo[state]
        if move is None:
            i = next(j for j, c in enumerate(state) if c)
            state = minus(state, ((i, 1),))
            continue
        offer, take, saving = move
        uses.append(Use(offer, to_skus(take, classes, left), saving))
        state = minus(state, take)
    return uses


def to_skus(take, classes, left):
    """((group, n), ...) → ((sku, n), ...), taking each group's SKUs in order. Any choice is equally good:
    the SKUs of a group are interchangeable."""
    out = Counter()
    for j, n in take:
        for sku in classes[j]:
            k = min(n, left[sku])
            if k:
                out[sku] += k
                left[sku] -= k
                n -= k
            if not n:
                break
    return tuple(sorted(out.items()))


def minus(state, take):
    out = list(state)
    for j, c in take:
        out[j] -= c
    return tuple(out)


# --- the simple rule, for carts too big to search ------------------------------------------------------
def simple(order, units, groups, alone):
    left = {s: units[s][0] for s in order}
    uses = []
    packages = [o for o in groups if o.kind == "package"]
    full = {o.id: sum(units[s][1] * q for s, q in o.parts) for o in packages}
    for offer in sorted(packages, key=lambda o: (o.price - full[o.id], o.id)):  # biggest saving first
        saving = full[offer.id] - offer.price
        while saving > 0 and all(left[s] >= q for s, q in offer.parts):
            for s, q in offer.parts:
                left[s] -= q
            uses.append(Use(offer, tuple(offer.parts), saving))
    for offer in (o for o in groups if o.kind != "package"):
        k = set_size(offer)
        pool = sorted(((units[s][1], s) for s in order if covers(offer, s, units[s][2]) for _ in range(left[s])),
                      reverse=True)
        for start in range(0, len(pool) - k + 1, k):
            chunk = pool[start:start + k]
            prices = sorted(p for p, _ in chunk)
            saving = sum(prices[:offer.get]) if offer.kind == "bxgy" else sum(prices) - offer.price
            if saving > sum(alone[s][0] for _, s in chunk):
                take = Counter(s for _, s in chunk)
                for s, c in take.items():
                    left[s] -= c
                uses.append(Use(offer, tuple(sorted(take.items())), saving))
    return uses
