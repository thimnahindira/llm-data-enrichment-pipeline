from types import SimpleNamespace

import duckdb

from enrichment import pipeline, report
from enrichment.providers import ClaudeProvider, Result, RulesProvider
from enrichment.schema import TicketEnrichment


def test_end_to_end_with_rules(tmp_path):
    db, raw = str(tmp_path / "t.duckdb"), str(tmp_path / "raw")
    summary = pipeline.run(db, raw, RulesProvider(), n_tickets=120)
    assert summary.tickets_rejeitados > 0
    assert summary.enriquecidos + summary.quarentena == summary.tickets_preparados
    assert 0 < summary.acuracia["categoria"] <= 1

    con = duckdb.connect(db, read_only=True)
    # Nenhum CPF chega ao texto que iria para o LLM.
    leaked = con.execute(
        "SELECT count(*) FROM prep_tickets "
        "WHERE regexp_matches(texto_mascarado, '\\d{3}\\.\\d{3}\\.\\d{3}-\\d{2}')"
    ).fetchone()[0]
    assert leaked == 0
    assert con.execute("SELECT count(*) FROM mart_fila_atendimento").fetchone()[0] > 0
    con.close()

    text = report.build(db, str(tmp_path / "r.md"))
    assert "Comparação entre execuções" in text


def test_second_run_uses_cache(tmp_path):
    db, raw = str(tmp_path / "t.duckdb"), str(tmp_path / "raw")
    first = pipeline.run(db, raw, RulesProvider(), n_tickets=60)
    second = pipeline.run(db, raw, RulesProvider(), n_tickets=60)
    assert first.chamadas_llm == first.tickets_preparados
    assert second.chamadas_llm == 0 and second.cache_hits == second.tickets_preparados


class HallucinatingProvider:
    """Sempre devolve um pedido que não está no texto."""

    name = "inventa"

    def enrich(self, text):
        e = TicketEnrichment(
            categoria="entrega",
            sentimento="neutro",
            urgencia="media",
            pedido_id="PED-000000",
            resumo="x",
        )
        return Result(e, None, "fake")


def test_invented_order_goes_to_quarantine(tmp_path):
    db, raw = str(tmp_path / "t.duckdb"), str(tmp_path / "raw")
    summary = pipeline.run(db, raw, HallucinatingProvider(), n_tickets=40)
    assert summary.quarentena == summary.tickets_preparados
    con = duckdb.connect(db, read_only=True)
    motivos = {r[0] for r in con.execute("SELECT motivo FROM quarentena_enriquecimento").fetchall()}
    assert motivos == {"pedido_inventado"}


class FakeMessages:
    def __init__(self, stop_reason="end_turn"):
        self.calls = []
        self.stop_reason = stop_reason

    def parse(self, **kwargs):
        self.calls.append(kwargs)
        parsed = TicketEnrichment(
            categoria="pagamento",
            sentimento="negativo",
            urgencia="alta",
            pedido_id=None,
            resumo="Cobrança em dobro.",
        )
        return SimpleNamespace(
            stop_reason=self.stop_reason,
            parsed_output=parsed if self.stop_reason == "end_turn" else None,
            model="claude-opus-5-5",
            usage=SimpleNamespace(input_tokens=500, output_tokens=80),
        )


def test_claude_provider_sends_schema_and_reads_usage():
    messages = FakeMessages()
    provider = ClaudeProvider(client=SimpleNamespace(beta=SimpleNamespace(messages=messages)))
    result = provider.enrich("fui cobrado duas vezes [CPF]")
    assert result.erro is None and result.enrichment.categoria == "pagamento"
    assert (result.tokens_entrada, result.tokens_saida) == (500, 80)
    call = messages.calls[0]
    assert call["output_format"] is TicketEnrichment
    assert call["model"] == "claude-opus-5-5"
    assert "[CPF]" in call["messages"][0]["content"]


def test_claude_refusal_becomes_error():
    messages = FakeMessages(stop_reason="refusal")
    provider = ClaudeProvider(client=SimpleNamespace(beta=SimpleNamespace(messages=messages)))
    result = provider.enrich("texto")
    assert result.enrichment is None and result.erro == "recusa"
