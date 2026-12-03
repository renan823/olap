# OLAP — Mobilidade Urbana em São Carlos SP

Data warehouse OLAP sobre transporte público de São Carlos, SP.
Disciplina **SCC0245 – Processamento Analítico de Dados** · ICMC/USP

Coleta posições de ônibus em tempo real via API Mobilibus, enriquece com dados
geográficos do IBGE (Censo 2022) e clima histórico real (ERA5) da Open-Meteo, e
materializa uma constelação de fatos em `datawarehouse/warehouse.duckdb`.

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
│       ├── vehicles/        posições em tempo real (particionado por data)
│       ├── clima_horaria/   clima ERA5 (particionado por data)
│       ├── ibge_sectors/    setores censitários
│       └── bus_routes/      dados estáticos de rotas
├── etl/                   sources/data/raw/ → datawarehouse/warehouse.duckdb
├── datawarehouse/         warehouse.duckdb gerado pelo ETL
├── tools/                 utilitários de acesso ao warehouse (dw.py)
└── web/                   dashboard Streamlit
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

    DW[("datawarehouse/\nwarehouse.duckdb")]
    DASH["web/\n(Streamlit)"]

    V --> J
    W --> P
    B --> R
    J --> ST
    P --> ST
    R --> ST
    S --> ST
    ST --> D & F
    D & F --> DW
    DW --> DASH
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
no endpoint `/v1/archive` da Open-Meteo (dados ERA5 reais, granularidade de **15 minutos**, lag de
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

Lê os dados locais e materializa a constelação de fatos em `datawarehouse/warehouse.duckdb`.

```bash
make etl
# equivalente a: uv run etl/build.py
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
# equivalente a: uv run sources/bus_routes/collect.py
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
| `stops.parquet` | 1.723 | Paradas únicas com coordenadas e endereço |
| `route_stops.parquet` | 12.664 | Sequência de paradas por trip |
| `shapes.parquet` | 328 | Geometria de cada trip (polyline codificada) |

Para visualizar o mapa de todas as linhas com seus shapes:

```bash
make routes-map
# equivalente a: uv run sources/bus_routes/routes_map.py
```

---

### `tools/` — Utilitários de acesso ao warehouse

**`dw.py`** — abre uma conexão DuckDB com o arquivo `datawarehouse/warehouse.duckdb`.
Detecta automaticamente a fonte disponível: arquivo DuckDB → Parquet exportado → dados sintéticos.

---

### `web/` — Visualizações OLAP (Streamlit)

As páginas consultam o warehouse diretamente (`fato_posicao_veiculo`,
`fato_partida_programada`, `fato_parada_itinerario` e `fato_clima_horario`).
A visão de Clima faz drill-across com `fato_clima_horario` pelas dimensões
dia, intervalo de 15 min e região.

| Página | Operação | O que a vista faz |
|---|---|---|
| Home | visão geral | KPIs do cubo, mapa de linhas e questões norteadoras |
| Operação | drill-across | TVO e aderência à programação, ranking de criticidade e conformidade (C5) |
| Mapas interativos | navegação | animação de uma viagem com posições GPS, atraso e paradas |
| Pontualidade | roll-up / slice | ICO, TRPP e atraso por geografia, relógio, calendário e dimensão |
| Dice | subcubo | heatmap hora × dia da semana e ICO/%AS por linha sob restrições (C3) |
| Pivot | pivot | mesma medida com linhas e colunas intercambiáveis (C4) |
| Clima | drill-across | atraso com × sem chuva por setor, hora e intensidade (C6) |

#### KPIs de pontualidade

As definições SQL ficam em um único módulo, `web/services/queries/metrics.py`,
e são reutilizadas por todas as páginas. A classificação por captura continua
no ETL (`categoria_atraso`); as consultas apenas agregam os contadores.

| KPI | Regra | Denominador |
|---|---|---|
| ICO | `-60 s ≤ atraso ≤ 60 s` (`categoria_atraso = 'No horário'`) | capturas com atraso informado |
| TRPP | `atraso < -60 s` (`categoria_atraso = 'Adiantado'`) | capturas com atraso informado |
| % no horário | mesmo conceito do ICO | capturas com atraso informado |
| % Atraso severo | `categoria_atraso = 'Atraso severo'` (`atraso > 300 s`) | capturas com atraso informado |

Percentuais não são materializados no fato: eles não são aditivos e quebrariam
roll-ups. Se o volume crescer, a evolução natural é uma tabela agregada com
**contadores** (capturas, capturas ICO, capturas TRPP etc.), não com a média ou
o percentual já calculado.

```bash
make web
# equivalente a: uv run streamlit run web/main.py
```

---

## Modelo de Dados

### Constelação de fatos

```mermaid
erDiagram
    dim_dia_mes_ano {
        bigint  dia_sk              PK
        date    data_completa
        int     ano
        int     trimestre
        int     mes
        string  nome_mes
        int     dia
        int     semestre
        int     dia_semana_num
        string  dia_semana_nome
        bool    eh_fim_semana
        string  tipo_dia
        string  nome_feriado
        string  escopo_feriado
        bool    periodo_letivo
    }
    dim_intervalo_15min {
        bigint  intervalo_sk        PK
        bigint  intervalo_15min_id
        bigint  hora_inicio
        bigint  minuto_inicio
        string  intervalo_rotulo
        string  periodo_dia
        string  faixa_pico
        bool    eh_pico
    }
    dim_hora_minuto {
        bigint  hora_sk             PK
        bigint  hora
        bigint  minuto
        string  hora_minuto
        bigint  intervalo_15min_id
        string  intervalo_15min_rotulo
        string  periodo_dia
        string  faixa_pico
        bool    eh_pico
        bigint  intervalo_sk        FK
    }
    dim_situacao_operacional {
        int     situacao_sk         PK
        string  categoria_atraso
        bool    eh_chegando
        string  direcao_cardinal
        string  conformidade_contrato
    }
    dim_setor_censitario {
        bigint  setor_sk            PK
        string  cd_setor
        string  cd_mun
        string  nome_municipio
        string  cd_dist
        string  nome_distrito
        string  nome_setor
        string  situacao_zona
        string  tipo_situacao
        string  tipo_setor
        float   area_km2
        string  nucleo_urbano
        bigint  regiao_sk           FK
        float   latitude_centroide
        float   longitude_centroide
        string  geometria_wkt
    }
    dim_regiao_cidade {
        bigint  regiao_sk           PK
        string  nome_regiao
        string  descricao_regiao
        float   latitude
        float   longitude
    }
    dim_condicao_clima {
        bigint  condicao_sk         PK
        int     codigo_wmo
        string  descricao_clima
        string  grupo_climatico
        string  severidade_climatica
    }
    dim_rota {
        bigint  rota_sk             PK
        string  id_rota
        string  nome_curto
        string  nome_rota
        string  id_viagem           "deg."
        string  descricao_viagem
        int     id_direcao
        string  descricao_direcao
    }
    dim_programacao {
        bigint  programacao_sk      PK
        string  id_rota             FK
        int     id_direcao
        int     id_servico
        string  descricao_servico
        date    vigente_de
        date    vigente_ate
        bool    domingo
        bool    segunda
        bool    terca
        bool    quarta
        bool    quinta
        bool    sexta
        bool    sabado
        string  horario_partida
        string  horario_chegada
    }
    dim_formato_rota {
        string  id_viagem           PK
        string  geometria_codificada
    }
    dim_parada {
        bigint  parada_sk           PK
        bigint  id_parada
        string  endereco
        float   latitude
        float   longitude
    }
    dim_parada_rota {
        bigint  parada_sk           PK
        string  id_rota             PK
        string  id_viagem           PK
        bigint  posicao             PK
        bigint  segundos_intervalo
    }

    fato_posicao_veiculo {
        bigint  dia_sk              PK
        bigint  hora_sk             PK
        string  id_veiculo               "deg."
        int     situacao_sk         PK
        bigint  setor_sk            PK
        bigint  rota_sk             PK
        time    horario_inicio           "deg."
        string  id_viagem                "deg."
        timestamp capturado_em
        float   latitude
        float   longitude
        bigint  direcao_graus
        bigint  percentual_percorrido
        string  estagio_percurso         "deg."
        hugeint atraso_seg
        decimal atraso_min
        bigint  sequencia
        int     quantidade_capturas
    }
    fato_partida_programada {
        bigint  dia_sk              PK
        bigint  hora_sk             PK
        bigint  rota_sk             PK
        bigint  programacao_sk      PK
        int     quantidade_partidas
        int     duracao_prevista_min
    }
    fato_parada_itinerario {
        bigint  dia_sk              PK
        bigint  rota_sk             PK
        bigint  parada_sk           PK
        bigint  setor_sk            PK
        bigint  posicao                  "deg."
        int     quantidade_ocorrencias
        hugeint tempo_previsto_acumulado_seg
    }
    fato_clima_horario {
        bigint    clima_sk          PK
        bigint    dia_sk            FK
        bigint    intervalo_sk      FK
        bigint    regiao_sk         FK
        bigint    condicao_sk       FK
        timestamp valido_em_ts
        string    coletado_em
        float     temperatura_2m
        float     umidade_relativa_pct
        float     temperatura_aparente
        float     precipitacao_mm
        float     chuva_mm
        float     velocidade_vento_kmh
        float     direcao_vento_graus
    }

    dim_dia_mes_ano      ||--o{ fato_posicao_veiculo    : ""
    dim_hora_minuto      ||--o{ fato_posicao_veiculo    : ""
    dim_situacao_operacional ||--o{ fato_posicao_veiculo : ""
    dim_setor_censitario ||--o{ fato_posicao_veiculo    : ""
    dim_rota             ||--o{ fato_posicao_veiculo    : ""

    dim_dia_mes_ano      ||--o{ fato_partida_programada : ""
    dim_hora_minuto      ||--o{ fato_partida_programada : ""
    dim_rota             ||--o{ fato_partida_programada : ""
    dim_programacao      ||--o{ fato_partida_programada : ""

    dim_dia_mes_ano      ||--o{ fato_parada_itinerario  : ""
    dim_rota             ||--o{ fato_parada_itinerario  : ""
    dim_parada           ||--o{ fato_parada_itinerario  : ""
    dim_setor_censitario ||--o{ fato_parada_itinerario  : ""

    dim_dia_mes_ano      ||--o{ fato_clima_horario      : ""
    dim_intervalo_15min  ||--o{ fato_clima_horario      : ""
    dim_regiao_cidade    ||--o{ fato_clima_horario      : ""
    dim_condicao_clima   ||--o{ fato_clima_horario      : ""

    dim_regiao_cidade    ||--o{ dim_setor_censitario    : ""
    dim_intervalo_15min  ||--o{ dim_hora_minuto         : ""
    dim_rota             ||--o{ dim_programacao         : ""
    dim_rota             ||--o{ dim_formato_rota        : ""
    dim_rota             ||--o{ dim_parada_rota         : ""
    dim_parada           ||--o{ dim_parada_rota         : ""
```

As dimensões `dim_dia_mes_ano`, `dim_hora_minuto`, `dim_rota` e `dim_setor_censitario` são **conformadas** —
aparecem em múltiplos fatos e habilitam consultas **drill-across** entre mobilidade, agenda e clima.

---

### Views auxiliares

Criadas pelo ETL e persistidas em `warehouse.duckdb`:

**`vw_clima_hora`** — desduplicação de `fato_clima_horario`. Para cada combinação
`(dia_sk, intervalo_sk, regiao_sk)` mantém apenas a leitura mais recente por `coletado_em`.
Usada em qualquer consulta climática para evitar `QUALIFY` inline.

**`vw_rota_viagem`** — lookup `id_viagem → rota` derivado de `dim_rota`. Inclui
`rota` (número curto com fallback para `id_rota`), `nome_rota`, `id_direcao`,
`descricao_direcao` e `descricao_viagem`. Requer `dim_rota` disponível.

---

### Dimensões

**`dim_regiao_cidade`** — 5 Macrorregiões de São Carlos

| Coluna | Descrição |
|---|---|
| `regiao_sk` | Chave substituta (1=Centro, 2=Norte, 3=Sul, 4=Leste, 5=Oeste) |
| `nome_regiao` | Centro / Norte / Sul / Leste / Oeste |
| `descricao_regiao` | Detalhes da cobertura (ex: UFSCar, Aracy, Vila Nery, Vila Prado) |
| `latitude` / `longitude` | Coordenadas centrais da região de medição |

**`dim_dia_mes_ano`** — 1 linha por dia coberto pelos dados

| Coluna | Descrição |
|---|---|
| `dia_sk` | Chave substituta sequencial |
| `data_completa` | Data (índice único) |
| `ano`, `trimestre`, `mes`, `nome_mes`, `dia` | Hierarquia de data |
| `semestre` | 1 (jan–jun) ou 2 (jul–dez) |
| `dia_semana_num` / `dia_semana_nome` | 0=Dom … 6=Sáb |
| `eh_fim_semana` | Booleano |
| `tipo_dia` | Feriado / Ponto facultativo / Fim de semana / Dia útil |
| `nome_feriado` | Nome do feriado (NULL se não for) |
| `escopo_feriado` | nacional / estadual / municipal (NULL se não for) |
| `periodo_letivo` | TRUE se a data cai em período letivo da USP/UFSCar |

Feriados cobertos: 9 nacionais fixos, 5 móveis relativos à Páscoa (algoritmo Meeus/Jones/Butcher),
2 pontos facultativos fixos, 1 estadual (SP — 09/07) e 1 municipal (São Carlos — 04/11).

**`dim_intervalo_15min`** — 96 linhas (janelas de 15 min do dia) · dimensão conformada exclusiva de `fato_clima_horario`

| Coluna | Descrição |
|---|---|
| `intervalo_sk` | Chave substituta (1–96) |
| `intervalo_15min_id` | Identificador do intervalo (0–95), compatível com `dim_hora_minuto.intervalo_15min_id` |
| `hora_inicio` / `minuto_inicio` | Hora e minuto de início da janela (minuto ∈ {0, 15, 30, 45}) |
| `intervalo_rotulo` | Ex: "07:00–07:14", "17:30–17:44" |
| `periodo_dia` | Madrugada / Manhã / Tarde / Noite |
| `faixa_pico` | Pico manhã / Pico tarde / Fora do pico |
| `eh_pico` | TRUE para intervalos dentro do horário de pico |

Espelha o padrão de `dim_regiao_cidade` ↔ `dim_setor_censitario`: `fato_posicao_veiculo` referencia `dim_hora_minuto` (grão fino, 1 min) e `fato_clima_horario` referencia `dim_intervalo_15min` (grão do dado climático, 15 min). O drill-across entre os dois fatos é feito via `dim_hora_minuto.intervalo_sk = dim_intervalo_15min.intervalo_sk` (ou pela chave natural `intervalo_15min_id`).

**`dim_hora_minuto`** — 1.440 linhas (todos os minutos do dia)

| Coluna | Descrição |
|---|---|
| `hora_sk` | Chave substituta sequencial (1–1440) |
| `hora` | 0–23 |
| `minuto` | 0–59 |
| `hora_minuto` | Rótulo formatado "HH:MM" |
| `intervalo_15min_id` / `intervalo_15min_rotulo` | Janelas de 15 min (0–95) |
| `periodo_dia` | Madrugada / Manhã / Tarde / Noite |
| `eh_pico` | TRUE para horas 7–8 e 17–18; filtrar com `tipo_dia = 'Dia útil'` para pico efetivo |
| `faixa_pico` | Pico manhã / Pico tarde / Fora do pico |
| `intervalo_sk` | FK → `dim_intervalo_15min` (outrigger, mesmo padrão de `dim_setor_censitario.regiao_sk`) |

**`dim_setor_censitario`** — 476 setores (fonte: IBGE Censo 2022)

| Coluna | Descrição |
|---|---|
| `setor_sk` | Chave substituta |
| `cd_setor` | Código do setor censitário IBGE (15 dígitos) |
| `cd_mun` / `nome_municipio` | Código e nome do município |
| `cd_dist` / `nome_distrito` | Código e nome do distrito |
| `nome_setor` | Rótulo legível (distrito · últimos 6 dígitos do código) |
| `situacao_zona` | `Urbana` / `Rural` |
| `tipo_situacao` | `Área urbana` / `Expansão urbana` / `Área urbana isolada` / `Área rural` |
| `tipo_setor` | `Regular` / `Aglomerado subnormal` / `Logradouro` / `Área isolada` |
| `area_km2` | Área do setor em km² |
| `nucleo_urbano` | Nome do núcleo urbano (22 distintos; NULL para setores rurais) |
| `regiao_sk` | FK → macrorregião mais próxima (`dim_regiao_cidade`) |
| `latitude_centroide` / `longitude_centroide` | Coordenadas do centroide |
| `geometria_wkt` | Polígono do setor em formato WKT |

**`dim_situacao_operacional`** — junk dimension: 96 combinações de indicadores de estado

| Coluna | Valores |
|---|---|
| `situacao_sk` | Chave substituta (1–96) |
| `categoria_atraso` | Não informado / Adiantado / No horário / Atraso leve / Atraso moderado / Atraso severo |
| `eh_chegando` | TRUE se `percentual_percorrido ≥ 90%` |
| `direcao_cardinal` | N / NE / L / SE / S / SO / O / NO |
| `conformidade_contrato` | Em conformidade / Alerta / Fora de conformidade / Não avaliado |

**`dim_condicao_clima`** — códigos WMO

| Coluna | Descrição |
|---|---|
| `condicao_sk` | Chave substituta |
| `codigo_wmo` | Código numérico WMO (−1 para "não informado") |
| `descricao_clima` | Ex: "Chuva leve", "Trovoada" |
| `grupo_climatico` | Claro / Nublado / Neblina / Chuva / Neve / Tempestade / Não informado |
| `severidade_climatica` | Normal / Leve / Moderado / Severo / Extremo / Não informado |

**`dim_rota`** — fonte: `sources/data/raw/bus_routes/routes.parquet`

| Coluna | Descrição |
|---|---|
| `rota_sk` | Chave substituta |
| `id_rota` | ID da rota na API Mobilibus |
| `nome_curto` | Número da linha (ex: "06") |
| `nome_rota` | Nome completo (ex: "Cardinalli x Vila São José") |
| `id_viagem` | ID da trip (dimensão degenerada nas fatos) |
| `descricao_viagem` | Descrição do sentido/horário |
| `id_direcao` | 0 = Ida, 1 = Volta |
| `descricao_direcao` | "Ida" / "Volta" |

**`dim_programacao`** — fonte: `sources/data/raw/bus_routes/schedules.parquet`

| Coluna | Descrição |
|---|---|
| `programacao_sk` | Chave substituta |
| `id_rota` | FK natural para `dim_rota` |
| `id_direcao` | 0 = Ida, 1 = Volta |
| `id_servico` | ID do calendário de serviço |
| `descricao_servico` | "Dias úteis" / "Sábados" / "Domingos e feriados" |
| `vigente_de` / `vigente_ate` | Período de vigência |
| `domingo` … `sabado` | Booleanos de dias de operação |
| `horario_partida` / `horario_chegada` | HH:MM |

**`dim_formato_rota`** — fonte: `sources/data/raw/bus_routes/shapes.parquet`

| Coluna | Descrição |
|---|---|
| `id_viagem` | PK natural (trip_id) |
| `geometria_codificada` | Trajeto em Google Encoded Polyline |

**`dim_parada`** — fonte: `sources/data/raw/bus_routes/stops.parquet`

| Coluna | Descrição |
|---|---|
| `parada_sk` | Chave substituta |
| `id_parada` | ID da parada na API Mobilibus |
| `endereco` | Endereço retornado pela API |
| `latitude` / `longitude` | Coordenadas GPS |

**`dim_parada_rota`** — fonte: `sources/data/raw/bus_routes/route_stops.parquet`

| Coluna | Descrição |
|---|---|
| `parada_sk` | FK para `dim_parada` |
| `id_rota` | FK natural para `dim_rota` |
| `id_viagem` | Trip associada |
| `posicao` | Ordem da parada na sequência da trip |
| `segundos_intervalo` | Tempo de viagem desde a parada anterior |

---

### Tabelas de fato

**`fato_posicao_veiculo`** — grão: captura de posição de um veículo num instante

| Coluna | Tipo | Descrição |
|---|---|---|
| `dia_sk` | PK/FK | Dia da captura → `dim_dia_mes_ano` |
| `hora_sk` | PK/FK | Minuto da captura → `dim_hora_minuto` |
| `id_veiculo` | string | Dimensão degenerada: identificador do veículo |
| `situacao_sk` | PK/FK | Estado operacional → `dim_situacao_operacional` |
| `setor_sk` | PK/FK | Setor Censitário IBGE → `dim_setor_censitario` (acessa região via `.regiao_sk`) |
| `rota_sk` | PK/FK | Rota → `dim_rota` (NULL se viagem sem cadastro GTFS) |
| `horario_inicio` | time | Dimensão degenerada: início da viagem |
| `id_viagem` | string | Dimensão degenerada: liga a `dim_rota` e `dim_formato_rota` |
| `capturado_em` | timestamp | Timestamp exato da captura (America/Sao_Paulo) |
| `latitude` / `longitude` | float | Posição GPS |
| `direcao_graus` | int | Direção em graus (0–359) |
| `percentual_percorrido` | int | Semiaditivo (0–100%) |
| `estagio_percurso` | string | Dimensão degenerada: Início / Meio / Chegando / Finalizou |
| `atraso_seg` / `atraso_min` | int/float | Aditivo: atraso (negativo = adiantado) |
| `sequencia` | int | Número de sequência da leitura |
| `quantidade_capturas` | int | Medida aditiva auxiliar (1 por linha) |

**`fato_partida_programada`** — grão: partida programada (horário × dia × rota)

| Coluna | Tipo | Descrição |
|---|---|---|
| `dia_sk` | PK/FK | Dia → `dim_dia_mes_ano` |
| `hora_sk` | PK/FK | Hora da partida → `dim_hora_minuto` |
| `rota_sk` | PK/FK | Rota → `dim_rota` (acesso direto sem passar por `dim_programacao`) |
| `programacao_sk` | PK/FK | Horário programado → `dim_programacao` (serviço, vigência, dias) |
| `quantidade_partidas` | int | Partidas previstas na combinação dia × hora × rota |
| `duracao_prevista_min` | int | Duração prevista em minutos |

**`fato_parada_itinerario`** — grão: parada dentro de um itinerário (snapshot diário)

| Coluna | Tipo | Descrição |
|---|---|---|
| `dia_sk` | PK/FK | Data do snapshot → `dim_dia_mes_ano` |
| `rota_sk` | PK/FK | Rota → `dim_rota` |
| `parada_sk` | PK/FK | Parada → `dim_parada` |
| `setor_sk` | PK/FK | Setor censitário mais próximo → `dim_setor_censitario` |
| `posicao` | int | Dimensão degenerada: posição na sequência |
| `quantidade_ocorrencias` | int | Ocorrências da parada no itinerário |
| `tempo_previsto_acumulado_seg` | int | Tempo acumulado desde a primeira parada |

**`fato_clima_horario`** — grão: leitura climática por região a cada 15 minutos

| Coluna | Tipo | Descrição |
|---|---|---|
| `clima_sk` | PK | Chave substituta |
| `dia_sk` | FK | Dia da medição → `dim_dia_mes_ano` |
| `intervalo_sk` | FK | Janela de 15 min → `dim_intervalo_15min` |
| `regiao_sk` | FK | Macrorregião → `dim_regiao_cidade` |
| `condicao_sk` | FK | Condição WMO → `dim_condicao_clima` |
| `valido_em_ts` | timestamp | Timestamp da hora medida (com fuso) |
| `coletado_em` | string | Timestamp UTC da coleta (ISO 8601) |
| `temperatura_2m` | float | Temperatura (°C) |
| `umidade_relativa_pct` | float | Umidade relativa (%) |
| `temperatura_aparente` | float | Sensação térmica (°C) |
| `precipitacao_mm` | float | Precipitação acumulada (mm) |
| `chuva_mm` | float | Chuva (mm) |
| `velocidade_vento_kmh` | float | Velocidade do vento (km/h) |
| `direcao_vento_graus` | float | Direção do vento (graus) |

---

## Quick start

```bash
# 1. Coletores contínuos (fontes de dados em tempo real)
cd sources/collectors && make up

# 2. Dados estáticos de rotas (setup único — já commitado)
make bus-collect

# 3. ETL (após coletar dados suficientes)
make etl
# → gera datawarehouse/warehouse.duckdb

# 4. Dashboard
make web

# (opcional) Mapa interativo de todas as linhas
make routes-map
```
