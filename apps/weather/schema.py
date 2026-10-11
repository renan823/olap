"""Contrato Parquet compartilhado pela coleta e pelo warehouse."""
import hashlib
import json

import pyarrow as pa

TIMEZONE = "America/Sao_Paulo"
API_URL = "https://api.open-meteo.com/v1/forecast"
SOURCE_SK = 1

# Nome original da API -> unidade solicitada. Cada variável vira uma coluna.
CURRENT = {
    "temperature_2m": "°C", "relative_humidity_2m": "%",
    "apparent_temperature": "°C", "is_day": "",
    "precipitation": "mm", "rain": "mm", "showers": "mm",
    "snowfall": "cm", "weather_code": "wmo code", "cloud_cover": "%",
    "pressure_msl": "hPa", "surface_pressure": "hPa",
    "wind_speed_10m": "km/h", "wind_direction_10m": "°",
    "wind_gusts_10m": "km/h",
}
HOURLY = {
    **CURRENT, "dew_point_2m": "°C", "precipitation_probability": "%",
    "cloud_cover_low": "%", "cloud_cover_mid": "%", "cloud_cover_high": "%",
    "visibility": "m", "evapotranspiration": "mm",
    "et0_fao_evapotranspiration": "mm", "vapour_pressure_deficit": "kPa",
    "snow_depth": "m", "wind_speed_80m": "km/h", "wind_speed_120m": "km/h",
    "wind_speed_180m": "km/h", "wind_direction_80m": "°",
    "wind_direction_120m": "°", "wind_direction_180m": "°",
    "temperature_80m": "°C", "temperature_120m": "°C", "temperature_180m": "°C",
    "soil_temperature_0cm": "°C", "soil_temperature_6cm": "°C",
    "soil_temperature_18cm": "°C", "soil_temperature_54cm": "°C",
    "soil_moisture_0_to_1cm": "m³/m³", "soil_moisture_1_to_3cm": "m³/m³",
    "soil_moisture_3_to_9cm": "m³/m³", "soil_moisture_9_to_27cm": "m³/m³",
    "soil_moisture_27_to_81cm": "m³/m³", "uv_index": "",
    "uv_index_clear_sky": "", "sunshine_duration": "s",
    "wet_bulb_temperature_2m": "°C", "cape": "J/kg",
    "freezing_level_height": "m", "shortwave_radiation": "W/m²",
    "direct_radiation": "W/m²", "diffuse_radiation": "W/m²",
    "direct_normal_irradiance": "W/m²", "terrestrial_radiation": "W/m²",
}
DAILY = {
    "weather_code": "wmo code", "temperature_2m_max": "°C",
    "temperature_2m_min": "°C", "temperature_2m_mean": "°C",
    "apparent_temperature_max": "°C", "apparent_temperature_min": "°C",
    "apparent_temperature_mean": "°C", "sunrise": "unixtime", "sunset": "unixtime",
    "daylight_duration": "s", "sunshine_duration": "s", "uv_index_max": "",
    "uv_index_clear_sky_max": "", "precipitation_sum": "mm", "rain_sum": "mm",
    "showers_sum": "mm", "snowfall_sum": "cm", "precipitation_hours": "h",
    "precipitation_probability_max": "%", "wind_speed_10m_max": "km/h",
    "wind_gusts_10m_max": "km/h", "wind_direction_10m_dominant": "°",
    "shortwave_radiation_sum": "MJ/m²", "et0_fao_evapotranspiration": "mm",
}
VARIABLES = {"current": CURRENT, "hourly": HOURLY, "daily": DAILY}
TABLES = {"current": "fact_clima_atual", "hourly": "fact_clima_horario",
          "daily": "fact_clima_diario"}
WMO = {
    0: "Céu limpo", 1: "Predominantemente limpo", 2: "Parcialmente nublado",
    3: "Encoberto", 45: "Nevoeiro", 48: "Nevoeiro com gelo",
    51: "Garoa leve", 53: "Garoa moderada", 55: "Garoa intensa",
    56: "Garoa congelante leve", 57: "Garoa congelante intensa",
    61: "Chuva leve", 63: "Chuva moderada", 65: "Chuva forte",
    66: "Chuva congelante leve", 67: "Chuva congelante forte",
    71: "Neve leve", 73: "Neve moderada", 75: "Neve forte", 77: "Grãos de neve",
    80: "Pancadas leves", 81: "Pancadas moderadas", 82: "Pancadas violentas",
    85: "Pancadas de neve leves", 86: "Pancadas de neve fortes",
    95: "Tempestade", 96: "Tempestade com granizo leve",
    99: "Tempestade com granizo forte",
}


def stable_id(*parts):
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False, separators=(",", ":"),
                                    default=str).encode()).hexdigest()


def fact_schema(kind):
    fields = [
        pa.field("clima_id", pa.string(), nullable=False),
        pa.field("bairro_sk", pa.int64(), nullable=False),
        pa.field("osm_id", pa.int64(), nullable=False),
        pa.field("tempo_sk", pa.int64(), nullable=False),
        pa.field("condicao_sk", pa.int64(), nullable=False),
        pa.field("fonte_sk", pa.int64(), nullable=False),
        pa.field("valid_at", pa.timestamp("us", tz="UTC"), nullable=False),
        pa.field("collected_at", pa.timestamp("us", tz="UTC"), nullable=False),
        pa.field("interval_seconds", pa.int64(), nullable=False),
        pa.field("requested_latitude", pa.float64(), nullable=False),
        pa.field("requested_longitude", pa.float64(), nullable=False),
        pa.field("grid_latitude", pa.float64()), pa.field("grid_longitude", pa.float64()),
        pa.field("elevation_m", pa.float64()),
        pa.field("utc_offset_seconds", pa.int64()),
        pa.field("generationtime_ms", pa.float64()),
    ]
    for name, unit in VARIABLES[kind].items():
        if name == "weather_code":
            continue
        dtype = (pa.bool_() if name == "is_day" else
                 pa.timestamp("us", tz="UTC") if name in ("sunrise", "sunset")
                 else pa.float64())
        fields.append(pa.field(name, dtype, metadata={"unit": unit}))
    return pa.schema(fields, metadata={"schema_version": "1", "source": API_URL,
                                      "kind": kind, "timezone": TIMEZONE})
