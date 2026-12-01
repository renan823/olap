.PHONY: etl web

etl:
	uv run etl/build.py

dashboard:
	uv run marimo run tools/dashboard.py

web:
	uv run streamlit run web/main.py

bus-collect:
	uv run sources/bus_routes/collect.py

routes-map:
	uv run sources/bus_routes/routes_map.py

# Copia Parquet de sources/data/ e dumpa o warehouse PostgreSQL para backup/
backup:
	@set -a && . ./.env && set +a && \
	mkdir -p backup/parquet && \
	echo "→ Copiando Parquet de sources/data/..." && \
	rsync -a --info=progress2 sources/data/raw/ backup/parquet/ && \
	echo "→ Exportando warehouse PostgreSQL..." && \
	docker exec warehouse-db pg_dump \
		-U $${WAREHOUSE_DB_USER:-warehouse} \
		$${WAREHOUSE_DB:-warehousedb} > backup/warehouse_$$(date +%Y%m%d_%H%M%S).sql && \
	echo "✓ Backup em backup/"
