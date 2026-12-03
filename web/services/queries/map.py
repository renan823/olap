from datetime import date

from services.queries.cube import Consulta, exec_consulta


def viagens_disponiveis(
    data_selecionada: date,
    rota_nome: str | None = None,
    min_capturas: int = 10,
) -> Consulta:
    """Lista viagens de um dia específico com rastro GPS suficiente para animação."""
    filtros = ["d.data_completa = ?", "f.id_viagem IS NOT NULL"]
    params: list = [data_selecionada]

    if rota_nome:
        filtros.append("COALESCE(rt.nome_curto, rt.id_rota) = ?")
        params.append(rota_nome)

    where = " AND ".join(filtros)
    sql = f"""
        SELECT f.id_viagem,
               COALESCE(rt.nome_curto, rt.id_rota, 'Sem rota') AS linha,
               COALESCE(rt.descricao_direcao, 'Único') AS sentido,
               COALESCE(CAST(f.id_veiculo AS VARCHAR), 'Não informado') AS veiculo,
               MIN(f.capturado_em) AS inicio_captura,
               MAX(f.capturado_em) AS fim_captura,
               COUNT(*) AS capturas,
               ROUND(AVG(f.atraso_seg) / 60.0, 1) AS atraso_medio_min
        FROM fato_posicao_veiculo f
        JOIN dim_dia_mes_ano d USING (dia_sk)
        LEFT JOIN dim_rota rt ON rt.rota_sk = f.rota_sk
        WHERE {where}
        GROUP BY 1, 2, 3, 4
        HAVING COUNT(*) >= ?
        ORDER BY inicio_captura ASC
        LIMIT 100
    """
    return exec_consulta(sql, [*params, min_capturas])


def trajetoria_viagem(id_viagem: str, data_selecionada: date) -> Consulta:
    """Retorna a sequência temporal de capturas GPS de uma viagem em um dia específico."""
    sql = """
        SELECT f.capturado_em,
               strftime(f.capturado_em, '%H:%M:%S') AS horario,
               f.sequencia,
               f.latitude,
               f.longitude,
               f.direcao_graus,
               COALESCE(f.percentual_percorrido, 0) AS percentual_percorrido,
               COALESCE(f.estagio_percurso, 'Não informado') AS estagio_percurso,
               ROUND(f.atraso_seg / 60.0, 1) AS atraso_min,
               COALESCE(fl.categoria_atraso, 'Não informado') AS categoria_atraso,
               COALESCE(fl.conformidade_contrato, 'Não classificado') AS conformidade,
               COALESCE(CAST(f.id_veiculo AS VARCHAR), 'Não informado') AS veiculo
        FROM fato_posicao_veiculo f
        JOIN dim_dia_mes_ano d USING (dia_sk)
        LEFT JOIN dim_situacao_operacional fl ON fl.situacao_sk = f.situacao_sk
        WHERE f.id_viagem = ?
          AND d.data_completa = ?
          AND f.latitude IS NOT NULL
          AND f.longitude IS NOT NULL
        ORDER BY f.capturado_em ASC, f.sequencia ASC
    """
    return exec_consulta(sql, [id_viagem, data_selecionada])


def geometria_e_paradas_viagem(id_viagem: str) -> tuple[str | None, Consulta]:
    """Busca a polyline codificada da rota e a lista ordenada de paradas da viagem."""
    df_geom = exec_consulta(
        """
        SELECT geometria_codificada
        FROM dim_formato_rota
        WHERE id_viagem = ?
        LIMIT 1
        """,
        [id_viagem],
    ).dados

    geom = (
        str(df_geom["geometria_codificada"].iloc[0])
        if not df_geom.empty and df_geom["geometria_codificada"].iloc[0]
        else None
    )

    paradas = exec_consulta(
        """
        SELECT pr.posicao,
               p.id_parada,
               COALESCE(p.endereco, 'Parada ' || CAST(pr.posicao AS VARCHAR)) AS endereco,
               p.latitude,
               p.longitude,
               pr.segundos_intervalo
        FROM dim_parada_rota pr
        JOIN dim_parada p ON p.parada_sk = pr.parada_sk
        WHERE pr.id_viagem = ?
          AND p.latitude IS NOT NULL
          AND p.longitude IS NOT NULL
        ORDER BY pr.posicao ASC
        """,
        [id_viagem],
    )
    return geom, paradas