"""Proves the cart stays fast and correct with a big catalog and many orders at the same moment.

    python cart/loadtest.py                       # 1 lakh SKUs, 10,000 quotes, 10,000 checkouts, 200 at a time
    python cart/loadtest.py --size 20000 --orders 2000 --workers 100   # quicker

Phase 1, big catalog (in process): build the catalog, then time fresh SKU lookups, searches and cart
quotes. Phase 2, many orders at once (over HTTP, server in its own process): 200 clients send cart
quotes, then checkouts designed to collide: hot SKUs with little stock, a coupon with few uses, BREW15
with repeat customers, and double-clicked checkouts. Then it checks from the database that nothing
was oversold, no coupon was over-used, no retry made a second order, and every total adds up.
Writes results/loadtest.json and the results block in README.md.
"""
import argparse
import http.client
import json
import multiprocessing
import os
import random
import re
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from shop.http import App  # noqa: E402

HOT_SKUS, HOT_STOCK, LIMITED_COUPON_USES = 20, 50, 200


def ms(seconds):
    return round(seconds * 1000, 2)


def spread(samples):
    """Typical and worst-case times, in milliseconds."""
    s = sorted(samples)
    pick = lambda q: s[min(len(s) - 1, int(q * len(s)))]
    return {"count": len(s), "p50_ms": ms(pick(0.50)), "p95_ms": ms(pick(0.95)), "p99_ms": ms(pick(0.99)), "max_ms": ms(s[-1])}


def timed(fn, *args):
    start = time.perf_counter()
    fn(*args)
    return time.perf_counter() - start


# --- phase 1: big catalog -------------------------------------------------------------------------
def big_catalog(db_path, size, rng):
    for suffix in ("", "-wal", "-shm"):
        Path(str(db_path) + suffix).unlink(missing_ok=True)
    start = time.perf_counter()
    app = App(db_path, seed_size=size, limit=False)
    seconds = time.perf_counter() - start
    conn = app.db.conn()
    skus = [r[0] for r in conn.execute("SELECT sku FROM products WHERE stock >= 20")]
    bundles = [r[0] for r in conn.execute("SELECT sku FROM bundles")]
    words = ["cold brew", "hazelnut", "chikmagalur dark", "instant vanilla", "french press", "grinder copper", "mocha", "beans 1 kg"]
    prefixes = ["IN-00", "BN-01", "CB-02", "GR-03", "PK-0"]
    lookups = [timed(app.catalog.items, [rng.choice(skus)], True) for _ in range(10_000)]
    searches = [timed(app.catalog.search, rng.choice(words + prefixes)) for _ in range(2_000)]
    quotes = [timed(app.orders.price, random_cart(rng, skus, bundles), rng.choice([None, "BREW15", "FLAT100", "BUNDLE10"]))
              for _ in range(5_000)]
    db_mb = sum(os.path.getsize(str(db_path) + s) for s in ("", "-wal") if os.path.exists(str(db_path) + s)) / 1e6
    return app, skus, bundles, {
        "products": conn.execute("SELECT COUNT(*) FROM products").fetchone()[0],
        "packages": len(bundles), "coupons": conn.execute("SELECT COUNT(*) FROM coupons").fetchone()[0],
        "build_seconds": round(seconds, 2), "database_mb": round(db_mb, 1),
        "sku_lookup": spread(lookups), "search": spread(searches), "cart_quote_1_to_20_lines": spread(quotes),
    }


def random_cart(rng, skus, bundles, hot=()):
    lines = [{"sku": rng.choice(skus), "qty": rng.randint(1, 3)} for _ in range(rng.randint(1, 20))]
    if rng.random() < 0.3:
        lines.append({"sku": rng.choice(bundles), "qty": 1})
    if hot and rng.random() < 0.3:
        lines.append({"sku": rng.choice(hot), "qty": rng.randint(1, 2)})
    return lines


# --- phase 2: many orders at once, over HTTP --------------------------------------------------------
def start_servers(db_path, first_port, count):
    """`count` server processes on one database file, like app servers behind a load balancer."""
    ports = list(range(first_port, first_port + count))
    procs = [subprocess.Popen([sys.executable, str(HERE / "dev_server.py"), "--db", str(db_path), "--port", str(port),
                               "--size", "0", "--no-limit", "--no-static"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
             for port in ports]
    for port in ports:
        for _ in range(200):
            try:
                c = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
                c.request("GET", "/api/health")
                if c.getresponse().status == 200:
                    break
            except OSError:
                time.sleep(0.1)
        else:
            for p in procs:
                p.kill()
            raise RuntimeError(f"server on port {port} did not start")
    return procs, ports


def send(conn, port, path, body):
    """(conn, (status, error code, seconds, server ms, idempotency key, order id)), reconnecting once if needed."""
    data = json.dumps(body)
    for _ in range(2):
        try:
            start = time.perf_counter()
            conn.request("POST", path, data, {"content-type": "application/json"})
            resp = conn.getresponse()
            payload = json.loads(resp.read())
            seconds = time.perf_counter() - start
            server_ms = float((resp.getheader("server-timing") or "app;dur=0").split("dur=")[1])
            return conn, (resp.status, payload.get("error", {}).get("code"), seconds, server_ms,
                          body.get("idempotency_key"), (payload.get("order") or {}).get("id"))
        except (http.client.HTTPException, OSError):
            conn.close()
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    raise RuntimeError("connection failed twice")


def client_process(ports, path, jobs, threads, start_line, out, interval=None):
    """One client process with `threads` threads, each on its own keep-alive connection to one server.
    All connections are opened first; then every thread in every process starts at the same moment.
    interval=None: send without pause (capacity). Otherwise each thread sends one request every
    `interval` seconds, and the time is measured from when the request was due, so falling behind counts."""
    connects, results, lock = [], [], threading.Lock()
    clock = {}
    gate = threading.Barrier(threads, action=lambda: (start_line.wait(), clock.setdefault("start", time.time())))

    def worker(i):
        port = ports[i % len(ports)]
        began = time.perf_counter()
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
        conn.request("GET", "/api/health")
        conn.getresponse().read()
        connected = time.perf_counter() - began
        if jobs:  # one untimed quote warms this server's cache and the database file, as on a live server
            conn, _ = send(conn, port, "/api/price", {"lines": jobs[i % len(jobs)]["lines"]})
        gate.wait()
        mine, first = [], time.perf_counter() + (interval or 0) * i / threads  # spread the threads' start
        for n, body in enumerate(jobs[i::threads]):
            due = first + n * interval if interval else time.perf_counter()
            time.sleep(max(0.0, due - time.perf_counter()))
            conn, result = send(conn, port, path, body)
            if interval:  # counted from when the request was due, not from when it finally went out
                result = result[:2] + (max(result[2], time.perf_counter() - due),) + result[3:]
            mine.append(result)
        with lock:
            connects.append(connected)
            results.extend(mine)

    pool = [threading.Thread(target=worker, args=(i,)) for i in range(threads)]
    for t in pool:
        t.start()
    for t in pool:
        t.join()
    out.put((results, connects, clock["start"], time.time()))


def run(ports, path, jobs, processes, threads, rate=None):
    """Spreads the jobs over client processes and returns (results, connect times, seconds).
    rate: requests per second in total, sent at a steady pace; None sends as fast as possible."""
    ctx = multiprocessing.get_context("spawn")
    start_line, out = ctx.Barrier(processes), ctx.Queue()
    interval = processes * threads / rate if rate else None
    procs = [ctx.Process(target=client_process, args=(ports, path, jobs[n::processes], threads, start_line, out, interval))
             for n in range(processes)]
    for p in procs:
        p.start()
    parts = [out.get() for _ in procs]
    for p in procs:
        p.join()
    results = [r for part in parts for r in part[0]]
    connects = [c for part in parts for c in part[1]]
    return results, connects, max(p[3] for p in parts) - min(p[2] for p in parts)


def summary(results, connects, seconds):
    codes = {}
    for status, code, *_ in results:
        key = str(status) if status in (200, 201) else f"{status} {code}"
        codes[key] = codes.get(key, 0) + 1
    return {"requests": len(results), "seconds": round(seconds, 2), "per_second": round(len(results) / seconds),
            "latency": spread([r[2] for r in results]), "server_time": spread([r[3] / 1000 for r in results]),
            "first_connection": spread(connects), "outcomes": dict(sorted(codes.items()))}


def checkout_jobs(rng, count, skus, bundles, hot):
    customers = [f"cust{n}@example.com" for n in range(count // 2)]   # repeat customers: BREW15 once each
    jobs = []
    for _ in range(count):
        coupon = rng.choices([None, "BREW15", "LAUNCH50", "FLAT100", "BUNDLE10"], [50, 25, 10, 10, 5])[0]
        jobs.append({"customer_id": rng.choice(customers), "lines": random_cart(rng, skus[:5000], bundles[:200], hot)[:8],
                     "coupon": coupon, "payment": "cod" if rng.random() < 0.15 else "prepaid",
                     "idempotency_key": uuid.uuid4().hex})
    jobs += [dict(job) for job in rng.sample(jobs, count // 20)]   # 5% double-clicked: same key, same cart
    rng.shuffle(jobs)
    return jobs


# --- the checks ---------------------------------------------------------------------------------------
def check(conn, initial_stock, initial_uses, results, hot):
    sold = {}
    for sku, qty in conn.execute("SELECT sku, SUM(qty) FROM order_lines WHERE kind = 'product' GROUP BY sku"):
        sold[sku] = sold.get(sku, 0) + qty
    for sku, qty in conn.execute("SELECT b.sku, SUM(l.qty * b.qty) FROM order_lines l JOIN bundle_items b "
                                 "ON b.bundle_sku = l.sku WHERE l.kind = 'bundle' GROUP BY b.sku"):
        sold[sku] = sold.get(sku, 0) + qty
    now = dict(conn.execute("SELECT sku, stock FROM products"))
    mismatched = [sku for sku, before in initial_stock.items() if before - now[sku] != sold.get(sku, 0)]
    coupons = conn.execute("SELECT c.code, c.used_count, c.max_uses, COUNT(r.order_id) FROM coupons c "
                           "LEFT JOIN coupon_redemptions r ON r.code = c.code GROUP BY c.code").fetchall()
    twice = conn.execute("SELECT COUNT(*) FROM (SELECT r.code, r.customer_id FROM coupon_redemptions r JOIN coupons c "
                         "ON c.code = r.code WHERE c.per_customer = 1 GROUP BY r.code, r.customer_id HAVING COUNT(*) > 1)"
                         ).fetchone()[0]
    bad_totals = conn.execute("SELECT COUNT(*) FROM orders o WHERE o.total_paise != (SELECT SUM(total_paise) FROM order_lines "
                              "WHERE order_id = o.id) + o.shipping_paise + o.cod_fee_paise").fetchone()[0]
    by_key = {}
    for status, _, _, _, key, order_id in results:
        if status in (200, 201):
            by_key.setdefault(key, set()).add(order_id)
    orders = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    return {
        "negative_stock": conn.execute("SELECT COUNT(*) FROM products WHERE stock < 0").fetchone()[0],
        "skus_where_sold_units_do_not_match_stock_change": len(mismatched),
        "coupons_used_beyond_their_limit": sum(1 for _, used, cap, _ in coupons if cap is not None and used > cap),
        "coupons_whose_count_differs_from_redemptions": sum(1 for code, used, _, n in coupons if used - initial_uses[code] != n),
        "once_per_customer_coupons_used_twice": twice,
        "orders_whose_total_does_not_add_up": bad_totals,
        "retried_keys_with_more_than_one_order": sum(1 for ids in by_key.values() if len(ids) > 1),
        "orders_in_database": orders, "distinct_successful_keys": len(by_key),
        "hot_skus_sold_out": conn.execute(f"SELECT COUNT(*) FROM products WHERE sku IN ({','.join('?' * len(hot))}) "
                                          "AND stock = 0", hot).fetchone()[0],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--size", type=int, default=100_000)
    parser.add_argument("--quotes", type=int, default=10_000)
    parser.add_argument("--orders", type=int, default=10_000)
    parser.add_argument("--workers", type=int, default=200, help="clients sending at the same time, in total")
    parser.add_argument("--servers", type=int, default=4, help="server processes sharing one database")
    parser.add_argument("--client-processes", type=int, default=4)
    parser.add_argument("--quote-rate", type=int, default=300, help="steady phase: cart quotes per second")
    parser.add_argument("--order-rate", type=int, default=100, help="steady phase: checkouts per second")
    parser.add_argument("--steady-seconds", type=int, default=10)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--readme-only", action="store_true", help="rewrite the README block from results/loadtest.json")
    args = parser.parse_args()
    if args.readme_only:
        return write_readme(json.loads((HERE / "results" / "loadtest.json").read_text(encoding="utf-8")))
    threads = max(1, args.workers // args.client_processes)
    rng = random.Random(42)
    db_path = HERE / "data" / "loadtest.db"
    db_path.parent.mkdir(exist_ok=True)

    print(f"phase 1: building {args.size:,} SKUs and timing lookups, searches and quotes...", flush=True)
    app, skus, bundles, catalog = big_catalog(db_path, args.size, rng)
    print(json.dumps(catalog, indent=1), flush=True)

    conn = app.db.conn()
    hot = skus[:HOT_SKUS]
    conn.executemany("UPDATE products SET stock = ? WHERE sku = ?", [(HOT_STOCK, s) for s in hot])
    conn.execute("UPDATE coupons SET max_uses = ?, per_customer = NULL WHERE code = 'LAUNCH50'", (LIMITED_COUPON_USES,))
    initial_stock = dict(conn.execute("SELECT sku, stock FROM products"))
    initial_uses = dict(conn.execute("SELECT code, used_count FROM coupons"))  # FIRST10 starts used up

    print(f"phase 2: {args.servers} server processes on one database, {threads * args.client_processes} clients "
          f"in {args.client_processes} processes...", flush=True)
    servers, ports = start_servers(db_path, args.port, args.servers)
    quote_job = lambda: {"lines": random_cart(rng, skus, bundles, hot), "coupon": rng.choice([None, "BREW15", "FLAT100"])}
    try:
        # A busy shop at a steady pace: how long does each request take when the system keeps up?
        steady_quotes = summary(*run(ports, "/api/price", [quote_job() for _ in range(args.quote_rate * args.steady_seconds)],
                                     args.client_processes, threads, args.quote_rate))
        print("steady cart quotes:", json.dumps(steady_quotes), flush=True)
        steady_jobs = checkout_jobs(rng, args.order_rate * args.steady_seconds, skus, bundles, hot)
        steady_placed, connects, seconds = run(ports, "/api/orders", steady_jobs, args.client_processes, threads, args.order_rate)
        steady_checkouts = summary(steady_placed, connects, seconds)
        print("steady checkouts:", json.dumps(steady_checkouts), flush=True)
        # Capacity: everyone sends without pause. How many per second before it saturates?
        quotes = summary(*run(ports, "/api/price", [quote_job() for _ in range(args.quotes)], args.client_processes, threads))
        print("cart quotes:", json.dumps(quotes), flush=True)
        placed, connects, seconds = run(ports, "/api/orders", checkout_jobs(rng, args.orders, skus, bundles, hot),
                                        args.client_processes, threads)
        checkouts = summary(placed, connects, seconds)
        print("checkouts:", json.dumps(checkouts), flush=True)
    finally:
        for server in servers:
            server.kill()
    checks = check(app.db.conn(), initial_stock, initial_uses, steady_placed + placed, hot)
    print("checks:", json.dumps(checks, indent=1), flush=True)

    result = {"date": time.strftime("%Y-%m-%d"), "machine": f"{os.cpu_count()} CPU threads, Python {sys.version.split()[0]}, "
              f"SQLite {__import__('sqlite3').sqlite_version}", "workers": threads * args.client_processes,
              "servers": args.servers, "client_processes": args.client_processes, "hot_skus": HOT_SKUS,
              "hot_stock_each": HOT_STOCK, "limited_coupon_uses": LIMITED_COUPON_USES,
              "big_catalog": catalog, "quote_rate": args.quote_rate, "order_rate": args.order_rate,
              "steady_seconds": args.steady_seconds, "steady_cart_quotes": steady_quotes, "steady_checkouts": steady_checkouts,
              "cart_quotes_under_load": quotes, "checkouts_under_load": checkouts, "checks": checks}
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results" / "loadtest.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    write_readme(result)
    failed = {k: v for k, v in checks.items() if k not in ("orders_in_database", "distinct_successful_keys", "hot_skus_sold_out") and v}
    print("ALL CHECKS PASSED" if not failed else f"CHECKS FAILED: {failed}")
    sys.exit(1 if failed else 0)


def write_readme(r):
    c, q, o, k = r["big_catalog"], r["cart_quotes_under_load"], r["checkouts_under_load"], r["checks"]
    lat = lambda s: f"{s['p50_ms']} ms | {s['p95_ms']} ms | {s['p99_ms']} ms"
    lines = [
        f"Measured {r['date']} on {r['machine']}. Generated by `python cart/loadtest.py`; raw numbers in `results/loadtest.json`.",
        "", f"**Big catalog:** {c['products']:,} SKUs, {c['packages']:,} packages and {c['coupons']:,} coupons, built in "
            f"{c['build_seconds']} s ({c['database_mb']} MB on disk).", "",
        "| Operation (in process) | Count | Typical (p50) | p95 | p99 |", "|---|---|---|---|---|",
        f"| Look up a SKU (no cache) | {c['sku_lookup']['count']:,} | {lat(c['sku_lookup'])} |",
        f"| Search by name or SKU prefix | {c['search']['count']:,} | {lat(c['search'])} |",
        f"| Price a cart of 1-20 items with packages and coupons | {c['cart_quote_1_to_20_lines']['count']:,} | "
        f"{lat(c['cart_quote_1_to_20_lines'])} |", "",
        f"**Many orders at once,** over HTTP: {r['servers']} server processes share one database file (like app servers "
        f"behind a load balancer) and {r['workers']} clients send from {r['client_processes']} processes. Connections are "
        "opened, and every server warmed with one untimed quote per client, before the clock starts.", "",
        f"*A busy shop, at a steady pace* ({r['quote_rate']} cart updates and {r['order_rate']} checkouts a second, for "
        f"{r['steady_seconds']} s each; time counted from when each request was due, so falling behind would show):", "",
        "| Steady load | Requests | Response time p50 | p95 | p99 |", "|---|---|---|---|---|",
        f"| Live cart quotes | {r['steady_cart_quotes']['requests']:,} | {lat(r['steady_cart_quotes']['latency'])} |",
        f"| Checkouts | {r['steady_checkouts']['requests']:,} | {lat(r['steady_checkouts']['latency'])} |", "",
        f"*Capacity: all {r['workers']} clients send without pause* (the waits here are mostly queueing: with every client "
        "always waiting, each one waits about clients ÷ throughput):", "",
        "| Capacity | Requests | Per second | Response time p50 | p95 | p99 | Server work p50 | p95 |",
        "|---|---|---|---|---|---|---|---|",
        f"| Live cart quotes | {q['requests']:,} | {q['per_second']:,} | {lat(q['latency'])} | "
        f"{q['server_time']['p50_ms']} ms | {q['server_time']['p95_ms']} ms |",
        f"| Checkouts (stock, coupons, retries) | {o['requests']:,} | {o['per_second']:,} | {lat(o['latency'])} | "
        f"{o['server_time']['p50_ms']} ms | {o['server_time']['p95_ms']} ms |", "",
        "Response time is what a client waits, including queueing while every client sends at once; server work is the "
        "time the request spent in the cart code. A real shopper sends a request every few seconds, not continuously, "
        f"so {r['workers']} non-stop clients stand for thousands of shoppers.", "",
        f"At full saturation the slowest checkouts (p99 {o['latency']['p99_ms']} ms) also wait for the database: SQLite "
        "lets one process write at a time, so with every client writing without pause some wait several turns. At the "
        "steady busy pace above that never builds up. On Postgres, orders for different SKUs write in parallel.", "",
        "Checkout outcomes: " +", ".join(f"{n:,} × {code}" for code, n in o["outcomes"].items()) +
        f". The refusals are the point: {r['hot_skus']} hot SKUs had {r['hot_stock_each']} units each, LAUNCH50 had "
        f"{r['limited_coupon_uses']} uses, BREW15 is once per customer, and 5% of checkouts were sent twice.", "",
        "**Correctness after the run, checked in the database:**", "",
        f"- Stock below zero: **{k['negative_stock']}**. SKUs where units sold ≠ stock taken: **{k['skus_where_sold_units_do_not_match_stock_change']}**.",
        f"- Coupons used beyond their limit: **{k['coupons_used_beyond_their_limit']}**. Once-per-customer coupons used twice: "
        f"**{k['once_per_customer_coupons_used_twice']}**. Coupon counts that differ from redemptions: **{k['coupons_whose_count_differs_from_redemptions']}**.",
        f"- Checkout keys that produced more than one order: **{k['retried_keys_with_more_than_one_order']}** "
        f"({k['orders_in_database']:,} orders for {k['distinct_successful_keys']:,} successful keys).",
        f"- Orders whose total does not add up: **{k['orders_whose_total_does_not_add_up']}**. Hot SKUs sold out exactly: "
        f"{k['hot_skus_sold_out']} of {r['hot_skus']}.",
    ]
    readme = HERE / "README.md"
    if readme.exists():
        text = readme.read_text(encoding="utf-8")
        block = "<!-- LOADTEST:START -->\n" + "\n".join(lines) + "\n<!-- LOADTEST:END -->"
        readme.write_text(re.sub(r"<!-- LOADTEST:START -->.*?<!-- LOADTEST:END -->", lambda _: block, text, flags=re.S),
                          encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
