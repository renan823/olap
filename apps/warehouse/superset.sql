-- Dataset viagems
SELECT vi.*, t.periodo_dia, t.hora, t.dia_semana_nome, t.eh_fim_semana, v.vehicle_id
FROM fact_viagem vi
JOIN dim_tempo t   ON t.tempo_sk = vi.tempo_sk
JOIN dim_veiculo v ON v.veiculo_sk = vi.veiculo_sk

-- Dataset posicoes
SELECT p.snapshot_ts, p.lat, p.lng, p.heading, p.delay_min, p.delay_seg,
       p.perc_travelled, p.start_time, p.trip_id,
       t.data_completa, t.hora, t.periodo_dia, t.dia_semana_nome,
       t.eh_fim_semana, t.bucket_15min_label,
       v.vehicle_id, b.nome AS bairro,
       f.categoria_atraso, f.eh_chegando, f.direcao_cardinal,
       r.route_id, r.short_name, r.route_name, r.direction_desc
FROM fact_posicao_veiculo p
JOIN dim_tempo t         ON t.tempo_sk = p.tempo_sk
JOIN dim_veiculo v       ON v.veiculo_sk = p.veiculo_sk
JOIN dim_bairro b        ON b.bairro_sk = p.bairro_sk
JOIN dim_flags_veiculo f ON f.flags_sk = p.flags_sk
LEFT JOIN (SELECT DISTINCT trip_id, route_id, short_name, route_name, direction_desc
           FROM dim_rota) r ON r.trip_id = p.trip_id

-- Dataset voronoi_bairros
SELECT v.bairro_sk, v.nome, v.tipo_osm, v.parte, v.poligono,
       COALESCE(a.n_capturas, 0) AS n_capturas,
       a.atraso_medio_min
FROM dim_bairro_voronoi v
LEFT JOIN (
    SELECT bairro_sk, COUNT(*) AS n_capturas, AVG(delay_min) AS atraso_medio_min
    FROM fact_posicao_veiculo
    GROUP BY bairro_sk
) a ON a.bairro_sk = v.bairro_sk