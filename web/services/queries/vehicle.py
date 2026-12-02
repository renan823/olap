from datetime import date

from services.duckdb import run_query


class QueryVehiclePositionsByRoute:
    @staticmethod
    def execute(
        trip_ids: list[str | int],
        target_date: date,
    ) -> list[dict]:
        if not trip_ids:
            return []

        placeholders = ", ".join(["?"] * len(trip_ids))

        sql = f"""
        WITH posicoes_deduplicadas AS (
            SELECT
                f.id_viagem,
                f.veiculo_sk,
                v.id_veiculo,
                f.dia_sk,
                f.hora_sk,
                f.flags_sk,
                f.setor_sk,
                f.regiao_sk,
                f.horario_inicio,
                f.capturado_em,
                DATE_TRUNC('minute', f.capturado_em) AS janela_minuto,
                f.latitude,
                f.longitude,
                f.direcao_graus,
                f.percentual_percorrido,
                f.atraso_seg,
                f.atraso_min,
                f.sequencia,
                CASE
                    WHEN f.atraso_seg <= 60  THEN 'No horário'
                    WHEN f.atraso_seg <= 180 THEN 'Atraso leve'
                    WHEN f.atraso_seg <= 300 THEN 'Atraso moderado'
                    ELSE 'Atraso severo'
                END AS categoria_atraso,
                ROW_NUMBER() OVER (
                    PARTITION BY f.id_viagem, f.veiculo_sk, f.horario_inicio, f.hora_sk
                    ORDER BY f.capturado_em DESC, f.sequencia DESC
                ) AS rn
            FROM fact_posicao_veiculo f
            JOIN dim_dia_mes_ano dd
              ON dd.dia_sk = f.dia_sk
            JOIN dim_veiculo v
              ON v.veiculo_sk = f.veiculo_sk
            WHERE dd.data_completa = ?
              AND f.id_viagem IN ({placeholders})
              AND f.latitude IS NOT NULL
              AND f.longitude IS NOT NULL
        ),
        posicoes_ordenadas AS (
            SELECT
                id_viagem,
                veiculo_sk,
                id_veiculo,
                dia_sk,
                hora_sk,
                flags_sk,
                setor_sk,
                regiao_sk,
                horario_inicio,
                capturado_em,
                janela_minuto,
                latitude,
                longitude,
                direcao_graus,
                percentual_percorrido,
                atraso_seg,
                atraso_min,
                categoria_atraso,
                sequencia,
                LAG(latitude) OVER w AS prev_lat,
                LAG(longitude) OVER w AS prev_lon,
                LAG(capturado_em) OVER w AS prev_capturado_em
            FROM posicoes_deduplicadas
            WHERE rn = 1
            WINDOW w AS (
                PARTITION BY id_viagem, veiculo_sk, horario_inicio
                ORDER BY capturado_em ASC, sequencia ASC
            )
        ),
        com_metricas AS (
            SELECT
                *,
                EXTRACT(EPOCH FROM (capturado_em - prev_capturado_em)) / 3600.0 AS delta_horas,
                CASE
                    WHEN prev_lat IS NULL OR prev_lon IS NULL THEN NULL
                    ELSE (
                        2.0 * 6371.0 * ASIN(
                            SQRT(
                                POWER(SIN(RADIANS(latitude - prev_lat) / 2.0), 2)
                                + COS(RADIANS(prev_lat))
                                * COS(RADIANS(latitude))
                                * POWER(SIN(RADIANS(longitude - prev_lon) / 2.0), 2)
                            )
                        )
                    )
                END AS distancia_km
            FROM posicoes_ordenadas
        )
        SELECT
            id_viagem,
            veiculo_sk,
            id_veiculo,
            flags_sk,
            setor_sk,
            regiao_sk,
            horario_inicio,
            capturado_em,
            janela_minuto,
            latitude,
            longitude,
            prev_lat,
            prev_lon,
            direcao_graus,
            percentual_percorrido,
            atraso_seg,
            atraso_min,
            categoria_atraso,
            sequencia,
            ROUND(COALESCE(distancia_km, 0.0)::NUMERIC, 4) AS distancia_km,
            CASE
                WHEN prev_capturado_em IS NULL
                  OR delta_horas IS NULL
                  OR delta_horas <= 0
                  OR distancia_km IS NULL
                THEN NULL
                WHEN (distancia_km / delta_horas) > 130.0 THEN NULL
                ELSE ROUND((distancia_km / delta_horas)::NUMERIC, 2)
            END AS velocidade_media_kmh
        FROM com_metricas
        ORDER BY janela_minuto ASC, capturado_em ASC, id_veiculo ASC, sequencia ASC
        """

        params: list = [target_date.isoformat(), *[str(tid) for tid in trip_ids]]
        res = run_query(sql, params)
        return res.to_dict("records")