"""The database layer: the background checkpoint keeps the WAL short while readers never stop."""
import gc
import os
import threading
import time
import uuid

from shop import db as dbmod
from shop.http import App


def wal_mb(path):
    wal = str(path) + "-wal"
    return os.path.getsize(wal) / 1e6 if os.path.exists(wal) else 0


def busy_shop(app, seconds):
    """Readers price carts without a break while writers place orders, like a busy server."""
    stop, orders = time.monotonic() + seconds, [0]
    lock = threading.Lock()

    def reader():
        # A short pause between reads, like a server thread between requests. Without it, four threads
        # pricing non-stop in one process hold Python's GIL and the writers barely run (a test artefact).
        while time.monotonic() < stop:
            app.orders.price([{"sku": "CB-CLS-6", "qty": 1}, {"sku": "IN-100", "qty": 3}])
            time.sleep(0.001)

    def writer(n):
        while time.monotonic() < stop:
            try:
                app.orders.place(f"w{n}@x.com", [{"sku": "BN-MED-250", "qty": 1}], None, "prepaid", uuid.uuid4().hex)
                with lock:
                    orders[0] += 1
            except Exception:
                pass

    threads = [threading.Thread(target=reader) for _ in range(4)] + [threading.Thread(target=writer, args=(n,)) for n in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return orders[0]


def test_background_checkpoints_keep_the_wal_short_under_constant_reads(tmp_path, monkeypatch):
    """The same busy shop twice: with the background thread, and with only large checkpoints in the
    commits. SQLite reuses the WAL file without shrinking it, so its size is the WAL's high point."""
    monkeypatch.setattr(dbmod, "RESTART_PAGES", 100)  # restart early, so a short test shows it
    with_thread = App(tmp_path / "thread.db", seed_size=300, limit=False, server=True)
    placed = busy_shop(with_thread, 3)
    without = App(tmp_path / "none.db", seed_size=300, limit=False)
    without.db._backstop = dbmod.BACKSTOP_PAGES  # big checkpoints in commits, no thread to restart the WAL
    placed_without = busy_shop(without, 3)
    assert placed > 500 and placed_without > 500
    assert wal_mb(tmp_path / "thread.db") * 3 < wal_mb(tmp_path / "none.db"), (wal_mb(tmp_path / "thread.db"),
                                                                                wal_mb(tmp_path / "none.db"))


def test_the_checkpoint_thread_stops_with_its_database(tmp_path):
    def checkpointers():
        return {t for t in threading.enumerate() if t.name == "wal-checkpoint"}

    before = checkpointers()
    app = App(tmp_path / "gone.db", seed_size=50, limit=False, server=True)
    mine = checkpointers() - before
    assert len(mine) == 1
    del app
    gc.collect()
    time.sleep(dbmod.CHECKPOINT_SECONDS * 4)
    assert not any(t.is_alive() for t in mine)


def test_many_visitor_connections_share_a_few_database_connections(app, monkeypatch):
    """60 visitor connections (60 server threads), but only 4 requests worked on at once: the server
    must open about 4 database connections, not 60."""
    import http.client
    from http.server import ThreadingHTTPServer
    from shop.http import make_handler

    opened = []
    real_connect = app.db._connect
    monkeypatch.setattr(app.db, "_connect", lambda: opened.append(1) or real_connect())
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(app, workers=4))
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def visitor():
        conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=20)
        for _ in range(5):
            conn.request("POST", "/api/price", '{"lines": [{"sku": "CB-CLS-6", "qty": 2}]}', {"content-type": "application/json"})
            resp = conn.getresponse()
            assert resp.status == 200
            resp.read()

    visitors = [threading.Thread(target=visitor) for _ in range(60)]
    for t in visitors:
        t.start()
    for t in visitors:
        t.join()
    srv.shutdown()
    assert 1 <= len(opened) <= 5


def test_without_the_thread_sqlite_keeps_its_default_checkpoints(tmp_path):
    app = App(tmp_path / "plain.db", seed_size=50, limit=False)
    assert app.db.conn().execute("PRAGMA wal_autocheckpoint").fetchone()[0] == 1000
    served = App(tmp_path / "served.db", seed_size=50, limit=False, server=True)
    assert served.db.conn().execute("PRAGMA wal_autocheckpoint").fetchone()[0] == dbmod.BACKSTOP_PAGES
