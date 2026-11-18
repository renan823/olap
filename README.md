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

Lê os 197 bairros de `weather/config/bairros.json` e consulta o endpoint
`/v1/archive` da Open-Meteo (dados ERA5 reais, granularidade horária, lag de
~5 dias). Produz ~9 400 linhas por execução (197 bairros × 24 h × N dias).

**Schema Parquet — `raw/clima_horaria/`:**

| Campo | Tipo | Descrição |
|---|---|---|
| `bairro_sk` | INT64 | FK para `dim_bairro` |
| `osm_id` | INT64 | ID do bairro no OpenStreetMap |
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
dim_bairro ──► fact_posicao_veiculo ◄── dim_veiculo
                        │
              dim_flags_veiculo (junk)

                   fact_viagem ◄── dim_veiculo
                        │
                    dim_tempo

dim_parada ──► dim_parada_rota ◄── dim_rota ◄── dim_shape
                                       │
                                   dim_horario

dim_bairro ──► fact_clima_horario ◄── dim_tempo
```

Os fatos `fact_posicao_veiculo` e `fact_clima_horario` compartilham `dim_bairro`
e `dim_tempo`, habilitando consultas **drill-across** entre mobilidade e clima.

---

### Dimensões

**`dim_tempo`** — granularidade: 1 minuto

| Coluna | Descrição |
|---|---|
| `tempo_sk` | Surrogate key (`YYYYMMDDHHmm`) |
| `data_completa` | Date |
| `ano`, `mes`, `dia` | Hierarquia de data |
| `dia_semana_num` / `dia_semana_nome` | 0=Dom … 6=Sáb |
| `eh_fim_semana` | Boolean |
| `hora`, `minuto` | Hierarquia de hora |
| `bucket_15min_id` / `bucket_15min_label` | Janelas de 15 min |
| `periodo_dia` | Madrugada / Manhã / Tarde / Noite |

**`dim_veiculo`**

| Coluna | Descrição |
|---|---|
| `veiculo_sk` | Surrogate key |
| `vehicle_id` | Identificador original do veículo |

**`dim_bairro`** — 197 linhas (fonte: OpenStreetMap)

| Coluna | Descrição |
|---|---|
| `bairro_sk` | Surrogate key |
| `nome` | Nome do bairro |
| `tipo_osm` | `neighbourhood` ou `suburb` |
| `latitude` / `longitude` | Centroide OSM |
| `osm_id` | ID original no OpenStreetMap |
| `cidade` / `estado` | São Carlos / SP |

**`dim_rota`** — uma linha por trip (rota × variante × sentido)

| Coluna | Descrição |
|---|---|
| `rota_sk` | Surrogate key |
| `route_id` | ID da rota na API |
| `short_name` | Número da linha (01, 04 …) |
| `route_name` | Nome completo |
| `trip_id` | ID da viagem |
| `direction_id` | 0 = Ida, 1 = Volta |
| `ac` | Ar-condicionado disponível |

**`dim_flags_veiculo`** — junk dimension (64 combinações)

| Coluna | Valores |
|---|---|
| `categoria_atraso` | No horário / Leve / Moderado / Severo |
| `eh_chegando` | TRUE se `perc_travelled ≥ 90%` |
| `direcao_cardinal` | N / NE / L / SE / S / SO / O / NO |

**`dim_parada`**, **`dim_parada_rota`**, **`dim_horario`**, **`dim_shape`** —
dados estáticos de paradas, sequência e geometria de rotas, horários programados.

---

### Tabelas de fato

**`fact_posicao_veiculo`** — grão: captura de posição de um veículo num instante

| Coluna | Tipo | Descrição |
|---|---|---|
| `tempo_sk` | FK | Minuto da captura |
| `veiculo_sk` | FK | Veículo |
| `bairro_sk` | FK | Bairro (spatial join Haversine) |
| `flags_sk` | FK | Junk dimension |
| `start_time` | string | Dimensão degenerada: início da viagem |
| `snapshot_ts` | timestamp | Timestamp exato da captura |
| `lat` / `lng` | float | Posição GPS |
| `trip_id` | string | Liga a `dim_rota` e `dim_shape` |
| `perc_travelled` | int | Semiaditivo |
| `delay_seg` / `delay_min` | int/float | Aditivo: atraso |
| `dist_bairro_km` | float | Semiaditivo: distância ao centroide |

**`fact_viagem`** — grão: viagem completa (agregação de `fact_posicao_veiculo`)

| Coluna | Tipo | Descrição |
|---|---|---|
| `veiculo_sk` | FK | Veículo |
| `tempo_sk` | FK | Primeiro minuto da viagem |
| `delay_medio_seg` | float | Semiaditivo |
| `delay_minimo_seg` / `delay_maximo_seg` | int | Aditivo |
| `perc_inicio` / `perc_fim` | int | % início e fim monitorados |

**`fact_clima_horario`** — grão: leitura climática por bairro por hora

| Coluna | Tipo | Descrição |
|---|---|---|
| `tempo_sk` | FK | Hora da medição |
| `bairro_sk` | FK | Bairro |
| `temperature_2m` | float | Temperatura (°C) |
| `precipitation` | float | Precipitação (mm) |
| `weather_code` | int | Código WMO |
| `wind_speed_10m` | float | Velocidade do vento (km/h) |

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
