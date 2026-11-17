#!/usr/bin/env python3
"""
Teste: atribuição de bairro por polígono (OpenStreetMap) x centroide mais próximo.

O que o script faz
  1. Lê os 197 bairros limpos (apps/adresses/data/neighborhoods_clean.parquet) e,
     pelo JSON bruto, descobre quais são vias/relações (têm limite) e quais são nós.
  2. Consulta a Overpass API pedindo a GEOMETRIA (out geom) dessas vias e relações.
  3. Monta os polígonos (relações: junta os trechos "outer" em anéis fechados).
  4. Para cada parada (stops.parquet) e cada posição distinta de ônibus
     (bus/data/2*.parquet), compara:
       - método atual: bairro de centroide mais próximo (Haversine);
       - método proposto: bairro cujo polígono contém o ponto.
  5. Imprime o resumo e grava os detalhes em CSV.

Não altera nenhum arquivo do projeto. Saída em teste_poligonos/ (pasta atual).

Uso (a partir da raiz do repositório):
  python teste_bairros_poligonos.py
  python teste_bairros_poligonos.py --repo /caminho/para/olap-main
  python teste_bairros_poligonos.py --overpass-json resposta.json   # reusa uma resposta salva

Dependências: pandas e pyarrow (já usadas no projeto) e requests.
"""
import argparse
import csv
import glob
import json
import math
import os
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
R_TERRA_KM = 6371.0


# ---------------------------------------------------------------------------
# Leitura dos dados do repositório
# ---------------------------------------------------------------------------

def ler_parquet(caminho):
    """Retorna lista de dicionários. Usa pandas/pyarrow."""
    import pandas as pd
    return pd.read_parquet(caminho).to_dict("records")


def carregar_bairros(repo):
    dados = repo / "apps" / "adresses" / "data"
    limpos = ler_parquet(dados / "neighborhoods_clean.parquet")
    brutos = json.load(open(dados / "neighborhoods_osm.json", encoding="utf-8"))
    # osm_id não é único entre tipos (nó, via e relação podem ter o mesmo número);
    # usamos (osm_id, nome) para recuperar o tipo com segurança.
    tipo = {(r["osm_id"], r["nome"]): r["osm_type"] for r in brutos}
    for b in limpos:
        b["osm_type"] = tipo.get((int(b["osm_id"]), b["nome"]))
    sem_tipo = [b["nome"] for b in limpos if b["osm_type"] is None]
    if sem_tipo:
        print(f"AVISO: {len(sem_tipo)} bairros sem tipo OSM identificado: {sem_tipo[:5]}")
    return limpos


def carregar_paradas(repo):
    caminho = repo / "apps" / "bus" / "data" / "stops.parquet"
    return [{"id": str(r["stop_id"]), "lat": float(r["lat"]), "lng": float(r["lng"])}
            for r in ler_parquet(caminho)]


def carregar_posicoes(repo):
    """Posições distintas (lat, lng) de todos os snapshots de ônibus."""
    vistos = set()
    for f in sorted(glob.glob(str(repo / "apps" / "bus" / "data" / "2*.parquet"))):
        for r in ler_parquet(f):
            vistos.add((round(float(r["lat"]), 6), round(float(r["lng"]), 6)))
    return [{"id": f"{lat},{lng}", "lat": lat, "lng": lng} for lat, lng in sorted(vistos)]


# ---------------------------------------------------------------------------
# Overpass
# ---------------------------------------------------------------------------

def consultar_overpass(bairros, saida):
    import requests
    vias = [str(int(b["osm_id"])) for b in bairros if b["osm_type"] == "way"]
    rels = [str(int(b["osm_id"])) for b in bairros if b["osm_type"] == "relation"]
    partes = []
    if vias:
        partes.append(f"way(id:{','.join(vias)});")
    if rels:
        partes.append(f"relation(id:{','.join(rels)});")
    consulta = f"[out:json][timeout:120];({''.join(partes)});out geom tags;"
    for tentativa in range(3):
        resp = requests.post(OVERPASS_URL, data={"data": consulta}, timeout=180,
                             headers={"User-Agent": "olap-scc0245/teste-poligonos"})
        if resp.status_code == 200:
            break
        print(f"Overpass respondeu {resp.status_code}; nova tentativa em 20 s...")
        time.sleep(20)
    resp.raise_for_status()
    dados = resp.json()
    (saida / "overpass_resposta.json").write_text(json.dumps(dados), encoding="utf-8")
    return dados


# ---------------------------------------------------------------------------
# Geometria (sem dependências externas)
# ---------------------------------------------------------------------------

def juntar_aneis(trechos):
    """Junta trechos de linha (listas de (lat, lng)) em anéis fechados."""
    trechos = [list(t) for t in trechos if len(t) >= 2]
    aneis = []
    while trechos:
        anel = trechos.pop(0)
        mudou = True
        while anel[0] != anel[-1] and mudou:
            mudou = False
            for i, t in enumerate(trechos):
                if t[0] == anel[-1]:
                    anel += t[1:]
                elif t[-1] == anel[-1]:
                    anel += t[::-1][1:]
                elif t[-1] == anel[0]:
                    anel = t[:-1] + anel
                elif t[0] == anel[0]:
                    anel = t[::-1][:-1] + anel
                else:
                    continue
                trechos.pop(i)
                mudou = True
                break
        if anel[0] == anel[-1] and len(anel) >= 4:
            aneis.append(anel)
    return aneis


def montar_poligonos(dados):
    """Retorna {(tipo, osm_id): [anéis externos]} (furos são ignorados)."""
    poligonos = {}
    for el in dados.get("elements", []):
        if el["type"] == "way" and el.get("geometry"):
            anel = [(p["lat"], p["lon"]) for p in el["geometry"]]
            if anel[0] == anel[-1] and len(anel) >= 4:
                poligonos[("way", el["id"])] = [anel]
        elif el["type"] == "relation":
            trechos = [[(p["lat"], p["lon"]) for p in m["geometry"]]
                       for m in el.get("members", [])
                       if m.get("type") == "way" and m.get("role") in ("outer", "")
                       and m.get("geometry")]
            aneis = juntar_aneis(trechos)
            if aneis:
                poligonos[("relation", el["id"])] = aneis
    return poligonos


def caixa(anel):
    lats = [p[0] for p in anel]
    lngs = [p[1] for p in anel]
    return min(lats), max(lats), min(lngs), max(lngs)


def dentro(lat, lng, anel):
    """Ray casting: True se (lat, lng) está dentro do anel."""
    resultado = False
    n = len(anel)
    j = n - 1
    for i in range(n):
        yi, xi = anel[i]
        yj, xj = anel[j]
        if (yi > lat) != (yj > lat):
            x = (xj - xi) * (lat - yi) / (yj - yi) + xi
            if lng < x:
                resultado = not resultado
        j = i
    return resultado


def haversine_km(lat1, lng1, lat2, lng2):
    f1, f2 = math.radians(lat1), math.radians(lat2)
    df, dl = f2 - f1, math.radians(lng2 - lng1)
    a = math.sin(df / 2) ** 2 + math.cos(f1) * math.cos(f2) * math.sin(dl / 2) ** 2
    return 2 * R_TERRA_KM * math.asin(math.sqrt(a))


def area_aprox_km2(anel):
    """Área aproximada (projeção equiretangular local), para desempates."""
    lat0 = math.radians(sum(p[0] for p in anel) / len(anel))
    pts = [(math.radians(p[1]) * math.cos(lat0) * R_TERRA_KM, math.radians(p[0]) * R_TERRA_KM)
           for p in anel]
    s = sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(pts, pts[1:]))
    return abs(s) / 2


# ---------------------------------------------------------------------------
# Comparação
# ---------------------------------------------------------------------------

def comparar(pontos, bairros, poligonos):
    alvos = []
    for b in bairros:
        aneis = poligonos.get((b["osm_type"], int(b["osm_id"])), [])
        alvos.append({
            "nome": b["nome"], "lat": float(b["latitude"]), "lng": float(b["longitude"]),
            "aneis": [(caixa(a), a, area_aprox_km2(a)) for a in aneis],
        })
    linhas = []
    for p in pontos:
        dist, prox = min((haversine_km(p["lat"], p["lng"], a["lat"], a["lng"]), a["nome"])
                         for a in alvos)
        contem = []
        for a in alvos:
            for (la0, la1, ln0, ln1), anel, area in a["aneis"]:
                if la0 <= p["lat"] <= la1 and ln0 <= p["lng"] <= ln1 and dentro(p["lat"], p["lng"], anel):
                    contem.append((area, a["nome"]))
                    break
        contem.sort()  # se houver sobreposição, fica o menor polígono
        por_poligono = contem[0][1] if contem else None
        linhas.append({
            "id": p["id"], "lat": p["lat"], "lng": p["lng"],
            "bairro_centroide": prox, "dist_centroide_km": round(dist, 3),
            "bairro_poligono": por_poligono or "",
            "qtd_poligonos": len(contem),
            "situacao": ("fora de polígonos" if not contem else
                         "concorda" if por_poligono == prox else "diverge"),
        })
    return linhas


def resumir(titulo, linhas):
    n = len(linhas)
    c = Counter(l["situacao"] for l in linhas)
    sobre = sum(1 for l in linhas if l["qtd_poligonos"] > 1)
    dentro_n = n - c["fora de polígonos"]
    pct = lambda x, base: f"{100 * x / base:.1f}%" if base else "-"
    print(f"\n== {titulo}: {n} pontos")
    print(f"  dentro de algum polígono : {dentro_n} ({pct(dentro_n, n)})")
    print(f"    concorda com centroide : {c['concorda']} ({pct(c['concorda'], dentro_n)} dos que estão dentro)")
    print(f"    diverge do centroide   : {c['diverge']} ({pct(c['diverge'], dentro_n)} dos que estão dentro)")
    print(f"    em mais de um polígono : {sobre}")
    print(f"  fora de todos os polígonos: {c['fora de polígonos']} ({pct(c['fora de polígonos'], n)})")
    div = [l for l in linhas if l["situacao"] == "diverge"]
    if div:
        print("  exemplos de divergência (centroide -> polígono):")
        for l in div[:5]:
            print(f"    {l['bairro_centroide']} -> {l['bairro_poligono']} "
                  f"(dist. ao centroide {l['dist_centroide_km']} km)")


def gravar_csv(caminho, linhas):
    with open(caminho, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(linhas[0]))
        w.writeheader()
        w.writerows(linhas)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", type=Path, default=Path("."), help="raiz do repositório (olap-main)")
    ap.add_argument("--overpass-json", type=Path, help="usar uma resposta da Overpass já salva")
    ap.add_argument("--saida", type=Path, default=Path("teste_poligonos"))
    args = ap.parse_args()
    args.saida.mkdir(exist_ok=True)

    bairros = carregar_bairros(args.repo)
    tipos = Counter(b["osm_type"] for b in bairros)
    print(f"Bairros limpos: {len(bairros)} -> {dict(tipos)}")

    if args.overpass_json:
        dados = json.load(open(args.overpass_json, encoding="utf-8"))
    else:
        print("Consultando a Overpass API (pode levar alguns segundos)...")
        dados = consultar_overpass(bairros, args.saida)

    poligonos = montar_poligonos(dados)
    esperados = tipos.get("way", 0) + tipos.get("relation", 0)
    print(f"Polígonos válidos montados: {len(poligonos)} de {esperados} vias/relações")
    faltando = [b["nome"] for b in bairros if b["osm_type"] in ("way", "relation")
                and (b["osm_type"], int(b["osm_id"])) not in poligonos]
    if faltando:
        print(f"  sem polígono fechado: {faltando[:8]}{' ...' if len(faltando) > 8 else ''}")

    paradas = comparar(carregar_paradas(args.repo), bairros, poligonos)
    posicoes = comparar(carregar_posicoes(args.repo), bairros, poligonos)
    resumir("Paradas", paradas)
    resumir("Posições distintas de ônibus", posicoes)
    gravar_csv(args.saida / "paradas.csv", paradas)
    gravar_csv(args.saida / "posicoes.csv", posicoes)
    print(f"\nDetalhes gravados em {args.saida}/paradas.csv e {args.saida}/posicoes.csv")


if __name__ == "__main__":
    sys.exit(main())