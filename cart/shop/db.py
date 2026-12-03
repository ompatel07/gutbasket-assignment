"""SQLite, set up for many small transactions at once.

- WAL mode: readers never wait for the writer, and the writer never waits for readers.
- One connection per thread (sqlite3 connections must not be shared between threads).
- Writes use BEGIN IMMEDIATE: the write lock is taken at the start, so two checkouts never both
  read stock and then fight to upgrade; the second one simply waits its turn (busy_timeout).
- Inside one process, writers queue in order behind a threading lock, so only one thread per process
  competes for SQLite's file lock. Without it, dozens of threads poll that lock with growing sleeps
  and a few unlucky checkouts wait seconds (measured in loadtest.py: the slowest 1% took 2.5 s).
- Server processes keep the WAL short with a background thread (checkpoint_in_background). Without it,
  the peak test collapsed: at 300 checkouts a second on 5 lakh SKUs, four servers reading all the time
  never left SQLite a moment to restart the WAL, so it grew to 150 MB, every commit ran a checkpoint,
  and the shop served about 40 checkouts a second with waits of nearly a minute ("checkpoint
  starvation"). The thread copies the WAL every 0.1 s and, once it is long and fully copied, runs a
  RESTART checkpoint, which waits a moment for the reads in flight and lets the WAL start over.
  Processes without the thread (tests, scripts) keep SQLite's default checkpoint every 1,000 pages.

On Postgres the same transactions work with row locks, so orders for different SKUs run in parallel
and the in-process queue is not needed.
"""
import random
import sqlite3
import threading
import time
import weakref
from contextlib import contextmanager
from pathlib import Path

SCHEMA = Path(__file__).with_name("schema.sql")
BUSY_TIMEOUT_MS = 10_000
CHECKPOINT_SECONDS = 0.1   # how often the background thread copies the WAL into the database
RESTART_PAGES = 4_000      # once the WAL is this long (about 16 MB) and fully copied, start it over
BACKSTOP_PAGES = 20_000    # with the thread running, a commit checkpoints only if the thread falls far behind
FTS = ("CREATE VIRTUAL TABLE IF NOT EXISTS product_search USING fts5 "
       "(sku, name, content='products', content_rowid='rowid')")


class Database:
    def __init__(self, path, fts=FTS):
        self.path = str(path)
        self._local = threading.local()
        self._idle = []                  # connections handed back by finished requests, ready for the next
        self._idle_lock = threading.Lock()
        self._writer = threading.Lock()  # one writer per process at a time, first come first served
        self._backstop = None            # set by checkpoint_in_background
        self.conn().executescript(SCHEMA.read_text(encoding="utf-8"))
        self.fts = full_text(self.conn(), fts)

    def conn(self):
        """This thread's connection: the one it is holding, an idle one, or a new one."""
        conn = getattr(self._local, "conn", None)
        if conn is None:
            with self._idle_lock:
                conn = self._idle.pop() if self._idle else None
            self._local.conn = conn or self._connect()
        return self._local.conn

    def release(self):
        """Hands this thread's connection back for the next request. The servers call it after every
        request; a server keeps one thread per visitor connection (hundreds), but only a few work at
        once, so a few connections are enough. Holding one per thread made each server grow from about
        110 MB to over 600 MB in the peak test (every connection has its own cache)."""
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            self._local.conn = None
            with self._idle_lock:
                self._idle.append(conn)

    def _connect(self):
        # check_same_thread=False: a connection may serve different threads, one request at a time.
        conn = sqlite3.connect(self.path, timeout=BUSY_TIMEOUT_MS / 1000, isolation_level=None, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")  # durable at every WAL checkpoint, much faster
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
        if self._backstop:
            conn.execute(f"PRAGMA wal_autocheckpoint = {self._backstop}")
        return conn

    def checkpoint_in_background(self, seconds=CHECKPOINT_SECONDS):
        """For server processes: keeps the WAL short however busy the readers are (see the notes at the
        top). Call before the first request. The thread stops once this Database is gone."""
        self._backstop = BACKSTOP_PAGES
        self.conn().execute(f"PRAGMA wal_autocheckpoint = {BACKSTOP_PAGES}")
        with self._idle_lock:
            for idle in self._idle:
                idle.execute(f"PRAGMA wal_autocheckpoint = {BACKSTOP_PAGES}")
        path, alive = self.path, weakref.ref(self)

        def loop():
            conn = sqlite3.connect(path, isolation_level=None)
            conn.execute("PRAGMA busy_timeout = 200")  # RESTART waits at most this long for reads in flight
            while alive() is not None:
                time.sleep(seconds)
                try:
                    _, log, copied = conn.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchone()
                    if log >= RESTART_PAGES and copied == log:
                        conn.execute("PRAGMA wal_checkpoint(RESTART)")
                except sqlite3.OperationalError:
                    pass  # busy: another process is checkpointing, or reads did not finish in time; next round
            conn.close()

        threading.Thread(target=loop, daemon=True, name="wal-checkpoint").start()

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
