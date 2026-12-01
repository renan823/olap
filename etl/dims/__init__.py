from .dim_dia_mes_ano import DimDiaMesAnoProcessor
from .dim_hora_minuto import DimHoraMinutoProcessor
from .dim_veiculo import DimVeiculoProcessor
from .dim_regiao_cidade import DimRegiaoCidadeProcessor
from .dim_setor_censitario import DimSetorCensitarioProcessor
from .dim_flags_veiculo import DimFlagsVeiculoProcessor
from .dim_condicao_clima import DimCondicaoClimaProcessor, DESCRICOES_WMO
from .dim_rota import DimRotaOpcionalProcessor
from .dim_parada import DimParadaOpcionalProcessor

__all__ = [
    "DimDiaMesAnoProcessor",
    "DimHoraMinutoProcessor",
    "DimVeiculoProcessor",
    "DimRegiaoCidadeProcessor",
    "DimSetorCensitarioProcessor",
    "DimFlagsVeiculoProcessor",
    "DimCondicaoClimaProcessor",
    "DESCRICOES_WMO",
    "DimRotaOpcionalProcessor",
    "DimParadaOpcionalProcessor",
]
