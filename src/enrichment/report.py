"""Relatório em Markdown com o resultado das execuções, lido direto do DuckDB."""

from __future__ import annotations

import os

import duckdb


def _table(con, sql: str) -> str:
    cursor = con.execute(sql)
    headers = [d[0] for d in cursor.description]
    rows = cursor.fetchall()
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join("" if v is None else str(v) for v in row) + " |" for row in rows]
    return "\n".join(lines)


def build(db_path: str, out_path: str) -> str:
    con = duckdb.connect(db_path, read_only=True)
    parts = [
        "# Relatório do pipeline de enriquecimento",
        "## Comparação entre execuções",
        "A acurácia é medida contra o gabarito. Ticket em quarentena conta como erro.",
        _table(
            con,
            """
            SELECT provider, strftime(executado_em, '%Y-%m-%d %H:%M') AS quando,
                   enriquecidos, quarentena,
                   chamadas_llm, cache_hits, round(custo_usd, 4) AS custo_usd,
                   round(latencia_media_ms) AS latencia_ms,
                   acc_categoria, acc_sentimento, acc_urgencia, acc_pedido_id
            FROM execucoes ORDER BY executado_em DESC LIMIT 10""",
        ),
        "## Preparação do dado (última execução)",
        _table(
            con,
            """SELECT split_part(motivo, ':', 1) AS motivo, count(*) AS tickets
                       FROM prep_rejeitados GROUP BY 1 ORDER BY 2 DESC""",
        ),
        _table(
            con,
            """SELECT coalesce(nullif(pii_encontrada, ''), '(nenhum)') AS pii_mascarada,
                       count(*) AS tickets FROM prep_tickets GROUP BY 1 ORDER BY 2 DESC""",
        ),
        "## Quarentena do enriquecimento",
        _table(
            con,
            "SELECT motivo, count(*) AS tickets FROM quarentena_enriquecimento "
            "GROUP BY 1 ORDER BY 2 DESC",
        ),
        "## Onde a categoria erra (esperada x obtida, só divergências)",
        _table(
            con,
            "SELECT * FROM matriz_confusao_categoria WHERE cat_esperada <> cat_obtida "
            "ORDER BY n DESC LIMIT 10",
        ),
        "## Fila de atendimento (10 primeiros)",
        _table(
            con,
            "SELECT ticket_id, prioridade, categoria, sentimento, pedido_id, "
            "acao_sugerida, resumo FROM mart_fila_atendimento LIMIT 10",
        ),
    ]
    con.close()
    text = "\n\n".join(parts) + "\n"
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return text
