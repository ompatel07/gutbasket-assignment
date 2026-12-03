"""SQLite, set up for many small transactions at once.

- WAL mode: readers never wait for the writer, and the writer never waits for readers.
- One connection per thread (sqlite3 connections must not be shared between threads).
- Writes use BEGIN IMMEDIATE: the write lock is taken at the start, so two checkouts never both
  read stock and then fight to upgrade; the second one simply waits its turn (busy_timeout).
- Inside one process, writers queue in order behind a threading lock, so only one thread per process
  competes for SQLite's file lock. Without it, dozens of threads poll that lock with growing sleeps
  and a few unlucky checkouts wait seconds (measured in loadtest.py: the slowest 1% took 2.5 s).

On Postgres the same transactions work with row locks, so orders for different SKUs run in parallel
and the in-process queue is not needed.
"""
import random
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

SCHEMA = Path(__file__).with_name("schema.sql")
BUSY_TIMEOUT_MS = 10_000
FTS = ("CREATE VIRTUAL TABLE IF NOT EXISTS product_search USING fts5 "
       "(sku, name, content='products', content_rowid='rowid')")


class Database:
    def __init__(self, path, fts=FTS):
        self.path = str(path)
        self._local = threading.local()
        self._writer = threading.Lock()  # one writer per process at a time, first come first served
        self.conn().executescript(SCHEMA.read_text(encoding="utf-8"))
        self.fts = full_text(self.conn(), fts)

    def conn(self):
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.path, timeout=BUSY_TIMEOUT_MS / 1000, isolation_level=None)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = NORMAL")  # durable at every WAL checkpoint, much faster
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
            self._local.conn = conn
        return conn

    @contextmanager
    def transaction(self):
        """All or nothing: any exception rolls everything back."""
        conn = self.conn()
        with self._writer:
            begin(conn)
            try:
                yield conn
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            conn.execute("COMMIT")

    def is_empty(self):
        return self.conn().execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0


def full_text(conn, sql):
    """True if the FTS5 search table exists or could be made. Most SQLite builds have FTS5; on one that
    does not, search uses LIKE instead (slower on a big catalog) rather than the shop failing to start."""
    try:
        conn.execute(sql)
        return True
    except sqlite3.OperationalError:
        return False


def begin(conn):
    """BEGIN IMMEDIATE, retrying every fraction of a millisecond while another process holds the lock.
    SQLite's own wait backs off to 100 ms sleeps, so a process often sleeps through a free lock; with
    several server processes that made the slowest checkouts wait over a second (loadtest.py)."""
    deadline = time.monotonic() + BUSY_TIMEOUT_MS / 1000
    conn.execute("PRAGMA busy_timeout = 0")
    try:
        while True:
            try:
                conn.execute("BEGIN IMMEDIATE")
                return
            except sqlite3.OperationalError as e:
                if "locked" not in str(e) or time.monotonic() > deadline:
                    raise
                time.sleep(random.uniform(0.0001, 0.0008))
    finally:
        conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
