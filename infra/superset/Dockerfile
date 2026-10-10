ARG SUPERSET_TAG=4.1.2
FROM apache/superset:${SUPERSET_TAG}

USER root
# Driver do Postgres. Funciona tanto em imagens com venv (/app/.venv + uv)
# quanto nas que usam o Python do sistema (pip).
RUN set -e; \
    if [ -x /app/.venv/bin/python ]; then PY=/app/.venv/bin/python; else PY="$(command -v python)"; fi; \
    if command -v uv >/dev/null 2>&1; then \
        uv pip install --python "$PY" psycopg2-binary; \
    else \
        "$PY" -m pip install --no-cache-dir psycopg2-binary; \
    fi
USER superset