"""Integração opcional; usa schema temporário no PostgreSQL indicado."""
from contextlib import redirect_stdout
import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "warehouse"))
import build
from test_pipeline import fixture, COLLECTED, write_snapshot


@unittest.skipUnless(os.environ.get("WEATHER_TEST_DATABASE_URL"), "PostgreSQL de teste não configurado")
class WarehouseTests(unittest.TestCase):
    def test_rebuild_foreign_keys_and_interval_join(self):
        url = os.environ["WEATHER_TEST_DATABASE_URL"]
        schema = "test_clima_" + uuid4().hex
        admin = create_engine(url)
        with admin.begin() as con:
            con.execute(text(f"CREATE SCHEMA {schema}"))
        scoped = make_url(url).update_query_dict({"options": f"-csearch_path={schema}"})
        engine = create_engine(scoped)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                neighborhood = pd.read_parquet(build.NEIGHBORHOODS_PKT).iloc[0].to_dict()
                write_snapshot(root / "weather", fixture(), neighborhood, COLLECTED)
                source = next(Path(build.BASE, "bus/data").glob("2*.parquet"))
                position = pd.read_parquet(source).iloc[:1].copy()
                position["lat"] = float(neighborhood["latitude"])
                position["lng"] = float(neighborhood["longitude"])
                for stamp in ("20261009_233000", "20261009_234000", "20261009_234600"):
                    position.to_parquet(root / (stamp + ".parquet"), index=False)
                with patch.object(build, "PARQUET_GLOB", str(root / "2*.parquet")), \
                     patch.object(build, "WEATHER_DIR", root / "weather"), \
                     patch.dict(os.environ, {"DATABASE_URL": scoped.render_as_string(hide_password=False)}), \
                     redirect_stdout(io.StringIO()):
                    build.build()
                    build.build()  # FK e view não devem impedir reconstrução.
                with engine.begin() as con:
                    count, matched = con.execute(text(
                        "SELECT count(*), count(clima_id) FROM vw_mobilidade_clima")).one()
                    self.assertEqual(count, 3)
                    self.assertEqual(matched, 1)
                    hourly_count, hourly_matched = con.execute(text(
                        "SELECT count(*), count(clima_id) FROM vw_mobilidade_clima_horario")).one()
                    self.assertEqual(hourly_count, 3)
                    self.assertEqual(hourly_matched, 2)
                    self.assertEqual(con.execute(text("SELECT COUNT(*) FROM fact_clima_atual")).scalar(), 1)
                    foreign_keys = con.execute(text("""SELECT COUNT(*) FROM information_schema.table_constraints
                        WHERE table_schema=:schema AND constraint_type='FOREIGN KEY'
                        AND table_name LIKE 'fact_clima_%'"""), {"schema": schema}).scalar()
                    self.assertEqual(foreign_keys, 12)
                # A ausência de clima também precisa funcionar após reconstrução.
                with patch.object(build, "PARQUET_GLOB", str(root / "2*.parquet")), \
                     patch.object(build, "WEATHER_DIR", root / "empty"), \
                     patch.dict(os.environ, {"DATABASE_URL": scoped.render_as_string(hide_password=False)}), \
                     redirect_stdout(io.StringIO()):
                    build.build()
                with engine.begin() as con:
                    self.assertEqual(con.execute(text("SELECT COUNT(*) FROM vw_mobilidade_clima")).scalar(), 3)
                    self.assertEqual(con.execute(text("SELECT COUNT(*) FROM fact_clima_atual")).scalar(), 0)
        finally:
            engine.dispose()
            with admin.begin() as con:
                con.execute(text(f"DROP SCHEMA {schema} CASCADE"))
            admin.dispose()
