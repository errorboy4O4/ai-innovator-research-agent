"""CLI entry point for the research agent."""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

from .ingest import parse_date
from .pipeline import VARIANTS, run_pipeline, run_scan


def _setup_logging():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-5s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )


def _date_argument(text: str) -> date:
    try:
        return parse_date(text)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e)) from e


def cmd_run(args):
    """Run the research agent pipeline."""
    if args.dry_run:
        run_scan(args.pack, args.as_of)
        return

    brief, trace = run_pipeline(
        ticker=args.ticker,
        pack_dir=args.pack,
        as_of=args.as_of,
        out_dir=args.out,
        variant=args.variant,
    )
    print(f"\n{'=' * 60}")
    print(f"BRIEF ({trace.variant} variant, {trace.brief_word_count} words)")
    print(f"{'=' * 60}\n")
    print(brief)
    if trace.verification_passed is False:
        print("\nWARNING: this brief did not pass verification:", file=sys.stderr)
        for issue in trace.verification_issues:
            print(f"  - {issue}", file=sys.stderr)


def cmd_scan(args):
    """Run sanitise + scan only (no API key needed)."""
    run_scan(args.pack, args.as_of)


def _add_pack_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--pack", required=True, type=Path, help="Path to research pack directory")
    parser.add_argument(
        "--as-of",
        type=_date_argument,
        default=date.today(),
        help="Date the brief is written for, YYYY-MM-DD (default: today)",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="research-agent",
        description="AI research agent for source-grounded investment briefs",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="Run the full pipeline")
    run_parser.add_argument("--ticker", required=True, help="NSE ticker symbol")
    _add_pack_arguments(run_parser)
    run_parser.add_argument("--out", type=Path, default=Path("out"), help="Output directory")
    run_parser.add_argument(
        "--variant", choices=VARIANTS, default="full", help="Pipeline variant to run"
    )
    run_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run ingest and sanitise only, without an API key",
    )
    run_parser.set_defaults(func=cmd_run)

    scan_parser = subparsers.add_parser("scan", help="Scan documents (no API key needed)")
    _add_pack_arguments(scan_parser)
    scan_parser.set_defaults(func=cmd_scan)
    return parser


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    load_dotenv()
    _setup_logging()

    args = build_parser().parse_args()
    try:
        if not args.pack.is_dir():
            raise ValueError(f"pack directory not found: {args.pack}")
        args.func(args)
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        sys.exit(1)
    except (RuntimeError, ValueError, OSError) as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
