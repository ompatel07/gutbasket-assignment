"""Search at scale: pages never repeat or skip, the shop's own range matches like the index, and every
catalog query uses an index instead of reading or sorting the whole table (checked in the query plan,
which does not depend on how fast the machine is)."""
import pytest

from shop.catalog import has_words


def all_pages(app, text, limit=7):
    seen, after = [], ""
    while True:
        page = app.catalog.search(text, after, limit)
        if not page:
            return seen
        seen += [i.sku for i in page]
        after = page[-1].sku


@pytest.mark.parametrize("text", ["cold", "beans dark", "instant", "lot", "x"])
def test_word_search_pages_cover_every_match_once(app, text):
    conn = app.db.conn()
    expected = {r[0] for r in conn.execute(
        "SELECT p.sku FROM product_search s JOIN products p ON p.rowid = s.rowid WHERE product_search MATCH ? "
        "AND p.featured = 0 AND p.active = 1", (" ".join(f'"{w}"*' for w in text.split()),))}
    seen = all_pages(app, text)
    assert len(seen) == len(set(seen)) and set(seen) == expected


def test_an_unknown_cursor_ends_the_list(app):
    assert app.catalog.search("cold", "NO-SUCH-SKU") == []


@pytest.mark.parametrize("text", ["hazelnut", "cold brew", "CB", "beans 250", "kit", "decaf", "ins", "french press", "zzz"])
def test_own_range_matches_exactly_like_the_search_index(app, text):
    by_index = {r[0] for r in app.db.conn().execute(
        "SELECT p.sku FROM product_search s JOIN products p ON p.rowid = s.rowid WHERE product_search MATCH ? "
        "AND p.featured = 1", (" ".join(f'"{w}"*' for w in text.split()),))}
    assert {i.sku for i in app.catalog.featured(text=text)} == by_index


def test_word_prefix_rule():
    class Item:
        sku, name = "CB-HZL-6", "Hazelnut Cold Brew (6 × 200 ml)"
    assert has_words(Item, "haz cold") and has_words(Item, "cb hzl") and has_words(Item, "200")
    assert not has_words(Item, "nut") and not has_words(Item, "hazelnut tea")


def plan(app, sql, args):
    return " | ".join(r[3] for r in app.db.conn().execute("EXPLAIN QUERY PLAN " + sql, args))


def test_no_catalog_query_reads_or_sorts_the_whole_table(app, monkeypatch):
    """The queries the shop runs, captured as it runs them, then explained by SQLite."""
    seen = []
    conn = app.db.conn()
    real_execute = conn.execute

    class Spy:
        def __getattr__(self, name):
            return getattr(conn, name)

        def execute(self, sql, args=()):
            if sql.lstrip().upper().startswith("SELECT"):
                seen.append((sql, list(args)))
            return real_execute(sql, args)

    monkeypatch.setattr(app.db, "conn", lambda: Spy())
    app.catalog.search("cold brew")
    app.catalog.search("cold brew", app.catalog.search("cold brew")[-1].sku)
    app.catalog.search("")
    app.catalog.search("", "BN-000100", category="beans")
    app.catalog.search("IN-00")
    app.catalog.featured()
    app.catalog.featured("beans")
    app.catalog.featured(text="cold")
    bad = []
    for sql, args in seen:
        p = plan(app, sql, args)
        own_range = "featured = 1" in sql  # a few dozen rows: sorting them is fine, if read through their index
        if own_range and "products_own_range" not in p:
            bad.append(f"own range without its index: {sql[:70]} -> {p}")
        if not own_range and "USE TEMP B-TREE" in p:
            bad.append(f"sorts the matches: {sql[:70]} -> {p}")
        if "SCAN products" in p and "USING" not in p:
            bad.append(f"reads the whole table: {sql[:70]} -> {p}")
    assert not bad, bad


@pytest.mark.parametrize("args", [("", ""), ("", "BN-000100"), ("IN-00", ""), ("IN-00", "IN-000050")])
def test_listings_and_sku_prefixes_walk_the_primary_key(app, args):
    """A plain index on (featured, ...) once made SQLite list the wider catalog by reading and sorting
    every row (300 ms on 5 lakh SKUs). The listing must walk the SKU index and stop after a page."""
    seen = []
    conn = app.db.conn()
    real_execute = conn.execute

    class Spy:
        def __getattr__(self, name):
            return getattr(conn, name)

        def execute(self, sql, params=()):
            seen.append((sql, list(params)))
            return real_execute(sql, params)

    app.db.conn = lambda: Spy()
    app.catalog.search(*args)
    sql, params = next((s, p) for s, p in seen if "ORDER BY sku LIMIT" in s)
    p = plan(app, sql, params)
    assert "sqlite_autoindex_products_1" in p and "TEMP B-TREE" not in p, p
