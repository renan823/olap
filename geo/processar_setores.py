#!/usr/bin/env python3
"""
Processamento e recorte dos Setores Censitários do IBGE (Censo 2022) exclusivamente para São Carlos, SP.

Objetivo:
  - Filtrar os 476 setores de São Carlos a partir dos arquivos do estado de SP (132MB).
  - Gerar arquivos leves (< 2MB) que podem ser commitados e enviados ao GitHub (limite de 100MB).
  - Associar os setores aos bairros oficiais para o Data Warehouse.

Entrada : SP_setores_CD2022.shp, SP_setores_CD2022.dbf, SP_setores_CD2022.shx
Saídas  : geo/data/setores_sao_carlos.parquet
          geo/data/setores_sao_carlos.shp (e .dbf, .shx)
"""

import json
import struct
import sys
from pathlib import Path
import numpy as np
import pandas as pd

DIRETORIO_RAIZ = Path(__file__).parent.parent
DIRETORIO_DADOS = Path(__file__).parent / "data"

ARQUIVO_SHP = DIRETORIO_RAIZ / "SP_setores_CD2022.shp"
ARQUIVO_DBF = DIRETORIO_RAIZ / "SP_setores_CD2022.dbf"
ARQUIVO_SHX = DIRETORIO_RAIZ / "SP_setores_CD2022.shx"

ARQUIVO_BAIRROS = DIRETORIO_DADOS / "bairros_limpos.parquet"
if not ARQUIVO_BAIRROS.exists():
    ARQUIVO_BAIRROS = DIRETORIO_DADOS / "neighborhoods_clean.parquet"

ARQUIVO_SAIDA_PARQUET = DIRETORIO_DADOS / "setores_sao_carlos.parquet"
ARQUIVO_SAIDA_SHP = DIRETORIO_DADOS / "setores_sao_carlos.shp"
ARQUIVO_SAIDA_DBF = DIRETORIO_DADOS / "setores_sao_carlos.dbf"
ARQUIVO_SAIDA_SHX = DIRETORIO_DADOS / "setores_sao_carlos.shx"

# Código oficial do IBGE para o município de São Carlos (7 dígitos no Censo 2022)
CODIGO_MUNICIPIO_SAO_CARLOS = "3548906"


def verificar_arquivos() -> bool:
    """Verifica se os arquivos fonte do IBGE estão presentes."""
    faltando = []
    for arq in [ARQUIVO_SHP, ARQUIVO_DBF, ARQUIVO_SHX]:
        if not arq.exists():
            faltando.append(arq.name)

    if faltando:
        print(f"[ERRO] Arquivos necessários não encontrados na raiz: {', '.join(faltando)}")
        print("Certifique-se de extrair o .shp, .dbf e .shx do arquivo SP_setores_CD2022.zip do IBGE.")
        return False
    return True


def recortar_sao_carlos():
    """Recorta apenas São Carlos a partir dos shapefiles brutos de SP."""
    print("Lendo e filtrando setores censitários de São Carlos...")

    with open(ARQUIVO_SHX, "rb") as f_shx, \
         open(ARQUIVO_SHP, "rb") as f_shp, \
         open(ARQUIVO_DBF, "rb", buffering=2 * 1024 * 1024) as f_dbf:

        # Header do DBF
        cabecalho_dbf = f_dbf.read(32)
        total_registros_sp, tamanho_cabecalho_dbf, tamanho_registro_dbf = struct.unpack("<IHH", cabecalho_dbf[4:12])
        f_dbf.seek(tamanho_cabecalho_dbf)

        # Header do SHX (100 bytes)
        f_shx.seek(100)

        setores = []
        registros_shp_bytes = []
        registros_shx_tuplas = []
        registros_dbf_bytes = []

        for idx in range(total_registros_sp):
            rec_dbf = f_dbf.read(tamanho_registro_dbf)
            rec_shx = f_shx.read(8)

            # CD_MUN fica no offset 93 (7 caracteres)
            cd_mun = rec_dbf[93:100].decode("ascii", errors="ignore").strip()

            if cd_mun == CODIGO_MUNICIPIO_SAO_CARLOS:
                cd_setor = rec_dbf[1:16].decode("ascii", errors="ignore").strip()
                situacao = rec_dbf[16:22].decode("utf-8", errors="ignore").strip()
                area_km2_str = rec_dbf[24:55].decode("ascii", errors="ignore").strip()
                area_km2 = float(area_km2_str) if area_km2_str else 0.0
                nm_mun = rec_dbf[100:150].decode("utf-8", errors="ignore").strip()
                cd_dist = rec_dbf[150:159].decode("ascii", errors="ignore").strip()
                nm_dist = rec_dbf[159:209].decode("utf-8", errors="ignore").strip()
                cd_subdist = rec_dbf[209:220].decode("ascii", errors="ignore").strip()
                nm_subdist = rec_dbf[220:270].decode("utf-8", errors="ignore").strip()
                cd_bairro = rec_dbf[270:283].decode("ascii", errors="ignore").strip()
                nm_bairro_ibge = rec_dbf[283:537].decode("utf-8", errors="ignore").strip()

                # Leitura da geometria no SHP
                offset_palavras, len_palavras = struct.unpack(">II", rec_shx)
                f_shp.seek(offset_palavras * 2)

                # Cabeçalho do registro no SHP: número (4B) e tamanho (4B)
                rec_num, tamanho_conteudo_shp = struct.unpack(">II", f_shp.read(8))
                conteudo_geometria = f_shp.read(tamanho_conteudo_shp * 2)

                # Tipo da geometria (5 = Polygon)
                shape_type, = struct.unpack("<I", conteudo_geometria[0:4])
                caixa = struct.unpack("<dddd", conteudo_geometria[4:36])  # xmin, ymin, xmax, ymax
                num_partes, num_pontos = struct.unpack("<II", conteudo_geometria[36:44])

                # Desempacotar pontos para calcular centroide e WKT
                offset_pts = 44 + 4 * num_partes
                pts = []
                for p_idx in range(num_pontos):
                    px, py = struct.unpack_from("<dd", conteudo_geometria, offset_pts + p_idx * 16)
                    pts.append((px, py))

                lon_centroide = sum(p[0] for p in pts) / len(pts)
                lat_centroide = sum(p[1] for p in pts) / len(pts)

                # Criar representação WKT básica (Polygon)
                wkt = "POLYGON((" + ", ".join(f"{round(p[0], 6)} {round(p[1], 6)}" for p in pts) + "))"

                setores.append({
                    "setor_sk": len(setores) + 1,
                    "cd_setor": cd_setor,
                    "cd_mun": cd_mun,
                    "nome_municipio": nm_mun,
                    "cd_dist": cd_dist,
                    "nome_distrito": nm_dist,
                    "cd_subdist": cd_subdist,
                    "nome_subdist": nm_subdist,
                    "cd_bairro_ibge": cd_bairro,
                    "nome_bairro_ibge": nm_bairro_ibge,
                    "situacao": situacao,
                    "area_km2": area_km2,
                    "longitude_centroide": round(lon_centroide, 6),
                    "latitude_centroide": round(lat_centroide, 6),
                    "geometria_wkt": wkt,
                })

                registros_shp_bytes.append(conteudo_geometria)
                registros_dbf_bytes.append(rec_dbf)

    print(f"Total de setores encontrados em São Carlos: {len(setores)}")
    df_setores = pd.DataFrame(setores)

    # Associar aos bairros locais de São Carlos
    if ARQUIVO_BAIRROS.exists():
        df_bairros = pd.read_parquet(ARQUIVO_BAIRROS)
        df_setores = associar_a_bairros(df_setores, df_bairros)
    else:
        df_setores["bairro_sk"] = None
        df_setores["nome_bairro"] = df_setores["nome_bairro_ibge"].replace("", "Desconhecido")

    # 1. Salvar Parquet filtrado (ultra-leve, ~200 KB)
    DIRETORIO_DADOS.mkdir(exist_ok=True)
    df_setores.to_parquet(ARQUIVO_SAIDA_PARQUET, index=False)
    tamanho_kb = ARQUIVO_SAIDA_PARQUET.stat().st_size / 1024
    print(f"-> Salvo Parquet: {ARQUIVO_SAIDA_PARQUET} ({tamanho_kb:.1f} KB)")

    # 2. Salvar Shapefile recortado de São Carlos (< 1.5 MB)
    salvar_shapefile_sao_carlos(registros_shp_bytes, registros_dbf_bytes)

    return df_setores


def associar_a_bairros(df_setores: pd.DataFrame, df_bairros: pd.DataFrame) -> pd.DataFrame:
    """Associa cada setor censitário ao bairro mais próximo para manter hierarquia."""
    pts_bairro = df_bairros[["latitude", "longitude", "bairro_sk", "nome"]].values
    bairros_lat = pts_bairro[:, 0].astype(float)
    bairros_lon = pts_bairro[:, 1].astype(float)

    sks = []
    nomes = []

    for _, linha in df_setores.iterrows():
        lat_s = linha["latitude_centroide"]
        lon_s = linha["longitude_centroide"]

        # Haversine simplificado para vincular ao bairro de referência
        distancias = (bairros_lat - lat_s) ** 2 + (bairros_lon - lon_s) ** 2
        idx_min = np.argmin(distancias)

        sks.append(int(df_bairros.iloc[idx_min]["bairro_sk"]))
        nomes.append(str(df_bairros.iloc[idx_min]["nome"]))

    df_setores["bairro_sk"] = sks
    df_setores["nome_bairro"] = nomes
    return df_setores


def salvar_shapefile_sao_carlos(registros_shp, registros_dbf):
    """Grava o shapefile (.shp, .dbf, .shx) recortado apenas com São Carlos."""
    total = len(registros_shp)
    if total == 0:
        return

    # 1. Escrever DBF
    with open(ARQUIVO_DBF, "rb") as f_in, open(ARQUIVO_SAIDA_DBF, "wb") as f_out:
        cabecalho = bytearray(f_in.read(961))
        # Atualizar número de registros no cabeçalho DBF (offset 4, 4 bytes)
        struct.pack_into("<I", cabecalho, 4, total)
        f_out.write(cabecalho)
        for rec in registros_dbf:
            f_out.write(rec)
        f_out.write(b"\x1a")  # EOF DBF

    # 2. Escrever SHP e SHX
    with open(ARQUIVO_SHP, "rb") as f_in_shp, \
         open(ARQUIVO_SAIDA_SHP, "wb") as f_out_shp, \
         open(ARQUIVO_SAIDA_SHX, "wb") as f_out_shx:

        cabecalho_shp = bytearray(f_in_shp.read(100))
        # Bounding box aproximado de São Carlos
        # Xmin=-48.15, Ymin=-22.25, Xmax=-47.65, Ymax=-21.75
        struct.pack_into("<dddd", cabecalho_shp, 36, -48.15, -22.25, -47.65, -21.75)

        # Deixar espaço para o cabeçalho
        f_out_shp.write(cabecalho_shp)
        f_out_shx.write(cabecalho_shp)

        offset_palavras = 50  # 100 bytes / 2
        for idx, conteudo in enumerate(registros_shp, start=1):
            tamanho_palavras = len(conteudo) // 2
            # Cabeçalho do registro no SHP (número 1-based, tamanho)
            f_out_shp.write(struct.pack(">II", idx, tamanho_palavras))
            f_out_shp.write(conteudo)

            # Entrada no SHX: offset e tamanho em palavras
            f_out_shx.write(struct.pack(">II", offset_palavras, tamanho_palavras))
            offset_palavras += 4 + tamanho_palavras

        # Atualizar tamanho final nos cabeçalhos SHP e SHX
        tamanho_total_shp_palavras = offset_palavras
        tamanho_total_shx_palavras = 50 + (total * 4)

        f_out_shp.seek(24)
        f_out_shp.write(struct.pack(">I", tamanho_total_shp_palavras))

        f_out_shx.seek(24)
        f_out_shx.write(struct.pack(">I", tamanho_total_shx_palavras))

    tamanho_shp_mb = ARQUIVO_SAIDA_SHP.stat().st_size / (1024 * 1024)
    print(f"-> Salvo Shapefile recortado: {ARQUIVO_SAIDA_SHP} ({tamanho_shp_mb:.2f} MB)")


def main():
    print("=== Recorte dos Setores Censitários de São Carlos (Censo 2022) ===")
    if not verificar_arquivos():
        sys.exit(1)
    recortar_sao_carlos()
    print("\nProcessamento concluído com sucesso!")


if __name__ == "__main__":
    main()
