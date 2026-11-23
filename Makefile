etl:
	uv run etl/build.py

notebook:
	uv run marimo edit tools/notebook.py

dashboard:
	uv run marimo run tools/dashboard.py
