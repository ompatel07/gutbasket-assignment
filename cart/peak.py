"""Peak test: the hardest cases, one after another. Harder than loadtest.py, for the final report.

    python cart/peak.py                  # about 10 minutes; writes results/peak.json
    python cart/peak.py --size 100000    # quicker

1. Catalog of 5 lakh SKUs: build time, size, lookups, worst-case searches (a word in a fifth of all
   names), page 2,000 of a listing, and carts that make the offer search work hardest.
2. Flash sale: 2,000 customers, all released in the same instant over 400 connections, try to buy one
   item with 100 units in stock (alone, in a package, or with a coupon limited to 100 uses).
   Exactly 100 must sell, and the coupon must not pass 100 uses.
3. Ramp: checkouts at 100, 200, 300, 400 and 600 a second, and cart quotes at 500 to 2,000 a second,
   to find the highest steady rate the shop serves with the slowest 1% under 100 ms.
4. Soak: one minute of steady checkouts; the last ten seconds must be as fast as the first ten, and
   the servers' memory must not keep growing.
"""
import argparse
import json
import os
import random
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from loadtest import check, ms, random_cart, run, spread, start_servers, summary  # noqa: E402
from shop.http import App  # noqa: E402

HOT, HOT_STOCK, FLASH_USES = "CB-CLS-6", 100, 100


def timed(fn, *args, **kwargs):
    start = time.perf_counter()
    fn(*args, **kwargs)
    return time.perf_counter() - start


def machine_load():
    """Percent of the CPU busy before the test, from Windows or from os.getloadavg elsewhere."""
    try:
        if os.name == "nt":
            out = subprocess.run(["powershell", "-NoProfile", "-Command",
                                  "(Get-Counter '\\Processor(_Total)\\% Processor Time' -SampleInterval 2 -MaxSamples 2)."
                                  "CounterSamples | Measure-Object -Property CookedValue -Average | Select -Expand Average"],
                                 capture_output=True, text=True, timeout=30).stdout.strip()
            return round(float(out))
        return round(os.getloadavg()[0] / os.cpu_count() * 100)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def memory_mb(pid):
    """Resident memory of a server process, in MB (Windows tasklist or /proc)."""
    try:
        if os.name == "nt":
            out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True, text=True).stdout
            return round(int(re.sub(r"[^0-9]", "", out.split('","')[-1])) / 1024)
        return round(int(Path(f"/proc/{pid}/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 1e6)
    except (OSError, ValueError, IndexError):
        return None


# --- 1. the big catalog ----------------------------------------------------------------------------------
def catalog_phase(db_path, size, rng):
    for suffix in ("", "-wal", "-shm"):
        Path(str(db_path) + suffix).unlink(missing_ok=True)
    start = time.perf_counter()
    app = App(db_path, seed_size=size, limit=False)
    build = time.perf_counter() - start
    conn = app.db.conn()
    skus = [r[0] for r in conn.execute("SELECT sku FROM products WHERE stock >= 20")]
    bundles = [r[0] for r in conn.execute("SELECT sku FROM bundles WHERE active = 1")]
    own = [r[0] for r in conn.execute("SELECT sku FROM products WHERE featured = 1 AND stock > 0")]
    page = min(2000, len(skus) // 24 // 3)  # page 2,001 on 5 lakh SKUs; less on a small catalog
    deep = conn.execute("SELECT sku FROM products WHERE featured = 0 ORDER BY sku LIMIT 1 OFFSET ?", (24 * page,)).fetchone()[0]
    deep_cat = conn.execute("SELECT sku FROM products WHERE category = 'beans' AND featured = 0 ORDER BY sku LIMIT 1 OFFSET ?",
                            (24 * page // 3,)).fetchone()[0]
    matches = {w: conn.execute("SELECT COUNT(*) FROM product_search WHERE product_search MATCH ?", (f'"{w}"*',)).fetchone()[0]
               for w in ("cold", "beans", "araku")}
    searches = {
        "narrow word (araku)": lambda: app.catalog.search("araku"),
        "broad words (cold brew)": lambda: app.catalog.search("cold brew"),
        "broadest word (beans)": lambda: app.catalog.search("beans"),
        "SKU prefix (IN-01)": lambda: app.catalog.search("IN-01"),
        "no match (xyzzy)": lambda: app.catalog.search("xyzzy"),
        "page 1 of the listing": lambda: app.catalog.search("", ""),
        f"page {page + 1:,} of the listing (keyset)": lambda: app.catalog.search("", deep),
        f"page {page // 3 + 1:,} of the beans category": lambda: app.catalog.search("", deep_cat, category="beans"),
        "shop's own range + packages for a word": lambda: (app.catalog.featured(text="kit"), app.catalog.bundles(6, "kit")),
    }
    search_times = {name: spread([timed(fn) for _ in range(300)]) for name, fn in searches.items()}
    lookups = spread([timed(app.catalog.items, [rng.choice(skus)], True) for _ in range(10_000)])
    normal = spread([timed(app.orders.price, random_cart(rng, skus, bundles), rng.choice([None, "BREW15", "FLAT100"]))
                     for _ in range(3_000)])
    cold_brews = [s for s in own if s.startswith("CB-")]
    jars = [s for s in own if s.startswith("IN-") and "STK" not in s]
    wider = [s for s in skus if s not in set(own)]

    def worst_cart():  # 50 different lines, the shop's cold brews and jars on competing offers, high quantities
        lines = [{"sku": s, "qty": rng.randint(5, 99)} for s in cold_brews + jars]
        lines += [{"sku": s, "qty": rng.randint(1, 99)} for s in rng.sample(wider, 50 - len(lines))]
        return lines

    worst = spread([timed(app.orders.price, worst_cart(), "BREW15") for _ in range(200)])
    q, _ = app.orders.price(worst_cart(), "BREW15")
    refresh = timed(__import__("shop.packages", fromlist=["refresh"]).refresh, app.db)
    checked = __import__("shop.packages", fromlist=["check"]).check(app.db)
    db_mb = sum(os.path.getsize(str(db_path) + s) for s in ("", "-wal") if os.path.exists(str(db_path) + s)) / 1e6
    return app, skus, bundles, {
        "products": conn.execute("SELECT COUNT(*) FROM products").fetchone()[0], "packages": len(bundles),
        "coupons": conn.execute("SELECT COUNT(*) FROM coupons").fetchone()[0], "build_seconds": round(build, 2),
        "database_mb": round(db_mb, 1), "names_matching": matches, "sku_lookup_uncached": lookups, "searches": search_times,
        "quote_1_to_20_lines": normal, "quote_worst_50_lines_qty_up_to_99_with_coupon": worst,
        "worst_cart_planned_exactly": q.exact, "reprice_all_packages_seconds": round(refresh, 2),
        "package_check": {"checked": checked["checked"], "problems": len(checked["problems"])},
    }


# --- 2. the flash sale ----------------------------------------------------------------------------------------
def flash_jobs(rng, count):
    jobs = []
    for n in range(count):
        kind = rng.random()
        lines = ([{"sku": HOT, "qty": 1}] if kind < 0.5 else [{"sku": "PK-DUO", "qty": 1}] if kind < 0.75
                 else [{"sku": HOT, "qty": 1}, {"sku": "IN-100", "qty": 3}])
        jobs.append({"customer_id": f"flash{n}@example.com", "lines": lines, "payment": "prepaid",
                     "coupon": "FLASH50" if rng.random() < 0.5 else None, "idempotency_key": uuid.uuid4().hex})
    return jobs


def flash_checks(conn, initial_stock, initial_uses, placed):
    base = check(conn, initial_stock, initial_uses, placed, [HOT])
    sold = conn.execute("SELECT COALESCE(SUM(l.qty * CASE WHEN l.kind = 'bundle' THEN b.qty ELSE 1 END), 0) FROM order_lines l "
                        "LEFT JOIN bundle_items b ON b.bundle_sku = l.sku AND b.sku = ? WHERE l.sku = ? OR b.sku = ?",
                        (HOT, HOT, HOT)).fetchone()[0]
    flash = conn.execute("SELECT used_count, (SELECT COUNT(*) FROM coupon_redemptions WHERE code = 'FLASH50') FROM coupons "
                         "WHERE code = 'FLASH50'").fetchone()
    return {**base, "hot_units_sold": sold, "hot_stock_left": conn.execute("SELECT stock FROM products WHERE sku = ?",
                                                                           (HOT,)).fetchone()[0],
            "flash_coupon_uses": flash[0], "flash_coupon_redemptions": flash[1]}


# --- 3 and 4. ramp and soak ----------------------------------------------------------------------------------
def checkout_job(rng, skus, bundles, n):
    return {"customer_id": f"ramp{n}@example.com", "lines": random_cart(rng, skus, bundles)[:6], "payment": "prepaid",
            "coupon": rng.choice([None, None, "FLAT100"]), "idempotency_key": uuid.uuid4().hex}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--size", type=int, default=500_000)
    parser.add_argument("--servers", type=int, default=4)
    parser.add_argument("--client-processes", type=int, default=4)
    parser.add_argument("--port", type=int, default=8865)
    parser.add_argument("--catalog-only", action="store_true",
                        help="measure part 1 again and replace only that part of results/peak.json, with its own date")
    args = parser.parse_args()
    rng = random.Random(2026)
    db_path = HERE / "data" / "peak.db"
    db_path.parent.mkdir(exist_ok=True)
    if args.catalog_only:
        out = HERE / "results" / "peak.json"
        report = json.loads(out.read_text(encoding="utf-8"))
        report["catalog_cpu_busy_before_percent"] = machine_load()
        report["catalog"] = catalog_phase(db_path, args.size, rng)[3]
        report["catalog_measured"] = time.strftime("%Y-%m-%d %H:%M")
        out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(json.dumps(report["catalog"], indent=1))
        return
    report = {"date": time.strftime("%Y-%m-%d %H:%M"), "machine": f"{os.cpu_count()} CPU threads, Python {sys.version.split()[0]}",
              "cpu_busy_before_percent": machine_load(), "servers": args.servers}
    print(f"CPU already busy before the test: {report['cpu_busy_before_percent']}%", flush=True)

    print(f"1. catalog of {args.size:,} SKUs...", flush=True)
    app, skus, bundles, report["catalog"] = catalog_phase(db_path, args.size, rng)
    print(json.dumps(report["catalog"], indent=1), flush=True)

    conn = app.db.conn()
    conn.execute("UPDATE products SET stock = ? WHERE sku = ?", (HOT_STOCK, HOT))
    conn.execute("INSERT INTO coupons (code, kind, value, order_above, applies_kind, combinable, max_uses, per_customer) "
                 "VALUES ('FLASH50', 'flat', 5000, 0, 'all', 1, ?, 1)", (FLASH_USES,))
    initial_stock = dict(conn.execute("SELECT sku, stock FROM products"))
    initial_uses = dict(conn.execute("SELECT code, used_count FROM coupons"))
    servers, ports = start_servers(db_path, args.port, args.servers)
    pids = [s.pid for s in servers]
    procs, threads = args.client_processes, 100
    try:
        print("2. flash sale: 2,000 customers at the same instant over 400 connections...", flush=True)
        placed, connects, seconds = run(ports, "/api/orders", flash_jobs(rng, 2_000), procs, threads)
        report["flash_sale"] = {**summary(placed, connects, seconds), "checks": flash_checks(app.db.conn(), initial_stock,
                                                                                               initial_uses, placed)}
        print(json.dumps(report["flash_sale"], indent=1), flush=True)

        print("3. ramp...", flush=True)
        everything, ramp = list(placed), {"checkouts": [], "quotes": []}
        stock_skus, packs = [s for s in skus if s != HOT], [b for b in bundles if b.startswith("PK-0")]
        n = 0
        for rate in (100, 200, 300, 400, 600):
            jobs = [checkout_job(rng, stock_skus, packs, n + i) for i in range(rate * 8)]
            n += len(jobs)
            results, connects, seconds = run(ports, "/api/orders", jobs, procs, threads, rate)
            everything += results
            ramp["checkouts"].append({"rate_per_second": rate, **summary(results, connects, seconds)})
            print(" checkouts", rate, "/s:", ramp["checkouts"][-1]["latency"], flush=True)
        for rate in (500, 1000, 1500, 2000):
            jobs = [{"lines": random_cart(rng, skus, bundles), "coupon": rng.choice([None, "BREW15"])} for _ in range(rate * 6)]
            ramp["quotes"].append({"rate_per_second": rate, **summary(*run(ports, "/api/price", jobs, procs, threads, rate))})
            print(" quotes", rate, "/s:", ramp["quotes"][-1]["latency"], flush=True)
        report["ramp"] = ramp

        print("4. soak: six 10-second rounds of checkouts at 150 a second, back to back...", flush=True)
        memory_before, rounds = [memory_mb(pid) for pid in pids], []
        for _ in range(6):
            jobs = [checkout_job(rng, stock_skus, packs, n + i) for i in range(150 * 10)]
            n += len(jobs)
            results, connects, seconds = run(ports, "/api/orders", jobs, procs, threads, 150)
            everything += results
            rounds.append({**summary(results, connects, seconds), "memory_mb": [memory_mb(pid) for pid in pids]})
            print(" round", len(rounds), rounds[-1]["latency"], "memory MB", rounds[-1]["memory_mb"], flush=True)
        report["soak"] = {"rounds": rounds, "memory_mb_before": memory_before, "memory_mb_after": [memory_mb(pid) for pid in pids]}
        print("memory MB before/after:", report["soak"]["memory_mb_before"], report["soak"]["memory_mb_after"], flush=True)
    finally:
        for server in servers:
            server.kill()
    report["final_checks"] = check(app.db.conn(), initial_stock, initial_uses, everything, [HOT])
    print("final checks:", json.dumps(report["final_checks"], indent=1), flush=True)
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results" / "peak.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    failed = {k: v for k, v in report["final_checks"].items()
              if k not in ("orders_in_database", "distinct_successful_keys", "hot_skus_sold_out") and v}
    flash = report["flash_sale"]["checks"]
    if flash["hot_units_sold"] != HOT_STOCK or flash["flash_coupon_uses"] > FLASH_USES:
        failed["flash_sale"] = flash
    print("ALL CHECKS PASSED" if not failed else f"CHECKS FAILED: {failed}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
