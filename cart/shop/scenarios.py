"""Test carts with the answers worked out by hand, for the demo shop's catalog (shop/seed.py).

The same list drives three things: the tests (tests/test_scenarios.py), the "How to test" page in
the shop, where each cart can be loaded with one click, and its "Run all checks" button, which prices
every cart through the live API and compares. Prices are in paise; each `why` shows the sum.

Packages made by rules (shop/packages.py) used below, priced by the formula:
    Party Pack: 2 × Hazelnut   ₹1,200 less 10% = ₹1,080, rounded down to end in 9 = ₹1,079
    French Press Brew Kit      ₹1,598 less 12%, and below the items with announced offers
                               (Gear Fest 15% + Beans Fest 10% = ₹1,378.25) = ₹1,369
    Cold Brew Tasting Box      ₹3,020 less 20% = ₹2,416 → ₹2,409
"""

SCENARIOS = [
    # --- automatic offers ---------------------------------------------------------------------------
    {"id": "b2g1", "group": "Automatic offers", "title": "Buy 2 get 1 free on instant jars",
     "lines": [("IN-100", 3)],
     "why": "3 × ₹249 = ₹747, one jar free (−₹249) = ₹498. ₹498 is not above ₹499, so shipping is ₹49: ₹547.",
     "expect": {"offer_paise": 24_900, "shipping_paise": 4_900, "total_paise": 54_700}},
    {"id": "b2g1-cheapest", "group": "Automatic offers", "title": "The cheapest jar of the three is the free one",
     "lines": [("IN-100", 2), ("IN-HZL-100", 1)],
     "why": "₹249 + ₹249 + ₹279 = ₹777; a ₹249 jar is free = ₹528, free shipping.",
     "expect": {"offer_paise": 24_900, "shipping_paise": 0, "total_paise": 52_800}},
    {"id": "sticks", "group": "Automatic offers", "title": "Instant sticks are not 100 g jars: no free item",
     "lines": [("IN-STK-10", 3)],
     "why": "3 × ₹99 = ₹297, no offer, plus ₹49 shipping = ₹346.",
     "expect": {"offer_paise": 0, "total_paise": 34_600}},
    {"id": "mix-3", "group": "Automatic offers", "title": "Any 3 cold brew 6-packs for ₹1,499",
     "lines": [("CB-HZL-6", 1), ("CB-VAN-6", 1), ("CB-MOC-6", 1)],
     "why": "₹600 + ₹600 + ₹620 = ₹1,820 → ₹1,499 (−₹321).",
     "expect": {"offer_paise": 32_100, "total_paise": 1_49_900}},
    {"id": "beans-fest", "group": "Automatic offers", "title": "Beans Fest: 10% off every bag of beans",
     "lines": [("BN-DRK-250", 2)],
     "why": "2 × ₹399 = ₹798, 10% off each bag (−₹39.90 × 2) = ₹718.20.",
     "expect": {"offer_paise": 7_980, "total_paise": 71_820}},
    {"id": "upcoming", "group": "Automatic offers", "title": "Gear Fest has not started: no discount on brewers yet",
     "lines": [("GR-FRP-350", 1)],
     "why": "Gear Fest (15% off brewers) starts in 5 days, so the French Press is ₹1,199.",
     "expect": {"offer_paise": 0, "total_paise": 1_19_900}},
    {"id": "ended", "group": "Automatic offers", "title": "The Monsoon Sale has ended: full price on accessories",
     "lines": [("AC-MUG-350", 2)],
     "why": "The 20% Monsoon Sale ended a month ago: 2 × ₹349 = ₹698.",
     "expect": {"offer_paise": 0, "total_paise": 69_800}},
    {"id": "best-mix", "group": "Automatic offers", "title": "Offers compete: the cart picks the best mix",
     "lines": [("CB-HZL-6", 5)],
     "why": "5 Hazelnut = ₹3,000. Any 3 for ₹1,499 saves ₹301; a Party Pack of 2 saves ₹121. Best: one of each "
            "(−₹422) = ₹2,578. Two Party Packs would save only ₹242.",
     "expect": {"offer_paise": 42_200, "total_paise": 2_57_800}},
    # --- packages ----------------------------------------------------------------------------------------
    {"id": "auto-duo", "group": "Packages", "title": "Separate items get the package price by themselves",
     "lines": [("CB-CLS-6", 1), ("CB-HZL-6", 1)],
     "why": "Classic ₹540 + Hazelnut ₹600 = ₹1,140; together they are the Cold Brew Duo, ₹1,050.",
     "expect": {"offer_paise": 9_000, "total_paise": 1_05_000}},
    {"id": "auto-party", "group": "Packages", "title": "Two of the same item: the Party Pack price",
     "lines": [("CB-CLS-6", 2)],
     "why": "2 × ₹540 = ₹1,080; the Classic Party Pack is ₹999.",
     "expect": {"offer_paise": 8_100, "total_paise": 99_900}},
    {"id": "auto-kit", "group": "Packages", "title": "A rule-made Brew Kit, assembled in the cart",
     "lines": [("GR-FRP-350", 1), ("BN-MED-250", 1)],
     "why": "₹1,199 + ₹399 = ₹1,598; the French Press Brew Kit is ₹1,369. Beans Fest alone would save only ₹39.90.",
     "expect": {"offer_paise": 22_900, "total_paise": 1_36_900}},
    {"id": "starter-and-b2g1", "group": "Packages", "title": "A package and buy-2-get-1 in the same cart",
     "lines": [("IN-100", 4), ("BN-MED-250", 1), ("CB-CLS-6", 1)],
     "why": "₹1,935 in all. One jar + beans + Classic make the Starter Kit (₹1,188 → ₹999, −₹189); the other three "
            "jars get one free (−₹249). Total ₹1,497.",
     "expect": {"offer_paise": 43_800, "total_paise": 1_49_700}},
    {"id": "tasting", "group": "Packages", "title": "Five singles become the Tasting Box",
     "lines": [("CB-CLS-6", 1), ("CB-HZL-6", 1), ("CB-VAN-6", 1), ("CB-MOC-6", 1), ("CB-OAT-6", 1)],
     "why": "₹3,020 for one of each flavour. The Tasting Box is ₹2,409 (−₹611); any 3 for ₹1,499 plus the Duo would "
            "save only ₹471.",
     "expect": {"offer_paise": 61_100, "total_paise": 2_40_900}},
    # --- coupons -------------------------------------------------------------------------------------------
    {"id": "brew15-wins", "group": "Coupons", "title": "BREW15 beats the Party Pack, so the coupon is used",
     "lines": [("CB-HZL-6", 2)], "coupon": "BREW15",
     "why": "₹1,200. The Party Pack would save ₹121; BREW15 (15%, not with offers) saves ₹180. Total ₹1,020.",
     "expect": {"offer_paise": 0, "coupon_paise": 18_000, "coupon_code": "BREW15", "total_paise": 1_02_000}},
    {"id": "brew15-not-better", "group": "Coupons", "title": "BREW15 loses to any-3-for-₹1,499, so the offer stays",
     "lines": [("CB-HZL-6", 3)], "coupon": "BREW15",
     "why": "₹1,800. Any 3 for ₹1,499 saves ₹301; BREW15 would save ₹270. The cart keeps the offer and says why.",
     "expect": {"offer_paise": 30_100, "coupon_paise": 0, "coupon_code": None, "notice": "coupon_not_better",
                "total_paise": 1_49_900}},
    {"id": "beans20-mix", "group": "Coupons", "title": "BEANS20 on the beans, buy 2 get 1 on the jars",
     "lines": [("BN-DRK-250", 2), ("IN-100", 3)], "coupon": "BEANS20",
     "why": "Beans ₹798 + jars ₹747 = ₹1,545. BEANS20 (20%, not with offers) beats Beans Fest (10%) on the beans: "
            "−₹159.60. The jars keep their offer: −₹249. Total ₹1,136.40.",
     "expect": {"offer_paise": 24_900, "coupon_paise": 15_960, "coupon_code": "BEANS20", "total_paise": 1_13_640}},
    {"id": "flat100", "group": "Coupons", "title": "FLAT100 adds to the offers (it combines)",
     "lines": [("CB-CLS-6", 1), ("CB-HZL-6", 1)], "coupon": "FLAT100",
     "why": "Duo price ₹1,050 is above ₹999, so ₹100 off as well: ₹950.",
     "expect": {"offer_paise": 9_000, "coupon_paise": 10_000, "total_paise": 95_000}},
    {"id": "bundle10", "group": "Coupons", "title": "BUNDLE10 on a package",
     "lines": [("PK-STARTER", 1)], "coupon": "BUNDLE10",
     "why": "Starter Kit ₹999, 10% off (up to ₹300) = −₹99.90: ₹899.10.",
     "expect": {"coupon_paise": 9_990, "total_paise": 89_910}},
    {"id": "bundle10-auto", "group": "Coupons", "title": "BUNDLE10 also counts items that formed a package",
     "lines": [("CB-CLS-6", 1), ("CB-HZL-6", 1)], "coupon": "BUNDLE10",
     "why": "Classic + Hazelnut = Duo price ₹1,050, and 10% off that: −₹105. Total ₹945.",
     "expect": {"offer_paise": 9_000, "coupon_paise": 10_500, "total_paise": 94_500}},
    {"id": "launch50", "group": "Coupons", "title": "A coupon can bring back shipping",
     "lines": [("CB-CLS-6", 1)], "coupon": "LAUNCH50",
     "why": "₹540 − ₹50 = ₹490, which is not above ₹499, so ₹49 shipping: ₹539 (still less than ₹540).",
     "expect": {"coupon_paise": 5_000, "shipping_paise": 4_900, "total_paise": 53_900}},
    {"id": "brew15-minimum", "group": "Coupons", "title": "BREW15 needs an order above ₹499",
     "lines": [("IN-100", 1)], "coupon": "BREW15",
     "why": "₹249 is below the minimum: the cart explains and checkout waits. ₹249 + ₹49 shipping.",
     "expect": {"problem": "coupon_minimum", "total_paise": 29_800}},
    {"id": "beans20-none", "group": "Coupons", "title": "BEANS20 without beans in the cart",
     "lines": [("CB-CLS-6", 1)], "coupon": "BEANS20",
     "why": "BEANS20 is for coffee beans only.", "expect": {"problem": "coupon_not_applicable", "total_paise": 54_000}},
    {"id": "expired", "group": "Coupons", "title": "DIWALI10 has expired", "lines": [("CB-CLS-6", 1)], "coupon": "DIWALI10",
     "why": "It ran in October and November 2025.", "expect": {"problem": "coupon_expired", "total_paise": 54_000}},
    {"id": "not-started", "group": "Coupons", "title": "SOON25 has not started", "lines": [("CB-CLS-6", 1)],
     "coupon": "SOON25", "why": "It starts in 10 days.", "expect": {"problem": "coupon_not_started", "total_paise": 54_000}},
    {"id": "used-up", "group": "Coupons", "title": "FIRST10 is used up", "lines": [("CB-CLS-6", 1)], "coupon": "FIRST10",
     "why": "It was for the first 10 customers.", "expect": {"problem": "coupon_used_up", "total_paise": 54_000}},
    {"id": "unknown", "group": "Coupons", "title": "A code that does not exist", "lines": [("CB-CLS-6", 1)],
     "coupon": "NOSUCH", "why": "Unknown codes are refused.", "expect": {"problem": "coupon_unknown", "total_paise": 54_000}},
    # --- shipping and payment --------------------------------------------------------------------------------
    {"id": "cod-fee", "group": "Shipping and payment", "title": "Cash on delivery adds ₹40",
     "lines": [("CB-CLS-6", 1)], "payment": "cod",
     "why": "₹540, free shipping, ₹40 cash-on-delivery fee: ₹580.", "expect": {"cod_fee_paise": 4_000, "total_paise": 58_000}},
    {"id": "cod-limit", "group": "Shipping and payment", "title": "Cash on delivery only up to ₹2,000",
     "lines": [("GR-MOKA-3", 2)], "payment": "cod",
     "why": "2 × ₹1,499 + ₹40 = ₹3,038: pay online instead.", "expect": {"problem": "cod_limit", "total_paise": 3_03_800}},
]


def compare(scenario, quote):
    """Differences between a quote (as the API returns it) and the scenario's hand-worked answer."""
    expect, wrong = scenario["expect"], []
    for key, value in expect.items():
        if key == "problem":
            got = [p["code"] for p in quote["problems"]]
            if value not in got:
                wrong.append(f"problem {value} expected, got {got}")
        elif key == "notice":
            got = [n["code"] for n in quote["notices"]]
            if value not in got:
                wrong.append(f"notice {value} expected, got {got}")
        elif quote.get(key) != value:
            wrong.append(f"{key}: expected {value}, got {quote.get(key)}")
    if "problem" not in expect and quote["problems"]:
        wrong.append(f"unexpected problems: {[p['code'] for p in quote['problems']]}")
    return wrong


def as_request(scenario):
    return {"lines": [{"sku": sku, "qty": qty} for sku, qty in scenario["lines"]],
            "coupon": scenario.get("coupon"), "payment": scenario.get("payment", "prepaid")}
