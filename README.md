# OLAP — Mobilidade Urbana em São Carlos SP

Data warehouse OLAP sobre transporte público de São Carlos, SP.
Coleta posições de ônibus em tempo real via API Mobilibus, enriquece com dados geográficos do OpenStreetMap e clima da Open-Meteo e materializa uma constelação de fatos no PostgreSQL.

Os módulos ficam em `apps/`. Código legado está em `antigo/`.

---

## Arquitetura atual (Data Lake)

```
Mobilibus API  ──►  api-colectors/vehicles/  (Redpanda Connect) ──► S3 raw/vehicles/**/*.parquet
Open-Meteo     ──►  api-colectors/weather/   (Redpanda Connect) ──► S3 raw/clima_15min/**/*.parquet
                                                                              │
                                                                    warehouse/build.py  (a implementar)
                                                                              │
                                                                         PostgreSQL
```

Dados brutos ficam em um object store S3-compatível particionado por Hive
(`year=/month=/day=/`). Em desenvolvimento local, o `docker-compose.yml` sobe o
`adobe/s3mock` automaticamente na porta 9000.

---

## Módulos

### `api-colectors/` — Coletores Redpanda Connect

Dois workers declarativos em YAML ([Redpanda Connect](https://docs.redpanda.com/redpanda-connect/)) que coletam dados em background e gravam Parquet diretamente no S3.

#### Dependências

- [Docker](https://docs.docker.com/engine/install/) ≥ 24
- [Docker Compose](https://docs.docker.com/compose/install/) ≥ 2 (plugin `docker compose`, não o legado `docker-compose`)

Nenhum outro runtime é necessário — Redpanda Connect e o storage S3 rodam inteiramente em containers.

#### Setup

Para desenvolvimento local, o `docker compose up` funciona sem nenhuma configuração adicional — os containers usam defaults que já funcionam juntos:

```bash
cd apps/api-colectors
docker compose up -d
```

Para personalizar bucket, credenciais ou intervalos de coleta, copie o `.env.example`:

```bash
cp .env.example .env
# edite .env conforme necessário
docker compose up -d
```

O compose sobe três containers:
- **`local_s3`** (`adobe/s3mock`) — S3-compatível na porta 9000, cria o bucket automaticamente
- **`redpanda_vehicles_worker`** — coleta posições de ônibus
- **`redpanda_weather_worker`** — coleta dados climáticos

Para inspecionar os arquivos gerados:

```bash
# instale o mc (MinIO Client) — exemplo Linux amd64:
curl -L https://github.com/minio/mc/releases/download/RELEASE.2025-08-13T08-35-41Z/mc.linux-amd64.RELEASE.2025-08-13T08-35-41Z -o /usr/local/bin/mc
chmod +x /usr/local/bin/mc

mc alias set local http://localhost:9000 SEU_USER SEU_PASSWORD --api s3v4
mc ls local/SEU_BUCKET/raw/ --recursive
```

---

#### `vehicles/pipeline.yaml` — Posições de ônibus

| Parâmetro | Valor padrão | Env var |
|---|---|---|
| Intervalo de coleta | 1 min | `COLLECT_INTERVAL` |
| Janela de flush | 1 h | `FLUSH_PERIOD` |
| Fonte | Mobilibus API | — |
| Destino | `raw/vehicles/year=/month=/day=/` | — |

Lê a lista de alvos em `vehicles/config/targets.json` (331 pares `RouteID`/`TripID`).
Faz GET paralelo em `mobilibus.com/api/vehicles?trip_id=X&route_id=Y`, descarta 404
(viagem sem veículo ativo) e acumula os registros até o fim da janela de flush.

**Schema Parquet — `raw/vehicles/`:**

| Campo | Tipo | Descrição |
|---|---|---|
| `vehicleId` | UTF8 | Identificador do veículo |
| `positionTime` | UTF8 | Horário da posição (HH:MM:SS) |
| `lat` / `lng` | DOUBLE | Coordenadas GPS |
| `percTravelled` | INT64 | % da viagem concluída (0–100) |
| `heading` | INT64 | Direção em graus (0–359) |
| `startTime` | UTF8 | Horário de início da viagem |
| `delay` | INT64 | Atraso em segundos |
| `seq` | INT64 | Número de sequência da captura |
| `trip_id` | UTF8 | ID da viagem |
| `route_id` | UTF8 | ID da rota |
| `collected_at` | UTF8 | Timestamp UTC da coleta |

---

#### `weather/pipeline.yaml` — Clima (granularidade 15 min)

| Parâmetro | Valor padrão | Env var |
|---|---|---|
| Intervalo de coleta | 15 min | `WEATHER_COLLECT_INTERVAL` |
| Janela de flush | 1 h | `WEATHER_FLUSH_PERIOD` |
| Fonte | Open-Meteo API (`minutely_15`) | — |
| Destino | `raw/clima_15min/year=/month=/day=/` | — |

Lê os 197 bairros de `weather/config/bairros.json` e consulta a Open-Meteo com
`minutely_15=...` retornando 7 dias de previsão (~96 timestamps por bairro).
Os timestamps `valid_at` são múltiplos de 900 s, alinhando diretamente com o
`bucket_15min_id` da dimensão `dim_horaminuto` do warehouse.

**Schema Parquet — `raw/clima_15min/`:**

| Campo | Tipo | Descrição |
|---|---|---|
| `bairro_sk` | INT64 | FK para `dim_bairro` |
| `osm_id` | INT64 | ID do bairro no OpenStreetMap |
| `valid_at` | INT64 | Unix timestamp (múltiplo de 900 s) |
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

### `bus/` — Coletor Go (legado)

Serviço Go que interroga a API Mobilibus a cada 30 segundos e persiste cada snapshot como Parquet em `bus/data/YYYYMMDD_HHMMSS.parquet`.

Na inicialização, o `StopsWorker` consulta a timetable API para descobrir os `trip_id`s ativos de cada rota e salva cinco arquivos de referência estáticos:

| Arquivo | Conteúdo |
|---|---|
| `stops.parquet` | Paradas únicas (stop_id, nome, lat, lng) |
| `route_stops.parquet` | Sequência de paradas por trip (posição, tempos) |
| `routes.parquet` | Rotas com metadados (short_name, long_name, ac, direction) |
| `schedules.parquet` | Horários programados por serviço e direção |
| `shapes.parquet` | Geometria de cada trip em Google Encoded Polyline |

Os `trip_id`s descobertos são repassados ao `VehicleWorker`, que os inclui em cada registro de posição — eliminando a necessidade de IDs hardcoded.

**Linhas monitoradas (49 rotas):**

01, 02, 03, 04, 06, 08, 08-Circular 2, 09, 13, 14, 15, 18, 20, 21, 22.2, 22.6, 22.9, 23, 24, 25, 27, 27.1, 30, 31, 34, 36, 38, 40, 41, 42, 43, 44, 50, 52, 53, 54, 55, 57, 58, 60, 63, 64, 69, 70, 71, 72, 73, ESP109, ESP110

**Campos coletados por snapshot:**

| Campo | Tipo | Descrição |
|---|---|---|
| `vehicle_id` | string | Identificador do veículo |
| `position_time` | string | Horário da posição (HH:MM:SS) |
| `lat` / `lng` | float32 | Coordenadas GPS |
| `perc_travelled` | int | % da viagem concluída (0–100) |
| `heading` | int | Direção em graus (0–359) |
| `start_time` | string | Horário de início da viagem |
| `delay` | int | Atraso em segundos |
| `seq` | int | Número de sequência da captura |
| `trip_id` | string | ID da viagem (descoberto via timetable API) |
| `route_id` | string | ID da rota |

```bash
cd bus && go run ./cmd/main.go
```

---

### `adresses/` — Dados Geográficos (legado)

Scripts Python que coletam bairros e ruas de São Carlos via Overpass API (OpenStreetMap) e salvam em Parquet.

```bash
python adresses/collect.py   # coleta OSM → JSON + Parquet
python adresses/clean.py     # deduplica e filtra bounding box → neighborhoods_clean.parquet
```

**Saída:** `adresses/data/neighborhoods_clean.parquet` com 197 bairros, contendo `bairro_sk`, `nome`, `tipo_osm`, `latitude`, `longitude`, `osm_id`.

---

### `weather/` — Clima integrado ao OLAP (legado)

```bash
python -m pip install -r apps/weather/requirements.txt
python apps/weather/collect.py
```

Coleta condições atuais, séries horárias e resumos diários com medidas em colunas
separadas, timestamps UTC, IDs determinísticos e os mesmos bairros OSM usados
pelos ônibus. Preserva JSON original, unidades e valores nulos. Chuva em mm e
probabilidade em % são atributos distintos.

O ETL gera `fact_clima_atual`, `fact_clima_horario`, `fact_clima_diario`,
`dim_condicao_clima`, `dim_fonte_clima` e `vw_mobilidade_clima`. Os fatos compartilham
`dim_bairro` e `dim_tempo` com a mobilidade, com PKs/FKs verificadas. O calendário
também inclui as datas retornadas pelo clima. Sem Parquets de clima, os fatos ficam
vazios e o fluxo de ônibus continua funcionando.

A API Go operacional em `apps/weather` permanece disponível; o coletor Python é o
fluxo analítico Parquet e não depende do cadastro local da API Go. Modelagem,
atributos, granularidades, agregação, comandos e exemplos de cruzamento estão no
[README de clima](apps/weather/README.md).

---

### `warehouse/` — ETL OLAP (legado, a reescrever)

ETL Python que carrega os Parquets em tabelas staging no PostgreSQL e materializa uma constelação com fatos de mobilidade e clima.

```bash
DATABASE_URL=postgresql://user@/olap python warehouse/build.py
```

O ETL detecta automaticamente o intervalo de datas coberto pelos arquivos coletados — `dim_tempo` é gerado para todos os dias presentes, não apenas um dia fixo.

#### Star Schema

```
                    dim_tempo
                        │
dim_bairro ──► fact_posicao_veiculo ◄── dim_veiculo
                        │
              dim_flags_veiculo (junk)
                        │
                   fact_viagem ◄── dim_veiculo
                        │
                    dim_tempo

dim_parada ──► dim_parada_rota ◄── dim_rota ◄── dim_shape
                                       │
                                   dim_horario
```

---

#### Dimensões

**`dim_tempo`** — granularidade: 1 minuto, cobre todos os dias com dados coletados

| Coluna | Descrição |
|---|---|
| `tempo_sk` | Surrogate key (`YYYYMMDDHHмм`) |
| `data_completa` | Date |
| `ano`, `mes`, `dia` | Hierarquia de data |
| `dia_semana_num` / `dia_semana_nome` | 0=Dom … 6=Sáb |
| `eh_fim_semana` | Boolean |
| `hora`, `minuto` | Hierarquia de hora |
| `bucket_15min_id` / `bucket_15min_label` | Agrupamento em janelas de 15 min |
| `periodo_dia` | Madrugada / Manhã / Tarde / Noite |

---

**`dim_veiculo`**

| Coluna | Descrição |
|---|---|
| `veiculo_sk` | Surrogate key |
| `vehicle_id` | Identificador original do veículo |

---

**`dim_rota`** — uma linha por trip (rota × variante × sentido)

| Coluna | Descrição |
|---|---|
| `rota_sk` | Surrogate key |
| `route_id` | ID da rota na API |
| `short_name` | Número da linha (01, 04 …) |
| `route_name` | Nome completo da rota |
| `trip_id` | ID da viagem na API |
| `trip_desc` | Descrição da variante de viagem |
| `direction_id` | 0 = Ida, 1 = Volta |
| `direction_desc` | "Ida" / "Volta" |
| `ac` | Ar-condicionado disponível |

---

**`dim_bairro`** — 197 linhas (fonte: OpenStreetMap)

| Coluna | Descrição |
|---|---|
| `bairro_sk` | Surrogate key |
| `nome` | Nome do bairro |
| `tipo_osm` | `neighbourhood` ou `suburb` |
| `latitude` / `longitude` | Centroide OSM |
| `osm_id` | ID original no OpenStreetMap |
| `cidade` | São Carlos (fixo) |
| `estado` | SP (fixo) |

---

**`dim_parada`** — paradas únicas de todas as rotas

| Coluna | Descrição |
|---|---|
| `stop_id` | Identificador original da parada |
| `nome` | Nome da parada |
| `latitude` / `longitude` | Coordenadas GPS |

---

**`dim_parada_rota`** — bridge entre paradas e trips

| Coluna | Descrição |
|---|---|
| `route_id` / `trip_id` | Identificadores da rota/viagem |
| `stop_id` | Referência à parada |
| `position` | Ordem na viagem |
| `int_seconds` | Tempo de deslocamento até a próxima parada (s) |
| `wait_seconds` | Tempo de espera na parada (s) |

---

**`dim_flags_veiculo`** — 64 linhas (junk dimension: 4 × 2 × 8 combinações)

| Coluna | Valores |
|---|---|
| `flags_sk` | Surrogate key |
| `categoria_atraso` | No horário / Atraso leve / Atraso moderado / Atraso severo |
| `eh_chegando` | `TRUE` se `perc_travelled >= 90%` |
| `direcao_cardinal` | N / NE / L / SE / S / SO / O / NO |

---

**`dim_horario`** — horários programados de todas as rotas (fonte: timetable API)

| Coluna | Descrição |
|---|---|
| `horario_sk` | Surrogate key |
| `route_id` | Rota |
| `direction_id` | Sentido |
| `service_id` | Identificador do serviço |
| `service_desc` | Descrição do serviço |
| `valid_from` / `valid_to` | Período de vigência |
| `sun` … `sat` | Dias de operação (booleanos) |
| `dep_time` / `arr_time` | Horário de partida/chegada (texto — convenção GTFS 24:xx) |
| `extra` | Partida extra fora da grade regular |

Permite comparar horário previsto (`dep_time`) com `start_time` real de `fact_posicao_veiculo`.

---

**`dim_shape`** — geometria de cada trip

| Coluna | Descrição |
|---|---|
| `trip_id` | ID da viagem |
| `shape_encoded` | Trajeto em Google Encoded Polyline |

---

#### Tabelas de Fato

**`fact_posicao_veiculo`** — grão: captura de posição de um veículo em um instante

| Coluna | Tipo | Descrição |
|---|---|---|
| `tempo_sk` | FK | Minuto da captura |
| `veiculo_sk` | FK | Veículo |
| `flags_sk` | FK | Junk dimension |
| `bairro_sk` | FK | Bairro (spatial join Haversine) |
| `start_time` | string | Dimensão degenerada: início da viagem |
| `snapshot_ts` | timestamp | Timestamp exato da captura |
| `lat` / `lng` | float | Posição GPS |
| `heading` | int | Direção em graus |
| `trip_id` | string | ID da viagem (liga a `dim_shape` e `dim_rota`) |
| `perc_travelled` | int | Semiaditivo: % da viagem concluída |
| `delay_seg` | int | Aditivo: atraso em segundos |
| `delay_min` | float | Aditivo: atraso em minutos (derivado) |
| `dist_bairro_km` | float | Semiaditivo: distância ao centroide do bairro |
| `seq` | int | Sequência interna da captura |

Spatial join: cada posição GPS é associada ao bairro com centroide mais próximo por distância Haversine, pré-calculada sobre posições únicas para eficiência.

---

**`fact_viagem`** — grão: viagem completa de um veículo (agregação de `fact_posicao_veiculo`)

| Coluna | Tipo | Descrição |
|---|---|---|
| `viagem_sk` | PK | Surrogate key |
| `veiculo_sk` | FK | Veículo |
| `tempo_sk` | FK | Primeiro minuto da viagem |
| `start_time` | string | Dimensão degenerada |
| `data_completa` | date | Data da viagem |
| `num_capturas` | int | Quantidade de snapshots |
| `delay_medio_seg` | float | Semiaditivo |
| `delay_minimo_seg` | int | Aditivo |
| `delay_maximo_seg` | int | Aditivo |
| `delay_final_seg` | int | Semiaditivo: atraso no último snapshot |
| `delay_medio_min` / `delay_maximo_min` | float | Derivados em minutos |
| `perc_inicio` / `perc_fim` | int | % início e fim da viagem monitorada |

---

### `viz/` — Visualizações (legado)

Todos os scripts leem exclusivamente do warehouse PostgreSQL (tabelas `dim_*` e `fact_*`). Utilitários compartilhados em `viz/utils.py` (`decode_polyline`, `make_engine`).

**`map.py`** — mapa de Voronoi dos bairros de São Carlos. Cada bairro recebe uma região colorida por tipo OSM (`neighbourhood` / `suburb`). Lê `dim_bairro`.

```bash
python viz/map.py
```

**`route.py`** — rota de um veículo ao longo do tempo. Usa o shape oficial da linha (Google Encoded Polyline de `dim_shape`) quando disponível; cai para OSRM como fallback para dados mais antigos sem `trip_id`.

```bash
python viz/route.py              # veículo com mais posições
python viz/route.py <vehicle_id> # veículo específico
```

**`route-all.py`** — mapa de todas as linhas simultaneamente. Desenha o shape de cada rota (ida em linha sólida, volta em tracejado) com uma cor por linha, mais as posições mais recentes de cada veículo. Possui LayerControl para ligar/desligar linhas individualmente.

```bash
python viz/route-all.py
```

---

## Configuração

### Coletores (fluxo atual)

```bash
cd apps/api-colectors
cp .env.example .env
# edite .env com S3_ROOT_USER, S3_ROOT_PASSWORD, S3_BUCKET
docker compose up -d

# acompanhar logs
docker compose logs -f

# listar arquivos coletados (mc disponível em /usr/local/bin/mc após instalação)
mc alias set local http://localhost:9000 SEU_USER SEU_PASSWORD --api s3v4
mc ls local/SEU_BUCKET/raw/ --recursive
```

Os workers escrevem Parquet com compressão zstd, particionado por `year/month/day`.
Veículos são coletados a cada 1 minuto; clima a cada 15 minutos (granularidade `minutely_15`).

---

### ETL e Visualização (legado)

#### Dependências Python

```bash
pip install sqlalchemy psycopg2-binary pandas pyarrow folium scipy shapely requests
```

#### Banco de dados

```bash
createdb olap
export DATABASE_URL=postgresql+psycopg2://user@/olap?host=/var/run/postgresql
```

Se `DATABASE_URL` não for definida, os scripts usam o fallback `postgresql+psycopg2://biel@/olap?host=/var/run/postgresql`.

#### Fluxo legado completo

```bash
# 1. Coletar dados geográficos (uma vez)
python adresses/collect.py
python adresses/clean.py

# 2. Coletar posições de ônibus (roda continuamente, Ctrl+C para parar)
cd bus && go run ./cmd/main.go

# 3. Coletar clima (em outro terminal; a partir de apps/)
python weather/collect.py

# 4. Construir o warehouse
DATABASE_URL=... python warehouse/build.py

# 5. Visualizar
python viz/map.py
python viz/route.py [vehicle_id]
python viz/route-all.py
```
