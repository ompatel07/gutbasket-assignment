"""Packages made by rules: the price formula, the generator, repricing, and the checks."""
import random

import pytest

from shop import packages
from shop.money import percent_of
from shop.packages import RULES, check, ends_in_9, package_price, refresh


def test_prices_end_in_9_and_round_down():
    assert [ends_in_9(p) for p in (1_40_624, 1_22_900, 1_23_000, 1_00_000, 99_999, 99_899)] == [
        1_39_900, 1_22_900, 1_22_900, 99_900, 99_900, 98_900]


def test_formula_bounds_on_10000_random_packages():
    rng = random.Random(9)
    for _ in range(10_000):
        full, off = rng.randrange(20_000, 20_00_000, 100), rng.choice([500, 1000, 1200, 1500, 2000])
        price = package_price(full, off)
        assert price % 100 == 0 and price // 100 % 10 == 9                  # whole rupees, ends in 9
        assert full - price >= percent_of(full, off)                         # at least the rule's discount
        assert full - price < percent_of(full, off) + 1_000                  # and at most ₹10 more, from rounding
        cheaper = rng.randrange(price - 5_000, price + 5_000)
        assert package_price(full, off, cheaper) < cheaper                   # below the items with offers


def rows(app, sql="SELECT sku, name, price_paise, rule FROM bundles WHERE active = 1 AND rule IS NOT 'VALUE' ORDER BY sku"):
    return [tuple(r) for r in app.db.conn().execute(sql)]


def test_every_rule_made_its_packages(app):
    made = {}
    for sku, name, price, rule in rows(app):
        made.setdefault(rule, []).append(name)
    assert len(made["PARTY"]) == 4 and len(made["KIT"]) == 4 and made["TRIO"] == ["Origins Trio"]
    assert made["TASTING"] == ["Cold Brew Tasting Box"] and made["DESK"] == ["Desk Coffee Set"]
    assert "Party Pack: 2 × Classic Cold Brew" not in made["PARTY"]  # the hand-made PK-CB-12 already is that


def test_the_demo_shop_passes_every_check(app):
    result = check(app.db)
    assert result["problems"] == [] and result["checked"] == len(rows(app, "SELECT sku FROM bundles WHERE active = 1"))


def test_regenerating_gives_the_same_skus_and_prices(app):
    before = rows(app)
    assert refresh(app.db) == {"made": 0, "updated": len([r for r in before if r[3]]), "retired": 0}
    assert rows(app) == before


def test_prices_follow_a_price_change_and_the_check_catches_drift(app):
    conn = app.db.conn()
    conn.execute("UPDATE products SET price_paise = 70_000, mrp_paise = 70_000 WHERE sku = 'CB-HZL-6'")
    assert any("differs from the formula" in p for p in check(app.db)["problems"])
    refresh(app.db)
    assert check(app.db)["problems"] == []
    party = conn.execute("SELECT price_paise FROM bundles WHERE name = 'Party Pack: 2 × Hazelnut Cold Brew'").fetchone()[0]
    assert party == package_price(1_40_000, 1000) == 1_25_900


def test_a_retired_item_switches_its_packages_off(app):
    conn = app.db.conn()
    conn.execute("UPDATE products SET active = 0 WHERE sku = 'AC-MUG-350'")
    assert refresh(app.db)["retired"] == 1
    assert conn.execute("SELECT active FROM bundles WHERE rule = 'DESK'").fetchone()[0] == 0
    app.catalog.forget(["IN-100"])
    assert all(p.rule != "DESK" for p in app.catalog.packages_containing("IN-100"))


def test_a_new_flavour_gets_its_party_pack_and_joins_the_tasting_box(app):
    conn = app.db.conn()
    conn.execute("INSERT INTO products (sku, name, category, price_paise, mrp_paise, stock, featured) "
                 "VALUES ('CB-CAR-6', 'Caramel Cold Brew (6 × 200 ml)', 'cold-brew', 60_000, 66_000, 100, 1)")
    counts = refresh(app.db)
    assert counts["made"] == 2 and counts["retired"] == 1  # new Party Pack and new Tasting Box; the old box retires
    assert ("Party Pack: 2 × Caramel Cold Brew",) in rows(app, "SELECT name FROM bundles WHERE active = 1")
    assert check(app.db)["problems"] == []


def test_package_stock_comes_from_its_items(app):
    app.db.conn().execute("UPDATE products SET stock = 7 WHERE sku = 'CB-HZL-6'")
    party = app.catalog.items([sku for sku, name, _, _ in rows(app) if name == "Party Pack: 2 × Hazelnut Cold Brew"],
                              fresh=True)
    assert [p.stock for p in party.values()] == [3]  # 7 // 2


@pytest.mark.parametrize("rule", [r.code for r in RULES])
def test_buying_a_package_never_costs_more_than_its_items(app, rule):
    for sku, _, price, _ in [r for r in rows(app) if r[3] == rule]:
        item = app.catalog.items([sku])[sku]
        singles, _ = app.orders.price([{"sku": s, "qty": q} for s, q in item.components])
        package, _ = app.orders.price([{"sku": sku, "qty": 1}])
        assert package.goods <= singles.goods and package.goods == price


def test_hand_made_packages_are_checked_too(app):
    app.db.conn().execute("UPDATE bundles SET price_paise = 1_20_000 WHERE sku = 'PK-DUO'")
    problems = check(app.db)["problems"]
    assert any(p.startswith("PK-DUO: costs 120000 paise, not less than its items") for p in problems)


def test_rules_without_their_fixed_items_make_nothing():
    products = {}
    assert list(packages.rule_parts(RULES[2], products)) == []  # TRIO needs three bean SKUs
