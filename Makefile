etl:
	uv run etl/build.py

notebook:
	uv run marimo edit tools/notebook.py

dashboard:
	uv run marimo run tools/dashboard.py

# Copia Parquet de collectors/data/ e dumpa o warehouse PostgreSQL para backup/
backup:
	@set -a && . ./.env && set +a && \
	mkdir -p backup/parquet && \
	echo "→ Copiando Parquet de collectors/data/..." && \
	rsync -a --info=progress2 collectors/data/raw/ backup/parquet/ && \
	echo "→ Exportando warehouse PostgreSQL..." && \
	docker exec warehouse-db pg_dump \
		-U $${WAREHOUSE_DB_USER:-warehouse} \
		$${WAREHOUSE_DB:-warehousedb} > backup/warehouse_$$(date +%Y%m%d_%H%M%S).sql && \
	echo "✓ Backup em backup/"
