import marimo

__generated_with = "0.26.0"
app = marimo.App(width="full", app_title="OLAP — Mobilidade Urbana em São Carlos")


@app.cell
def _():
    import sys
    from pathlib import Path

    import altair as alt
    import marimo as mo
    import plotly.express as px

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import dw

    _ = alt.data_transformers.disable_max_rows()
    return alt, dw, mo, px


@app.cell
def _(dw, mo):
    with mo.status.spinner("Conectando ao data warehouse..."):
        con, fonte = dw.conectar()
        disponiveis = dw.tabelas_disponiveis(con)

    def consulta(sql: str):
        return con.execute(sql).df()

    tem_rotas = "dim_rota" in disponiveis
    tem_paradas = "dim_parada" in disponiveis and "dim_parada_rota" in disponiveis
    tem_setores = "dim_setor_censitario" in disponiveis
    return consulta, disponiveis, fonte, tem_paradas, tem_rotas, tem_setores


@app.cell(hide_code=True)
def _(dw, disponiveis, fonte, mo):
    _tipo = "warn" if fonte.startswith("Dados de exemplo") else "success"
    _opc = [t for t in dw.OPCIONAIS if t not in disponiveis]
    _aviso = f" Dimensões opcionais ausentes (gerar com `tools/bus` + `make etl`): {', '.join(_opc)}." if _opc else ""
    mo.vstack([
        mo.md(
            "# Mobilidade Urbana em São Carlos — Dashboard OLAP\n"
            "Constelação de fatos do `etl/build.py`: **fact_posicao_veiculo**, **fact_viagem** e "
            "**fact_clima_horario**. Hierarquia geográfica: setor censitário → região climática."
        ),
        mo.callout(mo.md(f"**Fonte dos dados:** {fonte}.{_aviso}"), kind=_tipo),
    ])
    return


@app.cell
def _(consulta, tem_rotas):
    datas_disponiveis = consulta(
        "SELECT DISTINCT dia_sk, data_completa::DATE AS data, eh_fim_semana FROM dim_dia_mes_ano "
        "WHERE dia_sk IN (SELECT DISTINCT dia_sk FROM fact_posicao_veiculo "
        "UNION SELECT DISTINCT dia_sk FROM fact_clima_horario) ORDER BY 1"
    )
    datas_disponiveis["data"] = datas_disponiveis["data"].dt.date
    opcoes_regioes = consulta("SELECT regiao_sk, nome_regiao FROM dim_regiao_cidade ORDER BY regiao_sk")
    opcoes_rotas = consulta(
        "SELECT id_rota, ANY_VALUE(rota || ' — ' || COALESCE(nome_rota, '')) AS rotulo "
        "FROM vw_rota_viagem GROUP BY 1 ORDER BY 2"
    ) if tem_rotas else None
    return datas_disponiveis, opcoes_regioes, opcoes_rotas


@app.cell
def _(datas_disponiveis, mo, opcoes_regioes, opcoes_rotas):
    _ini, _fim = datas_disponiveis["data"].min(), datas_disponiveis["data"].max()
    filtro_datas = mo.ui.date_range(start=_ini, stop=_fim, value=(_ini, _fim), label="Período")
    filtro_tipo_dia = mo.ui.dropdown(
        options=["Todos", "Dias úteis", "Fins de semana"], value="Todos", label="Tipo de dia"
    )
    filtro_regioes = mo.ui.multiselect(
        options=dict(zip(opcoes_regioes["nome_regiao"], opcoes_regioes["regiao_sk"].astype(int))),
        label="Regiões climáticas (vazio = todas)",
    )
    filtro_rotas = mo.ui.multiselect(
        options=dict(zip(opcoes_rotas["rotulo"], opcoes_rotas["id_rota"])) if opcoes_rotas is not None else {},
        label="Rotas (vazio = todas)",
    )
    mo.hstack(
        [filtro_datas, filtro_tipo_dia, filtro_regioes] + ([filtro_rotas] if opcoes_rotas is not None else []),
        justify="start", gap=2,
    )
    return filtro_datas, filtro_regioes, filtro_rotas, filtro_tipo_dia


@app.cell
def _(datas_disponiveis, filtro_datas, filtro_regioes, filtro_rotas, filtro_tipo_dia):
    _ini, _fim = filtro_datas.value
    _d = datas_disponiveis[(datas_disponiveis["data"] >= _ini) & (datas_disponiveis["data"] <= _fim)]
    if filtro_tipo_dia.value != "Todos":
        _d = _d[_d["eh_fim_semana"] == (filtro_tipo_dia.value == "Fins de semana")]
    dias_filtro = ", ".join(_d["dia_sk"].astype(str))
    _tempo = f"f.dia_sk IN ({dias_filtro})" if dias_filtro else "FALSE"
    _regioes = ", ".join(str(r) for r in filtro_regioes.value)
    _rotas = ", ".join(f"'{r}'" for r in filtro_rotas.value)
    filtro_rota_id = f"CAST(id_rota AS VARCHAR) IN ({_rotas})" if _rotas else "TRUE"

    def _cond(prefixo: str) -> tuple[str, str]:
        regiao = f"{prefixo}regiao_sk IN ({_regioes})" if _regioes else "TRUE"
        rota = (
            f"CAST({prefixo}id_viagem AS VARCHAR) IN (SELECT id_viagem FROM vw_rota_viagem WHERE id_rota IN ({_rotas}))"
            if _rotas else "TRUE"
        )
        return regiao, rota

    _regiao_f, _rota_f = _cond("f.")
    _regiao_c, _rota_c = _cond("")
    # posição: tempo + região + rota | clima: tempo + região | viagem: tempo + região/rota da 1ª captura
    filtro_posicao = f"{_tempo} AND {_regiao_f} AND {_rota_f}"
    filtro_clima = f"{_tempo} AND {_regiao_f}"
    filtro_viagem = (
        f"{_tempo} AND f.viagem_sk IN (SELECT viagem_sk FROM vw_viagem_contexto WHERE {_regiao_c} AND {_rota_c})"
    )
    return dias_filtro, filtro_clima, filtro_posicao, filtro_rota_id, filtro_viagem


@app.cell
def _(alt):
    ordem_categorias = ["No horário", "Atraso leve", "Atraso moderado", "Atraso severo"]
    escala_categorias = alt.Scale(domain=ordem_categorias, range=["#2a9d8f", "#e9c46a", "#f4a261", "#e76f51"])
    ordem_semana = ["Domingo", "Segunda-feira", "Terça-feira", "Quarta-feira", "Quinta-feira", "Sexta-feira", "Sábado"]
    ordem_cardinal = ["N", "NE", "L", "SE", "S", "SO", "O", "NO"]
    escala_regioes = alt.Scale(
        domain=["Centro", "Norte", "Sul", "Leste", "Oeste"],
        range=["#e63946", "#457b9d", "#2a9d8f", "#f4a261", "#8d5fd3"],
    )
    return escala_categorias, escala_regioes, ordem_cardinal, ordem_categorias, ordem_semana


@app.cell(hide_code=True)
def _(consulta, filtro_clima, filtro_posicao, filtro_viagem, mo):
    _pos = consulta(f"""
        SELECT COUNT(*) AS capturas, COUNT(DISTINCT f.veiculo_sk) AS veiculos,
               COUNT(DISTINCT f.id_viagem) AS itinerarios,
               AVG(f.atraso_seg) / 60.0 AS atraso_medio,
               AVG(CASE WHEN fl.categoria_atraso = 'No horário' THEN 1 ELSE 0 END) AS pct_horario
        FROM fact_posicao_veiculo f JOIN dim_flags_veiculo fl USING (flags_sk)
        WHERE {filtro_posicao}
    """)
    _via = consulta(f"""
        SELECT COUNT(*) AS viagens, AVG(atraso_final_seg) / 60.0 AS atraso_final
        FROM fact_viagem f WHERE {filtro_viagem}
    """)
    _clima = consulta(f"""
        SELECT AVG(temperatura_2m) AS temp, SUM(precipitacao_mm) / NULLIF(COUNT(DISTINCT regiao_sk), 0) AS chuva
        FROM vw_clima_hora f WHERE {filtro_clima}
    """)

    def _num(v, fmt="{:,.0f}"):
        return "—" if v is None or v != v else fmt.format(v).replace(",", ".")

    mo.hstack([
        mo.stat(_num(_pos["capturas"][0]), label="Capturas de posição", bordered=True),
        mo.stat(_num(_pos["veiculos"][0]), label="Veículos", caption=f"{_num(_pos['itinerarios'][0])} itinerários (trip_id)", bordered=True),
        mo.stat(_num(_via["viagens"][0]), label="Viagens", caption=f"atraso final médio {_num(_via['atraso_final'][0], '{:.1f}')} min", bordered=True),
        mo.stat(_num(_pos["atraso_medio"][0], "{:.2f} min"), label="Atraso médio", bordered=True),
        mo.stat(_num(100 * _pos["pct_horario"][0], "{:.1f}%"), label="Capturas no horário", caption="atraso ≤ 1 min", bordered=True),
        mo.stat(_num(_clima["temp"][0], "{:.1f} °C"), label="Temperatura média", caption=f"{_num(_clima['chuva'][0], '{:.1f}')} mm de chuva/região", bordered=True),
    ], widths="equal", gap=1)
    return


@app.cell
def _(alt, consulta, filtro_posicao, mo, ordem_semana):
    _df = consulta(f"""
        SELECT d.dia_semana_nome, h.hora, AVG(f.atraso_seg) / 60.0 AS atraso_medio_min, COUNT(*) AS capturas
        FROM fact_posicao_veiculo f
        JOIN dim_dia_mes_ano d USING (dia_sk)
        JOIN dim_hora_minuto h USING (hora_sk)
        WHERE {filtro_posicao} GROUP BY ALL
    """)
    graf_atraso_heatmap = mo.md("Sem dados") if _df.empty else alt.Chart(
        _df, title="Atraso médio (min) por hora × dia da semana"
    ).mark_rect().encode(
        x=alt.X("hora:O", title="Hora"),
        y=alt.Y("dia_semana_nome:N", sort=ordem_semana, title=None),
        color=alt.Color("atraso_medio_min:Q", scale=alt.Scale(scheme="orangered"), title="min"),
        tooltip=["dia_semana_nome", "hora", alt.Tooltip("atraso_medio_min:Q", format=".2f"), "capturas"],
    ).properties(width="container", height=260)
    return (graf_atraso_heatmap,)


@app.cell
def _(alt, consulta, filtro_posicao, mo):
    _df = consulta(f"""
        SELECT h.bucket_15min_id, h.bucket_15min_rotulo,
               CASE WHEN d.eh_fim_semana THEN 'Fim de semana' ELSE 'Dia útil' END AS tipo_dia,
               AVG(f.atraso_seg) / 60.0 AS atraso_medio_min, COUNT(*) AS capturas
        FROM fact_posicao_veiculo f
        JOIN dim_dia_mes_ano d USING (dia_sk)
        JOIN dim_hora_minuto h USING (hora_sk)
        WHERE {filtro_posicao} GROUP BY ALL ORDER BY 1
    """)
    graf_atraso_15min = mo.md("Sem dados") if _df.empty else alt.Chart(
        _df, title="Atraso médio a cada 15 minutos"
    ).mark_line().encode(
        x=alt.X("bucket_15min_rotulo:O", title="Horário", sort=alt.SortField("bucket_15min_id"),
                axis=alt.Axis(labelExpr="slice(datum.value, 3) == '00' ? datum.value : ''", labelAngle=0)),
        y=alt.Y("atraso_medio_min:Q", title="Atraso médio (min)"),
        color=alt.Color("tipo_dia:N", title=None),
        tooltip=["bucket_15min_rotulo", "tipo_dia", alt.Tooltip("atraso_medio_min:Q", format=".2f"), "capturas"],
    ).properties(width="container", height=260)
    return (graf_atraso_15min,)


@app.cell
def _(alt, consulta, escala_categorias, filtro_posicao, mo, ordem_cardinal, ordem_categorias):
    _df = consulta(f"""
        SELECT fl.categoria_atraso, fl.direcao_cardinal,
               CASE WHEN fl.eh_chegando THEN 'Chegando (≥ 90%)' ELSE 'Em percurso' END AS situacao,
               COUNT(*) AS capturas
        FROM fact_posicao_veiculo f JOIN dim_flags_veiculo fl USING (flags_sk)
        WHERE {filtro_posicao} GROUP BY ALL
    """)
    if _df.empty:
        graf_categoria = graf_direcao = mo.md("Sem dados")
    else:
        _cat = _df.groupby("categoria_atraso", as_index=False)["capturas"].sum()
        graf_categoria = alt.Chart(_cat, title="Capturas por categoria de atraso").mark_arc(innerRadius=60).encode(
            theta="capturas:Q",
            color=alt.Color("categoria_atraso:N", scale=escala_categorias, sort=ordem_categorias, title="Categoria"),
            order=alt.Order("categoria_atraso:N", sort="ascending"),
            tooltip=["categoria_atraso", "capturas"],
        ).properties(width="container", height=260)
        graf_direcao = alt.Chart(_df, title="Capturas por direção e categoria (dim_flags_veiculo)").mark_bar().encode(
            x=alt.X("direcao_cardinal:N", sort=ordem_cardinal, title="Direção", axis=alt.Axis(labelAngle=0)),
            y=alt.Y("sum(capturas):Q", title="Capturas", stack="normalize", axis=alt.Axis(format="%")),
            color=alt.Color("categoria_atraso:N", scale=escala_categorias, sort=ordem_categorias, legend=None),
            column=alt.Column("situacao:N", title=None),
            tooltip=["direcao_cardinal", "situacao", "categoria_atraso", "sum(capturas):Q"],
        ).properties(width=150, height=200)
    return graf_categoria, graf_direcao


@app.cell
def _(alt, consulta, filtro_posicao, mo):
    _df = consulta(f"""
        SELECT LEAST(f.perc_percorrido // 10 * 10, 90) AS faixa_percurso, h.periodo_dia,
               AVG(f.atraso_seg) / 60.0 AS atraso_medio_min, COUNT(*) AS capturas
        FROM fact_posicao_veiculo f JOIN dim_hora_minuto h USING (hora_sk)
        WHERE {filtro_posicao} GROUP BY ALL
    """)
    graf_atraso_percurso = mo.md("Sem dados") if _df.empty else alt.Chart(
        _df, title="Acúmulo de atraso ao longo da viagem"
    ).mark_line(point=True).encode(
        x=alt.X("faixa_percurso:Q", title="% do percurso"),
        y=alt.Y("atraso_medio_min:Q", title="Atraso médio (min)"),
        color=alt.Color("periodo_dia:N", sort=["Madrugada", "Manhã", "Tarde", "Noite"], title="Período"),
        tooltip=["periodo_dia", "faixa_percurso", alt.Tooltip("atraso_medio_min:Q", format=".2f"), "capturas"],
    ).properties(width="container", height=260)
    return (graf_atraso_percurso,)


@app.cell
def _(alt, consulta, filtro_posicao, mo, tem_rotas):
    if tem_rotas:
        _df = consulta(f"""
            SELECT COALESCE(r.rota, 'Sem rota') AS rotulo, AVG(f.atraso_seg) / 60.0 AS atraso_medio_min, COUNT(*) AS capturas
            FROM fact_posicao_veiculo f
            LEFT JOIN vw_rota_viagem r ON r.id_viagem = CAST(f.id_viagem AS VARCHAR)
            WHERE {filtro_posicao} GROUP BY 1 ORDER BY 2 DESC LIMIT 20
        """)
        _titulo = "Atraso médio por rota"
    else:
        _df = consulta(f"""
            SELECT 'Veículo ' || v.id_veiculo AS rotulo, AVG(f.atraso_seg) / 60.0 AS atraso_medio_min, COUNT(*) AS capturas
            FROM fact_posicao_veiculo f JOIN dim_veiculo v USING (veiculo_sk)
            WHERE {filtro_posicao} GROUP BY 1 ORDER BY 2 DESC LIMIT 20
        """)
        _titulo = "Veículos com maior atraso médio (top 20)"
    graf_atraso_ranking = mo.md("Sem dados") if _df.empty else alt.Chart(_df, title=_titulo).mark_bar().encode(
        x=alt.X("atraso_medio_min:Q", title="Atraso médio (min)"),
        y=alt.Y("rotulo:N", sort="-x", title=None),
        color=alt.Color("atraso_medio_min:Q", scale=alt.Scale(scheme="reds"), legend=None),
        tooltip=["rotulo", alt.Tooltip("atraso_medio_min:Q", format=".2f"), "capturas"],
    ).properties(width="container", height=260)
    return (graf_atraso_ranking,)


@app.cell
def _(consulta, filtro_posicao, mo, px, tem_rotas):
    _rota = (
        "COALESCE(r.rota, '—') AS rota FROM fact_posicao_veiculo f "
        "LEFT JOIN vw_rota_viagem r ON r.id_viagem = CAST(f.id_viagem AS VARCHAR)"
        if tem_rotas else "'—' AS rota FROM fact_posicao_veiculo f"
    )
    _df = consulta(f"""
        SELECT ROUND(f.latitude, 5) AS latitude, ROUND(f.longitude, 5) AS longitude,
               ROUND(f.atraso_seg / 60.0, 1) AS atraso_min,
               COALESCE(sc.nome_setor, '—') AS localidade, v.id_veiculo, {_rota}
        LEFT JOIN dim_setor_censitario sc ON sc.setor_sk = f.setor_sk
        JOIN dim_veiculo v ON v.veiculo_sk = f.veiculo_sk
        WHERE {filtro_posicao}
        USING SAMPLE 2000 ROWS (reservoir, 42)
    """)

    if _df.empty:
        mapa_posicoes = mo.md("Sem dados de posição para o filtro selecionado.")
    else:
        mapa_posicoes = px.scatter_map(
            _df,
            lat="latitude",
            lon="longitude",
            color="atraso_min",
            color_continuous_scale=[
                (0.0, "#2ecc71"), (0.1, "#2ecc71"),
                (0.1, "#f1c40f"), (0.3, "#f1c40f"),
                (0.3, "#e67e22"), (0.5, "#e67e22"),
                (0.5, "#e74c3c"), (1.0, "#e74c3c"),
            ],
            range_color=[0, 10],
            hover_data={"id_veiculo": True, "localidade": True, "atraso_min": ":.1f",
                        "latitude": False, "longitude": False},
            labels={"atraso_min": "Atraso (min)", "id_veiculo": "Veículo", "localidade": "Localidade"},
            map_style="open-street-map",
            zoom=12,
            center={"lat": -22.0175, "lon": -47.8908},
            height=480,
        ).update_layout(margin={"r": 0, "t": 0, "l": 0, "b": 0},
                        coloraxis_colorbar={"title": "Atraso (min)", "thickness": 12})
    return (mapa_posicoes,)


@app.cell
def _(alt, consulta, escala_regioes, filtro_posicao, mo):
    _df = consulta(f"""
        SELECT r.nome_regiao, AVG(f.atraso_seg) / 60.0 AS atraso_medio_min, COUNT(*) AS capturas,
               COUNT(DISTINCT f.setor_sk) AS setores
        FROM fact_posicao_veiculo f
        JOIN dim_setor_censitario s ON s.setor_sk = f.setor_sk
        JOIN dim_regiao_cidade r ON r.regiao_sk = s.regiao_sk
        WHERE {filtro_posicao} GROUP BY 1
    """)
    graf_regioes = mo.md("Sem dados") if _df.empty else alt.Chart(
        _df, title="Nível região climática: atraso médio"
    ).mark_bar().encode(
        x=alt.X("nome_regiao:N", title=None, sort="-y", axis=alt.Axis(labelAngle=0)),
        y=alt.Y("atraso_medio_min:Q", title="Atraso médio (min)"),
        color=alt.Color("nome_regiao:N", scale=escala_regioes, legend=None),
        tooltip=["nome_regiao", alt.Tooltip("atraso_medio_min:Q", format=".2f"), "capturas", "setores"],
    ).properties(width="container", height=280)
    return (graf_regioes,)


@app.cell
def _(mo, opcoes_regioes):
    regiao_detalhe = mo.ui.dropdown(
        options={"Todas": 0, **dict(zip(opcoes_regioes["nome_regiao"], opcoes_regioes["regiao_sk"].astype(int)))},
        value="Todas", label="Detalhar região (drill-down)",
    )
    return (regiao_detalhe,)


@app.cell
def _(alt, consulta, escala_regioes, filtro_posicao, mo, px, regiao_detalhe):
    _cond = f" AND s.regiao_sk = {regiao_detalhe.value}" if regiao_detalhe.value else ""
    _setores = consulta(f"""
        SELECT s.cd_setor, COALESCE(s.nome_setor, s.cd_setor) AS localidade,
               r.nome_regiao, ROUND(AVG(f.atraso_seg) / 60.0, 2) AS atraso_medio_min, COUNT(*) AS capturas
        FROM fact_posicao_veiculo f
        JOIN dim_setor_censitario s ON s.setor_sk = f.setor_sk
        JOIN dim_regiao_cidade r ON r.regiao_sk = s.regiao_sk
        WHERE {filtro_posicao}{_cond} GROUP BY ALL HAVING COUNT(*) >= 30 ORDER BY 4 DESC LIMIT 20
    """)
    graf_setores = mo.md("Sem dados") if _setores.empty else alt.Chart(
        _setores, title="Nível setor censitário: maiores atrasos médios (mín. 30 capturas)"
    ).mark_bar().encode(
        x=alt.X("atraso_medio_min:Q", title="Atraso médio (min)"),
        y=alt.Y("localidade:N", sort="-x", title=None),
        color=alt.Color("nome_regiao:N", scale=escala_regioes, title="Região"),
        tooltip=["cd_setor", "localidade", "nome_regiao",
                 alt.Tooltip("atraso_medio_min:Q", format=".2f"), "capturas"],
    ).properties(width="container", height=420)

    import json as _json
    from shapely import wkt as _wkt, make_valid as _make_valid, to_geojson as _to_geojson
    import pandas as _pd_geo

    _todos = consulta(f"""
        SELECT s.setor_sk, s.cd_setor,
               COALESCE(s.nome_setor, s.cd_setor) AS localidade,
               r.nome_regiao,
               COALESCE(ROUND(dados.atraso_medio_min, 2), 0.0) AS atraso_medio_min,
               COALESCE(dados.capturas, 0) AS capturas
        FROM dim_setor_censitario s
        JOIN dim_regiao_cidade r ON r.regiao_sk = s.regiao_sk
        LEFT JOIN (
            SELECT f.setor_sk,
                   AVG(f.atraso_seg) / 60.0 AS atraso_medio_min,
                   COUNT(*) AS capturas
            FROM fact_posicao_veiculo f
            WHERE {filtro_posicao}{_cond}
            GROUP BY f.setor_sk
        ) dados ON dados.setor_sk = s.setor_sk
    """)
    _todos["atraso_txt"] = _todos.apply(
        lambda r: f"{r['atraso_medio_min']:.2f} min" if r["capturas"] > 0 else "sem dados no período",
        axis=1,
    )

    _parquet_geo = _pd_geo.read_parquet(dw.CAMINHO_SETORES, columns=["setor_sk", "geometria_wkt"])
    _features = []
    for _, _gr in _parquet_geo.iterrows():
        try:
            _g = _wkt.loads(_gr["geometria_wkt"])
            if not _g.is_valid:
                _g = _make_valid(_g)
            _features.append({"type": "Feature", "id": str(_gr["setor_sk"]),
                               "geometry": _json.loads(_to_geojson(_g)), "properties": {}})
        except Exception:
            pass
    _geojson = {"type": "FeatureCollection", "features": _features}

    _df_map = _todos[_todos["setor_sk"].astype(str).isin({f["id"] for f in _features})].copy()
    _df_map["setor_id"] = _df_map["setor_sk"].astype(str)

    mapa_setores = px.choropleth_map(
        _df_map,
        geojson=_geojson,
        locations="setor_id",
        color="nome_regiao",
        hover_data={"cd_setor": True, "localidade": True, "nome_regiao": True,
                    "atraso_txt": True, "capturas": True, "setor_id": False},
        labels={"nome_regiao": "Região", "atraso_txt": "Atraso médio", "capturas": "Capturas"},
        map_style="open-street-map",
        zoom=10, center={"lat": -22.0175, "lon": -47.8908},
        height=480,
        opacity=0.55,
    ).update_layout(
        margin={"r": 0, "t": 0, "l": 0, "b": 0},
        legend={"title": "Região", "bgcolor": "rgba(255,255,255,0.85)"},
    )
    return graf_setores, mapa_setores


@app.cell
def _(alt, consulta, filtro_viagem, mo):
    _df = consulta(f"""
        SELECT f.viagem_sk, v.id_veiculo, f.horario_inicio, f.data_completa::DATE AS data, f.num_capturas,
               f.atraso_medio_seg / 60.0 AS atraso_medio_min, f.atraso_final_seg / 60.0 AS atraso_final_min,
               f.atraso_maximo_seg / 60.0 AS atraso_maximo_min, f.perc_fim - f.perc_inicio AS cobertura_pct,
               CAST(SUBSTR(CAST(f.horario_inicio AS VARCHAR), 1, 2) AS INT) AS hora, d.dia_semana_nome
        FROM fact_viagem f JOIN dim_veiculo v USING (veiculo_sk) JOIN dim_dia_mes_ano d USING (dia_sk)
        WHERE {filtro_viagem}
    """)
    viagens = _df
    if _df.empty:
        graf_hist_viagem = graf_dispersao_viagem = mo.md("Sem dados")
    else:
        _bins = (_df["atraso_medio_min"] * 4).round().div(4).value_counts().rename_axis("atraso_medio_min").reset_index(name="viagens")
        graf_hist_viagem = alt.Chart(_bins, title="Distribuição do atraso médio por viagem").mark_bar(color="#457b9d").encode(
            x=alt.X("atraso_medio_min:Q", title="Atraso médio da viagem (min, faixas de 15 s)"),
            y=alt.Y("viagens:Q", title="Viagens"),
            tooltip=["atraso_medio_min", "viagens"],
        ).properties(width="container", height=280)
        graf_dispersao_viagem = alt.Chart(
            _df[["id_veiculo", "data", "horario_inicio", "num_capturas", "atraso_medio_min", "atraso_final_min", "cobertura_pct"]]
            .sample(min(len(_df), 1500), random_state=0).astype({"data": str, "horario_inicio": str}).round({"atraso_medio_min": 2, "atraso_final_min": 2, "cobertura_pct": 2}),
            title="Atraso médio × atraso final (amostra de 1.500 viagens)"
        ).mark_circle(opacity=0.5, size=18).encode(
            x=alt.X("atraso_medio_min:Q", title="Atraso médio (min)"),
            y=alt.Y("atraso_final_min:Q", title="Atraso final (min)"),
            color=alt.Color("cobertura_pct:Q", scale=alt.Scale(scheme="viridis"), title="% percurso coberto"),
            tooltip=["id_veiculo", "data", "horario_inicio", "num_capturas",
                     alt.Tooltip("atraso_medio_min:Q", format=".2f"), alt.Tooltip("atraso_final_min:Q", format=".2f")],
        ).properties(width="container", height=280)
    return graf_dispersao_viagem, graf_hist_viagem, viagens


@app.cell
def _(alt, mo, ordem_semana, viagens):
    if viagens.empty:
        graf_viagens_hora = tabela_veiculos = mo.md("Sem dados")
    else:
        _h = viagens.groupby(["dia_semana_nome", "hora"], as_index=False).agg(
            viagens=("viagem_sk", "count"), atraso_medio_min=("atraso_medio_min", "mean")
        )
        graf_viagens_hora = alt.Chart(_h, title="Viagens iniciadas por hora × dia (cor = atraso médio)").mark_circle().encode(
            x=alt.X("hora:O", title="Hora de início"),
            y=alt.Y("dia_semana_nome:N", sort=ordem_semana, title=None),
            size=alt.Size("viagens:Q", title="Viagens"),
            color=alt.Color("atraso_medio_min:Q", scale=alt.Scale(scheme="orangered"), title="min"),
            tooltip=["dia_semana_nome", "hora", "viagens", alt.Tooltip("atraso_medio_min:Q", format=".2f")],
        ).properties(width="container", height=280)
        _v = viagens.groupby("id_veiculo", as_index=False).agg(
            viagens=("viagem_sk", "count"), capturas=("num_capturas", "sum"),
            atraso_medio_min=("atraso_medio_min", "mean"), atraso_maximo_min=("atraso_maximo_min", "max"),
            cobertura_media_pct=("cobertura_pct", "mean"),
        ).sort_values("atraso_medio_min", ascending=False).round(2)
        tabela_veiculos = mo.ui.table(_v, selection=None, label="Viagens por veículo (fact_viagem)")
    return graf_viagens_hora, tabela_veiculos


@app.cell
def _(alt, consulta, escala_regioes, filtro_clima, mo):
    _df = consulta(f"""
        SELECT CAST(d.data_completa AS TIMESTAMP) + TO_HOURS(CAST(h.hora AS BIGINT)) AS momento, r.nome_regiao,
               f.temperatura_2m, f.temperatura_aparente, f.precipitacao_mm, f.umidade_relativa_pct, f.velocidade_vento_kmh
        FROM vw_clima_hora f
        JOIN dim_dia_mes_ano d USING (dia_sk)
        JOIN dim_hora_minuto h USING (hora_sk)
        JOIN dim_regiao_cidade r USING (regiao_sk)
        WHERE {filtro_clima}
    """)
    _num = _df.select_dtypes(include="number").columns
    _df[_num] = _df[_num].round(1)
    clima = _df
    if _df.empty:
        graf_clima_serie = mo.md("Sem dados de clima")
    else:
        _zoom = alt.selection_interval(encodings=["x"])
        _cor = alt.Color("nome_regiao:N", scale=escala_regioes, title="Região")
        _temp = alt.Chart(_df).mark_line(strokeWidth=1.3).encode(
            x=alt.X("momento:T", title=None, scale=alt.Scale(domain=_zoom)),
            y=alt.Y("temperatura_2m:Q", title="Temperatura (°C)", scale=alt.Scale(zero=False)),
            color=_cor,
            tooltip=[alt.Tooltip("momento:T", format="%d/%m %H:%M"), "nome_regiao", "temperatura_2m",
                     "temperatura_aparente", "umidade_relativa_pct"],
        ).properties(width="container", height=220, title="Temperatura por região (arraste no gráfico de baixo para zoom)")
        _chuva = alt.Chart(_df).mark_bar().encode(
            x=alt.X("momento:T", title=None),
            y=alt.Y("sum(precipitacao_mm):Q", title="Precipitação (mm)"),
            color=_cor,
            tooltip=[alt.Tooltip("momento:T", format="%d/%m %H:%M"), "nome_regiao", "precipitacao_mm"],
        ).add_params(_zoom).properties(width="container", height=120)
        graf_clima_serie = alt.vconcat(_temp, _chuva)
    return clima, graf_clima_serie


@app.cell
def _(alt, consulta, filtro_clima, mo):
    _df = consulta(f"""
        SELECT c.descricao AS condicao, COUNT(*) AS horas
        FROM vw_clima_hora f JOIN dim_condicao_clima c USING (condicao_sk)
        WHERE {filtro_clima} GROUP BY 1
    """)
    graf_condicoes = mo.md("Sem dados") if _df.empty else alt.Chart(
        _df, title="Horas × região por condição climática (WMO)"
    ).mark_bar(color="#5fa8d3").encode(
        x=alt.X("horas:Q", title="Horas"),
        y=alt.Y("condicao:N", sort="-x", title=None),
        tooltip=["condicao", "horas"],
    ).properties(width="container", height=320)
    return (graf_condicoes,)


@app.cell
def _(clima, consulta, mo, px):
    _reg = consulta("SELECT nome_regiao, descricao, latitude, longitude FROM dim_regiao_cidade")
    _setores_fundo = consulta("""
        SELECT s.latitude_centroide AS latitude, s.longitude_centroide AS longitude,
               COALESCE(s.nome_setor, s.cd_setor) AS localidade, r.nome_regiao
        FROM dim_setor_censitario s JOIN dim_regiao_cidade r USING (regiao_sk)
    """)
    if clima.empty:
        mapa_regioes = mo.md("Sem dados")
    else:
        import plotly.graph_objects as _go
        _agg = clima.groupby("nome_regiao", as_index=False).agg(
            temperatura_media=("temperatura_2m", "mean"), chuva_total_mm=("precipitacao_mm", "sum"),
            umidade_media=("umidade_relativa_pct", "mean"), vento_medio=("velocidade_vento_kmh", "mean"),
        ).merge(_reg, on="nome_regiao").round(1)

        _fig = px.scatter_map(
            _setores_fundo,
            lat="latitude", lon="longitude",
            color="nome_regiao",
            hover_data={"localidade": True, "nome_regiao": True, "latitude": False, "longitude": False},
            labels={"nome_regiao": "Região"},
            map_style="open-street-map",
            zoom=11, center={"lat": -22.0175, "lon": -47.8908},
            height=380,
            opacity=0.3,
        )
        _fig.update_traces(marker_size=5)
        _fig.add_trace(_go.Scattermap(
            lat=_agg["latitude"], lon=_agg["longitude"],
            mode="markers+text",
            marker=dict(
                size=_agg["chuva_total_mm"].clip(lower=5).apply(lambda x: min(50, 10 + x * 0.3)),
                color=_agg["temperatura_media"],
                colorscale="RdBu",
                colorbar=dict(title="Temp (°C)", thickness=12, x=1.0),
                opacity=0.9,
                showscale=True,
            ),
            text=_agg.apply(lambda r: f"{r['nome_regiao']}<br>{r['temperatura_media']:.1f}°C", axis=1),
            textposition="top center",
            customdata=_agg[["descricao", "chuva_total_mm", "umidade_media", "vento_medio"]].values,
            hovertemplate=(
                "<b>%{text}</b><br>%{customdata[0]}<br>"
                "Chuva: %{customdata[1]:.1f} mm<br>"
                "Umidade: %{customdata[2]:.0f}%<br>"
                "Vento: %{customdata[3]:.1f} km/h<extra></extra>"
            ),
            showlegend=False, name="",
        ))
        mapa_regioes = _fig.update_layout(
            margin={"r": 0, "t": 0, "l": 0, "b": 0},
            legend={"title": "Região", "bgcolor": "rgba(255,255,255,0.8)"},
        )
    return (mapa_regioes,)


@app.cell
def _(consulta, filtro_posicao):
    posicao_clima = consulta(f"""
        WITH p AS (
            SELECT f.dia_sk, hp.hora, s.regiao_sk,
                   SUM(f.atraso_seg) / 60.0 AS soma_atraso, COUNT(*) AS capturas
            FROM fact_posicao_veiculo f
            JOIN dim_hora_minuto hp ON hp.hora_sk = f.hora_sk
            LEFT JOIN dim_setor_censitario s ON s.setor_sk = f.setor_sk
            WHERE {filtro_posicao} GROUP BY ALL
        )
        SELECT (p.dia_sk * 100 + p.hora) AS tempo_hora, p.soma_atraso, p.capturas, r.nome_regiao, p.hora,
               c.precipitacao_mm, c.temperatura_2m, cc.descricao AS condicao,
               CASE WHEN c.precipitacao_mm = 0 THEN '1. Sem chuva'
                    WHEN c.precipitacao_mm < 2.5 THEN '2. Fraca (< 2,5 mm)'
                    WHEN c.precipitacao_mm < 7.6 THEN '3. Moderada (2,5–7,6 mm)'
                    ELSE '4. Forte (≥ 7,6 mm)' END AS faixa_chuva
        FROM p
        JOIN dim_hora_minuto hc ON hc.hora = p.hora AND hc.minuto = 0
        JOIN vw_clima_hora c ON c.dia_sk = p.dia_sk AND c.hora_sk = hc.hora_sk AND c.regiao_sk = p.regiao_sk
        JOIN dim_condicao_clima cc ON cc.condicao_sk = c.condicao_sk
        JOIN dim_regiao_cidade r ON r.regiao_sk = p.regiao_sk
    """)
    return (posicao_clima,)


@app.cell
def _(alt, mo, posicao_clima):
    if posicao_clima.empty:
        graf_chuva_atraso = graf_condicao_atraso = mo.md("Sem dados para cruzar posição × clima")
    else:
        _faixa = posicao_clima.groupby("faixa_chuva", as_index=False)[["soma_atraso", "capturas"]].sum()
        _faixa["atraso_medio_min"] = _faixa["soma_atraso"] / _faixa["capturas"]
        graf_chuva_atraso = alt.Chart(_faixa, title="Atraso médio por intensidade de chuva").mark_bar().encode(
            y=alt.Y("faixa_chuva:N", title=None, sort="ascending"),
            x=alt.X("atraso_medio_min:Q", title="Atraso médio (min)"),
            color=alt.Color("faixa_chuva:N", scale=alt.Scale(scheme="blues"), legend=None),
            tooltip=["faixa_chuva", alt.Tooltip("atraso_medio_min:Q", format=".2f"), "capturas"],
        ).properties(width="container", height=300)
        _cond = posicao_clima.groupby("condicao", as_index=False)[["soma_atraso", "capturas"]].sum()
        _cond["atraso_medio_min"] = _cond["soma_atraso"] / _cond["capturas"]
        graf_condicao_atraso = alt.Chart(_cond, title="Atraso médio por condição climática").mark_bar(color="#457b9d").encode(
            x=alt.X("atraso_medio_min:Q", title="Atraso médio (min)"),
            y=alt.Y("condicao:N", sort="-x", title=None),
            tooltip=["condicao", alt.Tooltip("atraso_medio_min:Q", format=".2f"), "capturas"],
        ).properties(width="container", height=300)
    return graf_chuva_atraso, graf_condicao_atraso


@app.cell
def _(alt, escala_regioes, mo, posicao_clima):
    if posicao_clima.empty:
        graf_dispersao_clima = graf_regiao_chuva = mo.md("Sem dados")
    else:
        _h = posicao_clima[["nome_regiao", "hora", "precipitacao_mm", "soma_atraso", "capturas"]].copy()
        _h["atraso_medio_min"] = (_h["soma_atraso"] / _h["capturas"]).round(2)
        _pts = alt.Chart(_h).mark_circle(opacity=0.5).encode(
            x=alt.X("precipitacao_mm:Q", title="Precipitação na hora (mm)"),
            y=alt.Y("atraso_medio_min:Q", title="Atraso médio (min)"),
            color=alt.Color("nome_regiao:N", scale=escala_regioes, title="Região"),
            tooltip=["nome_regiao", "hora", alt.Tooltip("precipitacao_mm:Q", format=".1f"),
                     alt.Tooltip("atraso_medio_min:Q", format=".2f"), "capturas"],
        )
        graf_dispersao_clima = (_pts + _pts.transform_regression("precipitacao_mm", "atraso_medio_min").mark_line(color="#e76f51")).properties(
            title="Cada ponto = 1 região × 1 hora (com regressão linear)", width="container", height=300
        )
        _r = _h.assign(chovendo=lambda d: d["precipitacao_mm"].gt(0).map({True: "Com chuva", False: "Sem chuva"}))
        _r = _r.groupby(["nome_regiao", "chovendo"], as_index=False)[["soma_atraso", "capturas"]].sum()
        _r["atraso_medio_min"] = _r["soma_atraso"] / _r["capturas"]
        graf_regiao_chuva = alt.Chart(_r, title="Atraso médio por região, com e sem chuva").mark_bar().encode(
            x=alt.X("nome_regiao:N", title=None, axis=alt.Axis(labelAngle=0)),
            xOffset="chovendo:N",
            y=alt.Y("atraso_medio_min:Q", title="Atraso médio (min)"),
            color=alt.Color("chovendo:N", scale=alt.Scale(range=["#1d3557", "#a8dadc"]), title=None),
            tooltip=["nome_regiao", "chovendo", alt.Tooltip("atraso_medio_min:Q", format=".2f"), "capturas"],
        ).properties(width="container", height=300)
    return graf_dispersao_clima, graf_regiao_chuva


@app.cell
def _(alt, consulta, dias_filtro, disponiveis, filtro_posicao, filtro_rota_id, mo, tem_rotas):
    graf_prog_obs = tabela_rotas = mo.md("")
    if tem_rotas:
        _rotas = consulta(f"""
            WITH r AS (SELECT id_rota, ANY_VALUE(rota) AS rota, ANY_VALUE(nome_rota) AS nome_rota FROM vw_rota_viagem GROUP BY 1),
            p AS (
                SELECT rv.id_rota, COUNT(*) AS capturas, COUNT(DISTINCT f.veiculo_sk) AS veiculos,
                       COUNT(DISTINCT (f.veiculo_sk, f.horario_inicio, f.dia_sk)) AS viagens_observadas,
                       AVG(f.atraso_seg) / 60.0 AS atraso_medio_min,
                       AVG(CASE WHEN f.atraso_seg <= 60 THEN 1 ELSE 0 END) * 100 AS pct_no_horario
                FROM fact_posicao_veiculo f JOIN vw_rota_viagem rv ON rv.id_viagem = CAST(f.id_viagem AS VARCHAR)
                WHERE {filtro_posicao} GROUP BY 1
            )
            SELECT r.rota, r.nome_rota, p.veiculos, p.viagens_observadas, p.capturas,
                   ROUND(p.atraso_medio_min, 2) AS atraso_medio_min, ROUND(p.pct_no_horario, 1) AS pct_no_horario
            FROM r JOIN p USING (id_rota) ORDER BY atraso_medio_min DESC
        """)
        tabela_rotas = mo.ui.table(_rotas, selection=None, label="Resumo por rota (fact_posicao_veiculo × dim_rota)")
    if "dim_horario" in disponiveis and dias_filtro:
        _df = consulta(f"""
            WITH d AS (SELECT DISTINCT data_completa::DATE AS data, dia_semana_num FROM dim_dia_mes_ano WHERE dia_sk IN ({dias_filtro})),
            prog AS (
                SELECT CAST(SUBSTR(h.horario_partida, 1, 2) AS INT) AS hora, COUNT(*) AS partidas
                FROM dim_horario h JOIN d ON d.data BETWEEN COALESCE(h.vigente_de, DATE '1900-01-01') AND COALESCE(h.vigente_ate, DATE '2999-12-31')
                 AND CASE d.dia_semana_num WHEN 0 THEN h.domingo WHEN 1 THEN h.segunda WHEN 2 THEN h.terca
                     WHEN 3 THEN h.quarta WHEN 4 THEN h.quinta WHEN 5 THEN h.sexta ELSE h.sabado END
                WHERE {filtro_rota_id.replace("id_rota", "h.id_rota")} GROUP BY 1
            ),
            obs AS (
                SELECT CAST(SUBSTR(CAST(f.horario_inicio AS VARCHAR), 1, 2) AS INT) AS hora,
                       COUNT(DISTINCT (f.veiculo_sk, f.horario_inicio, f.dia_sk)) AS partidas
                FROM fact_posicao_veiculo f WHERE {filtro_posicao} GROUP BY 1
            )
            SELECT hora, 'Programadas (dim_horario)' AS tipo, partidas FROM prog
            UNION ALL SELECT hora, 'Observadas por GPS' AS tipo, partidas FROM obs
        """)
        graf_prog_obs = alt.Chart(_df, title="Partidas por hora: programadas × observadas").mark_line(point=True).encode(
            x=alt.X("hora:O", title="Hora de partida"),
            y=alt.Y("partidas:Q", title="Partidas no período"),
            color=alt.Color("tipo:N", title=None, scale=alt.Scale(range=["#adb5bd", "#e76f51"])),
            tooltip=["hora", "tipo", "partidas"],
        ).properties(width="container", height=300)
    return graf_prog_obs, tabela_rotas


@app.cell
def _(alt, consulta, disponiveis, filtro_rota_id, mo):
    mapa_itinerarios = graf_tempo_acumulado = mo.md("")
    if {"dim_parada", "dim_parada_rota", "dim_rota"} <= disponiveis:
        _df = consulta(f"""
            WITH viagem_ida AS (
                SELECT id_rota, MIN(id_viagem) AS id_viagem FROM vw_rota_viagem WHERE {filtro_rota_id} GROUP BY 1
            )
            SELECT r.rota, pr.posicao, p.nome AS parada, p.latitude, p.longitude,
                   SUM(pr.segundos_intervalo + pr.segundos_espera) OVER (PARTITION BY pr.id_viagem ORDER BY pr.posicao) / 60.0 AS tempo_acumulado_min
            FROM dim_parada_rota pr
            JOIN viagem_ida v ON v.id_viagem = CAST(pr.id_viagem AS VARCHAR)
            JOIN vw_rota_viagem r ON r.id_viagem = v.id_viagem
            JOIN dim_parada p ON CAST(p.id_parada AS VARCHAR) = CAST(pr.id_parada AS VARCHAR)
        """)
        if not _df.empty:
            _sel = alt.selection_point(fields=["rota"], bind="legend")
            _cor = alt.Color("rota:N", title="Rota", scale=alt.Scale(scheme="tableau20"))
            _op = alt.condition(_sel, alt.value(1), alt.value(0.08))
            _linhas = alt.Chart(_df).mark_line(strokeWidth=2).encode(
                longitude="longitude:Q", latitude="latitude:Q", color=_cor, order="posicao:Q", detail="rota:N", opacity=_op
            )
            _paradas = alt.Chart(_df).mark_circle(size=30).encode(
                longitude="longitude:Q", latitude="latitude:Q", color=_cor, opacity=_op,
                tooltip=["rota", "posicao", "parada", alt.Tooltip("tempo_acumulado_min:Q", format=".0f")],
            )
            mapa_itinerarios = (_linhas + _paradas).add_params(_sel).project("mercator").properties(
                title="Itinerários (sentido ida) e paradas — clique na legenda", width="container", height=420
            )
            graf_tempo_acumulado = alt.Chart(_df, title="Tempo previsto acumulado ao longo do itinerário").mark_line(point=True).encode(
                x=alt.X("posicao:Q", title="Posição da parada"),
                y=alt.Y("tempo_acumulado_min:Q", title="Tempo acumulado (min)"),
                color=_cor, opacity=_op,
                tooltip=["rota", "posicao", "parada", alt.Tooltip("tempo_acumulado_min:Q", format=".0f")],
            ).add_params(_sel).properties(width="container", height=420)
    return graf_tempo_acumulado, mapa_itinerarios


@app.cell
def _(consulta, mo, tem_rotas):
    selector_rotas = btn_animacao_rota = None
    if tem_rotas:
        _df = consulta("""
            SELECT id_rota,
                   ANY_VALUE(nome_curto) AS nome_curto,
                   ANY_VALUE(nome_rota)  AS nome_rota,
                   STRING_AGG(DISTINCT descricao_direcao, ' / ' ORDER BY descricao_direcao) AS direcoes
            FROM dim_rota
            GROUP BY id_rota
            ORDER BY ANY_VALUE(nome_curto)
        """)
        _opts = {
            f"{row['nome_curto']} — {row['nome_rota']} ({row['direcoes']})": row["id_rota"]
            for _, row in _df.iterrows()
        }
        selector_rotas = mo.ui.multiselect(options=_opts, label="Linhas visíveis no mapa")
        btn_animacao_rota = mo.ui.button(label="▶  Gerar mapa animado", kind="success")
    return btn_animacao_rota, selector_rotas


@app.cell
def _(btn_animacao_rota, consulta, disponiveis, mo, selector_rotas, tem_paradas):
    import plotly.graph_objects as _go

    def _decode_poly(enc: str) -> list:
        """Google Maps encoded polyline → lista de (lat, lon)."""
        result = []
        lat = lng = 0
        idx = 0
        while idx < len(enc):
            for which in (0, 1):
                shift = val = 0
                while True:
                    b = ord(enc[idx]) - 63
                    idx += 1
                    val |= (b & 0x1F) << shift
                    shift += 5
                    if b < 32:
                        break
                val = -(val >> 1) if (val & 1) else (val >> 1)
                if which == 0:
                    lat += val
                else:
                    lng += val
            result.append((lat / 1e5, lng / 1e5))
        return result

    _CORES_ROTAS = [
        "#e74c3c", "#3498db", "#2ecc71", "#f39c12", "#9b59b6",
        "#1abc9c", "#e67e22", "#c0392b", "#16a085", "#8e44ad",
        "#d35400", "#2980b9", "#27ae60", "#f1c40f", "#7d3c98",
    ]

    if selector_rotas is None or not selector_rotas.value:
        mapa_selecao_rotas = mo.callout(
            mo.md("Selecione ao menos uma linha no painel à direita para visualizá-la no mapa."),
            kind="info",
        )
    else:
        _ids = selector_rotas.value
        _ids_in = ", ".join(f"'{r}'" for r in _ids)
        _cor_map = {rid: _CORES_ROTAS[i % len(_CORES_ROTAS)] for i, rid in enumerate(_ids)}
        _traces = []
        _tem_forma = "dim_forma" in disponiveis

        # Geometria precisa via dim_forma (encoded polylines por viagem/direção)
        if _tem_forma:
            _formas = consulta(f"""
                SELECT r.id_rota, r.nome_curto, r.nome_rota, r.id_direcao, r.descricao_direcao,
                       f.geometria_codificada
                FROM dim_rota r
                JOIN dim_forma f ON f.id_viagem = r.id_viagem
                WHERE r.id_rota IN ({_ids_in})
                QUALIFY ROW_NUMBER() OVER (PARTITION BY r.id_rota, r.id_direcao ORDER BY r.rota_sk) = 1
                ORDER BY r.nome_curto, r.id_direcao
            """)
            for _, _row in _formas.iterrows():
                _cor = _cor_map.get(str(_row["id_rota"]), "#7f8c8d")
                _coords = _decode_poly(str(_row["geometria_codificada"]))
                if not _coords:
                    continue
                _traces.append(_go.Scattermap(
                    lat=[c[0] for c in _coords],
                    lon=[c[1] for c in _coords],
                    mode="lines",
                    line=dict(color=_cor, width=4 if _row["id_direcao"] == 0 else 2),
                    opacity=0.9 if _row["id_direcao"] == 0 else 0.55,
                    name=f"Linha {_row['nome_curto']} — {_row['descricao_direcao']}",
                    hovertemplate=(f"<b>Linha {_row['nome_curto']}</b> {_row['descricao_direcao']}"
                                   f"<br>{_row['nome_rota']}<extra></extra>"),
                    showlegend=True,
                ))

        # Paradas e (se sem dim_forma) polylines via stops
        if tem_paradas:
            _paradas_ord = consulta(f"""
                SELECT p.latitude, p.longitude, p.nome AS parada,
                       r.nome_curto, r.id_rota, r.id_direcao, r.descricao_direcao, r.nome_rota,
                       pr.posicao
                FROM dim_parada_rota pr
                JOIN dim_parada p ON p.id_parada = pr.id_parada
                JOIN dim_rota r ON r.id_rota = pr.id_rota AND r.id_viagem = pr.id_viagem
                WHERE pr.id_rota IN ({_ids_in})
                QUALIFY ROW_NUMBER() OVER (
                    PARTITION BY r.id_rota, r.id_direcao, pr.posicao ORDER BY r.rota_sk
                ) = 1
                ORDER BY r.nome_curto, r.id_direcao, pr.posicao
            """)
            for (_rid, _direcao), _grp in _paradas_ord.groupby(["id_rota", "id_direcao"]):
                _cor = _cor_map.get(str(_rid), "#7f8c8d")
                _nc = _grp["nome_curto"].iloc[0]
                _descdir = _grp["descricao_direcao"].iloc[0]
                _nome_r = _grp["nome_rota"].iloc[0]
                if not _tem_forma:
                    _traces.append(_go.Scattermap(
                        lat=_grp["latitude"].tolist(),
                        lon=_grp["longitude"].tolist(),
                        mode="lines",
                        line=dict(color=_cor, width=4 if _direcao == 0 else 2),
                        opacity=0.9 if _direcao == 0 else 0.55,
                        name=f"Linha {_nc} — {_descdir}",
                        hovertemplate=f"<b>Linha {_nc}</b> {_descdir}<br>{_nome_r}<extra></extra>",
                        showlegend=True,
                    ))
                _traces.append(_go.Scattermap(
                    lat=_grp["latitude"].tolist(),
                    lon=_grp["longitude"].tolist(),
                    mode="markers",
                    marker=dict(size=7, color=_cor, opacity=0.75),
                    name=f"Paradas {_nc} {_descdir}",
                    text=_grp["parada"].tolist(),
                    hovertemplate="<b>%{text}</b><br>Linha " + _nc + " " + _descdir + "<extra></extra>",
                    showlegend=False,
                ))

        if _traces:
            _fig_r = _go.Figure(data=_traces)
            _fig_r.update_layout(
                map=dict(style="carto-positron", zoom=12, center={"lat": -22.0175, "lon": -47.8908}),
                margin={"r": 0, "t": 0, "l": 0, "b": 0},
                height=600,
                legend=dict(
                    bgcolor="rgba(255,255,255,0.92)", borderwidth=1,
                    x=0.0, y=1.0, xanchor="left", yanchor="top",
                    font=dict(size=12),
                ),
            )
            mapa_selecao_rotas = _fig_r
        else:
            mapa_selecao_rotas = mo.callout(
                mo.md("Nenhuma geometria disponível. Carregue dados GTFS com `tools/bus` + `make etl`."),
                kind="warn",
            )

    nota_animacao_rota = (
        mo.callout(
            mo.md("Acesse a aba **Posição dos veículos** e selecione a linha desejada na animação."),
            kind="success",
        )
        if btn_animacao_rota is not None and (btn_animacao_rota.value or 0) > 0
        else mo.md("")
    )
    return mapa_selecao_rotas, nota_animacao_rota


@app.cell
def _(datas_disponiveis, mo):
    _datas = sorted(datas_disponiveis["data"].unique())
    animacao_dia = mo.ui.dropdown(
        options={str(d): d for d in _datas},
        value=str(_datas[-1]),
        label="Dia",
    )
    btn_gerar_animacao = mo.ui.button(label="Gerar animação", kind="success")
    return animacao_dia, btn_gerar_animacao


@app.cell
def _(animacao_dia, consulta, mo, tem_rotas):
    from pathlib import Path as _Path

    _dia = animacao_dia.value
    _jsonl = (
        _Path(__file__).parent.parent / "collectors" / "data" / "raw" / "vehicles"
        / f"year={_dia.year}" / f"month={_dia.month:02d}" / f"day={_dia.day:02d}" / "vehicles.jsonl"
    )
    _rotas_opts = {"Todas as linhas": None}
    animacao_rota_trips: dict = {}

    if _jsonl.exists():
        _trips_df = consulta(f"""
            SELECT DISTINCT
                CAST(route_id AS VARCHAR) AS route_id,
                CAST(trip_id  AS VARCHAR) AS trip_id
            FROM read_json_auto('{_jsonl.as_posix()}')
        """)
        for _rid, _grp in _trips_df.groupby("route_id"):
            animacao_rota_trips[str(_rid)] = _grp["trip_id"].tolist()
        _rotas_opts.update({f"Linha {rid}": rid for rid in sorted(animacao_rota_trips)})
    elif tem_rotas:
        _vw = consulta("SELECT id_rota, id_viagem FROM vw_rota_viagem")
        _lb = consulta(
            "SELECT id_rota, ANY_VALUE(rota || ' — ' || COALESCE(nome_rota, '')) AS rotulo "
            "FROM vw_rota_viagem GROUP BY 1 ORDER BY 2"
        )
        for _rid, _grp in _vw.groupby("id_rota"):
            animacao_rota_trips[str(_rid)] = _grp["id_viagem"].tolist()
        _rotas_opts.update({row["rotulo"]: row["id_rota"] for _, row in _lb.iterrows()})

    animacao_rota = mo.ui.dropdown(
        options=_rotas_opts,
        value="Todas as linhas",
        label="Linha (opcional)",
    )
    return animacao_rota, animacao_rota_trips


@app.cell
def _(animacao_dia, animacao_rota, animacao_rota_trips, btn_gerar_animacao, consulta, mo, tem_paradas):
    import numpy as _np
    import plotly.graph_objects as _go

    if btn_gerar_animacao.value == 0:
        mapa_animado = mo.callout(
            mo.md("Configure o **Dia** e **Linha** acima e clique em **Gerar animação** para calcular os frames."),
            kind="info",
        )
    else:
        _N = 2
        _FRAME_MS = 100

        _dia_str = str(animacao_dia.value)
        _rota_id = animacao_rota.value
        if _rota_id is not None:
            _trips = animacao_rota_trips.get(str(_rota_id), [])
            _trips_in = ", ".join(f"'{t}'" for t in _trips)
            _rota_cond = f" AND f.id_viagem IN ({_trips_in})" if _trips_in else " AND FALSE"
        else:
            _rota_cond = ""

        _route_lats = _route_lons = _route_percs = None
        if tem_paradas and _rota_id is not None:
            _rota_geo = consulta(f"""
                WITH melhor_viagem AS (
                    SELECT id_viagem
                    FROM dim_parada_rota
                    WHERE id_rota = '{_rota_id}'
                    GROUP BY id_viagem
                    ORDER BY COUNT(*) DESC
                    LIMIT 1
                )
                SELECT p.latitude, p.longitude, pr.posicao
                FROM dim_parada_rota pr
                JOIN dim_parada p ON p.id_parada = pr.id_parada
                JOIN melhor_viagem mv ON mv.id_viagem = pr.id_viagem
                WHERE pr.id_rota = '{_rota_id}'
                ORDER BY pr.posicao
            """)
            if len(_rota_geo) >= 2:
                _lts = _rota_geo["latitude"].to_numpy(dtype=float)
                _lns = _rota_geo["longitude"].to_numpy(dtype=float)
                _dlat = _np.radians(_np.diff(_lts))
                _dlon = _np.radians(_np.diff(_lns))
                _a = (_np.sin(_dlat / 2) ** 2
                      + _np.cos(_np.radians(_lts[:-1])) * _np.cos(_np.radians(_lts[1:]))
                      * _np.sin(_dlon / 2) ** 2)
                _cum = _np.concatenate([[0.0], _np.cumsum(2 * 6371000 * _np.arcsin(_np.sqrt(_np.clip(_a, 0, 1))))])
                _route_percs = _cum / _cum[-1] * 100.0 if _cum[-1] > 0 else _np.linspace(0, 100, len(_lts))
                _route_lats = _lts
                _route_lons = _lns
        _use_route_geo = _route_percs is not None

        _df = consulta(f"""
            WITH ranked AS (
                SELECT ROUND(f.latitude, 4) AS latitude, ROUND(f.longitude, 4) AS longitude,
                       ROUND(f.atraso_seg / 60.0, 1) AS atraso_min,
                       CAST(f.perc_percorrido AS DOUBLE) AS perc_percorrido,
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
                WHERE d.data_completa = DATE '{_dia_str}'{_rota_cond}
            )
            SELECT latitude, longitude, atraso_min, perc_percorrido, momento, momento_id, id_veiculo
            FROM ranked WHERE rn = 1
            ORDER BY momento_id, id_veiculo
        """)

        if _df.empty:
            mapa_animado = mo.md("Sem dados para o dia e filtros selecionados.")
        else:
            _real: dict = {}
            _mom_to_rot: dict = {}
            for _r in _df.to_dict("records"):
                _mid = int(_r["momento_id"])
                _v = str(_r["id_veiculo"])
                if _mid not in _real:
                    _real[_mid] = {}
                    _mom_to_rot[_mid] = str(_r["momento"])
                _p_raw = _r["perc_percorrido"]
                _p = float(_p_raw) if (_p_raw is not None and _p_raw == _p_raw) else 50.0
                _real[_mid][_v] = (float(_r["latitude"]), float(_r["longitude"]),
                                    float(_r["atraso_min"]), _p)

            _momentos = sorted(_real.keys())
            _all_v = sorted({v for d in _real.values() for v in d})

            _colorscale = [
                [0.00, "#00c853"], [0.10, "#00c853"],
                [0.10, "#ffd600"], [0.30, "#ffd600"],
                [0.30, "#ff6d00"], [0.50, "#ff6d00"],
                [0.50, "#d50000"], [1.00, "#d50000"],
            ]
            _colorbar = dict(
                title=dict(text="Atraso (min)", side="right"),
                thickness=14, len=0.6,
                tickvals=[0, 2, 5, 10], ticktext=["0", "2", "5", "≥10"],
                bgcolor="rgba(255,255,255,0.85)", borderwidth=0, x=1.0,
            )

            _last_lat: dict = {}
            _last_lon: dict = {}
            _last_dl: dict = {}
            _frames = []
            _slider_steps = []

            for _i, _mid in enumerate(_momentos):
                _curr = _real[_mid]
                _nxt = _real[_momentos[_i + 1]] if _i + 1 < len(_momentos) else {}
                for _v, _p in _curr.items():
                    _last_lat[_v] = _p[0]; _last_lon[_v] = _p[1]; _last_dl[_v] = _p[2]

                for _s in range(_N):
                    _alpha = _s / _N
                    _fname = f"{_mid}|{_s}"
                    _lats, _lons, _dels, _ids = [], [], [], []

                    for _v in _all_v:
                        _cp = _curr.get(_v)
                        _cnx = _nxt.get(_v)
                        if _cp is not None and _cnx is not None and _alpha > 0:
                            _pi = _cp[3] + _alpha * (_cnx[3] - _cp[3])
                            if _use_route_geo:
                                _lt = float(_np.interp(_pi, _route_percs, _route_lats))
                                _ln = float(_np.interp(_pi, _route_percs, _route_lons))
                            else:
                                _lt = _cp[0] + _alpha * (_cnx[0] - _cp[0])
                                _ln = _cp[1] + _alpha * (_cnx[1] - _cp[1])
                            _dl = _cp[2] + _alpha * (_cnx[2] - _cp[2])
                        elif _cp is not None:
                            if _use_route_geo:
                                _lt = float(_np.interp(_cp[3], _route_percs, _route_lats))
                                _ln = float(_np.interp(_cp[3], _route_percs, _route_lons))
                            else:
                                _lt, _ln = _cp[0], _cp[1]
                            _dl = _cp[2]
                        elif _v in _last_lat:
                            _lt, _ln, _dl = _last_lat[_v], _last_lon[_v], _last_dl[_v]
                        else:
                            _lt, _ln, _dl = None, None, 0.0

                        _lats.append(_lt); _lons.append(_ln)
                        _dels.append(_dl); _ids.append(_v)

                    _frames.append(_go.Frame(
                        data=[_go.Scattermap(
                            lat=_lats, lon=_lons,
                            mode="markers",
                            marker=dict(
                                size=14, color=_dels, colorscale=_colorscale,
                                cmin=0, cmax=10, showscale=True, colorbar=_colorbar, opacity=0.92,
                            ),
                            text=_ids,
                            customdata=[[d] for d in _dels],
                            hovertemplate="<b>Veículo %{text}</b><br>Atraso: <b>%{customdata[0]:.1f} min</b><extra></extra>",
                            showlegend=False,
                        )],
                        traces=[0],
                        name=_fname,
                    ))
                    _slider_steps.append(dict(
                        args=[[_fname], {"frame": {"duration": _FRAME_MS, "redraw": True},
                                         "mode": "immediate", "transition": {"duration": 0}}],
                        label=_mom_to_rot[_mid] if _s == 0 else "",
                        method="animate",
                    ))

            _init_data = [_frames[0].data[0]]
            if _use_route_geo:
                _init_data.append(_go.Scattermap(
                    lat=_route_lats.tolist(), lon=_route_lons.tolist(),
                    mode="lines+markers",
                    line=dict(color="#1976D2", width=3),
                    marker=dict(size=5, color="#1976D2", opacity=0.65),
                    opacity=0.5,
                    hoverinfo="skip",
                    showlegend=False,
                ))

            _fig = _go.Figure(data=_init_data, frames=_frames)
            _fig.update_layout(
                map=dict(style="carto-positron", zoom=12, center={"lat": -22.0175, "lon": -47.8908}),
                margin={"r": 0, "t": 0, "l": 0, "b": 64},
                height=720,
                paper_bgcolor="#f8f8f8",
                updatemenus=[dict(
                    type="buttons",
                    showactive=False,
                    buttons=[
                        dict(
                            label="▶  Play",
                            method="animate",
                            args=[None, {"frame": {"duration": _FRAME_MS, "redraw": True},
                                         "fromcurrent": True, "transition": {"duration": 0}}],
                        ),
                        dict(
                            label="⏸  Pause",
                            method="animate",
                            args=[[None], {"frame": {"duration": 0, "redraw": False},
                                           "mode": "immediate", "transition": {"duration": 0}}],
                        ),
                    ],
                    direction="left", pad={"r": 8, "t": 8},
                    x=0.0, y=0, xanchor="left", yanchor="top",
                    bgcolor="rgba(255,255,255,0.92)", bordercolor="#d0d0d0",
                    borderwidth=1, font=dict(size=13, color="#333"),
                )],
                sliders=[dict(
                    steps=_slider_steps,
                    active=0,
                    currentvalue=dict(
                        prefix="Horário: ", visible=True, xanchor="center",
                        font=dict(size=14, color="#333", family="monospace"),
                    ),
                    pad={"b": 10, "t": 8}, len=0.86, x=0.14, y=0,
                    bgcolor="#eeeeee", activebgcolor="#bdbdbd",
                    bordercolor="#cccccc", borderwidth=1, tickwidth=0,
                    font=dict(size=10, color="#888"),
                )],
            )
            mapa_animado = _fig
    return (mapa_animado,)


@app.cell(hide_code=True)
def _(
    animacao_dia,
    animacao_rota,
    btn_animacao_rota,
    btn_gerar_animacao,
    graf_atraso_15min,
    graf_atraso_heatmap,
    graf_atraso_percurso,
    graf_atraso_ranking,
    graf_setores,
    graf_categoria,
    graf_chuva_atraso,
    graf_clima_serie,
    graf_condicao_atraso,
    graf_condicoes,
    graf_direcao,
    graf_dispersao_clima,
    graf_dispersao_viagem,
    graf_hist_viagem,
    graf_prog_obs,
    graf_regiao_chuva,
    graf_regioes,
    graf_tempo_acumulado,
    graf_viagens_hora,
    mapa_animado,
    mapa_itinerarios,
    mapa_posicoes,
    mapa_regioes,
    mapa_selecao_rotas,
    mapa_setores,
    mo,
    nota_animacao_rota,
    regiao_detalhe,
    selector_rotas,
    tabela_rotas,
    tabela_veiculos,
    tem_rotas,
):
    _abas = {
        "Posição dos veículos": mo.vstack([
            mo.hstack([graf_atraso_heatmap, graf_atraso_15min], widths="equal"),
            mo.hstack([graf_categoria, graf_atraso_percurso, graf_atraso_ranking], widths="equal"),
            mo.hstack([mapa_posicoes, graf_direcao], widths=[3, 2]),
        ]),
        "Animação": mo.vstack([
            mo.md("### Animação da frota ao longo do tempo"),
            mo.hstack([animacao_dia, animacao_rota, btn_gerar_animacao], justify="start", gap=2),
            mapa_animado,
        ]),
        "Região → setor censitário": mo.vstack([
            mo.md("Roll-up / drill-down na hierarquia geográfica de **fact_posicao_veiculo**: "
                  "`dim_regiao_cidade` (outrigger) → `dim_setor_censitario`."),
            mo.hstack([graf_regioes, regiao_detalhe], widths=[3, 1], align="center"),
            mo.hstack([graf_setores, mapa_setores], widths="equal"),
        ]),
        "Viagens": mo.vstack([
            mo.hstack([graf_hist_viagem, graf_dispersao_viagem, graf_viagens_hora], widths="equal"),
            tabela_veiculos,
        ]),
        "Clima horário": mo.vstack([
            graf_clima_serie,
            mo.hstack([graf_condicoes, mapa_regioes], widths=[2, 3]),
        ]),
        "Clima × atraso": mo.vstack([
            mo.md("Drill-across entre **fact_posicao_veiculo** e **fact_clima_horario** pelas dimensões conformadas "
                  "`dim_tempo` (hora) e `dim_regiao_cidade`."),
            mo.hstack([graf_chuva_atraso, graf_condicao_atraso], widths="equal"),
            mo.hstack([graf_dispersao_clima, graf_regiao_chuva], widths="equal"),
        ]),
    }
    if tem_rotas:
        _abas["Rotas e itinerários"] = mo.vstack([
            mo.hstack([
                mapa_selecao_rotas,
                mo.vstack([
                    selector_rotas,
                    btn_animacao_rota,
                    nota_animacao_rota,
                ], gap=1),
            ], widths=[3, 1], align="start"),
            mo.hstack([mapa_itinerarios, graf_tempo_acumulado], widths="equal"),
            graf_prog_obs,
            tabela_rotas,
        ])
    else:
        _abas["Rotas e itinerários"] = mo.callout(
            mo.md("`dim_rota`, `dim_horario`, `dim_parada` e `dim_parada_rota` não foram carregadas. "
                  "Gere os Parquets com `tools/bus` (pasta `tools/bus/data/`) e rode `make etl`."),
            kind="info",
        )
    mo.ui.tabs({nome: mo.lazy(conteudo, show_loading_indicator=True) for nome, conteudo in _abas.items()})
    return


if __name__ == "__main__":
    app.run()
