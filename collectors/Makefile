
include .env
export

DUCKDB := .tools/duckdb

.PHONY: up down logs explore peek-vehicles peek-weather

# ── Stack ───────────────────────────────────────────────────────────────────

up:
	docker compose up -d

down:
	docker compose down

logs:
	docker compose logs -f --tail=50

# ── DuckDB CLI (baixado automaticamente na primeira execução) ────────────────

$(DUCKDB):
	@mkdir -p .tools
	@echo "Baixando DuckDB CLI..."
	@curl -fsSL "https://github.com/duckdb/duckdb/releases/latest/download/duckdb-cli-linux-amd64.tar.gz" \
	    -o .tools/duckdb.tar.gz
	@tar -xzf .tools/duckdb.tar.gz -C .tools
	@chmod +x $@
	@rm .tools/duckdb.tar.gz
	@echo "DuckDB instalado em $@"

# Configuração S3 compartilhada
_S3   := -cmd "INSTALL httpfs; LOAD httpfs;"
_S3   += -cmd "SET s3_endpoint='localhost:$(S3_API_PORT)'; SET s3_use_ssl=false; SET s3_url_style='path';"
_S3   += -cmd "SET s3_access_key_id='$(S3_ROOT_USER)'; SET s3_secret_access_key='$(S3_ROOT_PASSWORD)'; SET s3_region='$(S3_REGION)';"

_VIEW_VEHICLES := -cmd "CREATE OR REPLACE VIEW vehicles AS SELECT * FROM read_parquet('s3://$(S3_BUCKET)/raw/vehicles/**/*.parquet', hive_partitioning=true);"
_VIEW_WEATHER  := -cmd "CREATE OR REPLACE VIEW weather  AS SELECT *, to_timestamp(valid_at) AS valid_ts FROM read_parquet('s3://$(S3_BUCKET)/raw/clima_horaria/**/*.parquet', hive_partitioning=true);"

explore: $(DUCKDB)        ## Abre REPL SQL com views prontas: vehicles, weather
	@echo "Views disponíveis: vehicles | weather"
	@$(DUCKDB) -no-agent $(_S3) $(_VIEW_VEHICLES) $(_VIEW_WEATHER)

peek-vehicles: $(DUCKDB)  ## Preview das últimas posições coletadas
	@$(DUCKDB) -no-agent $(_S3) $(_VIEW_VEHICLES) -c \
	  "SELECT collected_at, route_id, vehicleId, lat, lng, delay FROM vehicles ORDER BY collected_at DESC LIMIT 20;"

peek-weather: $(DUCKDB)   ## Preview das últimas leituras de clima
	@$(DUCKDB) -no-agent $(_S3) $(_VIEW_WEATHER) -c \
	  "SELECT valid_ts, regiao_sk, temperature_2m, rain, weather_code FROM weather ORDER BY valid_at DESC LIMIT 20;"
