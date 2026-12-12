"""Contrato do que o LLM deve devolver para cada ticket.

O mesmo modelo Pydantic serve para três coisas: pedir saída estruturada ao Claude,
validar a resposta e documentar o significado de cada campo.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Categoria = Literal[
    "entrega", "pagamento", "produto_defeituoso", "cancelamento", "acesso_conta", "outro"
]
Sentimento = Literal["negativo", "neutro", "positivo"]
Urgencia = Literal["baixa", "media", "alta"]

CATEGORIAS: tuple[str, ...] = Categoria.__args__  # type: ignore[attr-defined]
SENTIMENTOS: tuple[str, ...] = Sentimento.__args__  # type: ignore[attr-defined]
URGENCIAS: tuple[str, ...] = Urgencia.__args__  # type: ignore[attr-defined]


class TicketEnrichment(BaseModel):
    categoria: Categoria = Field(description="Assunto principal do ticket.")
    sentimento: Sentimento = Field(description="Tom do cliente na mensagem.")
    urgencia: Urgencia = Field(
        description="alta: dinheiro perdido, prazo vencido ou ameaça de cancelar/reclamar "
        "em órgão de defesa; media: problema real sem prejuízo imediato; baixa: dúvida."
    )
    pedido_id: str | None = Field(
        description="Número do pedido citado no texto, no formato PED-000000, ou null."
    )
    resumo: str = Field(description="Uma frase, em português, com o pedido do cliente.")
