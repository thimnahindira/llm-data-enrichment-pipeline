"""Linha de comando: `enrichment run --provider regras` ou `--provider claude`."""

from __future__ import annotations

import argparse

from enrichment import pipeline, report
from enrichment.providers import ClaudeProvider, RulesProvider


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="enrichment")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="roda o pipeline completo")
    run.add_argument("--provider", choices=["regras", "claude"], default="regras")
    run.add_argument("--model", default="claude-opus-5-5")
    run.add_argument("--effort", default="low", choices=["low", "medium", "high"])
    run.add_argument("--limit", type=int, help="enriquecer só os N primeiros (para testar custo)")
    run.add_argument("--tickets", type=int, default=300, help="quantos tickets gerar")
    run.add_argument("--db", default="data/tickets.duckdb")
    run.add_argument("--raw", default="data/raw")
    run.add_argument("--report", default="reports/relatorio.md")

    args = parser.parse_args(argv)
    provider = (
        RulesProvider()
        if args.provider == "regras"
        else ClaudeProvider(model=args.model, effort=args.effort)
    )
    summary = pipeline.run(args.db, args.raw, provider, n_tickets=args.tickets, limit=args.limit)
    print(pipeline.summary_json(summary))
    report.build(args.db, args.report)
    print(f"relatório: {args.report}")


if __name__ == "__main__":
    main()
