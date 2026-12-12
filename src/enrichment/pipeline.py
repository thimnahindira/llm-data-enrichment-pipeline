"""Orquestra as etapas e guarda tudo num DuckDB local.

    raw  ->  preparação  ->  enriquecimento (com cache)  ->  validação  ->  avaliação  ->  marts

Cada etapa grava uma tabela, então dá para abrir o banco e inspecionar o que aconteceu
em qualquer ponto (`duckdb data/tickets.duckdb`).
"""

from __future__ import annotations

import json
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime

import duckdb

from enrichment import generator
from enrichment.prepare import prepare
from enrichment.providers import Provider, Result, cost_usd
from enrichment.schema import TicketEnrichment

FIELDS = ("categoria", "sentimento", "urgencia", "pedido_id")


@dataclass
class RunSummary:
    run_id: str
    provider: str
    tickets_recebidos: int
    tickets_preparados: int
    tickets_rejeitados: int
    enriquecidos: int
    quarentena: int
    cache_hits: int
    chamadas_llm: int
    custo_usd: float
    acuracia: dict[str, float]


def connect(path: str) -> duckdb.DuckDBPyConnection:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    con = duckdb.connect(path)
    con.execute("""
        CREATE TABLE IF NOT EXISTS llm_cache (
            hash_conteudo VARCHAR, provider VARCHAR, resposta JSON, modelo VARCHAR,
            tokens_entrada INTEGER, tokens_saida INTEGER, criado_em TIMESTAMP,
            PRIMARY KEY (hash_conteudo, provider)
        )""")
    con.execute("""
        CREATE TABLE IF NOT EXISTS execucoes (
            run_id VARCHAR, executado_em TIMESTAMP, provider VARCHAR, preparados INTEGER,
            enriquecidos INTEGER, quarentena INTEGER, cache_hits INTEGER, chamadas_llm INTEGER,
            custo_usd DOUBLE, latencia_media_ms DOUBLE, acc_categoria DOUBLE,
            acc_sentimento DOUBLE, acc_urgencia DOUBLE, acc_pedido_id DOUBLE
        )""")
    return con


def load_raw(con: duckdb.DuckDBPyConnection, raw_dir: str) -> None:
    for table, name in (
        ("raw_tickets", "tickets"),
        ("raw_gabarito", "gabarito"),
        ("ref_pedidos", "pedidos"),
    ):
        path = os.path.join(raw_dir, f"{name}.jsonl")
        con.execute(f"CREATE OR REPLACE TABLE {table} AS SELECT * FROM read_json_auto(?)", [path])


def _rows(con: duckdb.DuckDBPyConnection, sql: str, params: list | None = None) -> list[dict]:
    cursor = con.execute(sql, params or [])
    columns = [d[0] for d in cursor.description]
    return [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]


def stage_prepare(con: duckdb.DuckDBPyConnection) -> tuple[list[dict], list[dict]]:
    tickets = _rows(
        con, "SELECT ticket_id, criado_em::VARCHAR AS criado_em, canal, texto FROM raw_tickets"
    )
    ready, rejected = prepare(tickets)
    con.execute(
        "CREATE OR REPLACE TABLE prep_tickets (ticket_id VARCHAR, criado_em TIMESTAMP, "
        "canal VARCHAR, texto_mascarado VARCHAR, pii_encontrada VARCHAR, "
        "hash_conteudo VARCHAR)"
    )
    con.executemany(
        "INSERT INTO prep_tickets VALUES (?, ?, ?, ?, ?, ?)",
        [
            (
                t["ticket_id"],
                t["criado_em"],
                t["canal"],
                t["texto_mascarado"],
                t["pii_encontrada"],
                t["hash_conteudo"],
            )
            for t in ready
        ],
    )
    con.execute(
        "CREATE OR REPLACE TABLE prep_rejeitados (ticket_id VARCHAR, texto VARCHAR, motivo VARCHAR)"
    )
    if rejected:
        con.executemany(
            "INSERT INTO prep_rejeitados VALUES (?, ?, ?)",
            [(t["ticket_id"], t["texto"], t["motivo"]) for t in rejected],
        )
    return ready, rejected


def _cached(con, digest: str, provider: str) -> Result | None:
    row = con.execute(
        "SELECT resposta, modelo FROM llm_cache WHERE hash_conteudo = ? AND provider = ?",
        [digest, provider],
    ).fetchone()
    if not row:
        return None
    return Result(TicketEnrichment.model_validate_json(row[0]), None, row[1])


def stage_enrich(
    con, ready: list[dict], provider: Provider, workers: int = 4
) -> tuple[list[tuple[dict, Result, bool]], int]:
    """Enriquece cada ticket, reaproveitando respostas do cache pelo hash do conteúdo."""
    todo, done = [], []
    for ticket in ready:
        hit = _cached(con, ticket["hash_conteudo"], provider.name)
        if hit:
            done.append((ticket, hit, True))
        else:
            todo.append(ticket)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(lambda t: provider.enrich(t["texto_mascarado"]), todo))

    now = datetime.now(UTC).replace(tzinfo=None)
    for ticket, result in zip(todo, results, strict=True):
        done.append((ticket, result, False))
        if result.enrichment is not None:
            con.execute(
                "INSERT OR REPLACE INTO llm_cache VALUES (?, ?, ?, ?, ?, ?, ?)",
                [
                    ticket["hash_conteudo"],
                    provider.name,
                    result.enrichment.model_dump_json(),
                    result.modelo,
                    result.tokens_entrada,
                    result.tokens_saida,
                    now,
                ],
            )
    return done, len(todo)


def validate(ticket: dict, result: Result, pedidos: set[str]) -> tuple[str | None, bool | None]:
    """Regras de negócio sobre a resposta. Devolve (motivo de quarentena, pedido existe)."""
    if result.enrichment is None:
        return result.erro or "sem_resposta", None
    pedido = result.enrichment.pedido_id
    if pedido is None:
        return None, None
    # Ancoragem: o código tem que estar no texto. Se não está, o modelo inventou.
    if pedido not in ticket["texto_mascarado"]:
        return "pedido_inventado", None
    return None, pedido in pedidos


def stage_validate(con, enriched: list[tuple[dict, Result, bool]], provider: str) -> None:
    pedidos = {r[0] for r in con.execute("SELECT pedido_id FROM ref_pedidos").fetchall()}
    good, bad = [], []
    for ticket, result, hit in enriched:
        motivo, pedido_existe = validate(ticket, result, pedidos)
        if motivo:
            bad.append((ticket["ticket_id"], provider, motivo))
            continue
        e = result.enrichment
        good.append(
            (
                ticket["ticket_id"],
                ticket["criado_em"],
                ticket["canal"],
                e.categoria,
                e.sentimento,
                e.urgencia,
                e.pedido_id,
                pedido_existe,
                e.resumo,
                ticket["pii_encontrada"],
                provider,
                result.modelo,
                hit,
                result.tokens_entrada,
                result.tokens_saida,
                result.latencia_ms,
            )
        )
    con.execute("""CREATE OR REPLACE TABLE tickets_enriquecidos (
        ticket_id VARCHAR, criado_em TIMESTAMP, canal VARCHAR, categoria VARCHAR,
        sentimento VARCHAR, urgencia VARCHAR, pedido_id VARCHAR, pedido_existe BOOLEAN,
        resumo VARCHAR, pii_encontrada VARCHAR, provider VARCHAR, modelo VARCHAR,
        cache_hit BOOLEAN, tokens_entrada INTEGER, tokens_saida INTEGER, latencia_ms INTEGER)""")
    if good:
        con.executemany(
            "INSERT INTO tickets_enriquecidos VALUES "
            "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            good,
        )
    con.execute(
        "CREATE OR REPLACE TABLE quarentena_enriquecimento (ticket_id VARCHAR, "
        "provider VARCHAR, motivo VARCHAR)"
    )
    if bad:
        con.executemany("INSERT INTO quarentena_enriquecimento VALUES (?, ?, ?)", bad)


def stage_evaluate(con) -> dict[str, float]:
    """Compara com o gabarito. Tickets em quarentena contam como erro (não são ignorados)."""
    con.execute("""
        CREATE OR REPLACE TABLE avaliacao AS
        SELECT g.ticket_id,
               g.categoria AS cat_esperada,  e.categoria AS cat_obtida,
               g.sentimento AS sent_esperado, e.sentimento AS sent_obtido,
               g.urgencia AS urg_esperada,  e.urgencia AS urg_obtida,
               g.pedido_id AS ped_esperado, e.pedido_id AS ped_obtido
        FROM raw_gabarito g
        LEFT JOIN tickets_enriquecidos e USING (ticket_id)
        WHERE g.ticket_id IN (SELECT ticket_id FROM prep_tickets)""")
    row = con.execute("""
        SELECT avg((cat_esperada = cat_obtida)::INT),
               avg((sent_esperado = sent_obtido)::INT),
               avg((urg_esperada = urg_obtida)::INT),
               avg((ped_esperado IS NOT DISTINCT FROM ped_obtido)::INT)
        FROM (SELECT * REPLACE (coalesce(cat_obtida, '-') AS cat_obtida,
                                coalesce(sent_obtido, '-') AS sent_obtido,
                                coalesce(urg_obtida, '-') AS urg_obtida)
              FROM avaliacao)""").fetchone()
    con.execute("""
        CREATE OR REPLACE TABLE matriz_confusao_categoria AS
        SELECT cat_esperada, coalesce(cat_obtida, '(quarentena)') AS cat_obtida, count(*) AS n
        FROM avaliacao GROUP BY ALL ORDER BY cat_esperada, n DESC""")
    return {f: round(v or 0.0, 4) for f, v in zip(FIELDS, row, strict=True)}


def stage_marts(con) -> None:
    con.execute("""
        CREATE OR REPLACE TABLE mart_fila_atendimento AS
        SELECT ticket_id, criado_em, canal, categoria, urgencia, sentimento, pedido_id,
               pedido_existe, resumo,
               CASE urgencia WHEN 'alta' THEN 1 WHEN 'media' THEN 2 ELSE 3 END AS prioridade,
               CASE WHEN pedido_id IS NOT NULL AND NOT pedido_existe
                    THEN 'confirmar número do pedido com o cliente' END AS acao_sugerida
        FROM tickets_enriquecidos
        ORDER BY prioridade, criado_em""")
    con.execute("""
        CREATE OR REPLACE TABLE mart_volume_diario AS
        SELECT criado_em::DATE AS dia, categoria,
               count(*) AS tickets,
               count(*) FILTER (WHERE urgencia = 'alta') AS urgentes,
               round(100.0 * count(*) FILTER (WHERE sentimento = 'negativo') / count(*), 1)
                   AS pct_negativo
        FROM tickets_enriquecidos GROUP BY ALL ORDER BY dia, categoria""")


def run(
    db_path: str,
    raw_dir: str,
    provider: Provider,
    n_tickets: int = 300,
    limit: int | None = None,
    workers: int = 4,
) -> RunSummary:
    if not os.path.exists(os.path.join(raw_dir, "tickets.jsonl")):
        generator.write(raw_dir, n=n_tickets)
    con = connect(db_path)
    load_raw(con, raw_dir)
    ready, rejected = stage_prepare(con)
    if limit:
        ready = ready[:limit]
        con.execute(
            "DELETE FROM prep_tickets WHERE ticket_id NOT IN (SELECT unnest(?::VARCHAR[]))",
            [[t["ticket_id"] for t in ready]],
        )
    enriched, calls = stage_enrich(con, ready, provider, workers)
    stage_validate(con, enriched, provider.name)
    accuracy = stage_evaluate(con)
    stage_marts(con)

    fresh = [r for _, r, hit in enriched if not hit]
    cost = sum(cost_usd(r.modelo, r.tokens_entrada, r.tokens_saida) for r in fresh)
    latency = sum(r.latencia_ms for r in fresh) / len(fresh) if fresh else 0.0
    quarantined = con.execute("SELECT count(*) FROM quarentena_enriquecimento").fetchone()[0]
    summary = RunSummary(
        run_id=uuid.uuid4().hex[:8],
        provider=provider.name,
        tickets_recebidos=len(ready) + len(rejected),
        tickets_preparados=len(ready),
        tickets_rejeitados=len(rejected),
        enriquecidos=len(enriched) - quarantined,
        quarentena=quarantined,
        cache_hits=len(enriched) - calls,
        chamadas_llm=calls,
        custo_usd=round(cost, 4),
        acuracia=accuracy,
    )
    con.execute(
        "INSERT INTO execucoes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            summary.run_id,
            datetime.now(UTC).replace(tzinfo=None),
            summary.provider,
            summary.tickets_preparados,
            summary.enriquecidos,
            summary.quarentena,
            summary.cache_hits,
            summary.chamadas_llm,
            summary.custo_usd,
            latency,
            *[accuracy[f] for f in FIELDS],
        ],
    )
    con.close()
    return summary


def summary_json(summary: RunSummary) -> str:
    return json.dumps(summary.__dict__, ensure_ascii=False, indent=2)
