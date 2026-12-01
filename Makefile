PYTHON ?= .venv/bin/python

.PHONY: etl dashboard bus-collect routes-map backup psql

etl:
	$(PYTHON) -m etl.build

dashboard:
	$(PYTHON) -m marimo run tools/dashboard.py

bus-collect:
	$(PYTHON) sources/bus_routes/collect.py

routes-map:
	$(PYTHON) sources/bus_routes/routes_map.py

psql:
	@set -a && . ./.env && set +a && \
	docker exec -it warehouse-db psql -U $${WAREHOUSE_DB_USER:-warehouse} $${WAREHOUSE_DB:-warehousedb}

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
