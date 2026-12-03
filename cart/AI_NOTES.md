# AI notes: the cart task

Built with Claude Code. What the AI got wrong or sub-optimal, and how each was caught. The session
log is in `../ai-logs/`.

## 1. The first load test measured a network storm, not the cart

The first run had 100 clients open their connections in the same instant. The slowest 5% of requests
took over a second and the slowest 1% over 4 seconds, which looked like a slow backend. The pattern
(steps at 1 s and 3 s, exactly 5% of requests = the first request of each of the 100 clients) is TCP
connection retries when too many connections arrive at once. **Fix:** connections are opened before
the clock starts, and their time is reported separately (about 10–20 ms each). The in-process timings
showed the cart code itself takes a fraction of a millisecond.

## 2. SQLite's waiting made a few checkouts wait seconds

With several threads writing, the slowest 1% of checkouts took 2.5 s while the typical one took 1.5 ms,
all of it inside the server. SQLite's busy handler backs off to 100 ms sleeps, so waiting threads
sleep through a free lock and unlucky ones starve. **Fix, in two steps, each measured:** writers inside
a process now queue in order behind a lock (only one per process competes), and the database lock is
retried every fraction of a millisecond instead of with SQLite's long sleeps. At a steady busy load the
slowest 1% of checkouts now take tens of milliseconds. At full saturation a tail remains: that is
SQLite allowing one writer at a time, and the reason the README recommends Postgres for production.

## 3. One process was assumed to be enough

The first design ran one server process. Measured, it tops out at a few hundred requests a second
(Python's standard HTTP server and the GIL), with multi-second tails. **Fix:** several server
processes share one database file, like app servers behind a load balancer; cart quotes went from
about 360 to several thousand a second. The client side was split into processes too, so the test
machine is not the bottleneck being measured.

## 4. Smaller ones

- The "capacity" numbers alone made checkouts look slow (a typical wait over 100 ms) because every
  client sends without pause, so each waits about clients ÷ throughput. A steady-pace phase was added,
  timed from when each request was due, which is what a real busy shop looks like.
- The first full run at 1 lakh SKUs showed 3-second stalls in the first phase only, on a freshly built
  42 MB database, while the server's own time stayed at milliseconds. Each client now sends one
  untimed quote first, as a live server would already be warm; this is stated in the README.
- The load test first used a global list to pass the hot SKUs to the checks. Rewritten as a parameter.
- One HTTP test failed about once in six full runs. The server answered 413 to an oversized request and
  closed the connection without reading the body; on Windows the client, still sending, saw a connection
  reset instead of the 413. A real browser would have shown a network error. The server now reads and
  discards bodies up to 1 MB before answering; 15 runs in a row pass.
- A test passed one file at a time but leaked state when the suites ran together (in Part B); the cart
  tests each get their own database file from the start.

## A decision made against the AI's suggestion

_To be written by the candidate._
