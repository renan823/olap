"""Aba "Animação" — frota ao longo do dia."""
from __future__ import annotations


def _txt(valor) -> str:
    return str(valor).replace("'", "''")


def trips_jsonl(caminho_jsonl: str) -> str:
    """Pares route_id/trip_id lidos do JSONL bruto do coletor do dia.

    ``caminho_jsonl`` = ``.../vehicles/year=YYYY/month=MM/day=DD/vehicles.jsonl``
    (use ``Path.as_posix()``).
    """
    return f"""
        SELECT DISTINCT
            CAST(route_id AS VARCHAR) AS route_id,
            CAST(trip_id  AS VARCHAR) AS trip_id
        FROM read_json_auto('{_txt(caminho_jsonl)}')
    """


def trips_por_rota() -> str:
    """Alternativa ao JSONL (quando ele não existe): rota → viagens, via warehouse."""
    return "SELECT id_rota, id_viagem FROM vw_rota_viagem"


# Os rótulos das linhas nesse caso vêm de ``opcoes.rotas_rotulos()``.


def geometria_rota(id_rota: str) -> str:
    """Paradas da viagem com mais paradas da rota (traçado de referência).

    Requer dim_parada e dim_parada_rota. As distâncias acumuladas / % do
    percurso são calculadas em Python (haversine) sobre este resultado.
    """
    r = _txt(id_rota)
    return f"""
        WITH melhor_viagem AS (
            SELECT id_viagem
            FROM dim_parada_rota
            WHERE id_rota = '{r}'
            GROUP BY id_viagem
            ORDER BY COUNT(*) DESC
            LIMIT 1
        )
        SELECT p.latitude, p.longitude, pr.posicao
        FROM dim_parada_rota pr
        JOIN dim_parada p ON p.id_parada = pr.id_parada
        JOIN melhor_viagem mv ON mv.id_viagem = pr.id_viagem
        WHERE pr.id_rota = '{r}'
        ORDER BY pr.posicao
    """


def frames_dia(dia: str, trips: list[str] | None = None) -> str:
    """Última posição de cada veículo por minuto, no dia.

    ``dia`` no formato ``YYYY-MM-DD``. ``trips=None`` = todas as linhas;
    lista vazia = nenhuma (resultado vazio); lista preenchida = só essas viagens.
    """
    if trips is None:
        cond = ""
    elif trips:
        cond = " AND f.id_viagem IN (" + ", ".join(f"'{_txt(t)}'" for t in trips) + ")"
    else:
        cond = " AND FALSE"
    return f"""
        WITH ranked AS (
            SELECT ROUND(f.latitude, 4) AS latitude, ROUND(f.longitude, 4) AS longitude,
                   ROUND(f.atraso_seg / 60.0, 1) AS atraso_min,
                   CAST(f.percentual_percorrido AS DOUBLE) AS percentual_percorrido,
                   (h.hora * 100 + h.minuto) AS momento_id,
                   h.hora_minuto AS momento,
                   v.id_veiculo,
                   ROW_NUMBER() OVER (
                       PARTITION BY v.id_veiculo, f.hora_sk
                       ORDER BY f.capturado_em DESC
                   ) AS rn
            FROM fact_posicao_veiculo f
            JOIN dim_dia_mes_ano d ON d.dia_sk = f.dia_sk
            JOIN dim_hora_minuto h ON h.hora_sk = f.hora_sk
            JOIN dim_veiculo v ON v.veiculo_sk = f.veiculo_sk
            WHERE d.data_completa = DATE '{_txt(dia)}'{cond}
        )
        SELECT latitude, longitude, atraso_min, percentual_percorrido, momento, momento_id, id_veiculo
        FROM ranked WHERE rn = 1
        ORDER BY momento_id, id_veiculo
    """