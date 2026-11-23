etl:
	uv run etl/build.py

notebook:
	uv run marimo edit tools/notebook.py

# Exporta dados do s3mock (Parquet) e do warehouse (PostgreSQL) para backup/
backup:
	@set -a && . ./.env && set +a && \
	mkdir -p backup && \
	echo "→ Sincronizando Parquet do S3..." && \
	docker run --rm \
		--network collectors_datalake-net \
		-v $(PWD)/backup:/backup \
		-e AWS_ACCESS_KEY_ID=$${S3_ROOT_USER:-dev} \
		-e AWS_SECRET_ACCESS_KEY=$${S3_ROOT_PASSWORD:-dev} \
		amazon/aws-cli:2.33.25 \
		s3 sync s3://$${S3_BUCKET:-olap}/ /backup/parquet/ \
		--endpoint-url $${S3_ENDPOINT_INTERNAL:-http://s3-storage:9090} && \
	echo "→ Exportando warehouse PostgreSQL..." && \
	docker exec warehouse-db pg_dump \
		-U $${WAREHOUSE_DB_USER:-warehouse} \
		$${WAREHOUSE_DB:-warehousedb} > backup/warehouse_$$(date +%Y%m%d_%H%M%S).sql && \
	echo "✓ Backup em backup/"