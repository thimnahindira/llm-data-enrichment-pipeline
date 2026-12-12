# Enriquecimento de dados com LLM: do texto livre à fila de atendimento

> **Projeto de estudos.** Escrevi que "IA não começa no modelo, começa no dado". Este
> repositório é a versão prática dessa ideia: um pipeline de engenharia de dados em que
> o LLM é uma etapa entre outras, cercada de preparação, validação, avaliação e controle
> de custo. Os tickets são sintéticos.

Um e-commerce recebe centenas de mensagens livres por dia ("meu pedido não chegou",
"fui cobrado duas vezes"...). O pipeline transforma esse texto em dado estruturado
(categoria, sentimento, urgência, número do pedido e resumo) e entrega uma **fila de
atendimento priorizada**. O enriquecimento é feito pelo **Claude** com saída estruturada,
e comparado com uma **linha de base por regras** para provar que o LLM vale o custo.

## Arquitetura

```mermaid
flowchart LR
    T[Tickets brutos<br/>JSONL] --> R[(raw_tickets)]
    R --> P[Preparação<br/>máscara de dados pessoais<br/>duplicatas, vazios]
    P -->|rejeitados| PR[(prep_rejeitados)]
    P --> C{Cache por<br/>hash do conteúdo}
    C -- já visto --> V
    C -- novo --> L[Claude<br/>saída estruturada<br/>Pydantic]
    L --> V[Validação<br/>schema + ancoragem<br/>+ pedido existe?]
    V -->|reprovados| Q[(quarentena)]
    V --> E[(tickets_enriquecidos)]
    E --> A[Avaliação<br/>contra o gabarito]
    E --> M[(mart_fila_atendimento<br/>mart_volume_diario)]
    A --> REP[Relatório<br/>acurácia, custo, latência]
```

Tudo roda localmente com Python e **DuckDB**. Cada etapa grava uma tabela, então dá para
abrir o banco e ver o que aconteceu em qualquer ponto.

## O que o projeto mostra

| Tema | Onde está |
|---|---|
| Preparação do dado antes da IA: máscara de CPF, e-mail e telefone; duplicatas; textos vazios | [`src/enrichment/prepare.py`](src/enrichment/prepare.py) |
| Contrato da saída do LLM como schema Pydantic | [`src/enrichment/schema.py`](src/enrichment/schema.py) |
| Chamada ao Claude com saída estruturada, esforço baixo, cache de prompt e fallback | [`src/enrichment/providers.py`](src/enrichment/providers.py) |
| Linha de base por regras para medir o ganho do LLM | [`src/enrichment/providers.py`](src/enrichment/providers.py) |
| Cache por hash: o mesmo texto nunca é pago duas vezes | [`src/enrichment/pipeline.py`](src/enrichment/pipeline.py) |
| Validação de negócio: pedido inventado vai para quarentena | [`src/enrichment/pipeline.py`](src/enrichment/pipeline.py) |
| Avaliação contra gabarito, matriz de confusão, custo e latência por execução | [`src/enrichment/pipeline.py`](src/enrichment/pipeline.py), [`src/enrichment/report.py`](src/enrichment/report.py) |
| Testes sem gastar com API (cliente falso) e CI | [`tests/`](tests), [`.github/workflows/ci.yml`](.github/workflows/ci.yml) |

## Por que cada etapa existe

| Etapa | Problema que resolve |
|---|---|
| **Máscara de dados pessoais** | CPF, e-mail e telefone não precisam sair da empresa para classificar um ticket. A máscara é aplicada antes de qualquer envio. |
| **Duplicatas e vazios** | Cliente que reenvia a mesma mensagem não pode virar dois tickets, nem duas cobranças de API. |
| **Saída estruturada** | O modelo devolve JSON validado contra o schema. Nada de interpretar texto livre com regex. |
| **Ancoragem** | Se o modelo devolve um número de pedido que não está no texto, ele inventou. A resposta vai para a quarentena. |
| **Pedido existe?** | Se o número está no texto mas não existe no sistema, o cliente digitou errado: a fila sugere confirmar. |
| **Cache** | Reprocessar o mesmo dia não chama o modelo de novo. Custo previsível. |
| **Gabarito e linha de base** | Sem medir, "o LLM é melhor" é opinião. Com gabarito, vira número, e a linha de base mostra quanto custa cada ponto de acurácia. |

## Resultado da linha de base

Com a linha de base por regras (300 tickets, sem custo), o pipeline gera
[este relatório](docs/exemplo-relatorio-regras.md):

| Campo | Acurácia das regras |
|---|---|
| categoria | 66% |
| sentimento | 98% |
| urgência | 66% |
| pedido | 100% |

As regras acertam o que tem palavra-chave óbvia e erram quando o cliente escreve de outro
jeito ("o motoboy nunca apareceu" é entrega, "vou cancelar tudo" não é pedido de
cancelamento). É aí que o LLM precisa provar o seu valor.

**Rode com o Claude e preencha:** a seção "Diário de estudo" abaixo é o lugar para
anotar acurácia, custo e tempo da sua execução.

## Como rodar

```bash
pip install -e ".[dev]"

# 1. Linha de base por regras: grátis, roda em segundos
enrichment run --provider regras

# 2. Com o Claude: autentique uma vez
ant auth login            # ou defina ANTHROPIC_API_KEY
enrichment run --provider claude --limit 20      # teste pequeno para ver o custo
enrichment run --provider claude                 # os 300 tickets

# 3. Ver o resultado
cat reports/relatorio.md
duckdb data/tickets.duckdb "SELECT * FROM mart_fila_atendimento LIMIT 10"
```

O relatório compara as execuções lado a lado (regras x Claude): acurácia por campo,
quantos foram para a quarentena, chamadas feitas, acertos de cache, custo em dólar e
latência média. Detalhes em [`docs/como-rodar.md`](docs/como-rodar.md).

**Testes:** `pytest -q`. Eles não chamam a API: usam a linha de base e um cliente falso
que imita a resposta do Claude.

## Estrutura

```
src/enrichment/
  generator.py     tickets sintéticos com gabarito
  prepare.py       máscara de dados pessoais, duplicatas, textos inválidos
  schema.py        contrato da saída (Pydantic)
  providers.py     Claude e linha de base por regras
  pipeline.py      etapas, cache, validação, avaliação e marts no DuckDB
  report.py        relatório em Markdown
  cli.py           linha de comando
tests/             testes sem custo de API
docs/              como rodar e exemplo de relatório
```

## Próximos passos de estudo

- [ ] Message Batches API para processar o volume diário com metade do custo
- [ ] Comparar modelos e níveis de esforço na mesma base (custo x acurácia)
- [ ] Gabarito revisado por pessoas para uma amostra de tickets reais anonimizados
- [ ] Orquestrar com Airflow ou Dagster e alertar quando a acurácia cair

## Diário de estudo

<!-- Rode com --provider claude e anote: acurácia por campo, custo total, latência
     média, exemplos em que o modelo acertou e as regras erraram (e o contrário). -->
