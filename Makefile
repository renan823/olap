PYTHON ?= .venv/bin/python

.PHONY: etl dashboard bus-collect routes-map backup psql web

etl:
	$(PYTHON) -m etl.build

dashboard:
	$(PYTHON) -m marimo run tools/dashboard.py

web:
	uv run streamlit run web/main.py

bus-collect:
	$(PYTHON) sources/bus_routes/collect.py

routes-map:
	$(PYTHON) sources/bus_routes/routes_map.py

psql:
	@set -a && . ./.env && set +a && \
	docker exec -it warehouse-db psql -U $${WAREHOUSE_DB_USER:-warehouse} $${WAREHOUSE_DB:-warehousedb}
