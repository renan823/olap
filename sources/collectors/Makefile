
include .env
export

DUCKDB := .tools/duckdb

.PHONY: up down logs explore peek-vehicles peek-weather

# ── Stack ───────────────────────────────────────────────────────────────────

up:
	@mkdir -p data/raw/vehicles data/raw/clima_horaria
	@chmod -R 777 data/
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

_VIEW_VEHICLES := -cmd "CREATE OR REPLACE VIEW vehicles AS SELECT * FROM read_json('$(PWD)/data/raw/vehicles/**/*.jsonl', hive_partitioning=true);"
_VIEW_WEATHER  := -cmd "CREATE OR REPLACE VIEW weather  AS SELECT *, to_timestamp(valid_at) AS valid_ts FROM read_parquet('$(PWD)/data/raw/clima_horaria/**/*.parquet', hive_partitioning=true);"

explore: $(DUCKDB)        ## Abre REPL SQL com views prontas: vehicles, weather
	@echo "Views disponíveis: vehicles | weather"
	@$(DUCKDB) -no-agent $(_VIEW_VEHICLES) $(_VIEW_WEATHER)

peek-vehicles: $(DUCKDB)  ## Preview das últimas posições coletadas
	@$(DUCKDB) -no-agent $(_VIEW_VEHICLES) -c \
	  "SELECT collected_at, route_id, vehicleId, lat, lng, delay FROM vehicles ORDER BY collected_at DESC LIMIT 20;"

peek-weather: $(DUCKDB)   ## Preview das últimas leituras de clima
	@$(DUCKDB) -no-agent $(_VIEW_WEATHER) -c \
	  "SELECT valid_ts, regiao_sk, temperature_2m, rain, weather_code FROM weather ORDER BY valid_at DESC LIMIT 20;"
