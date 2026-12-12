"""Gerador de tickets de atendimento sintéticos, com rótulos de referência ("gabarito").

Simula a caixa de entrada de um e-commerce: mensagens livres, em português, com
erros de digitação, dados pessoais no meio do texto, duplicatas e mensagens vazias.
Cada ticket nasce com o rótulo correto (categoria, sentimento, urgência e pedido),
que faz o papel de uma amostra revisada por pessoas e serve para medir a qualidade
do enriquecimento.

Determinístico: o mesmo seed gera sempre os mesmos tickets.
"""

from __future__ import annotations

import json
import os
import random
from dataclasses import dataclass
from datetime import datetime, timedelta

START = datetime(2026, 11, 1, 8, 0)

TEMPLATES = {
    "entrega": [
        "meu pedido {pedido} ainda nao chegou, ja passou do prazo",
        "o rastreio do {pedido} parou faz {dias} dias",
        "comprei faz {dias} dias e nada de entrega. pedido {pedido}",
        "a transportadora diz que entregou o {pedido} mas eu nao recebi nada",
        "ate agora nada do meu pacote {pedido}, ninguem me fala onde esta",
        "o motoboy nunca apareceu aqui em casa",
    ],
    "pagamento": [
        "fui cobrado duas vezes no cartao pelo pedido {pedido}",
        "paguei o boleto do {pedido} e o sistema diz que nao foi pago",
        "o pix caiu mas o pedido {pedido} continua aguardando pagamento",
        "apareceu uma cobranca que eu nao reconheco na fatura",
        "me tiraram dinheiro duas vezes pela mesma compra {pedido}",
        "o valor que saiu da minha conta e maior do que o anunciado",
    ],
    "produto_defeituoso": [
        "o produto do pedido {pedido} veio quebrado",
        "recebi o {pedido} e o aparelho nao liga",
        "veio a cor errada e com um risco enorme na tampa, pedido {pedido}",
        "o item parou de funcionar depois de {dias} dias de uso",
        "a tela do celular do pedido {pedido} ta piscando sozinha",
        "chegou faltando pecas pra montar o armario",
    ],
    "cancelamento": [
        "quero cancelar o pedido {pedido}",
        "desisti da compra {pedido}, como faco pra cancelar e receber o estorno?",
        "pedi o cancelamento do {pedido} faz {dias} dias e o estorno nao veio",
        "nao quero mais o {pedido}, podem segurar o envio?",
    ],
    "acesso_conta": [
        "nao consigo entrar na minha conta, o codigo nao chega",
        "esqueci a senha e o link de recuperacao da erro",
        "minha conta foi bloqueada sem motivo",
        "o app fica pedindo pra eu me identificar e nao aceita meus dados",
    ],
    "outro": [
        "voces entregam no interior do para?",
        "qual o horario de atendimento de voces?",
        "vcs tem loja fisica em curitiba?",
    ],
}

TONES = {
    "negativo": [
        "Absurdo!",
        "Estou muito insatisfeita.",
        "Pessimo atendimento.",
        "Ja e a terceira vez que reclamo.",
    ],
    "neutro": ["", "Aguardo retorno.", "Podem verificar?"],
    "positivo": [
        "Obrigada desde ja!",
        "Sempre fui bem atendido por voces.",
        "Adoro a loja, so preciso dessa ajuda.",
    ],
}

ESCALATION = [
    "Vou abrir reclamacao no Procon.",
    "Se nao resolverem hoje vou cancelar tudo.",
    "Preciso disso urgente, era presente de aniversario amanha.",
]

NAMES = ["Ana", "Bruno", "Carla", "Diego", "Elisa", "Fabio", "Julia", "Marcos", "Paula", "Rafael"]


@dataclass
class Ticket:
    ticket_id: str
    criado_em: str
    canal: str
    texto: str

    def to_dict(self) -> dict:
        return self.__dict__.copy()


def _cpf(rng: random.Random) -> str:
    d = [rng.randint(0, 9) for _ in range(11)]
    return f"{d[0]}{d[1]}{d[2]}.{d[3]}{d[4]}{d[5]}.{d[6]}{d[7]}{d[8]}-{d[9]}{d[10]}"


def _typo(rng: random.Random, text: str) -> str:
    if len(text) < 10 or rng.random() > 0.3:
        return text
    i = rng.randrange(1, len(text) - 1)
    return text[:i] + text[i + 1] + text[i] + text[i + 2 :]


def urgency_for(categoria: str, sentimento: str, escalated: bool) -> str:
    """Regra do gabarito, a mesma descrita no schema para o LLM."""
    if escalated:
        return "alta"
    if categoria in ("pagamento", "cancelamento") and sentimento == "negativo":
        return "alta"
    if categoria == "outro":
        return "baixa"
    return "media"


def generate(n: int = 300, seed: int = 11) -> tuple[list[Ticket], list[dict], list[str]]:
    """Devolve (tickets, gabarito, pedidos existentes no sistema)."""
    rng = random.Random(seed)
    pedidos = [f"PED-{rng.randint(100000, 999999)}" for _ in range(400)]
    tickets, gold = [], []
    clock = START

    for i in range(n):
        clock += timedelta(minutes=rng.randint(1, 90))
        categoria = rng.choices(list(TEMPLATES), [30, 20, 18, 14, 10, 8])[0]
        sentimento = rng.choices(list(TONES), [60, 28, 12])[0]
        escalated = sentimento == "negativo" and categoria != "outro" and rng.random() < 0.25
        template = rng.choice(TEMPLATES[categoria])
        pedido = rng.choice(pedidos) if "{pedido}" in template else None
        # Às vezes o cliente erra o número do pedido: não existe no sistema.
        if pedido and rng.random() < 0.05:
            pedido = f"PED-{rng.randint(100000, 999999)}"
        corpo = template.format(pedido=pedido or "", dias=rng.randint(2, 20))
        partes = [
            f"Oi, aqui e {rng.choice(NAMES)}.",
            corpo[0].upper() + corpo[1:] + ".",
            rng.choice(TONES[sentimento]),
        ]
        if escalated:
            partes.append(rng.choice(ESCALATION))
        # Dados pessoais que nunca deveriam chegar ao LLM sem máscara.
        pii = rng.random()
        if pii < 0.15:
            partes.append(f"Meu CPF e {_cpf(rng)}.")
        elif pii < 0.30:
            partes.append(f"Me responde no email {rng.choice(NAMES).lower()}{i}@exemplo.com.br")
        elif pii < 0.40:
            partes.append(
                f"Meu telefone e (11) 9{rng.randint(1000, 9999)}-{rng.randint(1000, 9999)}"
            )
        original = " ".join(p for p in partes if p)
        texto = _typo(rng, original)
        if pedido and pedido not in texto:
            texto = original  # o erro de digitação não pode cair no código do pedido

        ticket = Ticket(
            f"TCK-{i:05d}",
            clock.strftime("%Y-%m-%d %H:%M:%S"),
            rng.choices(["email", "chat", "app"], [40, 40, 20])[0],
            texto,
        )
        tickets.append(ticket)
        gold.append(
            {
                "ticket_id": ticket.ticket_id,
                "categoria": categoria,
                "sentimento": sentimento,
                "urgencia": urgency_for(categoria, sentimento, escalated),
                "pedido_id": pedido,
            }
        )

    # Problemas de origem: reenvios (duplicatas) e mensagens vazias.
    for j, original in enumerate(rng.sample(tickets, max(1, n // 25))):
        tickets.append(Ticket(f"TCK-D{j:04d}", original.criado_em, original.canal, original.texto))
    for j in range(max(1, n // 50)):
        tickets.append(
            Ticket(
                f"TCK-V{j:04d}",
                clock.strftime("%Y-%m-%d %H:%M:%S"),
                "app",
                rng.choice(["", "  ", "oi", "?"]),
            )
        )
    return tickets, gold, pedidos


def write(folder: str, n: int = 300, seed: int = 11) -> dict[str, str]:
    tickets, gold, pedidos = generate(n, seed)
    os.makedirs(folder, exist_ok=True)
    paths = {
        "tickets": os.path.join(folder, "tickets.jsonl"),
        "gabarito": os.path.join(folder, "gabarito.jsonl"),
        "pedidos": os.path.join(folder, "pedidos.jsonl"),
    }
    with open(paths["tickets"], "w", encoding="utf-8") as fh:
        fh.writelines(json.dumps(t.to_dict(), ensure_ascii=False) + "\n" for t in tickets)
    with open(paths["gabarito"], "w", encoding="utf-8") as fh:
        fh.writelines(json.dumps(g, ensure_ascii=False) + "\n" for g in gold)
    with open(paths["pedidos"], "w", encoding="utf-8") as fh:
        fh.writelines(json.dumps({"pedido_id": p}) + "\n" for p in pedidos)
    return paths
