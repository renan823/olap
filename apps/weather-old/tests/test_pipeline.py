from datetime import datetime, timedelta, timezone
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import pandas as pd
import pyarrow.parquet as pq
import requests

WEATHER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WEATHER))
from collect import normalize, read_neighborhoods, write_snapshot, collect
from schema import VARIABLES, fact_schema

spec = importlib.util.spec_from_file_location("weather_etl", WEATHER.parent / "warehouse/weather.py")
etl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(etl)

NEIGHBORHOOD = {"bairro_sk": 7, "osm_id": 123456, "latitude": -22.01, "longitude": -47.89}
COLLECTED = datetime(2026, 10, 10, 3, 2, tzinfo=timezone.utc)


def fixture():
    timestamp = int(datetime(2026, 10, 10, 2, 45, tzinfo=timezone.utc).timestamp())
    payload = {"latitude": -22.0, "longitude": -47.9, "elevation": 850,
               "utc_offset_seconds": -10800, "generationtime_ms": 1.2}
    for kind, fields in VARIABLES.items():
        payload[kind + "_units"] = {"time": "unixtime", **fields}
        values = {name: None for name in fields}
        values["weather_code"] = 61
        if kind != "daily":
            values.update({"is_day": 0, "rain": 2.5, "temperature_2m": 0.0})
        if kind == "current":
            payload[kind] = {"time": timestamp, "interval": 900, **values}
        else:
            payload[kind] = {"time": [timestamp], **{name: [v] for name, v in values.items()}}
    return payload


class PipelineTests(unittest.TestCase):
    def test_units_nulls_and_local_day(self):
        row = normalize(fixture(), NEIGHBORHOOD, COLLECTED)["current"][0]
        self.assertEqual(row["tempo_sk"], 202610092345)
        self.assertEqual(row["rain"], 2.5)
        self.assertEqual(row["temperature_2m"], 0)
        self.assertIsNone(row["relative_humidity_2m"])
        self.assertFalse(row["is_day"])
        self.assertEqual(row["condicao_sk"], 62)
        self.assertNotEqual(row["valid_at"], row["collected_at"])
        self.assertNotIn("precipitation_probability", row)

    def test_identity_current_and_forecast_revisions(self):
        a = normalize(fixture(), NEIGHBORHOOD, COLLECTED)
        b = normalize(fixture(), NEIGHBORHOOD, COLLECTED + timedelta(minutes=1))
        self.assertEqual(a["current"][0]["clima_id"], b["current"][0]["clima_id"])
        self.assertNotEqual(a["hourly"][0]["clima_id"], b["hourly"][0]["clima_id"])
        self.assertEqual(a, normalize(fixture(), NEIGHBORHOOD, COLLECTED))

    def test_bad_payloads_are_rejected(self):
        cases = []
        data = fixture(); del data["current"]; cases.append(data)
        data = fixture(); data["hourly"]["rain"] = []; cases.append(data)
        data = fixture(); data["current_units"]["rain"] = "%"; cases.append(data)
        data = fixture(); data["current"]["relative_humidity_2m"] = 150; cases.append(data)
        data = fixture(); data["current"]["is_day"] = 5; cases.append(data)
        data = fixture(); data["current"]["weather_code"] = 1000; cases.append(data)
        data = fixture(); data["current"]["time"] = "2026-10-10"; cases.append(data)
        data = fixture(); data["error"] = True; cases.append(data)
        for data in cases:
            with self.subTest(data=data), self.assertRaises(ValueError):
                normalize(data, NEIGHBORHOOD, COLLECTED)

    def test_parquet_roundtrip_dedup_and_bairro_remap(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            write_snapshot(output, fixture(), NEIGHBORHOOD, COLLECTED)
            revised = fixture()
            revised["current"]["rain"] = 3.0
            write_snapshot(output, revised, NEIGHBORHOOD, COLLECTED + timedelta(minutes=1))
            for kind in VARIABLES:
                table = pq.read_table(next((output / kind).glob("*.parquet")))
                self.assertTrue(table.schema.equals(fact_schema(kind), check_metadata=True))
            neighborhoods = pd.DataFrame([{**NEIGHBORHOOD, "bairro_sk": 99}])
            frames = etl.load_frames(output, neighborhoods)
            self.assertEqual(len(frames["current"]), 1)
            self.assertEqual(len(frames["hourly"]), 2)
            self.assertEqual(frames["current"].iloc[0].rain, 3)
            self.assertEqual(frames["current"].iloc[0].bairro_sk, 99)
            self.assertEqual(len(list((output / "raw").glob("*.json"))), 2)
            with self.assertRaises(ValueError):
                etl.load_frames(output, pd.DataFrame([{**NEIGHBORHOOD, "osm_id": 999}]))

    def test_missing_weather_still_has_typed_empty_tables(self):
        with tempfile.TemporaryDirectory() as tmp:
            frames = etl.load_frames(Path(tmp), pd.DataFrame([NEIGHBORHOOD]))
            self.assertTrue(all(frame.empty for frame in frames.values()))
            self.assertIn("temperature_2m", frames["current"])

    def test_invalid_response_does_not_publish(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                write_snapshot(Path(tmp), {}, NEIGHBORHOOD, COLLECTED)
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_partial_failure_keeps_success_and_reports_failure(self):
        class Response:
            def raise_for_status(self): pass
            def json(self): return fixture()
        with tempfile.TemporaryDirectory() as tmp, patch("collect.api_session") as session, patch("collect.time.sleep"):
            session.return_value.__enter__.return_value.get.side_effect = [
                requests.HTTPError("429"), Response()]
            with self.assertLogs("collect", level="ERROR"):
                failures = collect([NEIGHBORHOOD, {**NEIGHBORHOOD, "osm_id": 456}], Path(tmp))
            self.assertEqual(failures, 1)
            self.assertEqual(len(list(Path(tmp, "current").glob("*.parquet"))), 1)

    def test_neighborhood_selection_and_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "neighborhoods.parquet")
            pd.DataFrame([NEIGHBORHOOD]).to_parquet(path)
            self.assertEqual(read_neighborhoods(path, [7])[0]["osm_id"], 123456)
            with self.assertRaises(ValueError): read_neighborhoods(path, [8])
            pd.DataFrame([NEIGHBORHOOD, NEIGHBORHOOD]).to_parquet(path)
            with self.assertRaises(ValueError): read_neighborhoods(path)


if __name__ == "__main__":
    unittest.main()
