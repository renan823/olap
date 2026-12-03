"""Consultas da Consulta 6 (drill-across Pontualidade × Clima).

Pergunta: o atraso médio por bairro e hora é maior nas horas com chuva do que
nas horas sem chuva?

O clima é coletado por macrorregião e janela de 15 minutos. Cada captura de
posição herda a leitura climática da macrorregião do seu setor censitário, no
mesmo dia e bucket de 15 minutos. O "bairro" é representado pelo distrito ou
pelo setor censitário, conforme o nível geográfico escolhido.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import pandas as pd

from services.duckdb import run_query
from services.queries.cube import Consulta, exec_consulta

EXPR_BAIRRO: dict[str, str] = {
    "Distrito": "COALESCE(s.nome_distrito, 'Sem distrito')",
    "Setor censitário": "COALESCE(s.nome_setor, s.cd_setor, 'Sem setor')",
}

# "Com chuva" quando rain ou precipitation for positiva.
EXPR_CHUVA = (
    "GREATEST(COALESCE(c.chuva_mm, 0), COALESCE(c.precipitacao_mm, 0)) > 0"
)


@dataclass(frozen=True)
class FiltroClima:
    inicio: date
    fim: date
    regioes: tuple[str, ...] = ()
    nivel: str = "Distrito"


def _fonte_clima() -> str:
    df = run_query(
        "SELECT COUNT(*) AS total FROM information_schema.tables "
        "WHERE table_name = 'vw_clima_hora'"
    )
    return "vw_clima_hora" if int(df["total"].iloc[0]) > 0 else "fato_clima_horario"


def _base(filtro: FiltroClima, bairro_filtro: str | None = None) -> tuple[str, list]:
    bairro = EXPR_BAIRRO[filtro.nivel]
    condicoes = [
        "d.data_completa BETWEEN ? AND ?",
        "f.atraso_seg IS NOT NULL",
        "s.regiao_sk IS NOT NULL",
    ]
    params: list = [filtro.inicio, filtro.fim]

    if filtro.regioes:
        condicoes.append(
            f"r.nome_regiao IN ({', '.join('?' * len(filtro.regioes))})"
        )
        params.extend(filtro.regioes)
    if bairro_filtro is not None:
        condicoes.append(f"{bairro} = ?")
        params.append(bairro_filtro)

    sql = f"""
        WITH base AS (
            SELECT
                {bairro} AS bairro,
                s.cd_setor,
                COALESCE(s.nome_setor, s.cd_setor) AS nome_setor,
                r.nome_regiao AS regiao,
                h.hora,
                f.atraso_seg,
                GREATEST(
                    COALESCE(c.chuva_mm, 0),
                    COALESCE(c.precipitacao_mm, 0)
                ) AS chuva_mm,
                CASE WHEN {EXPR_CHUVA}
                     THEN 'Com chuva' ELSE 'Sem chuva' END AS condicao
            FROM fato_posicao_veiculo f
            JOIN dim_dia_mes_ano d USING (dia_sk)
            JOIN dim_hora_minuto h USING (hora_sk)
            JOIN dim_setor_censitario s ON s.setor_sk = f.setor_sk
            LEFT JOIN dim_regiao_cidade r ON r.regiao_sk = s.regiao_sk
            JOIN {_fonte_clima()} c
              ON c.dia_sk      = f.dia_sk
             AND c.intervalo_sk = h.intervalo_sk
             AND c.regiao_sk   = s.regiao_sk
            WHERE {' AND '.join(condicoes)}
        )
    """
    return sql, params


def periodo_disponivel() -> tuple[date, date]:
    df = run_query(
        """
        SELECT MIN(d.data_completa) AS inicio, MAX(d.data_completa) AS fim
        FROM fato_posicao_veiculo f
        JOIN dim_dia_mes_ano d USING (dia_sk)
        """
    )
    return (
        pd.Timestamp(df["inicio"].iloc[0]).date(),
        pd.Timestamp(df["fim"].iloc[0]).date(),
    )


def regioes_disponiveis() -> list[str]:
    df = run_query("SELECT nome_regiao FROM dim_regiao_cidade ORDER BY regiao_sk")
    return [str(v) for v in df["nome_regiao"].tolist()]


def resumo_clima(filtro: FiltroClima) -> Consulta:
    base, params = _base(filtro)
    sql = (
        base
        + """
        SELECT
            COUNT(*) AS capturas,
            COUNT(DISTINCT bairro) AS bairros,
            COUNT(*) FILTER (WHERE condicao = 'Com chuva') AS capturas_com_chuva,
            COUNT(*) FILTER (WHERE condicao = 'Sem chuva') AS capturas_sem_chuva,
            COUNT(DISTINCT hora) FILTER (WHERE condicao = 'Com chuva') AS horas_com_chuva,
            AVG(atraso_seg) FILTER (WHERE condicao = 'Com chuva') / 60.0 AS atraso_com,
            AVG(atraso_seg) FILTER (WHERE condicao = 'Sem chuva') / 60.0 AS atraso_sem
        FROM base
        """
    )
    return exec_consulta(sql, params)


def por_bairro(filtro: FiltroClima, minimo: int = 30) -> Consulta:
    base, params = _base(filtro)
    sql = (
        base
        + """
        , agregado AS (
            SELECT
                bairro,
                COUNT(*) AS capturas,
                COUNT(*) FILTER (WHERE condicao = 'Com chuva') AS capturas_com,
                COUNT(*) FILTER (WHERE condicao = 'Sem chuva') AS capturas_sem,
                AVG(atraso_seg) FILTER (WHERE condicao = 'Com chuva') / 60.0 AS atraso_com,
                AVG(atraso_seg) FILTER (WHERE condicao = 'Sem chuva') / 60.0 AS atraso_sem
            FROM base
            GROUP BY 1
        )
        SELECT
            *,
            atraso_com - atraso_sem AS sca_min,
            100.0 * (atraso_com / NULLIF(atraso_sem, 0) - 1) AS sca_pct
        FROM agregado
        WHERE capturas_com >= ? AND capturas_sem >= ?
          AND atraso_com IS NOT NULL AND atraso_sem IS NOT NULL
        ORDER BY sca_min DESC
        """
    )
    return exec_consulta(sql, params + [minimo, minimo])


def sensibilidade_por_setor(filtro: FiltroClima, minimo: int = 30) -> Consulta:
    """SCA por setor censitário, para o mapa de calor geográfico."""
    base, params = _base(filtro)
    sql = (
        base
        + """
        , agregado AS (
            SELECT
                cd_setor,
                nome_setor,
                regiao,
                COUNT(*) AS capturas,
                COUNT(*) FILTER (WHERE condicao = 'Com chuva') AS capturas_com,
                COUNT(*) FILTER (WHERE condicao = 'Sem chuva') AS capturas_sem,
                AVG(atraso_seg) FILTER (WHERE condicao = 'Com chuva') / 60.0 AS atraso_com,
                AVG(atraso_seg) FILTER (WHERE condicao = 'Sem chuva') / 60.0 AS atraso_sem
            FROM base
            WHERE cd_setor IS NOT NULL
            GROUP BY 1, 2, 3
        )
        SELECT
            *,
            atraso_com - atraso_sem AS sca_min,
            100.0 * (atraso_com / NULLIF(atraso_sem, 0) - 1) AS sca_pct
        FROM agregado
        WHERE capturas_com >= ? AND capturas_sem >= ?
          AND atraso_com IS NOT NULL AND atraso_sem IS NOT NULL
        ORDER BY sca_min DESC
        """
    )
    return exec_consulta(sql, params + [minimo, minimo])


def por_hora(filtro: FiltroClima, bairro: str | None = None) -> Consulta:
    base, params = _base(filtro, bairro)
    sql = (
        base
        + """
        , agregado AS (
            SELECT
                hora,
                COUNT(*) AS capturas,
                COUNT(*) FILTER (WHERE condicao = 'Com chuva') AS capturas_com,
                COUNT(*) FILTER (WHERE condicao = 'Sem chuva') AS capturas_sem,
                AVG(atraso_seg) FILTER (WHERE condicao = 'Com chuva') / 60.0 AS atraso_com,
                AVG(atraso_seg) FILTER (WHERE condicao = 'Sem chuva') / 60.0 AS atraso_sem
            FROM base
            GROUP BY 1
        )
        SELECT
            *,
            atraso_com - atraso_sem AS sca_min,
            100.0 * (atraso_com / NULLIF(atraso_sem, 0) - 1) AS sca_pct
        FROM agregado
        WHERE atraso_com IS NOT NULL AND atraso_sem IS NOT NULL
        ORDER BY hora
        """
    )
    return exec_consulta(sql, params)


def por_bairro_hora(filtro: FiltroClima, minimo_celula: int = 5) -> Consulta:
    base, params = _base(filtro)
    sql = (
        base
        + """
        , agregado AS (
            SELECT
                bairro,
                hora,
                COUNT(*) AS capturas,
                COUNT(*) FILTER (WHERE condicao = 'Com chuva') AS capturas_com,
                COUNT(*) FILTER (WHERE condicao = 'Sem chuva') AS capturas_sem,
                AVG(atraso_seg) FILTER (WHERE condicao = 'Com chuva') / 60.0 AS atraso_com,
                AVG(atraso_seg) FILTER (WHERE condicao = 'Sem chuva') / 60.0 AS atraso_sem
            FROM base
            GROUP BY 1, 2
        )
        SELECT
            *,
            atraso_com - atraso_sem AS sca_min
        FROM agregado
        WHERE capturas_com >= ? AND capturas_sem >= ?
          AND atraso_com IS NOT NULL AND atraso_sem IS NOT NULL
        ORDER BY bairro, hora
        """
    )
    return exec_consulta(sql, params + [minimo_celula, minimo_celula])


def por_intensidade(filtro: FiltroClima) -> Consulta:
    base, params = _base(filtro)
    sql = (
        base
        + """
        SELECT
            CASE
                WHEN chuva_mm <= 0    THEN '1. Sem chuva'
                WHEN chuva_mm <= 0.5  THEN '2. Leve (até 0,5 mm)'
                WHEN chuva_mm <= 2.5  THEN '3. Moderada (0,5–2,5 mm)'
                ELSE                       '4. Forte (> 2,5 mm)'
            END AS faixa_chuva,
            COUNT(*) AS capturas,
            AVG(chuva_mm) AS chuva_media_mm,
            AVG(atraso_seg) / 60.0 AS atraso_medio_min
        FROM base
        GROUP BY 1
        ORDER BY 1
        """
    )
    return exec_consulta(sql, params)
