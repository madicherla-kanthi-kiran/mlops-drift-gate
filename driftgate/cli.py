"""Command line interface.

Exit codes: 0 success, 1 usage/data error, 2 gate rejected the model.
CI can therefore fail a promotion job on the gate alone.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Optional, Sequence

from .api import serve
from .data import read_csv_columns, read_json
from .drift import DriftConfig, detect_drift
from .gate import GateConfig, evaluate_gate
from .registry import ModelRegistry, RegistryError
from .report import build_evaluation_report, write_report
from .schema import SchemaConfig, check_schema_drift


def _parse_key_values(pairs: Optional[list[str]], what: str) -> dict[str, float]:
    result: dict[str, float] = {}
    for pair in pairs or []:
        if "=" not in pair:
            raise ValueError(f"{what} {pair!r} must look like name=value")
        key, raw = pair.split("=", 1)
        result[key.strip()] = float(raw)
    return result


def _gate_config(args: argparse.Namespace) -> GateConfig:
    return GateConfig(
        min_metrics=_parse_key_values(getattr(args, "min_metric", None), "min-metric"),
        champion_metric=getattr(args, "champion_metric", None),
        champion_margin=getattr(args, "champion_margin", 0.0),
        max_psi=getattr(args, "max_psi", 0.25),
        max_missing_rate_delta=getattr(args, "max_missing_delta", 0.05),
    )


def _add_gate_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--min-metric", action="append", metavar="NAME=VALUE",
                        help="minimum metric, repeatable")
    parser.add_argument("--champion-metric",
                        help="metric that must beat the production champion")
    parser.add_argument("--champion-margin", type=float, default=0.0)
    parser.add_argument("--max-psi", type=float, default=0.25)
    parser.add_argument("--max-missing-delta", type=float, default=0.05)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="driftgate",
                                     description="Drift detection and model promotion gate")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("drift", help="compare two CSV datasets")
    p.add_argument("--reference", required=True)
    p.add_argument("--current", required=True)
    p.add_argument("--bins", type=int, default=10)
    p.add_argument("--out", help="write the JSON report here")

    p = sub.add_parser("schema", help="check structural (schema) drift")
    p.add_argument("--reference", required=True)
    p.add_argument("--current", required=True)
    p.add_argument("--max-unseen-rate", type=float, default=0.05)
    p.add_argument("--max-out-of-range-rate", type=float, default=0.05)
    p.add_argument("--extra-columns-critical", action="store_true")
    p.add_argument("--out", help="write the JSON report here")

    p = sub.add_parser("register", help="register a model version")
    p.add_argument("--registry", default="registry.json")
    p.add_argument("--name", required=True)
    p.add_argument("--version", required=True)
    p.add_argument("--metric", action="append", metavar="NAME=VALUE")
    p.add_argument("--metrics-file", help="JSON file with a metrics object")
    p.add_argument("--artifact", default="")

    p = sub.add_parser("list", help="list registered models")
    p.add_argument("--registry", default="registry.json")
    p.add_argument("--name")
    p.add_argument("--stage")

    p = sub.add_parser("promote", help="run the gate and promote on success")
    p.add_argument("--registry", default="registry.json")
    p.add_argument("--name", required=True)
    p.add_argument("--version", required=True)
    p.add_argument("--reference", help="reference CSV for drift checks")
    p.add_argument("--current", help="current CSV for drift checks")
    p.add_argument("--out", help="write the evaluation report here")
    _add_gate_args(p)

    p = sub.add_parser("evaluate", help="drift + gate report without a registry")
    p.add_argument("--reference", required=True)
    p.add_argument("--current", required=True)
    p.add_argument("--name", default="model")
    p.add_argument("--version", default="0.0.0")
    p.add_argument("--metric", action="append", metavar="NAME=VALUE")
    p.add_argument("--out")
    _add_gate_args(p)

    p = sub.add_parser("serve", help="run the HTTP API")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8080)
    p.add_argument("--registry", default="registry.json")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "drift":
            report = detect_drift(
                read_csv_columns(args.reference),
                read_csv_columns(args.current),
                DriftConfig(bins=args.bins),
            )
            payload = report.to_dict()
            if args.out:
                write_report(payload, args.out)
            print(json.dumps(payload, indent=2))
            return 0 if report.severity != "critical" else 2

        if args.command == "schema":
            report = check_schema_drift(
                read_csv_columns(args.reference),
                read_csv_columns(args.current),
                SchemaConfig(
                    max_unseen_category_rate=args.max_unseen_rate,
                    max_out_of_range_rate=args.max_out_of_range_rate,
                    extra_columns_critical=args.extra_columns_critical,
                ),
            )
            payload = report.to_dict()
            if args.out:
                write_report(payload, args.out)
            print(json.dumps(payload, indent=2))
            return 0 if report.passed else 2

        if args.command == "register":
            metrics = _parse_key_values(args.metric, "metric")
            if args.metrics_file:
                metrics.update({k: float(v) for k, v in
                                read_json(args.metrics_file).items()})
            model = ModelRegistry(args.registry).register(
                args.name, args.version, metrics, artifact_uri=args.artifact)
            print(json.dumps(model.to_dict(), indent=2))
            return 0

        if args.command == "list":
            registry = ModelRegistry(args.registry)
            print(json.dumps(
                [m.to_dict() for m in registry.list_models(args.name, args.stage)],
                indent=2))
            return 0

        if args.command == "promote":
            drift = None
            if bool(args.reference) != bool(args.current):
                raise ValueError("--reference and --current must be given together")
            if args.reference:
                drift = detect_drift(read_csv_columns(args.reference),
                                     read_csv_columns(args.current))
            registry = ModelRegistry(args.registry)
            candidate = registry.get(args.name, args.version)
            decision, promoted = registry.promote(
                args.name, args.version, drift=drift, config=_gate_config(args))
            report = build_evaluation_report(
                args.name, args.version, candidate.metrics,
                drift=drift, gate=decision)
            if args.out:
                write_report(report, args.out)
            print(json.dumps(report, indent=2))
            return 0 if promoted is not None else 2

        if args.command == "evaluate":
            drift = detect_drift(read_csv_columns(args.reference),
                                 read_csv_columns(args.current))
            metrics = _parse_key_values(args.metric, "metric")
            gate = evaluate_gate(metrics, drift=drift, config=_gate_config(args))
            report = build_evaluation_report(args.name, args.version, metrics,
                                             drift=drift, gate=gate)
            if args.out:
                write_report(report, args.out)
            print(json.dumps(report, indent=2))
            return 0 if gate.passed else 2

        if args.command == "serve":
            serve(args.host, args.port, args.registry)
            return 0
    except (ValueError, RegistryError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
