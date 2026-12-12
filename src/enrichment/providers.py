"""Quem enriquece o ticket: o Claude (LLM) ou uma linha de base por regras.

A linha de base por palavras-chave existe por dois motivos: deixa o projeto rodar sem
chave de API (testes e CI) e dá a régua para medir quanto o LLM agrega. Se o LLM não
ganhar com folga das regras, não vale o custo.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Protocol

from enrichment.schema import TicketEnrichment

PEDIDO = re.compile(r"PED-\d{6}")

SYSTEM_PROMPT = """Você classifica tickets de atendimento de um e-commerce brasileiro.
Leia a mensagem do cliente e devolva os campos pedidos.

Critérios:
- categoria: o assunto principal. "outro" só para dúvidas gerais sem problema concreto.
- sentimento: o tom do cliente, não a gravidade do problema. Um pedido educado de ajuda
  sobre um problema sério é "neutro" ou "positivo".
- urgencia: "alta" quando o cliente ameaça reclamar em órgão de defesa ou cancelar, tem
  prazo para amanhã, ou reclama com irritação de cobrança ou de cancelamento;
  "baixa" para dúvidas gerais; "media" nos demais casos.
- pedido_id: copie exatamente o código PED-000000 se aparecer; senão, null.
- resumo: uma frase curta em português.

Dados pessoais já foram trocados por marcadores como [CPF] e [EMAIL]; ignore-os."""


@dataclass
class Result:
    enrichment: TicketEnrichment | None
    erro: str | None
    modelo: str
    tokens_entrada: int = 0
    tokens_saida: int = 0
    latencia_ms: int = 0


class Provider(Protocol):
    name: str

    def enrich(self, text: str) -> Result: ...


class RulesProvider:
    """Linha de base: palavras-chave. Rápida, grátis e limitada."""

    name = "regras"
    KEYWORDS = {
        "cancelamento": ["cancel", "desisti", "estorno"],
        "pagamento": ["cobra", "boleto", "pix", "cartao", "fatura", "pago"],
        "produto_defeituoso": [
            "quebrad",
            "nao liga",
            "defeito",
            "risco",
            "parou de funcionar",
            "cor errada",
        ],
        "entrega": ["chegou", "rastreio", "entrega", "transportadora", "recebi nada"],
        "acesso_conta": ["senha", "conta", "codigo", "login", "bloquead"],
    }

    def enrich(self, text: str) -> Result:
        start = time.perf_counter()
        lower = text.lower()
        categoria = next(
            (c for c, words in self.KEYWORDS.items() if any(w in lower for w in words)), "outro"
        )
        negative = any(
            w in lower for w in ("absurdo", "insatisf", "pessimo", "terceira vez", "procon")
        )
        positive = any(w in lower for w in ("obrigad", "adoro", "bem atendid"))
        sentimento = "negativo" if negative else "positivo" if positive else "neutro"
        if any(w in lower for w in ("procon", "cancelar tudo", "urgente")):
            urgencia = "alta"
        elif categoria == "outro":
            urgencia = "baixa"
        else:
            urgencia = "media"
        match = PEDIDO.search(text)
        enrichment = TicketEnrichment(
            categoria=categoria,
            sentimento=sentimento,
            urgencia=urgencia,
            pedido_id=match.group() if match else None,
            resumo=text[:80],
        )
        return Result(
            enrichment, None, self.name, latencia_ms=int((time.perf_counter() - start) * 1000)
        )


class ClaudeProvider:
    """Saída estruturada com o Claude: a resposta já volta validada pelo schema Pydantic."""

    def __init__(self, client=None, model: str = "claude-opus-5-5", effort: str = "low"):
        if client is None:
            import anthropic

            # Lê ANTHROPIC_API_KEY ou o login feito com `ant auth login`.
            client = anthropic.Anthropic()
        self.client = client
        self.model = model
        self.effort = effort
        self.name = model

    def enrich(self, text: str) -> Result:
        import anthropic

        start = time.perf_counter()
        try:
            response = self.client.beta.messages.parse(
                model=self.model,
                max_tokens=4096,
                # Classificação é tarefa simples: esforço baixo gasta menos tokens.
                output_config={"effort": self.effort},
                # Se o modelo recusar por política, a API tenta outro modelo na mesma chamada.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                system=[
                    {"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}
                ],
                messages=[{"role": "user", "content": f"<ticket>\n{text}\n</ticket>"}],
                output_format=TicketEnrichment,
            )
        except anthropic.RateLimitError:
            return self._error("limite_de_taxa", start)
        except anthropic.APIStatusError as exc:
            return self._error(f"api_{exc.status_code}", start)
        except anthropic.APIConnectionError:
            return self._error("conexao", start)

        latency = int((time.perf_counter() - start) * 1000)
        usage = response.usage
        if response.stop_reason == "refusal":
            erro = "recusa"
        elif response.stop_reason == "max_tokens":
            erro = "resposta_cortada"
        else:
            erro = None if response.parsed_output is not None else "saida_invalida"
        return Result(
            response.parsed_output if erro is None else None,
            erro,
            response.model,
            usage.input_tokens,
            usage.output_tokens,
            latency,
        )

    def _error(self, erro: str, start: float) -> Result:
        return Result(None, erro, self.model, latencia_ms=int((time.perf_counter() - start) * 1000))


# Preço por milhão de tokens (US$), para estimar custo. Confira a tabela atual da Anthropic.
PRICES = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
}


def cost_usd(model: str, tokens_in: int, tokens_out: int) -> float:
    price_in, price_out = PRICES.get(model, (0.0, 0.0))
    return (tokens_in * price_in + tokens_out * price_out) / 1_000_000
