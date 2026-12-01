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
│   ├── ibge_sectors/      setores censitários IBGE Censo 2022 (setup único)
│   ├── bus_routes/        rotas, paradas, horários e shapes Mobilibus (setup único)
│   └── data/raw/          saída de todos os coletores e setups únicos
│       ├── vehicles/        posições em tempo real (versionado)
│       ├── clima_horaria/   clima ERA5 (versionado)
│       ├── ibge_sectors/    setores censitários (versionado)
│       └── bus_routes/      dados estáticos de rotas (versionado)
├── etl/                   sources/data/raw/ → PostgreSQL (constelação de fatos)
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

    subgraph bus_["sources/bus_routes/"]
        B["collect.py\n(setup único)"]
    end

    subgraph raw["sources/data/raw/"]
        J["vehicles/**/*.jsonl"]
        P["clima_horaria/**/*.parquet"]
        R["bus_routes/*.parquet"]
        S["ibge_sectors/setores_sao_carlos.parquet"]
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
    B --> R
    J --> ST
    P --> ST
    R --> ST
    S --> ST
    ST --> D & F
    D & F --> PG
    PG --> DW --> DASH
```

---

## Início rápido

```bash
source ./setup.sh   # cria .venv, sobe o banco PostgreSQL (Docker) e instala dependências
make etl            # popula o warehouse
make dashboard      # abre o dashboard interativo
make psql           # abre o psql no banco do warehouse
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
```

Ver seção [Modelo de Dados](#modelo-de-dados) para o schema completo.

---

### `sources/ibge_sectors/` — Dados geográficos estáticos

Script Python que recorta os 476 setores censitários de São Carlos do shapefile
estadual do IBGE (Censo 2022) e grava `sources/data/raw/ibge_sectors/setores_sao_carlos.parquet`.
O arquivo já está commitado — só é necessário re-executar se atualizar a base do IBGE.

```bash
# Requer SP_setores_CD2022.zip extraído na raiz do projeto
python sources/ibge_sectors/process.py
```

---

### `sources/bus_routes/` — Dados estáticos de rotas (Mobilibus API)

Script Python que coleta rotas, paradas, horários programados e shapes de todas as 49
linhas monitoradas via API Mobilibus e salva em `sources/data/raw/bus_routes/`.
Os arquivos já estão commitados — re-executar apenas se as rotas forem alteradas.

```bash
make bus-collect
```

Dois endpoints utilizados:

| Endpoint | Dados coletados |
|---|---|
| `/api/timetable?route_id={id}` | metadados da rota, sentidos, horários programados |
| `/api/trip-details?trip_id={id}` | paradas da viagem, shape (Google Encoded Polyline) |

**Arquivos gerados em `sources/data/raw/bus_routes/`:**

| Arquivo | Registros | Descrição |
|---|---|---|
| `routes.parquet` | 328 | Trips × rotas (49 rotas, ~6 trips/rota por sentido) |
| `schedules.parquet` | 3.167 | Horários programados por rota/sentido/serviço |
| `stops.parquet` | 1.723 | Paradas únicas com coordenadas e nome |
| `route_stops.parquet` | 12.664 | Sequência de paradas por trip |
| `shapes.parquet` | 328 | Geometria de cada trip (polyline codificada) |

Para visualizar o mapa de todas as linhas com seus shapes:

```bash
make routes-map
```

---

### `tools/` — Acesso ao warehouse e dashboard

**`dw.py`** — abre uma conexão DuckDB com as tabelas do warehouse. Detecta
automaticamente a fonte disponível: PostgreSQL → Parquet exportado → dados sintéticos.

**`dashboard.py`** — dashboard interativo (marimo) com visualizações de atraso,
cobertura espacial, correlação com clima e animação de rotas.

```bash
make dashboard
```

---

## Modelo de Dados

### Constelação de fatos — modelo teórico (relatório)

```mermaid
erDiagram
    dim_servico {
        int     id_servico          PK
        string  cod_servico
        string  desc_servico
        string  categoria_agenda
        date    vigencia_inicio
        date    vigencia_fim
        bool    opera_dom_a_sab
        string  versao
        date    data_inicio_registro
        date    data_fim_registro
        bool    registro_atual
    }

    dim_rota {
        int     id_rota             PK
        string  cod_variante
        string  desc_variante
        string  cod_sentido
        string  desc_sentido
        string  cod_linha
        string  codigo_curto_linha
        string  nome_linha
        string  tipo_linha
        bool    possui_ar_condicionado
    }

    dim_parada {
        int     id_parada           PK
        string  cod_parada
        string  endereco
        string  via_principal
        string  tipo_parada
        string  cidade
        string  estado
        float   latitude
        float   longitude
        float   dist_centroide_bairro_km
    }

    dim_dia_mes_ano {
        int     id_data             PK
        date    data_completa
        int     dia
        int     mes
        string  nome_mes
        int     trimestre
        int     semestre
        int     ano
        int     num_dia_semana
        string  nome_dia_semana
        bool    eh_fim_semana
        string  tipo_dia
        string  nome_feriado
        string  escopo_feriado
        string  periodo_letivo
    }

    dim_hora_minuto {
        int     id_horario          PK
        string  hora_minuto
        int     hora
        int     minuto
        int     faixa_15min_cod
        string  faixa_15min_rotulo
        string  periodo_dia
        string  faixa_pico
        bool    eh_pico
    }

    dim_bairro {
        int     id_bairro           PK
        string  cod_osm
        string  nome_bairro
        string  tipo_localidade
        string  regiao_urbana
        string  cidade
        string  estado
        string  regiao_pais
        float   latitude
        float   longitude
    }

    dim_situacao_operacional {
        int     id_situacao         PK
        string  categoria_atraso
        string  conformidade_contrato
        string  estagio_percurso
        string  direcao_cardinal
    }

    dim_condicao_clima {
        int     id_condicao_clima   PK
        int     cod_wmo
        string  descricao_clima
        string  grupo_climatico
        string  severidade_climatica
    }

    fato_partida_programada {
        int     id_data             PK
        int     id_horario          PK
        int     id_rota             PK
        int     id_servico          PK
        int     quantidade_partidas
        float   duracao_prevista_min
        int     quantidade_partidas_extras
    }

    fato_posicao_veiculo {
        int     id_data             PK
        int     id_horario          PK
        int     id_rota             PK
        int     id_bairro           PK
        int     id_situacao         PK
        string  num_veiculo         "deg."
        string  horario_partida     "deg."
        float   latitude
        float   longitude
        int     rumo_graus
        int     quantidade_capturas
        int     atraso_seg
        float   atraso_min
        int     percentual_percorrido
        float   distancia_bairro_km
    }

    fato_parada_itinerario {
        int     id_data             PK
        int     id_rota             PK
        int     id_parada           PK
        int     id_bairro           PK
        int     posicao_itinerario  PK "deg."
        int     quantidade_ocorrencias
        int     tempo_previsto_acumulado_seg
    }

    fato_clima_horario {
        int     id_data                     PK
        int     id_horario                  PK
        int     id_bairro                   PK
        int     id_condicao_clima           PK
        timestamp instante_coleta
        float   temperatura_c
        float   sensacao_termica_c
        float   umidade_relativa_pct
        float   precipitacao_mm
        float   chuva_mm
        float   probabilidade_precipitacao_pct
        float   velocidade_vento_kmh
        float   cobertura_nuvens_pct
    }

    dim_servico        ||--o{ fato_partida_programada  : ""
    dim_rota           ||--o{ fato_partida_programada  : ""
    dim_dia_mes_ano    ||--o{ fato_partida_programada  : ""
    dim_hora_minuto    ||--o{ fato_partida_programada  : ""

    dim_rota           ||--o{ fato_posicao_veiculo     : ""
    dim_dia_mes_ano    ||--o{ fato_posicao_veiculo     : ""
    dim_hora_minuto    ||--o{ fato_posicao_veiculo     : ""
    dim_bairro         ||--o{ fato_posicao_veiculo     : ""
    dim_situacao_operacional ||--o{ fato_posicao_veiculo : ""

    dim_rota           ||--o{ fato_parada_itinerario   : ""
    dim_dia_mes_ano    ||--o{ fato_parada_itinerario   : ""
    dim_parada         ||--o{ fato_parada_itinerario   : ""
    dim_bairro         ||--o{ fato_parada_itinerario   : ""

    dim_dia_mes_ano    ||--o{ fato_clima_horario       : ""
    dim_hora_minuto    ||--o{ fato_clima_horario       : ""
    dim_bairro         ||--o{ fato_clima_horario       : ""
    dim_condicao_clima ||--o{ fato_clima_horario       : ""
```

As dimensões `dim_rota`, `dim_dia_mes_ano`, `dim_hora_minuto` e `dim_bairro` são **conformadas** —
aparecem em múltiplos fatos e habilitam consultas **drill-across** entre mobilidade, agenda e clima.

---

### Constelação de fatos — implementação atual (`etl/`)

```mermaid
erDiagram
    dim_dia_mes_ano {
        bigint    dia_sk               PK
        date      data_completa
        int       ano
        int       trimestre
        int       mes
        string    nome_mes
        int       dia
        int       semestre
        int       dia_semana_num
        string    dia_semana_nome
        bool      eh_fim_semana
        string    tipo_dia
        string    nome_feriado
        string    escopo_feriado
        bool      periodo_letivo
    }
    dim_hora_minuto {
        bigint    hora_sk              PK
        int       hora
        int       minuto
        int       bucket_15min_id
        string    bucket_15min_rotulo
        string    periodo_dia
        bool      eh_pico
        string    faixa_pico
    }
    dim_veiculo {
        bigint    veiculo_sk           PK
        string    id_veiculo
    }
    dim_flags_veiculo {
        bigint    flags_sk             PK
        string    categoria_atraso
        bool      eh_chegando
        string    direcao_cardinal
    }
    dim_setor_censitario {
        bigint    setor_sk             PK
        string    cd_setor
        string    nome_municipio
        string    nome_distrito
        string    nome_subdist
        string    nome_setor
        string    situacao
        string    tipo_situacao
        string    tipo_setor
        float     area_km2
        string    nucleo_urbano
        bigint    regiao_sk            FK
        float     latitude_centroide
        float     longitude_centroide
        text      geometria_wkt
    }
    dim_regiao_cidade {
        bigint    regiao_sk            PK
        string    nome_regiao
        string    descricao
        float     latitude
        float     longitude
    }
    dim_condicao_clima {
        bigint    condicao_sk          PK
        int       codigo_wmo
        string    descricao
    }
    dim_rota {
        bigint    rota_sk              PK
        string    id_rota
        string    nome_curto
        string    nome_rota
        string    id_viagem            "deg."
        string    descricao_viagem
        int       id_direcao
        string    descricao_direcao
        bool      ar_condicionado
    }
    dim_horario {
        bigint    horario_sk           PK
        string    id_rota              FK
        int       id_direcao
        int       id_servico
        string    descricao_servico
        date      vigente_de
        date      vigente_ate
        bool      domingo
        bool      segunda
        bool      terca
        bool      quarta
        bool      quinta
        bool      sexta
        bool      sabado
        string    horario_partida
        string    horario_chegada
        bool      viagem_extra
    }
    dim_forma {
        string    id_viagem            PK
        string    geometria_codificada
    }
    dim_parada {
        int       id_parada            PK
        string    nome
        float     latitude
        float     longitude
    }
    dim_parada_rota {
        string    id_rota              FK
        string    id_viagem            FK
        int       id_parada            FK
        int       posicao
        int       segundos_intervalo
        int       segundos_espera
    }
    fact_posicao_veiculo {
        bigint    dia_sk               FK
        bigint    hora_sk              FK
        bigint    veiculo_sk           FK
        bigint    flags_sk             FK
        bigint    setor_sk             FK
        bigint    rota_sk              FK
        string    horario_inicio       "deg."
        string    id_viagem            "deg."
        timestamp capturado_em
        float     latitude
        float     longitude
        int       direcao_graus
        int       perc_percorrido
        int       atraso_seg
        float     atraso_min
        int       sequencia
    }
    fact_viagem {
        bigint    viagem_sk            PK
        bigint    veiculo_sk           FK
        bigint    dia_sk               FK
        string    horario_inicio       "deg."
        date      data_completa
        int       num_capturas
        float     atraso_medio_seg
        float     atraso_medio_min
        int       atraso_minimo_seg
        int       atraso_maximo_seg
        int       atraso_final_seg
        int       perc_inicio
        int       perc_fim
    }
    fact_partida_programada {
        bigint    dia_sk               FK
        bigint    hora_sk              FK
        bigint    horario_sk           FK
        int       quantidade_partidas
        float     duracao_prevista_min
        int       quantidade_partidas_extras
    }
    fact_parada_itinerario {
        bigint    dia_sk               FK
        bigint    rota_sk              FK
        int       id_parada            FK
        bigint    setor_sk             FK
        int       posicao              "deg."
        int       quantidade_ocorrencias
        int       tempo_previsto_acumulado_seg
    }
    fact_clima_horario {
        bigint    clima_sk             PK
        bigint    dia_sk               FK
        bigint    hora_sk              FK
        bigint    regiao_sk            FK
        bigint    condicao_sk          FK
        timestamp valido_em_ts
        timestamp coletado_em
        float     temperatura_2m
        float     umidade_relativa_pct
        float     temperatura_aparente
        float     precipitacao_mm
        float     chuva_mm
        int       codigo_wmo           "deg."
        float     velocidade_vento_kmh
        float     direcao_vento_graus
    }

    dim_dia_mes_ano      ||--o{ fact_posicao_veiculo    : ""
    dim_hora_minuto      ||--o{ fact_posicao_veiculo    : ""
    dim_veiculo          ||--o{ fact_posicao_veiculo    : ""
    dim_flags_veiculo    ||--o{ fact_posicao_veiculo    : ""
    dim_setor_censitario ||--o{ fact_posicao_veiculo    : ""
    dim_rota             ||--o{ fact_posicao_veiculo    : ""

    dim_dia_mes_ano      ||--o{ fact_viagem             : ""
    dim_veiculo          ||--o{ fact_viagem             : ""

    dim_dia_mes_ano      ||--o{ fact_partida_programada : ""
    dim_hora_minuto      ||--o{ fact_partida_programada : ""
    dim_horario          ||--o{ fact_partida_programada : ""

    dim_dia_mes_ano      ||--o{ fact_parada_itinerario  : ""
    dim_rota             ||--o{ fact_parada_itinerario  : ""
    dim_parada           ||--o{ fact_parada_itinerario  : ""
    dim_setor_censitario ||--o{ fact_parada_itinerario  : ""

    dim_dia_mes_ano      ||--o{ fact_clima_horario      : ""
    dim_hora_minuto      ||--o{ fact_clima_horario      : ""
    dim_regiao_cidade    ||--o{ fact_clima_horario      : ""
    dim_condicao_clima   ||--o{ fact_clima_horario      : ""

    dim_regiao_cidade    ||--o{ dim_setor_censitario    : ""

    dim_rota             ||--o{ dim_horario             : ""
    dim_rota             ||--o{ dim_forma               : ""
    dim_rota             ||--o{ dim_parada_rota         : ""
    dim_parada           ||--o{ dim_parada_rota         : ""
```

---

### Divergências entre modelo teórico e implementação

#### Tabelas

| Tabela | Teórico | Implementado | Motivo |
|---|---|---|---|
| `fato_partida_programada` | ✓ | ✓ | `rota_sk` e `servico_sk` substituídos por `horario_sk` (ver atributos ausentes) |
| `fato_parada_itinerario` | ✓ | ✓ | `bairro_sk` substituído por `setor_sk` → `dim_setor_censitario` |
| `fact_viagem` | ✗ | ✓ | agregação por viagem derivada das posições |
| `dim_bairro` | ✓ | ✗ | substituída por `dim_setor_censitario` (IBGE) + `dim_regiao_cidade` |
| `dim_setor_censitario` | ✗ | ✓ | 476 setores IBGE Censo 2022 com geometria WKT |
| `dim_regiao_cidade` | ✗ | ✓ | 5 macrorregiões da cidade; usada como outrigger de `dim_setor_censitario` e FK direta em `fact_clima_horario` (ERA5) |
| `dim_veiculo` | degenerate | ✓ | promovida a dimensão própria |
| `dim_situacao_operacional` | ✓ | ✗ | implementada como `dim_flags_veiculo` (junk) |
| `dim_flags_veiculo` | ✗ | ✓ | junk dimension — equivalente à `dim_situacao_operacional` |
| `dim_servico` | ✓ | ✗ | função absorvida por `dim_horario` em `fact_partida_programada` |
| `dim_parada` | ✓ | ✓ | 1.723 paradas via `sources/bus_routes/` |
| `dim_horario` | ✗ | ✓ | 3.167 horários programados via `sources/bus_routes/` |
| `dim_forma` | ✗ | ✓ | 328 shapes (Google Encoded Polyline) via `sources/bus_routes/` |
| `dim_parada_rota` | ✗ | ✓ | 12.664 registros de sequência rota×parada via `sources/bus_routes/` |

#### Atributos ausentes na implementação

| Tabela do teórico | Atributos não implementados |
|---|---|
| `dim_situacao_operacional` | `conformidade_contrato`, `estagio_percurso` |
| `dim_condicao_clima` | `grupo_climatico`, `severidade_climatica` |
| `fato_posicao_veiculo` | `distancia_bairro_km`, `quantidade_capturas` |
| `fato_partida_programada` | `rota_sk` (separado) e `servico_sk` — substituídos por `horario_sk` que agrega rota, serviço e horário numa só FK |
| `fato_clima_horario` | `probabilidade_precipitacao_pct`, `cobertura_nuvens_pct` (campo ausente na fonte ERA5) |

---

### Dimensões

**`dim_regiao_cidade`** — 5 Macrorregiões de São Carlos

| Coluna | Descrição |
|---|---|
| `regiao_sk` | Chave substituta (1=Centro, 2=Norte, 3=Sul, 4=Leste, 5=Oeste) |
| `nome_regiao` | Centro / Norte / Sul / Leste / Oeste |
| `descricao` | Detalhes da cobertura (ex: UFSCar, Aracy, Vila Nery, Vila Prado) |
| `latitude` / `longitude` | Coordenadas centrais da região de medição |

**`dim_dia_mes_ano`** — 1 linha por dia; range mínimo = menor data nos dados, máximo = 31/12 do ano corrente

| Coluna | Descrição |
|---|---|
| `dia_sk` | Chave substituta sequencial |
| `data_completa` | Data (índice único) |
| `ano`, `trimestre`, `mes`, `nome_mes`, `dia` | Hierarquia de data |
| `semestre` | 1 (jan–jun) ou 2 (jul–dez) |
| `dia_semana_num` / `dia_semana_nome` | 0=Dom … 6=Sáb |
| `eh_fim_semana` | Booleano |
| `tipo_dia` | Feriado / Ponto facultativo / Fim de semana / Dia útil |
| `nome_feriado` | Nome do feriado; `'Sem feriado'` se não for |
| `escopo_feriado` | nacional / estadual / municipal; `'Não se aplica'` se não for |
| `periodo_letivo` | `true` se o dia cai dentro de um semestre letivo da USP (São Carlos) |

Feriados cobertos: 9 nacionais fixos, 5 móveis relativos à Páscoa (algoritmo Meeus/Jones/Butcher),
2 pontos facultativos fixos, 1 estadual (SP — 09/07) e 1 municipal (São Carlos — 04/11).

Períodos letivos cobertos: calendários USP 2026 e 2027 (`etl/periodos_letivos.py`).
Fonte: Pró-Reitoria de Graduação USP — `calendario2026.pdf` / `calendario2027.pdf`.

**`dim_hora_minuto`** — 1.440 linhas (todos os minutos do dia)

| Coluna | Descrição |
|---|---|
| `hora_sk` | Chave substituta sequencial (1–1440) |
| `hora` | 0–23 |
| `minuto` | 0–59 |
| `hora_minuto` | Horário no formato HH:MM (ex: `07:16`) |
| `bucket_15min_id` | Identificador da faixa de 15 min (0–95) |
| `bucket_15min_rotulo` | Rótulo da faixa (ex: `07:15-07:29`) |
| `periodo_dia` | Madrugada / Manhã / Tarde / Noite |
| `faixa_pico` | `Pico manhã` (06:00–08:59) / `Pico tarde` (17:00–19:29) / `Fora do pico` |
| `eh_pico` | TRUE nos períodos de pico |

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
| `regiao_sk` | FK para macrorregião da cidade mais próxima (outrigger → `dim_regiao_cidade`) |
| `latitude_centroide` / `longitude_centroide` | Coordenadas do centroide |
| `geometria_wkt` | Polígono do setor em formato WKT |

**`dim_flags_veiculo`** — junk dimension (96 combinações)

| Coluna | Valores |
|---|---|
| `categoria_atraso` | Não informado / Adiantado / No horário / Atraso leve / Atraso moderado / Atraso severo |
| `eh_chegando` | TRUE se `perc_percorrido ≥ 90%` |
| `direcao_cardinal` | N / NE / L / SE / S / SO / O / NO |

**`dim_condicao_clima`** — códigos WMO

| Coluna | Descrição |
|---|---|
| `condicao_sk` | Chave substituta |
| `codigo_wmo` | Código numérico WMO |
| `descricao` | Ex: "Chuva leve", "Trovoada" |

**`dim_rota`** — fonte: `sources/data/raw/bus_routes/routes.parquet`

| Coluna | Descrição |
|---|---|
| `rota_sk` | Chave substituta |
| `id_rota` | ID da rota na API Mobilibus |
| `nome_curto` | Número da linha (ex: "06") |
| `nome_rota` | Nome completo (ex: "Cardinalli x Vila São José") |
| `id_viagem` | ID da trip (dimensão degenerada na fato) |
| `descricao_viagem` | Descrição do sentido/horário |
| `id_direcao` | 0 = Ida, 1 = Volta |
| `descricao_direcao` | "Ida" / "Volta" |
| `ar_condicionado` | Booleano |

**`dim_horario`** — fonte: `sources/data/raw/bus_routes/schedules.parquet`

| Coluna | Descrição |
|---|---|
| `horario_sk` | Chave substituta |
| `id_rota` | FK natural para `dim_rota` |
| `id_direcao` | 0 = Ida, 1 = Volta |
| `id_servico` | ID do calendário de serviço |
| `descricao_servico` | "Dias úteis" / "Sábado" / "Domingo" |
| `vigente_de` / `vigente_ate` | Período de vigência |
| `domingo` … `sabado` | Booleanos de dias de operação |
| `horario_partida` / `horario_chegada` | HH:MM |
| `viagem_extra` | TRUE para partidas extras |

**`dim_forma`** — fonte: `sources/data/raw/bus_routes/shapes.parquet`

| Coluna | Descrição |
|---|---|
| `id_viagem` | PK natural (trip_id) |
| `geometria_codificada` | Trajeto em Google Encoded Polyline |

**`dim_parada`** — fonte: `sources/data/raw/bus_routes/stops.parquet`

| Coluna | Descrição |
|---|---|
| `id_parada` | ID da parada na API Mobilibus |
| `nome` | Nome da parada |
| `latitude` / `longitude` | Coordenadas GPS |

**`dim_parada_rota`** — fonte: `sources/data/raw/bus_routes/route_stops.parquet`

| Coluna | Descrição |
|---|---|
| `id_rota` | FK natural para `dim_rota` |
| `id_viagem` | Trip associada |
| `id_parada` | FK natural para `dim_parada` |
| `posicao` | Ordem da parada na sequência da trip |
| `segundos_intervalo` | Tempo de viagem desde a parada anterior |
| `segundos_espera` | Tempo de permanência na parada |

---

### Tabelas de fato

**`fact_posicao_veiculo`** — grão: captura de posição de um veículo num instante

| Coluna | Tipo | Descrição |
|---|---|---|
| `dia_sk` | FK | Dia da captura → `dim_dia_mes_ano` |
| `hora_sk` | FK | Minuto da captura → `dim_hora_minuto` |
| `veiculo_sk` | FK | Veículo |
| `flags_sk` | FK | Junk dimension |
| `setor_sk` | FK | Setor Censitário do IBGE (acesso à região via `dim_setor_censitario.regiao_sk`) |
| `rota_sk` | FK | Rota → `dim_rota` (opcional; NULL se viagem sem cadastro GTFS) |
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
| `dia_sk` | FK | Dia da viagem → `dim_dia_mes_ano` |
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
| `dia_sk` | FK | Dia da medição → `dim_dia_mes_ano` |
| `hora_sk` | FK | Hora da medição (minuto=0) → `dim_hora_minuto` |
| `regiao_sk` | FK | Macrorregião → `dim_regiao_cidade` |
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

# 2. Coletores contínuos
cd sources/collectors && make up

# 3. Dados estáticos de rotas (setup único — já commitado)
make bus-collect

# 4. ETL (após coletar dados suficientes)
make etl

# 5. Dashboard
make dashboard

# (opcional) Mapa interativo de todas as linhas
make routes-map
```
