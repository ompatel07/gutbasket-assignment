"""The Shopify export: every payload fits the Admin API input types, and the rules map as described."""
import json

from shop.shopify import AUTO_APP, AUTO_BXGY, BUNDLE, CODE_BASIC, check_fields, plan


def step(result, what):
    return next(s for s in result["steps"] if s["what"] == what)


def test_the_demo_shop_exports_without_schema_problems(app):
    result = plan(app.db)
    assert result["summary"]["schema_problems"] == []
    kinds = [s["mutation"] for s in result["steps"]]
    assert kinds.count(BUNDLE) == 14 and kinds.count(AUTO_BXGY) == 1 and kinds.count(AUTO_APP) == 1
    codes = {s["what"] for s in result["steps"] if s["mutation"] == CODE_BASIC}
    assert "Coupon BREW15" in codes and "Coupon DIWALI10" not in codes  # expired coupons are left out
    assert not any(s["what"].startswith("Coupon PROMO") for s in result["steps"])
    assert "sku:CB-CLS-6" in result["lookup"]["variables"]["q"]


def test_brew15_maps_to_a_code_discount(app):
    data = step(plan(app.db), "Coupon BREW15")["variables"]["input"]
    assert data["customerGets"]["value"] == {"percentage": 0.15} and data["customerGets"]["items"] == {"all": True}
    assert data["minimumRequirement"] == {"subtotal": {"greaterThanOrEqualToSubtotal": "499.01"}}  # "above ₹499"
    assert data["appliesOncePerCustomer"] is True and data["combinesWith"]["productDiscounts"] is False


def test_what_shopify_cannot_copy_is_said(app):
    result = plan(app.db)
    assert any("Cap of 500.00" in n for n in step(result, "Coupon BEANS20")["notes"])
    assert step(result, "Coupon FIRST10")["variables"]["input"]["usageLimit"] == 0  # all 10 uses made already
    config = json.loads(step(result, "Discount Function config")["variables"]["input"]["metafields"][0]["value"])
    assert [m["id"] for m in config["mix"]] == ["CB-ANY3"] and len(config["packages"]) == 14


def test_buy_2_get_1_maps_to_an_automatic_bxgy(app):
    data = step(plan(app.db), "Offer B2G1-INSTANT")["variables"]["input"]
    assert data["customerBuys"]["value"] == {"quantity": "2"}
    assert data["customerGets"]["value"] == {"discountOnQuantity": {"quantity": "1", "effect": {"percentage": 1.0}}}


def test_store_ids_replace_the_placeholders(app):
    first = plan(app.db)
    ids = {"variants": {}, "products": {}, "collections": {}}
    for name in first["summary"]["placeholders"]:
        kind, key = name.split(":", 1)
        ids[kind][key] = f"gid://shopify/Thing/{abs(hash(name)) % 10**9}"
    again = plan(app.db, ids)
    assert again["summary"]["placeholders"] == [] and "REPLACE-" not in json.dumps(again["steps"])


def test_the_field_check_catches_mistakes():
    assert check_fields({"title": "x", "discountPercent": 5}, "DiscountCodeBasicInput") == [
        "input.discountPercent: not a field of DiscountCodeBasicInput"]
    assert check_fields({"customerGets": {"items": {"all": True, "collections": {"add": []}}}}, "DiscountCodeBasicInput") == [
        "input.customerGets.items: DiscountItemsInput takes exactly one field"]
