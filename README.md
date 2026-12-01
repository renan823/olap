# OLAP — Mobilidade Urbana em São Carlos SP

Data warehouse OLAP sobre transporte público de São Carlos, SP.
Disciplina **SCC0245 – Processamento Analítico de Dados** · ICMC/USP

Coleta posições de ônibus em tempo real via API Mobilibus, enriquece com dados
geográficos do IBGE (Censo 2022) e clima histórico real (ERA5) da Open-Meteo, e
materializa uma constelação de fatos no PostgreSQL.

---

## Estrutura do repositório

```
olap/
├── sources/               todas as fontes de dados
│   ├── collectors/        coletores contínuos (Docker Compose)
│   │   ├── vehicles/        posições de ônibus (Redpanda Connect → JSONL)
│   │   ├── weather/         clima ERA5 (Python batch → Parquet)
│   │   ├── discovery/       descoberta de trip_ids
│   │   └── monitor/         monitoramento dos coletores
│   ├── census_sectors/    setores censitários IBGE Censo 2022 (setup único)
│   └── data/raw/          saída dos coletores (não versionado)
├── etl/                   sources/ → PostgreSQL (constelação de fatos)
└── tools/                 acesso ao warehouse (dw.py) + dashboard (dashboard.py)
```

---

## Pipeline

```mermaid
flowchart LR
    subgraph col["sources/collectors/"]
        V["vehicles\n(Redpanda Connect)"]
        W["weather/collect.py"]
    end

    subgraph raw["sources/data/raw/"]
        J["vehicles/**/*.jsonl"]
        P["clima_horaria/**/*.parquet"]
    end

    subgraph geo_["sources/census_sectors/"]
        S["setores_sao_carlos.parquet"]
    end

    subgraph etl_["etl/build.py"]
        ST["staging.py"]
        D["dims/"]
        F["facts/"]
    end

    PG[(PostgreSQL)]
    DW["tools/dw.py"]
    DASH["tools/dashboard.py\n(marimo)"]

    V --> J
    W --> P
    J --> ST
    P --> ST
    S --> ST
    ST --> D & F
    D & F --> PG
    PG --> DW --> DASH
```

---

## Módulos

### `sources/collectors/` — Coletores contínuos

Serviços Docker que rodam em background e gravam dados em `sources/data/raw/`.

**Dependências:** Docker ≥ 24 e Docker Compose ≥ 2 (plugin `docker compose`).

```bash
cd sources/collectors
cp .env.example .env   # ajuste credenciais se necessário
make up                # sobe workers
make logs              # acompanha logs
make down              # derruba tudo
```

#### `vehicles/` — Posições de ônibus (Redpanda Connect)

| Parâmetro | Padrão | Env var |
|---|---|---|
| Intervalo de coleta | 1 min | `COLLECT_INTERVAL` |
| Fonte | `mobilibus.com/api/vehicles` | — |
| Destino | `sources/data/raw/vehicles/year=/month=/day=/*.jsonl` | — |

Lê pares `RouteID`/`TripID` de `vehicles/config/targets.json`, faz GET paralelo
para cada viagem e acumula em JSONL particionado por data.

**Schema — `raw/vehicles/**/*.jsonl`:**

| Campo | Tipo | Descrição |
|---|---|---|
| `vehicleId` | string | Identificador do veículo |
| `positionTime` | string | Horário da posição (HH:MM:SS) |
| `lat` / `lng` | float | Coordenadas GPS |
| `percTravelled` | int | % da viagem concluída (0–100) |
| `heading` | int | Direção em graus (0–359) |
| `startTime` | string | Horário de início da viagem |
| `delay` | int | Atraso em segundos (negativo = adiantado) |
| `seq` | int | Número de sequência da captura |
| `trip_id` | string | ID da viagem |
| `route_id` | string | ID da rota |
| `collected_at` | string | Timestamp UTC da coleta |

#### `weather/` — Clima histórico ERA5 (Python batch)

| Parâmetro | Padrão | Env var |
|---|---|---|
| Frequência | Diária | — |
| Lookback | 7 dias | `WEATHER_LOOKBACK_DAYS` |
| Fonte | Open-Meteo Archive API (ERA5 real) | — |
| Destino | `sources/data/raw/clima_horaria/year=/month=/day=/*.parquet` | — |

Consulta 5 macrorregiões estratégicas de São Carlos (**Centro, Norte, Sul, Leste, Oeste**)
no endpoint `/v1/archive` da Open-Meteo (dados ERA5 reais, granularidade horária, lag de
~5 dias). Reduz 476 chamadas redundantes para apenas 5 requisições diárias.

**Schema Parquet — `raw/clima_horaria/`:**

| Campo | Tipo | Descrição |
|---|---|---|
| `regiao_sk` | int | Chave da Macrorregião (1..5) |
| `valid_at` | int | Unix timestamp da hora medida |
| `collected_at` | string | Timestamp UTC da coleta |
| `requested_latitude` | float | Latitude consultada |
| `requested_longitude` | float | Longitude consultada |
| `temperature_2m` | float | Temperatura a 2 m (°C) |
| `relative_humidity_2m` | float | Umidade relativa (%) |
| `apparent_temperature` | float | Sensação térmica (°C) |
| `precipitation` | float | Precipitação acumulada (mm) |
| `rain` | float | Chuva (mm) |
| `weather_code` | int | Código WMO da condição |
| `wind_speed_10m` | float | Velocidade do vento a 10 m (km/h) |
| `wind_direction_10m` | float | Direção do vento (graus) |

---

### `etl/` — ETL OLAP

Lê os dados locais e materializa a constelação de fatos no PostgreSQL.

```bash
make etl
# equivalente a: uv run etl/build.py
```

Ver seção [Modelo de Dados](#modelo-de-dados) para o schema completo.

---

### `sources/census_sectors/` — Dados geográficos estáticos

Script Python que recorta os 476 setores censitários de São Carlos do shapefile
estadual do IBGE (Censo 2022) e grava `sources/census_sectors/data/setores_sao_carlos.parquet`.
O arquivo já está commitado — só é necessário re-executar se atualizar a base do IBGE.

```bash
# Requer SP_setores_CD2022.zip extraído na raiz do projeto
python sources/census_sectors/process.py
```

---

### `tools/` — Acesso ao warehouse e dashboard

**`dw.py`** — abre uma conexão DuckDB com as tabelas do warehouse. Detecta
automaticamente a fonte disponível: PostgreSQL → Parquet exportado → dados sintéticos.

**`dashboard.py`** — dashboard interativo (marimo) com visualizações de atraso,
cobertura espacial, correlação com clima e animação de rotas.

```bash
make dashboard
# equivalente a: uv run marimo run tools/dashboard.py
```

---

## Modelo de Dados

### Constelação de fatos

```mermaid
flowchart TD
    DT["dim_tempo"]
    DV["dim_veiculo"]
    DFV["dim_flags_veiculo\n(junk)"]
    DSC["dim_setor_censitario\n(IBGE 2022)"]
    DRC["dim_regiao_clima"]
    DCC["dim_condicao_clima\n(WMO)"]

    FPV(["fact_posicao_veiculo"])
    FV(["fact_viagem"])
    FCH(["fact_clima_horario"])

    DT --> FPV & FV & FCH
    DV --> FPV & FV
    DFV --> FPV
    DSC --> FPV
    DRC --> FPV & FCH
    DCC --> FCH

    subgraph gtfs["opcionais · GTFS"]
        DR["dim_rota"]
        DF["dim_forma"]
        DH["dim_horario"]
        DP["dim_parada"]
        DPR["dim_parada_rota"]
        DR --> DF & DH
        DR --> DPR
        DP --> DPR
    end
    DR -. id_viagem .-> FPV
```

Os fatos `fact_posicao_veiculo` e `fact_clima_horario` compartilham `dim_regiao_clima`
(5 macrorregiões) e `dim_tempo`, habilitando consultas **drill-across** instantâneas
entre mobilidade e clima.

---

### Dimensões

**`dim_regiao_clima`** — 5 Macrorregiões de São Carlos

| Coluna | Descrição |
|---|---|
| `regiao_sk` | Chave substituta (1=Centro, 2=Norte, 3=Sul, 4=Leste, 5=Oeste) |
| `nome_regiao` | Centro / Norte / Sul / Leste / Oeste |
| `descricao` | Detalhes da cobertura (ex: UFSCar, Aracy, Vila Nery, Vila Prado) |
| `latitude` / `longitude` | Coordenadas centrais da região de medição |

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

**`dim_setor_censitario`** — 476 setores (fonte: IBGE Censo 2022)

| Coluna | Descrição |
|---|---|
| `setor_sk` | Chave substituta |
| `cd_setor` | Código do setor censitário IBGE (15 dígitos) |
| `cd_mun` / `nome_municipio` | Código e nome do município |
| `cd_dist` / `nome_distrito` | Código e nome do distrito |
| `cd_subdist` / `nome_subdist` | Código e nome do subdistrito |
| `nome_setor` | Rótulo legível (distrito · últimos 6 dígitos do setor) |
| `situacao` | `Urbana` / `Rural` |
| `tipo_situacao` | `Área urbana` / `Expansão urbana` / `Área urbana isolada` / `Área rural` |
| `tipo_setor` | `Regular` / `Aglomerado subnormal` / `Logradouro` / `Área isolada` |
| `area_km2` | Área do setor em km² |
| `nucleo_urbano` | Nome do núcleo urbano (22 distintos; NULL para setores rurais) |
| `regiao_sk` | FK para macrorregião climática mais próxima |
| `latitude_centroide` / `longitude_centroide` | Coordenadas do centroide |
| `geometria_wkt` | Polígono do setor em formato WKT |

**`dim_flags_veiculo`** — junk dimension (64 combinações)

| Coluna | Valores |
|---|---|
| `categoria_atraso` | No horário / Atraso leve / Atraso moderado / Atraso severo |
| `eh_chegando` | TRUE se `perc_percorrido ≥ 90%` |
| `direcao_cardinal` | N / NE / L / SE / S / SO / O / NO |

**`dim_condicao_clima`** — códigos WMO

| Coluna | Descrição |
|---|---|
| `condicao_sk` | Chave substituta |
| `codigo_wmo` | Código numérico WMO |
| `descricao` | Ex: "Chuva leve", "Trovoada" |

**`dim_rota`**, **`dim_parada`**, **`dim_parada_rota`**, **`dim_horario`**, **`dim_forma`** —
dados estáticos de paradas, sequência e geometria de rotas, horários programados (opcionais, requerem GTFS).

---

### Tabelas de fato

**`fact_posicao_veiculo`** — grão: captura de posição de um veículo num instante

| Coluna | Tipo | Descrição |
|---|---|---|
| `tempo_sk` | FK | Minuto da captura |
| `veiculo_sk` | FK | Veículo |
| `flags_sk` | FK | Junk dimension |
| `setor_sk` | FK | Setor Censitário do IBGE |
| `regiao_sk` | FK | Macrorregião climática |
| `horario_inicio` | string | Dimensão degenerada: início da viagem |
| `capturado_em` | timestamp | Timestamp exato da captura |
| `latitude` / `longitude` | float | Posição GPS |
| `direcao_graus` | int | Direção em graus (0–359) |
| `id_viagem` | string | Liga a `dim_rota` e `dim_forma` (opcional) |
| `perc_percorrido` | int | Semiaditivo (0–100) |
| `atraso_seg` / `atraso_min` | int/float | Aditivo: atraso em segundos e minutos |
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

**`fact_clima_horario`** — grão: leitura climática por região por hora

| Coluna | Tipo | Descrição |
|---|---|---|
| `clima_sk` | PK | Chave substituta |
| `tempo_sk` | FK | Hora da medição (truncado na hora) |
| `regiao_sk` | FK | Macrorregião |
| `condicao_sk` | FK | Condição WMO |
| `valido_em_ts` | timestamp | Timestamp da hora medida |
| `coletado_em` | timestamp | Timestamp da coleta |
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
# 1. Infraestrutura (PostgreSQL)
docker compose up -d

# 2. Coletores
cd sources/collectors && make up

# 3. ETL (após coletar dados suficientes)
make etl

# 4. Dashboard
make dashboard
```
