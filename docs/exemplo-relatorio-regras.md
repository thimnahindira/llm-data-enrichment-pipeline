# Exemplo de relatório (linha de base por regras)

> Gerado com `enrichment run --provider regras`. Rode com `--provider claude` e compare.

## Comparação entre execuções

A acurácia é medida contra o gabarito. Ticket em quarentena conta como erro.

| provider | quando | enriquecidos | quarentena | chamadas_llm | cache_hits | custo_usd | latencia_ms | acc_categoria | acc_sentimento | acc_urgencia | acc_pedido_id |
|---|---|---|---|---|---|---|---|---|---|---|---|
| regras | 2026-12-12 20:47 | 300 | 0 | 300 | 0 | 0.0 | 0.0 | 0.66 | 0.9767 | 0.66 | 1.0 |

## Preparação do dado (última execução)

| motivo | tickets |
|---|---|
| duplicata_de | 12 |
| vazio | 5 |
| curto_demais | 1 |

| pii_mascarada | tickets |
|---|---|
| (nenhum) | 176 |
| cpf | 48 |
| telefone | 39 |
| email | 37 |

## Quarentena do enriquecimento

| motivo | tickets |
|---|---|

## Onde a categoria erra (esperada x obtida, só divergências)

| cat_esperada | cat_obtida | n |
|---|---|---|
| entrega | outro | 29 |
| cancelamento | outro | 14 |
| produto_defeituoso | entrega | 12 |
| pagamento | acesso_conta | 9 |
| pagamento | outro | 9 |
| produto_defeituoso | outro | 7 |
| entrega | cancelamento | 6 |
| acesso_conta | outro | 6 |
| outro | entrega | 5 |
| produto_defeituoso | cancelamento | 3 |

## Fila de atendimento (10 primeiros)

| ticket_id | prioridade | categoria | sentimento | pedido_id | acao_sugerida | resumo |
|---|---|---|---|---|---|---|
| TCK-00003 | 1 | cancelamento | negativo | PED-178468 |  | Oi, aqui e Paula. Veio a cor errada e com um risco enorme na tampa, pedido PED-1 |
| TCK-00009 | 1 | outro | negativo | PED-624050 |  | Oi, aqui e Ana. A tela do celular do pedido PED-624050 ta piscando sozinha. Absu |
| TCK-00021 | 1 | outro | negativo | PED-196670 |  | Oi, aqui e Julia. Me tiraram dinheiro duas vezes pela mesma compra PED-196670. A |
| TCK-00029 | 1 | cancelamento | negativo | PED-163739 | confirmar número do pedido com o cliente | Oi, aqui e Elisa. Desisti da compra PED-163739, como faco pra cancelar e receber |
| TCK-00036 | 1 | entrega | negativo | PED-942950 |  | Oi, aqui e Bruno. Comprei faz 15 dias e nada de entrega. pedido PED-942950. Pess |
| TCK-00039 | 1 | cancelamento | negativo |  |  | Oi, aqui e Fabio .O app fica pedindo pra eu me identificar e nao aceita meus dad |
| TCK-00041 | 1 | cancelamento | negativo | PED-721533 |  | Oi, aqui e Paula. Desisti da compra PED-721533, como faco pra cancelar e receber |
| TCK-00049 | 1 | cancelamento | negativo |  |  | Oi, aqui e Rafael. Chegou faltando pecas pra montar o armario. Estou muito insat |
| TCK-00050 | 1 | cancelamento | negativo | PED-308131 |  | Oi, aqui e Fabio. Desisti da compra PED-308131, como faco pra cancelar e receber |
| TCK-00051 | 1 | cancelamento | negativo |  |  | Oi, aqui e Carla. O motoboy nunca apareceu aqui em casa. Estou muito insatisfeit |
