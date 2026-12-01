"""
Feriados nacionais, estaduais (SP) e municipais (São Carlos) com cálculo de Páscoa.
Portado de antigo/apps-etl/utils/{easter_date,holiday_date}.py.
"""

from datetime import date, timedelta
from typing import NamedTuple


class InfoFeriado(NamedTuple):
    nome: str
    escopo: str  # 'nacional' | 'estadual' | 'municipal'
    tipo: str    # 'Feriado' | 'Ponto facultativo'


def _pascoa(year: int) -> date:
    """Algoritmo gregoriano anônimo para o domingo de Páscoa."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = (h + l - 7 * m + 114) % 31 + 1
    return date(year, month, day)


# (nome, tipo, escopo, regra, mes, dia, offset_pascoa, valid_from)
_REGRAS: list[tuple] = [
    # Nacionais fixos
    ("Confraternização Universal",           "Feriado",           "nacional",  "fixed",  1,  1, None, None),
    ("Tiradentes",                           "Feriado",           "nacional",  "fixed",  4, 21, None, None),
    ("Dia do Trabalho",                      "Feriado",           "nacional",  "fixed",  5,  1, None, None),
    ("Independência do Brasil",              "Feriado",           "nacional",  "fixed",  9,  7, None, None),
    ("Nossa Senhora Aparecida",              "Feriado",           "nacional",  "fixed", 10, 12, None, None),
    ("Finados",                              "Feriado",           "nacional",  "fixed", 11,  2, None, None),
    ("Proclamação da República",             "Feriado",           "nacional",  "fixed", 11, 15, None, None),
    ("Dia da Consciência Negra",             "Feriado",           "nacional",  "fixed", 11, 20, None, 2024),
    ("Natal",                                "Feriado",           "nacional",  "fixed", 12, 25, None, None),
    # Nacionais móveis (relativos à Páscoa)
    ("Sexta-feira Santa",                    "Feriado",           "nacional",  "easter", None, None, -2,  None),
    # Pontos facultativos móveis
    ("Carnaval (segunda-feira)",             "Ponto facultativo", "nacional",  "easter", None, None, -48, None),
    ("Carnaval (terça-feira)",               "Ponto facultativo", "nacional",  "easter", None, None, -47, None),
    ("Quarta-feira de Cinzas",               "Ponto facultativo", "nacional",  "easter", None, None, -46, None),
    ("Corpus Christi",                       "Ponto facultativo", "nacional",  "easter", None, None,  60, None),
    # Pontos facultativos fixos
    ("Véspera de Natal",                     "Ponto facultativo", "nacional",  "fixed", 12, 24, None, None),
    ("Véspera de Ano-Novo",                  "Ponto facultativo", "nacional",  "fixed", 12, 31, None, None),
    # Estadual (SP)
    ("Revolução Constitucionalista de 1932", "Feriado",           "estadual",  "fixed",  7,  9, None, None),
    # Municipal (São Carlos)
    ("Aniversário de São Carlos",            "Feriado",           "municipal", "fixed", 11,  4, None, None),
]

_PRECEDENCIA = {"nacional": 1, "estadual": 2, "municipal": 3}


def calcular_feriados(start_year: int, end_year: int) -> dict[date, InfoFeriado]:
    """Retorna {date: InfoFeriado} para o intervalo de anos (inclusive).
    Quando duas regras recaem sobre a mesma data, a de maior precedência vence.
    """
    candidatos: dict[date, tuple[InfoFeriado, int]] = {}

    for year in range(start_year, end_year + 1):
        pascoa = _pascoa(year)

        for nome, tipo, escopo, regra, mes, dia, offset, valid_from in _REGRAS:
            if valid_from and year < valid_from:
                continue

            d = (date(year, mes, dia) if regra == "fixed"
                 else pascoa + timedelta(days=offset))

            prec = _PRECEDENCIA.get(escopo, 99)
            info = InfoFeriado(nome, escopo, tipo)

            if d not in candidatos or prec < candidatos[d][1]:
                candidatos[d] = (info, prec)

    return {d: info for d, (info, _) in candidatos.items()}
