"""Preparação do dado antes da IA: a etapa que decide se o enriquecimento presta.

* normaliza espaços e caixa para comparar textos;
* mascara dados pessoais (CPF, e-mail, telefone) antes de qualquer envio ao LLM;
* marca duplicatas (mesmo texto normalizado) para não pagar duas vezes pela mesma coisa;
* barra mensagens sem conteúdo útil.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata

CPF = re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b")
EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(\.[\w-]+)+\b")
PHONE = re.compile(r"\(?\b\d{2}\)?\s?9?\d{4}-?\d{4}\b")
MIN_WORDS = 3


def mask_pii(text: str) -> tuple[str, list[str]]:
    """Troca dados pessoais por marcadores e devolve quais tipos foram encontrados."""
    found = []
    for name, pattern, token in (
        ("cpf", CPF, "[CPF]"),
        ("email", EMAIL, "[EMAIL]"),
        ("telefone", PHONE, "[TELEFONE]"),
    ):
        text, count = pattern.subn(token, text)
        if count:
            found.append(name)
    return text, found


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s-]", " ", text)).strip()


def content_hash(text: str) -> str:
    return hashlib.sha256(normalize(text).encode()).hexdigest()


def rejection_reason(text: str) -> str | None:
    if not text or not text.strip():
        return "vazio"
    if len(normalize(text).split()) < MIN_WORDS:
        return "curto_demais"
    return None


def prepare(tickets: list[dict]) -> tuple[list[dict], list[dict]]:
    """Devolve (prontos para enriquecer, rejeitados com motivo)."""
    ready, rejected, seen = [], [], {}
    for ticket in sorted(tickets, key=lambda t: (t["criado_em"], t["ticket_id"])):
        reason = rejection_reason(ticket["texto"])
        if reason:
            rejected.append({**ticket, "motivo": reason})
            continue
        masked, pii = mask_pii(ticket["texto"])
        digest = content_hash(masked)
        if digest in seen:
            rejected.append({**ticket, "motivo": f"duplicata_de:{seen[digest]}"})
            continue
        seen[digest] = ticket["ticket_id"]
        ready.append(
            {
                **ticket,
                "texto_mascarado": masked,
                "pii_encontrada": ",".join(pii),
                "hash_conteudo": digest,
            }
        )
    return ready, rejected
