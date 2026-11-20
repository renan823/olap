# OLAP — Mobilidade Urbana em São Carlos SP

Data warehouse OLAP sobre transporte público de São Carlos, SP.
Disciplina **SCC0245 – Processamento Analítico de Dados** · ICMC/USP

Coleta posições de ônibus em tempo real via API Mobilibus, enriquece com dados
geográficos do OpenStreetMap e clima histórico real (ERA5) da Open-Meteo, e
materializa uma constelação de fatos no PostgreSQL.

---

## Estrutura do repositório

```
olap/
├── collectors/   coleta contínua → S3 (veículos + clima)
├── etl/          S3 → PostgreSQL  (star schema / constelação)
├── geo/          dados estáticos OSM (197 bairros de São Carlos)
├── tools/        cliente Go para explorar a API + notebook de análise
├── infra/        infraestrutura (PostgreSQL via Docker Compose)
└── antigo/       código legado preservado (não usar em produção)
```

---

## Arquitetura

```
Mobilibus API ──► collectors/vehicles/   (Redpanda Connect, 1 min)
                       │
                       ▼
                  S3  raw/vehicles/year=/month=/day=/*.parquet
                       │
Open-Meteo ERA5 ──► collectors/weather/  (Python batch, diário)
                       │
                       ▼
              S3  raw/clima_horaria/year=/month=/day=/*.parquet
                       │
                       ▼
                  etl/build.py
                       │
                       ▼
                  PostgreSQL  (constelação de fatos)
```

Dados brutos ficam num object store S3-compatível particionado por Hive
(`year=/month=/day=/`). Em desenvolvimento local, o `docker-compose.yml` dentro
de `collectors/` sobe o `adobe/s3mock` automaticamente na porta 9000.

---

## Módulos

### `collectors/` — Coletores de dados

Dois coletores que rodam em background e gravam Parquet diretamente no S3.

**Dependências:** Docker ≥ 24 e Docker Compose ≥ 2 (plugin `docker compose`).

```bash
cd collectors
cp .env.example .env   # ajuste credenciais se necessário
make up                # sobe S3 + workers
make logs              # acompanha logs
make peek-vehicles     # preview SQL das últimas posições
make peek-weather      # preview SQL das últimas leituras de clima
make explore           # REPL DuckDB interativo (views: vehicles, weather)
make down              # derruba tudo
```

#### `vehicles/` — Posições de ônibus (Redpanda Connect)

| Parâmetro | Padrão | Env var |
|---|---|---|
| Intervalo de coleta | 1 min | `COLLECT_INTERVAL` |
| Janela de flush | 1 h | `FLUSH_PERIOD` |
| Fonte | `mobilibus.com/api/vehicles` | — |
| Destino S3 | `raw/vehicles/year=/month=/day=/` | — |

Lê 331 pares `RouteID`/`TripID` de `vehicles/config/targets.json`, faz GET
paralelo para cada viagem, descarta 404 (viagem sem veículo ativo) e acumula
até o flush.

**Schema Parquet — `raw/vehicles/`:**

| Campo | Tipo | Descrição |
|---|---|---|
| `vehicleId` | UTF8 | Identificador do veículo |
| `positionTime` | UTF8 | Horário da posição (HH:MM:SS) |
| `lat` / `lng` | DOUBLE | Coordenadas GPS |
| `percTravelled` | INT64 | % da viagem concluída (0–100) |
| `heading` | INT64 | Direção em graus (0–359) |
| `startTime` | UTF8 | Horário de início da viagem |
| `delay` | INT64 | Atraso em segundos (negativo = adiantado) |
| `seq` | INT64 | Número de sequência da captura |
| `trip_id` | UTF8 | ID da viagem |
| `route_id` | UTF8 | ID da rota |
| `collected_at` | UTF8 | Timestamp UTC da coleta |

#### `weather/` — Clima histórico ERA5 (Python batch)

| Parâmetro | Padrão | Env var |
|---|---|---|
| Frequência | Diária | — |
| Lookback | 7 dias | `WEATHER_LOOKBACK_DAYS` |
| Fonte | Open-Meteo Archive API (ERA5 real) | — |
| Destino S3 | `raw/clima_horaria/year=/month=/day=/` | — |

Consulta 5 macrorregiões estratégicas de São Carlos (**Centro, Norte, Sul, Leste, Oeste**)
no endpoint `/v1/archive` da Open-Meteo (dados ERA5 reais, granularidade horária, lag de
~5 dias). Otimiza a coleta reduzindo 197 chamadas redundantes para apenas 5 requisições diárias,
evitando bloqueios de API (*rate limits*) e redundâncias.

**Schema Parquet — `raw/clima_horaria/`:**

| Campo | Tipo | Descrição |
|---|---|---|
| `bairro_sk` | INT64 | Chave da Macrorregião (1..5) |
| `osm_id` | INT64 | Identificador de referência |
| `valid_at` | INT64 | Unix timestamp da hora medida |
| `collected_at` | UTF8 | Timestamp UTC da coleta |
| `requested_latitude` | DOUBLE | Latitude consultada |
| `requested_longitude` | DOUBLE | Longitude consultada |
| `temperature_2m` | DOUBLE | Temperatura a 2 m (°C) |
| `relative_humidity_2m` | DOUBLE | Umidade relativa (%) |
| `apparent_temperature` | DOUBLE | Sensação térmica (°C) |
| `precipitation` | DOUBLE | Precipitação acumulada (mm) |
| `rain` | DOUBLE | Chuva (mm) |
| `weather_code` | INT64 | Código WMO da condição |
| `wind_speed_10m` | DOUBLE | Velocidade do vento a 10 m (km/h) |
| `wind_direction_10m` | DOUBLE | Direção do vento (graus) |

---

### `etl/` — ETL OLAP

Lê os Parquets do S3 e materializa a constelação de fatos no PostgreSQL.

```bash
DATABASE_URL=postgresql://user:pass@localhost:5433/olap python etl/build.py
```

Ou pelo Makefile raiz:

```bash
make etl
```

Ver seção [Modelo de Dados](#modelo-de-dados) para o schema completo.

---

### `geo/` — Dados geográficos estáticos

Scripts Python que coletam bairros e ruas de São Carlos via Overpass API
(OpenStreetMap) e salvam em Parquet. Executar uma vez.

```bash
python geo/collect.py   # coleta OSM → JSON + Parquet
python geo/clean.py     # deduplica e filtra → neighborhoods_clean.parquet
```

**Saída:** `geo/data/neighborhoods_clean.parquet` — 197 bairros com
`bairro_sk`, `nome`, `tipo_osm`, `latitude`, `longitude`, `osm_id`.

---

### `tools/` — Utilitários

**`bus/`** — cliente Go que interroga a API Mobilibus para descobrir rotas,
trips, paradas e horários. Usado para gerar o `collectors/vehicles/config/targets.json`.

```bash
cd tools/bus && go run ./cmd/main.go
```

**`notebook.py`** — notebook Marimo para análise e visualização.

```bash
make notebook
```

---

### `infra/` — Infraestrutura

```bash
docker compose -f infra/warehouse.yml up -d   # PostgreSQL na porta 5433
```

---

## Modelo de Dados

### Constelação de fatos

```
                              dim_tempo
                                  │
dim_setor_censitario ──────► fact_posicao_veiculo ◄── dim_veiculo
       │                          │
   dim_bairro           dim_flags_veiculo (junk)
       │
dim_regiao_clima ──────────► fact_posicao_veiculo
       │
       │                     fact_viagem ◄── dim_veiculo
       │                          │
       │                      dim_tempo
       │
dim_parada ──► dim_parada_rota ◄── dim_rota ◄── dim_forma
                                       │
                                   dim_horario

dim_regiao_clima ──► fact_clima_horario ◄── dim_tempo
```

Os fatos `fact_posicao_veiculo` e `fact_clima_horario` compartilham `dim_regiao_clima` (5 macrorregiões: Centro, Norte, Sul, Leste, Oeste)
e `dim_tempo`, habilitando consultas **drill-across** instantâneas entre mobilidade e clima.
O fato `fact_posicao_veiculo` conecta-se também a `dim_setor_censitario` (IBGE Censo 2022) e `dim_bairro`.

---

### Dimensões

**`dim_regiao_clima`** — 5 Macrorregiões de São Carlos

| Coluna | Descrição |
|---|---|
| `regiao_sk` | Chave substituta (1=Centro, 2=Norte, 3=Sul, 4=Leste, 5=Oeste) |
| `nome_regiao` | Centro / Norte / Sul / Leste / Oeste |
| `descricao` | Detalhes da cobertura (ex: UFSCar, Aracy, Vila Nery, Vila Prado) |
| `latitude` / `longitude` | Coordenadas centrais da região de medição |

---

### Dimensões

**`dim_tempo`** — granularidade: 1 minuto

| Coluna | Descrição |
|---|---|
| `tempo_sk` | Chave substituta (`YYYYMMDDHHmm`) |
| `data_completa` | Data |
| `ano`, `mes`, `dia` | Hierarquia de data |
| `dia_semana_num` / `dia_semana_nome` | 0=Dom … 6=Sáb |
| `eh_fim_semana` | Booleano |
| `hora`, `minuto` | Hierarquia de hora |
| `bucket_15min_id` / `bucket_15min_rotulo` | Janelas de 15 min |
| `periodo_dia` | Madrugada / Manhã / Tarde / Noite |

**`dim_veiculo`**

| Coluna | Descrição |
|---|---|
| `veiculo_sk` | Chave substituta |
| `id_veiculo` | Identificador original do veículo |

**`dim_setor_censitario`** (fonte: IBGE Censo 2022)

| Coluna | Descrição |
|---|---|
| `setor_sk` | Chave substituta |
| `cd_setor` | Código do setor censitário IBGE (15 dígitos) |
| `cd_mun` / `nome_municipio` | Código e nome do município (São Carlos) |
| `cd_dist` / `nome_distrito` | Código e nome do distrito |
| `cd_subdist` / `nome_subdist` | Código e nome do subdistrito |
| `bairro_sk` / `nome_bairro` | FK e nome do bairro de referência |
| `latitude_centroide` / `longitude_centroide` | Coordenadas do centroide do setor |
| `geometria_wkt` | Geometria do polígono em formato WKT |

**`dim_bairro`** — 197 linhas (fonte: OpenStreetMap)

| Coluna | Descrição |
|---|---|
| `bairro_sk` | Chave substituta |
| `nome` | Nome do bairro |
| `tipo_osm` | `neighbourhood` ou `suburb` |
| `latitude` / `longitude` | Centroide OSM |
| `osm_id` | ID original no OpenStreetMap |
| `cidade` / `estado` | São Carlos / SP |

**`dim_rota`** — uma linha por viagem (rota × variante × sentido)

| Coluna | Descrição |
|---|---|
| `rota_sk` | Chave substituta |
| `id_rota` | ID da rota na API |
| `nome_curto` | Número da linha (01, 04 …) |
| `nome_rota` | Nome completo |
| `id_viagem` | ID da viagem |
| `descricao_viagem` | Descrição da viagem |
| `id_direcao` | 0 = Ida, 1 = Volta |
| `descricao_direcao` | Ida / Volta |
| `ar_condicionado` | Ar-condicionado disponível |

**`dim_flags_veiculo`** — junk dimension (64 combinações)

| Coluna | Valores |
|---|---|
| `categoria_atraso` | No horário / Atraso leve / Atraso moderado / Atraso severo |
| `eh_chegando` | TRUE se `perc_percorrido ≥ 90%` |
| `direcao_cardinal` | N / NE / L / SE / S / SO / O / NO |

**`dim_parada`**, **`dim_parada_rota`**, **`dim_horario`**, **`dim_forma`** —
dados estáticos de paradas, sequência e geometria de rotas, horários programados.

---

### Tabelas de fato

**`fact_posicao_veiculo`** — grão: captura de posição de um veículo num instante

| Coluna | Tipo | Descrição |
|---|---|---|
| `tempo_sk` | FK | Minuto da captura |
| `veiculo_sk` | FK | Veículo |
| `setor_sk` | FK | Setor Censitário do IBGE |
| `bairro_sk` | FK | Bairro |
| `flags_sk` | FK | Junk dimension |
| `horario_inicio` | string | Dimensão degenerada: início da viagem |
| `capturado_em` | timestamp | Timestamp exato da captura |
| `latitude` / `longitude` | float | Posição GPS |
| `id_viagem` | string | Liga a `dim_rota` e `dim_forma` |
| `perc_percorrido` | int | Semiaditivo (0–100) |
| `atraso_seg` / `atraso_min` | int/float | Aditivo: atraso em segundos e minutos |
| `dist_setor_km` | float | Semiaditivo: distância ao centroide |
| `sequencia` | int | Número de sequência da leitura |

**`fact_viagem`** — grão: viagem completa (agregação de `fact_posicao_veiculo`)

| Coluna | Tipo | Descrição |
|---|---|---|
| `viagem_sk` | PK | Chave substituta |
| `veiculo_sk` | FK | Veículo |
| `tempo_sk` | FK | Primeiro minuto da viagem |
| `horario_inicio` | string | Horário de início |
| `data_completa` | date | Data da viagem |
| `num_capturas` | int | Quantidade de posições registradas |
| `atraso_medio_seg` / `atraso_medio_min` | float | Semiaditivo: atraso médio |
| `atraso_minimo_seg` / `atraso_maximo_seg` | int | Aditivo: atrasos extremos |
| `atraso_final_seg` | int | Atraso no último ponto registrado |
| `perc_inicio` / `perc_fim` | int | % início e fim monitorados |

**`fact_clima_horario`** — grão: leitura climática por bairro por hora

| Coluna | Tipo | Descrição |
|---|---|---|
| `clima_sk` | PK | Chave substituta |
| `tempo_sk` | FK | Hora da medição |
| `bairro_sk` | FK | Bairro |
| `condicao_sk` | FK | Descrição WMO |
| `temperatura_2m` | float | Temperatura (°C) |
| `umidade_relativa_pct` | float | Umidade relativa (%) |
| `temperatura_aparente` | float | Sensação térmica (°C) |
| `precipitacao_mm` | float | Precipitação acumulada (mm) |
| `chuva_mm` | float | Chuva (mm) |
| `codigo_wmo` | int | Código WMO |
| `velocidade_vento_kmh` | float | Velocidade do vento (km/h) |
| `direcao_vento_graus` | float | Direção do vento (graus) |

---

## Quick start completo

```bash
# 1. Dados geográficos (uma vez)
python geo/collect.py && python geo/clean.py

# 2. Infraestrutura
docker compose -f infra/warehouse.yml up -d

# 3. Coletores
cd collectors && make up

# 4. ETL (após coletar dados suficientes)
DATABASE_URL=postgresql://user:pass@localhost:5433/olap python etl/build.py

# 5. Análise
make notebook
```
