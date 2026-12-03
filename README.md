# OLAP — Mobilidade Urbana em São Carlos SP

Data warehouse OLAP sobre transporte público de São Carlos, SP.
Disciplina **SCC0245 – Processamento Analítico de Dados** · ICMC/USP

Coleta posições de ônibus em tempo real via API Mobilibus, enriquece com dados
geográficos do IBGE (Censo 2022) e clima histórico da Open-Meteo, e
materializa uma constelação de fatos em `datawarehouse/warehouse.duckdb`.

---

## Requisitos

- Python 3.13+
- Docker e Docker Compose (apenas para os coletores em tempo real)

---

## Setup

```bash
source ./setup.sh
```

Cria o virtualenv `.venv` e instala todas as dependências declaradas em `pyproject.toml`.
Depois de rodar, o ambiente fica ativo no terminal atual.

Para ativar em outro terminal:

```bash
source .venv/bin/activate
```

---

## Rodar o dashboard

Com Makefile:

```bash
make web
```

Sem Makefile:

```bash
.venv/bin/python -m streamlit run web/main.py
```

Abre o dashboard Streamlit no navegador. O warehouse `datawarehouse/warehouse.duckdb` já está incluído no repositório.

---

## Reprocessar o ETL

Popula (ou recria) o warehouse a partir dos dados brutos em `sources/data/raw/`.

Com Makefile:

```bash
make etl
```

Sem Makefile:

```bash
.venv/bin/python -m etl.build
```

---

## Coletores em tempo real 

Os dados brutos já estão commitados. Os coletores são necessários apenas para coletar novos dados.

```bash
cd sources/collectors
make up      # sobe os coletores
make logs    # acompanha os logs
make down    # derruba tudo
```

---

## Dados estáticos de rotas 

Os dados de rotas, paradas e horários já estão commitados em `sources/data/raw/bus_routes/`.
Re-execute apenas se as rotas forem alteradas:

Com Makefile:

```bash
make bus-collect
```

Sem Makefile:

```bash
.venv/bin/python sources/bus_routes/collect.py
```

---

## Estrutura

```
olap/
├── sources/data/raw/   dados brutos (veículos, clima, rotas, IBGE)
├── etl/                transforma raw → warehouse.duckdb
├── datawarehouse/      warehouse.duckdb gerado pelo ETL
├── web/                dashboard Streamlit
└── tools/              utilitários de acesso ao warehouse
```
