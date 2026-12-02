PYTHON ?= .venv/bin/python

.PHONY: etl dashboard bus-collect routes-map backup psql web

etl:
	$(PYTHON) -m etl.build

dashboard:
	$(MAKE) web

web:
	$(PYTHON) -m streamlit run web/main.py

bus-collect:
	$(PYTHON) sources/bus_routes/collect.py

routes-map:
	$(PYTHON) sources/bus_routes/routes_map.py

