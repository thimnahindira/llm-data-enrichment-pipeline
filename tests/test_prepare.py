from enrichment.prepare import mask_pii, prepare, rejection_reason


def test_masks_cpf_email_and_phone():
    text = "CPF 123.456.789-09, email ana.souza@exemplo.com.br, fone (11) 98765-4321"
    masked, found = mask_pii(text)
    assert "123.456" not in masked and "@" not in masked and "98765" not in masked
    assert set(found) == {"cpf", "email", "telefone"}
    assert "[CPF]" in masked and "[EMAIL]" in masked and "[TELEFONE]" in masked


def test_order_codes_are_not_mistaken_for_pii():
    masked, found = mask_pii("pedido PED-123456 atrasado")
    assert masked == "pedido PED-123456 atrasado" and found == []


def test_rejects_empty_and_short():
    assert rejection_reason("   ") == "vazio"
    assert rejection_reason("oi") == "curto_demais"
    assert rejection_reason("meu pedido nao chegou") is None


def test_duplicates_point_to_the_first_ticket():
    tickets = [
        {
            "ticket_id": "A",
            "criado_em": "2026-01-01 10:00:00",
            "canal": "app",
            "texto": "Meu pedido PED-111111 nao chegou!",
        },
        {
            "ticket_id": "B",
            "criado_em": "2026-01-01 10:05:00",
            "canal": "app",
            "texto": "meu  pedido PED-111111 nao chegou",
        },
    ]
    ready, rejected = prepare(tickets)
    assert [t["ticket_id"] for t in ready] == ["A"]
    assert rejected[0]["motivo"] == "duplicata_de:A"
