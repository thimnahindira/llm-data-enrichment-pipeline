# Como rodar

## Instalar

```bash
git clone https://github.com/thimnahindira/llm-data-enrichment-pipeline
cd llm-data-enrichment-pipeline
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

## 1. Linha de base (sem custo)

```bash
enrichment run --provider regras
```

Gera 300 tickets em `data/raw/`, roda todas as etapas e escreve `reports/relatorio.md`.

## 2. Com o Claude

Autentique uma vez: `ant auth login` (login pelo navegador numa conta do Claude Console)
ou defina a variável `ANTHROPIC_API_KEY` com uma chave criada no Console.

```bash
enrichment run --provider claude --limit 20   # amostra pequena: veja o custo no resumo
enrichment run --provider claude              # base inteira
```

Opções úteis:

- `--model claude-sonnet-5-5` ou `--model claude-haiku-5-5` para comparar modelos
  mais baratos com o padrão (`claude-opus-5-5`);
- `--effort medium` para ver se mais raciocínio melhora a acurácia.

Cada combinação de modelo tem o seu cache: rodar o mesmo modelo de novo não gasta nada.

## 3. Explorar o banco

```bash
duckdb data/tickets.duckdb
```

```sql
-- Histórico das execuções: compare regras x Claude
SELECT provider, acc_categoria, acc_urgencia, custo_usd, latencia_media_ms FROM execucoes;

-- Onde o modelo errou a categoria
SELECT a.ticket_id, cat_esperada, cat_obtida, p.texto_mascarado
FROM avaliacao a JOIN prep_tickets p USING (ticket_id)
WHERE cat_esperada <> cat_obtida LIMIT 10;

-- O que foi para a quarentena e por quê
SELECT * FROM quarentena_enriquecimento;

-- A fila que o time de atendimento usaria
SELECT * FROM mart_fila_atendimento LIMIT 20;
```

## Começar do zero

Apague `data/` e `reports/`.
