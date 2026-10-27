import datetime as dt
import os
from pathlib import Path

import duckdb
from dims import (
    DimDateProcessor,
    DimDelayTypeProcessor,
    DimHeadingProcessor,
    DimStopProcessor,
    DimTimeProcessor,
    DimVehicleProcessor,
)
from facts import FactBusPositionProcessor
from utils import EasterDateProcessor, HolidayDateProcessor

BASE = Path(__file__).parent.parent
PARQUET_GLOB = str(BASE / "bus" / "data" / "2*.parquet")
NEIGHBORHOODS_PKT = str(BASE / "adresses" / "data" / "neighborhoods_clean.parquet")
STOPS_PKT = str(BASE / "bus" / "data" / "stops.parquet")
ROUTE_STOPS_PKT = str(BASE / "bus" / "data" / "route_stops.parquet")
ROUTES_PKT = str(BASE / "bus" / "data" / "routes.parquet")
SCHEDULES_PKT = str(BASE / "bus" / "data" / "schedules.parquet")
SHAPES_PKT = str(BASE / "bus" / "data" / "shapes.parquet")
WEATHER_DIR = str(BASE / "weather" / "data")


def main():
    conn = duckdb.connect(":memory:")

    # Range de anos para calcular
    start = dt.date.today().year
    end = start + 1

    try:
        os.mkdir("results")
    except:
        print("Diretorio já existe...")

    # Setup de feriados
    EasterDateProcessor(conn).execute(start, end)
    HolidayDateProcessor(conn).execute()

    # Data
    DimDateProcessor(conn).execute(start, end)
    conn.execute("COPY dim_date TO 'results/dim_date.parquet' (FORMAT parquet);")

    # Hora
    DimTimeProcessor(conn).execute([])
    conn.execute("COPY dim_time TO 'results/dim_time.parquet' (FORMAT parquet);")

    # Valor default de atrasos
    DimDelayTypeProcessor(conn).execute()
    conn.execute(
        "COPY dim_delay_type TO 'results/dim_delay_type.parquet' (FORMAT parquet);"
    )

    # Valor default do heading do onibus
    DimHeadingProcessor(conn).execute()
    conn.execute("COPY dim_heading TO 'results/dim_heading.parquet' (FORMAT parquet);")

    # Veiculo
    DimVehicleProcessor(conn).execute(PARQUET_GLOB)
    conn.execute("COPY dim_vehicle TO 'results/dim_vehicle.parquet' (FORMAT parquet);")

    # Paradas
    DimStopProcessor(conn).execute(STOPS_PKT)
    conn.execute("COPY dim_stop TO 'results/dim_stop.parquet' (FORMAT parquet);")

    # Fato posição veiculo
    FactBusPositionProcessor(conn).execute(PARQUET_GLOB)
    conn.execute(
        "COPY fact_bus_position TO 'results/fact_bus_position.parquet' (FORMAT parquet);"
    )

    conn.close()


if __name__ == "__main__":
    main()
