"""Períodos letivos da USP (São Carlos) — calendários 2026 e 2027."""

from datetime import date, timedelta


_SEMESTRES: list[tuple[str, date, date]] = [
    ("1S/2026", date(2026, 2, 23), date(2026, 7, 31)),
    ("2S/2026", date(2026, 8,  3), date(2026, 12, 12)),
    ("1S/2027", date(2027, 3,  1), date(2027, 7,  7)),
    ("2S/2027", date(2027, 8,  2), date(2027, 12, 13)),
]


def calcular_periodos_letivos(start_year: int, end_year: int) -> set[date]:
    """Retorna o conjunto de datas dentro de algum semestre letivo da USP."""
    resultado: set[date] = set()
    for _, inicio, fim in _SEMESTRES:
        if fim.year < start_year or inicio.year > end_year:
            continue
        d = max(inicio, date(start_year, 1, 1))
        fim_clamp = min(fim, date(end_year, 12, 31))
        while d <= fim_clamp:
            resultado.add(d)
            d += timedelta(days=1)
    return resultado
