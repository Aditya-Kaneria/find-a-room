"""Command line: ``findaroom collect`` and ``findaroom status``."""

from __future__ import annotations

import argparse
import logging
import os
import sys

from sqlalchemy import func, select, text

from . import collect, db, maintenance


def cmd_collect(args: argparse.Namespace) -> int:
    engine = db.get_engine()
    stats = collect.run(engine, force_discovery=args.discover, days_ahead=args.days)
    print(
        f"ok  requests={stats.requests} slots_seen={stats.slots_seen} "
        f"new={stats.new_slots} changes={stats.changes} discovered={stats.discovered} "
        f"failed_categories={stats.failed_categories or '-'}"
    )
    try:
        pruned = maintenance.run(engine)
        print(
            f"housekeeping rolled_up={pruned.rolled_up_slots} raw_deleted={pruned.raw_slots_deleted} "
            f"backtest_weeks={'-' if pruned.backtest_weeks is None else pruned.backtest_weeks} "
            f"polls_deleted={pruned.polls} answers_deleted={pruned.answers} "
            f"rate_counters={pruned.rate_counters}"
        )
    except Exception as e:  # noqa: BLE001 - housekeeping must never fail a collection
        print(f"prune failed: {e}", file=sys.stderr)
    # Some categories failing is tolerable; all of them failing is not.
    return 1 if stats.slots_seen == 0 else 0


def _database_bytes(engine, conn) -> int | None:
    if engine.dialect.name == "postgresql":
        return conn.execute(text("select pg_database_size(current_database())")).scalar()
    path = engine.url.database
    return os.path.getsize(path) if path and os.path.exists(path) else None


def cmd_status(args: argparse.Namespace) -> int:
    engine = db.get_engine()
    with engine.connect() as conn:
        count = lambda t: conn.execute(select(func.count()).select_from(t)).scalar()
        print(f"locations={count(db.locations)} categories={count(db.categories)} spaces={count(db.spaces)}")
        print(f"slots={count(db.slots)} slot_changes={count(db.slot_changes)} runs={count(db.runs)}")
        print(f"polls={count(db.polls)} answers={count(db.poll_responses)}")
        size = _database_bytes(engine, conn)
        if size is not None:
            print(f"database size={size / 1e6:.1f} MB (Neon's free plan allows 512 MB)")
        print("\nlast runs:")
        for r in conn.execute(select(db.runs).order_by(db.runs.c.started_at.desc()).limit(args.runs)):
            dur = (r.finished_at - r.started_at).total_seconds() if r.finished_at else None
            print(
                f"  {r.started_at:%Y-%m-%d %H:%M} UTC  ok={r.ok!s:5} "
                f"{f'{dur:5.1f}s' if dur is not None else '  -  '}  req={r.requests:3} "
                f"seen={r.slots_seen:6} new={r.new_slots:6} changes={r.changes:5}"
                f"{'  discovered' if r.discovered else ''}"
                f"{'  failed=' + r.failed_categories if r.failed_categories else ''}"
                f"{'  error=' + r.error[:80] if r.error else ''}"
            )
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    uvicorn.run("findaroom.api:app", host=args.host, port=args.port, reload=args.reload)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="findaroom")
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("collect", help="fetch availability once and store changes")
    p.add_argument("--discover", action="store_true", help="force re-discovery of rooms")
    p.add_argument("--days", type=int, default=collect.DAYS_AHEAD)
    p.set_defaults(func=cmd_collect)

    p = sub.add_parser("status", help="show what's in the database")
    p.add_argument("--runs", type=int, default=10)
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("serve", help="run the HTTP API")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--reload", action="store_true", help="restart on code changes")
    p.set_defaults(func=cmd_serve)

    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
