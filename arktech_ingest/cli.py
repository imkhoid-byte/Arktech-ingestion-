"""Command line entry point: `arktech ingest | search | show | stats | serve`."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from .extract import default_extractor
from .pipeline import Pipeline, discover
from .store import Store

DEFAULT_DB = "data/arktech.db"


def cmd_ingest(args: argparse.Namespace) -> int:
    root = Path(args.path)
    if not root.exists():
        print(f"error: {root} does not exist", file=sys.stderr)
        return 2
    pipeline = Pipeline(Store(args.db), default_extractor(args.extractor))
    report = pipeline.run(discover(root))
    summary = report.to_dict()

    width = max((len(r.source_path) for r in report.results), default=10)
    for r in report.results:
        print(f"  {r.status:<9}  {r.source_path:<{width}}  {r.detail}")
    totals = ", ".join(f"{k}={v}" for k, v in summary["totals"].items() if v)
    print(
        f"\n{len(report.results)} files in {summary['seconds']}s ({totals}) "
        f"using the {report.extractor} extractor"
    )
    if args.report:
        Path(args.report).write_text(json.dumps(summary, indent=2))
        print(f"run report written to {args.report}")
    return 1 if report.count("failed") and args.strict else 0


def cmd_search(args: argparse.Namespace) -> int:
    hits = Store(args.db).search(args.query, limit=args.limit, doc_type=args.type)
    if not hits:
        print("no matches")
    for i, h in enumerate(hits, 1):
        print(f"{i}. [{h.doc_type}] {h.title}  (doc {h.doc_id}, score {h.score})")
        print(f"   {h.source_path}")
        print(f"   {h.snippet}\n")
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    doc = Store(args.db).get_document(args.doc_id)
    if doc is None:
        print("not found", file=sys.stderr)
        return 1
    print(json.dumps(doc, indent=2))
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    print(json.dumps(Store(args.db).stats(), indent=2))
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    from .api import create_app

    uvicorn.run(
        create_app(Store(args.db), default_extractor(args.extractor)),
        host=args.host,
        port=args.port,
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="arktech", description=__doc__)
    p.add_argument("--db", default=DEFAULT_DB, help=f"SQLite database path (default {DEFAULT_DB})")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="command", required=True)

    extractor_help = "auto = Claude if ANTHROPIC_API_KEY is set, else heuristic"
    s = sub.add_parser("ingest", help="ingest a file or directory")
    s.add_argument("path")
    s.add_argument(
        "--extractor", choices=["auto", "claude", "heuristic"], default="auto", help=extractor_help
    )
    s.add_argument("--report", help="write a JSON run report to this path")
    s.add_argument("--strict", action="store_true", help="exit non-zero if any file failed")
    s.set_defaults(func=cmd_ingest)

    s = sub.add_parser("search", help="full-text search across ingested documents")
    s.add_argument("query")
    s.add_argument("--type", help="filter by doc_type (invoice, contract, email, ...)")
    s.add_argument("--limit", type=int, default=5)
    s.set_defaults(func=cmd_search)

    s = sub.add_parser("show", help="print a document's extracted fields")
    s.add_argument("doc_id", type=int)
    s.set_defaults(func=cmd_show)

    s = sub.add_parser("stats", help="corpus statistics")
    s.set_defaults(func=cmd_stats)

    s = sub.add_parser("serve", help="run the HTTP API")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8000)
    s.add_argument("--extractor", choices=["auto", "claude", "heuristic"], default="auto")
    s.set_defaults(func=cmd_serve)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )
    # pypdf warns on every malformed file; the run report already records those.
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
