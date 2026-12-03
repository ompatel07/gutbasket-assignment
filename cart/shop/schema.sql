-- Standard SQL apart from the FTS5 search table, so the same tables work on Postgres (see README).
-- Money is integer paise. Checks repeat the rules the code enforces, as a last line of defence.

CREATE TABLE IF NOT EXISTS products (
    sku         TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    category    TEXT NOT NULL,
    price_paise INTEGER NOT NULL CHECK (price_paise > 0),
    mrp_paise   INTEGER NOT NULL CHECK (mrp_paise >= price_paise),
    stock       INTEGER NOT NULL CHECK (stock >= 0),
    active      INTEGER NOT NULL DEFAULT 1,
    description TEXT NOT NULL DEFAULT '',
    featured    INTEGER NOT NULL DEFAULT 0    -- 1: the shop's own range, shown first; 0: the wider catalog
);
CREATE INDEX IF NOT EXISTS products_by_category ON products (category, sku);
-- The shop's own range, without a full scan. Partial (only featured rows), so SQLite cannot pick it for
-- the wider catalog: a plain (featured, category, sku) index made listings read and sort all 5 lakh rows.
DROP INDEX IF EXISTS products_featured;
CREATE INDEX IF NOT EXISTS products_own_range ON products (category, sku) WHERE featured = 1;

-- Full-text search on SKU and name (the FTS5 table product_search) is created by shop/db.py, which
-- falls back to plain LIKE matching on a SQLite built without FTS5.

-- A package: several SKUs sold together at one price. It has no stock of its own; buying it takes
-- stock from each of its components.
CREATE TABLE IF NOT EXISTS bundles (
    sku         TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    price_paise INTEGER NOT NULL CHECK (price_paise > 0),
    active      INTEGER NOT NULL DEFAULT 1,
    description TEXT NOT NULL DEFAULT '',
    rule        TEXT,                         -- the rule that generated it (shop/packages.py); NULL = made by hand
    off_bp      INTEGER,                      -- the rule's discount in basis points; NULL = made by hand
    CHECK (rule IS NULL OR off_bp BETWEEN 1 AND 9000)
);
CREATE TABLE IF NOT EXISTS bundle_items (
    bundle_sku TEXT NOT NULL REFERENCES bundles (sku),
    sku        TEXT NOT NULL REFERENCES products (sku),
    qty        INTEGER NOT NULL CHECK (qty > 0),
    PRIMARY KEY (bundle_sku, sku)
);
CREATE INDEX IF NOT EXISTS bundle_items_by_sku ON bundle_items (sku);  -- "which packages contain this item?"

-- Automatic offers: no code needed, each with its own dates. A unit gets at most one automatic offer.
--   bxgy:    in every set of buy + get units, the cheapest `get` are free
--   mix:     any `size` units for price_paise ("any 3 for ₹1,499")
--   percent: basis_points off each unit (1000 = 10%)
-- An offer covers the SKUs in offer_items, and every product of `category` if it is set.
CREATE TABLE IF NOT EXISTS offers (
    id           TEXT PRIMARY KEY,
    label        TEXT NOT NULL,
    kind         TEXT NOT NULL CHECK (kind IN ('bxgy', 'mix', 'percent')),
    buy          INTEGER NOT NULL DEFAULT 0,
    get          INTEGER NOT NULL DEFAULT 0,
    size         INTEGER NOT NULL DEFAULT 0,
    price_paise  INTEGER NOT NULL DEFAULT 0,
    basis_points INTEGER NOT NULL DEFAULT 0,
    category     TEXT,
    starts_at    TEXT,                         -- ISO 8601 UTC, NULL = no start
    ends_at      TEXT,                         -- ISO 8601 UTC, NULL = no end
    active       INTEGER NOT NULL DEFAULT 1,
    CHECK (kind != 'bxgy' OR (buy > 0 AND get > 0)),
    CHECK (kind != 'mix' OR (size > 1 AND price_paise > 0)),
    CHECK (kind != 'percent' OR basis_points BETWEEN 1 AND 9999)
);
CREATE TABLE IF NOT EXISTS offer_items (
    offer_id TEXT NOT NULL REFERENCES offers (id),
    sku      TEXT NOT NULL REFERENCES products (sku),
    PRIMARY KEY (offer_id, sku)
);

CREATE TABLE IF NOT EXISTS coupons (
    code             TEXT PRIMARY KEY,            -- stored in capitals
    kind             TEXT NOT NULL CHECK (kind IN ('percent', 'flat')),
    value            INTEGER NOT NULL CHECK (value > 0),  -- basis points for percent, paise for flat
    max_discount     INTEGER,                     -- cap in paise for percent coupons, NULL = no cap
    order_above      INTEGER NOT NULL DEFAULT 0,  -- the order must be ABOVE this, in paise
    applies_kind     TEXT NOT NULL DEFAULT 'all' CHECK (applies_kind IN ('all', 'category', 'skus', 'bundles')),
    applies_value    TEXT NOT NULL DEFAULT '',    -- the category, or SKUs separated by commas
    combinable       INTEGER NOT NULL DEFAULT 0,  -- 0: not on items that already have an offer or package price
    starts_at        TEXT,                        -- ISO 8601 UTC, NULL = no start
    ends_at          TEXT,                        -- ISO 8601 UTC, NULL = no end
    max_uses         INTEGER,                     -- NULL = unlimited
    used_count       INTEGER NOT NULL DEFAULT 0 CHECK (used_count >= 0),
    per_customer     INTEGER,                     -- NULL = unlimited
    active           INTEGER NOT NULL DEFAULT 1,
    CHECK (max_uses IS NULL OR used_count <= max_uses)
);

CREATE TABLE IF NOT EXISTS orders (
    id              TEXT PRIMARY KEY,
    idempotency_key TEXT NOT NULL UNIQUE,         -- a retried checkout returns the same order
    request_hash    TEXT NOT NULL,                -- the same key with a different cart is refused
    customer_id     TEXT NOT NULL,
    subtotal_paise  INTEGER NOT NULL,
    offer_paise     INTEGER NOT NULL,
    coupon_paise    INTEGER NOT NULL,
    shipping_paise  INTEGER NOT NULL,
    cod_fee_paise   INTEGER NOT NULL,
    total_paise     INTEGER NOT NULL CHECK (total_paise >= 0),
    coupon_code     TEXT,
    payment         TEXT NOT NULL CHECK (payment IN ('prepaid', 'cod')),
    status          TEXT NOT NULL DEFAULT 'placed',
    created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS orders_by_customer ON orders (customer_id, created_at);

CREATE TABLE IF NOT EXISTS order_lines (
    order_id     TEXT NOT NULL REFERENCES orders (id),
    line_no      INTEGER NOT NULL,
    sku          TEXT NOT NULL,
    name         TEXT NOT NULL,
    kind         TEXT NOT NULL,
    qty          INTEGER NOT NULL CHECK (qty > 0),
    unit_paise   INTEGER NOT NULL,
    offer_paise  INTEGER NOT NULL,
    coupon_paise INTEGER NOT NULL,
    total_paise  INTEGER NOT NULL,
    notes        TEXT NOT NULL DEFAULT '',     -- the offers and coupon applied, for the receipt
    PRIMARY KEY (order_id, line_no)
);

CREATE TABLE IF NOT EXISTS coupon_redemptions (
    order_id    TEXT PRIMARY KEY REFERENCES orders (id),
    code        TEXT NOT NULL REFERENCES coupons (code),
    customer_id TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS redemptions_by_customer ON coupon_redemptions (code, customer_id);
