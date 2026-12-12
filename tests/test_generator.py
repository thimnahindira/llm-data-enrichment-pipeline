import re

from enrichment.generator import generate


def test_deterministic_and_labeled():
    a, gold_a, _ = generate(50, seed=3)
    b, gold_b, _ = generate(50, seed=3)
    assert [t.texto for t in a] == [t.texto for t in b] and gold_a == gold_b
    assert len(gold_a) == 50


def test_gold_order_id_appears_in_text():
    tickets, gold, _ = generate(200)
    by_id = {t.ticket_id: t.texto for t in tickets}
    for g in gold:
        if g["pedido_id"]:
            assert g["pedido_id"] in by_id[g["ticket_id"]]


def test_contains_pii_duplicates_and_empty():
    tickets, _, _ = generate(200)
    texts = [t.texto for t in tickets]
    assert any(re.search(r"\d{3}\.\d{3}\.\d{3}-\d{2}", t) for t in texts)
    assert len(texts) > len(set(texts))
    assert any(not t.strip() for t in texts)
