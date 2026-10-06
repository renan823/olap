import os
from sqlalchemy import create_engine


def decode_polyline(encoded: str) -> list[tuple[float, float]]:
    coords = []
    index = lat = lng = 0
    while index < len(encoded):
        for is_lng in (False, True):
            result = shift = 0
            while True:
                b = ord(encoded[index]) - 63
                index += 1
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            delta = ~(result >> 1) if result & 1 else result >> 1
            if is_lng:
                lng += delta
            else:
                lat += delta
        coords.append((lat / 1e5, lng / 1e5))
    return coords


def make_engine():
    url = os.environ.get(
        "DATABASE_URL",
        "postgresql+psycopg2://biel@/olap?host=/var/run/postgresql",
    )
    return create_engine(
        url.replace("postgresql://", "postgresql+psycopg2://", 1)
           .replace("postgres://", "postgresql+psycopg2://", 1)
    )
