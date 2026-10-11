# Clima — Open-Meteo, Parquet e OLAP

O fluxo analítico usa `collect.py` para consultar a Open-Meteo nas coordenadas de
`apps/adresses/data/neighborhoods_clean.parquet`. Não exige cadastrar novamente os
bairros nem iniciar a API Go ou um banco operacional. Os arquivos são carregados
por `apps/warehouse/build.py` no mesmo warehouse dos ônibus.

A API Go existente continua disponível para cadastro e consulta operacional de
bairros. Sua coleta atual também foi corrigida, mas seus IDs locais não são
`bairro_sk`. O fluxo Parquet é o ponto de entrada para o OLAP; os registros antigos
do banco Go não são automaticamente migrados, pois não guardavam o instante da
API e confundiam chuva com probabilidade.

## Executar a partir da raiz do repositório

```bash
python -m pip install -r apps/weather/requirements.txt

# Uma coleta completa para todos os bairros, com sete dias de previsão
python apps/weather/collect.py

# Seleção de bairros; útil para uma primeira validação
python apps/weather/collect.py --bairro-sk 1 --bairro-sk 2 --forecast-days 1

# Incluir sete dias passados retornados pelo endpoint de previsão
python apps/weather/collect.py --past-days 7

# Coleta contínua (intervalo mínimo: 60 minutos)
python apps/weather/collect.py --interval-minutes 60

# Depois de configurar DATABASE_URL e coletar as referências dos ônibus
python apps/warehouse/build.py
```

`--output` altera o diretório de saída; configure `WEATHER_DATA_DIR` com o mesmo
caminho ao construir o warehouse. `--neighborhoods` permite outro catálogo com
as mesmas colunas. Os caminhos padrão independem do diretório de execução.
Falhas HTTP têm timeout, repetição com espera e respeito a `Retry-After`. Uma falha
em um bairro preserva os outros e faz a execução única terminar com código 1.
Com muitos bairros/variáveis, ajuste a frequência aos limites da sua conta.

## Arquivos e grãos

| Diretório | Conteúdo | Grão |
|---|---|---|
| `data/raw/*.json` | Resposta integral, bairro solicitado e instante de coleta | Resposta por bairro/coleta |
| `data/current/*.parquet` | Condições atuais modeladas | Bairro × instante de validade |
| `data/hourly/*.parquet` | Séries horárias do endpoint de previsão | Bairro × hora de validade × coleta |
| `data/daily/*.parquet` | Agregações diárias do endpoint de previsão | Bairro × dia local × coleta |

Os Parquets usam compressão Zstandard, esquema explícito e unidades nos metadados
de cada coluna. Escritas são publicadas por renomeação de arquivos temporários.
`schema.py` é o contrato comum entre coletor e ETL e contém o catálogo completo de
variáveis. Nulos são mantidos; unidade errada, campo solicitado ausente, série
desalinhada e chaves inválidas geram erro.

## Modelo dimensional

```mermaid
erDiagram
    dim_bairro ||--o{ fact_clima_atual : bairro_sk
    dim_tempo ||--o{ fact_clima_atual : tempo_sk
    dim_condicao_clima ||--o{ fact_clima_atual : condicao_sk
    dim_fonte_clima ||--o{ fact_clima_atual : fonte_sk
    dim_bairro ||--o{ fact_clima_horario : bairro_sk
    dim_tempo ||--o{ fact_clima_horario : tempo_sk
    dim_bairro ||--o{ fact_clima_diario : bairro_sk
    dim_tempo ||--o{ fact_clima_diario : tempo_sk
    dim_bairro ||--o{ fact_posicao_veiculo : bairro_sk
    dim_tempo ||--o{ fact_posicao_veiculo : tempo_sk
```

Os três fatos de clima têm PK `clima_id` e FKs verificadas para as quatro dimensões.
`dim_condicao_clima` separa código WMO e descrição; chave 0 representa condição
não informada. `dim_fonte_clima` identifica provedor, endpoint, seleção de modelo
`best_match` e fuso.

| Atributo | Significado |
|---|---|
| `clima_id` | SHA-256 determinístico de fonte, OSM, grão, validade e, nas séries horárias/diárias, coleta |
| `bairro_sk` | Chave compartilhada com o módulo geográfico e os fatos de mobilidade |
| `osm_id` | Identidade de origem para remapear a SK quando a limpeza renumera bairros |
| `tempo_sk` | `YYYYMMDDHHmm` da validade no fuso `America/Sao_Paulo`; diário usa meia-noite local |
| `condicao_sk` | Código WMO + 1; zero para nulo |
| `fonte_sk` | 1 = Open-Meteo Forecast / best_match |
| `valid_at` | Instante de validade informado pela API, timestamp UTC |
| `collected_at` | Instante de obtenção, timestamp UTC; não é a inicialização do modelo |
| `interval_seconds` | Janela de acumulação: retornada na coleta atual, 3600 horária, 86400 diária |
| `requested_latitude/longitude` | Centroide solicitado do bairro |
| `grid_latitude/longitude`, `elevation_m` | Coordenadas e altitude devolvidas pela API |
| `utc_offset_seconds`, `generationtime_ms` | Metadados de rastreabilidade da resposta |

Reprocessar o mesmo arquivo não duplica fatos. Para condições atuais repetidas,
o ETL conserva a coleta mais recente. Nas séries horárias/diárias, preserva versões
de previsão por coleta. Nunca some diferentes versões da mesma hora/dia.
Um OSM ausente do catálogo atual interrompe a carga; o ETL não inventa uma associação.

## Medidas disponíveis

As colunas conservam os nomes oficiais da API para facilitar a rastreabilidade:

- **Condições atuais:** temperatura, umidade, sensação térmica, dia/noite,
  precipitação total, chuva, pancadas, neve, condição WMO, nebulosidade,
  pressão ao nível do mar e na superfície, velocidade/direção/rajadas do vento.
- **Horário:** acrescenta probabilidade de precipitação, ponto de orvalho,
  nebulosidade por camada, visibilidade, evapotranspiração e ET₀, déficit de pressão
  de vapor, profundidade de neve, vento e temperatura em diferentes alturas,
  temperatura/umidade do solo por profundidade, UV, duração do sol, bulbo úmido,
  CAPE, altitude de congelamento e radiação solar direta/difusa/normal/terrestre.
- **Diário:** temperaturas e sensações mínima/média/máxima, nascer/pôr do sol,
  duração do dia e do sol, UV máximo, precipitação/chuva/pancadas/neve acumuladas,
  horas de precipitação, probabilidade máxima, vento/rajadas máximos, direção
  dominante, radiação acumulada e ET₀.

Unidades: °C, %, mm para água, cm para neve caída, km/h para vento, graus para
direção, hPa, metros, segundos, W/m² ou MJ/m² conforme o campo. A documentação
canônica dos nomes e unidades está em `schema.py`.

`rain` é volume em mm; `precipitation_probability` é percentual e está na tabela
horária. Temperatura, umidade, pressão, probabilidade e direção não são medidas
aditivas. Use médias, mínimos e máximos conforme a pergunta; para direção do vento,
use estatística circular. Volumes podem ser somados em intervalos não sobrepostos
de uma mesma localização/versão. Somar milímetros entre bairros não representa
volume de água da cidade. Não misture totais diários, horários e atuais.

## Cruzamentos com ônibus, rotas e horários

`vw_mobilidade_clima` preserva cada captura de ônibus, inclusive sem clima, e
procura no mesmo bairro uma condição atual cujo intervalo **anterior** termine em
`valid_at`: `valid_at - interval_seconds < snapshot_ts <= valid_at`.
Essa é uma associação retrospectiva; ela pode usar uma coleta feita depois da
captura e não serve para simular informações disponíveis em tempo real.
Não preenche lacunas com clima arbitrariamente antigo nem com previsões futuras.
Temperaturas e outras medidas instantâneas são uma aproximação temporal dentro
desse intervalo, enquanto chuva/precipitação são acumuladas na janela anterior.

`vw_mobilidade_clima_horario` usa a mesma regra com as séries horárias e escolhe
a coleta mais recente para cada hora. É apropriada para analisar os snapshots de
ônibus já existentes usando `--past-days`; trata-se de associação retrospectiva
com séries do modelo, não de clima observado nem de previsão disponível naquela
data. Ambas as views preservam capturas sem correspondência, com clima nulo.

Exemplo: média de atraso por bairro e condição. As medidas de clima podem aparecer
em várias capturas, portanto não se deve somar chuva diretamente nesta view:

```sql
SELECT b.nome, c.descricao, COUNT(*) AS capturas,
       AVG(m.delay_min) AS atraso_medio_min
FROM vw_mobilidade_clima m
JOIN dim_bairro b USING (bairro_sk)
LEFT JOIN dim_condicao_clima c USING (condicao_sk)
GROUP BY b.nome, c.descricao;
```

Ligue `trip_id` a `dim_rota` para obter linha e sentido. Para usar `dim_horario`,
compare rota, sentido, partida (`dep_time`/`start_time`), vigência e dia de operação;
um JOIN apenas por `route_id` multiplica capturas por todas as partidas da grade.
`fact_viagem` não guarda bairro: para clima ao longo da viagem use suas capturas
em `fact_posicao_veiculo`, evitando atribuir um único bairro a todo o percurso.

## Limites e validação

Dados atuais também são estimativas de modelos; não são medições de estações
em cada bairro. Vários centroides podem cair na mesma célula meteorológica.
Séries passadas obtidas com `--past-days` continuam pertencendo ao endpoint de
previsão, não se tornam observações históricas de estação. Variáveis podem retornar
nulo conforme o modelo/região. Não há inferência de causalidade entre clima e atraso.

O README principal é a referência de modelagem disponível no repositório. Sem um
enunciado separado da disciplina, a implementação segue sua constelação de fatos,
dimensões conformadas, chaves e granularidades explícitas.

```bash
python -m unittest discover -s apps/weather/tests -v
# Para incluir o teste PostgreSQL, configure WEATHER_TEST_DATABASE_URL.
# Ele cria/remove apenas um schema temporário de teste no banco indicado.
# API Go (requer Go e dependências do go.mod):
cd apps/weather
go test ./...
```

Na API Go, `observedAt` separa validade de `collectedAt`; `rainVolume` recebe mm
e `rainProbability` fica nulo para novas coletas atuais. Registros legados mantêm
seus valores antigos e têm `observedAt` nulo; não os interprete como corrigidos.
As novas medidas são adicionadas pelo AutoMigrate existente. A coleta operacional
executa ao iniciar o servidor e a cada 15 minutos.

Fonte e definição de variáveis: [documentação oficial Open-Meteo](https://open-meteo.com/en/docs).
Observe também os termos e a atribuição exigidos pela fonte ao publicar os dados.
