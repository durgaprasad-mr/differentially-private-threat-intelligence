"""Run one aggregate release on a local threat feed and print JSON."""

import argparse
import csv
import json
from collections.abc import Sequence
from pathlib import Path

from opendp.mod import OpenDPException

from .analytics import CountQuery, DPQuery, HistogramQuery, MeanQuery, SumQuery
from .data import ThreatIntelligenceFeed
from .privacy import DPAnalytics


def _numeric_value(value: object) -> float:
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return 0.0


def main(argv: Sequence[str] | None = None) -> int:
    """Parse command-line arguments and release only the requested aggregate."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("feed", type=Path, help="Local CSV or JSON file")
    parser.add_argument("--epsilon", type=float, required=True)
    parser.add_argument("--delta", type=float, help="Use Gaussian noise with this delta")
    subcommands = parser.add_subparsers(dest="query", required=True)
    subcommands.add_parser("count", help="Release the number of rows")
    for name in ("sum", "mean", "histogram"):
        command = subcommands.add_parser(name, help=f"Release a numeric column's {name}")
        command.add_argument("--column", default="severity")
        if name == "histogram":
            command.add_argument("--range", dest="bounds", type=float, nargs=2, required=True)
            command.add_argument("--bins", type=int, default=10)
        else:
            command.add_argument("--max-value", type=float, required=True)

    args = parser.parse_args(argv)
    try:
        analytics = DPAnalytics(args.epsilon, args.delta)
    except ValueError as error:
        parser.error(str(error))

    try:
        feed = ThreatIntelligenceFeed(args.feed)
    except (OSError, ValueError, csv.Error):
        parser.error("could not read the feed as a local CSV or JSON file")

    query: DPQuery
    data: list
    if args.query == "count":
        query = CountQuery(args.epsilon, args.delta)
        data = feed.indicators
    else:
        data = [_numeric_value(row.get(args.column)) for row in feed]
        if args.query == "histogram":
            query = HistogramQuery(args.epsilon, args.delta, args.bins, tuple(args.bounds))
        else:
            aggregate = SumQuery if args.query == "sum" else MeanQuery
            query = aggregate(args.epsilon, args.delta, args.max_value)
    try:
        result = analytics.execute(query, data)
        if args.query == "histogram":
            result = {key: array.tolist() for key, array in result.items()}
        output = json.dumps(
            {
                "query": args.query,
                "epsilon": analytics.epsilon_used,
                "delta": analytics.delta_used,
                "result": result,
            },
            allow_nan=False,
        )
    except (ValueError, OverflowError, OpenDPException):
        parser.error("could not release the aggregate with the supplied bounds and parameters")
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
