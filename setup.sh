#!/usr/bin/env bash

set -eo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

is_sourced() {
    [[ "${BASH_SOURCE[0]}" != "$0" ]]
}

_exit() {
    if is_sourced; then return "$1"; else exit "$1"; fi
}

echo
echo "========================================"
echo "Verificando Python 3"
echo "========================================"
if ! command -v python3 >/dev/null 2>&1; then
    echo "Python3 nao encontrado. Instale manualmente e execute o script novamente."
    echo "Ubuntu/Debian: sudo apt install python3 python3-venv"
    echo "Fedora: sudo dnf install python3"
    echo "Arch: sudo pacman -S python"
    echo "macOS: brew install python"
    _exit 1
fi

echo
echo "========================================"
echo "Verificando arquivo .env"
echo "========================================"
if [[ ! -f .env ]]; then
    echo "Arquivo .env nao encontrado. Criando a partir do .env.example..."
    cp .env.example .env
    echo "Edite o .env com suas credenciais antes de continuar."
else
    echo ".env ja existe"
fi

echo
echo "========================================"
echo "Configurando o ambiente virtual"
echo "========================================"
if [[ ! -d .venv ]]; then
    echo "Criando .venv..."
    python3 -m venv .venv
else
    echo ".venv ja existe, reaproveitando o ambiente"
fi

source .venv/bin/activate
python -m pip install --upgrade pip --quiet

echo "Instalando dependencias do pyproject.toml..."
python -c "
import tomllib
with open('pyproject.toml', 'rb') as f:
    deps = tomllib.load(f)['project']['dependencies']
print('\n'.join(deps))
" | python -m pip install -q -r /dev/stdin || { echo "AVISO: falha ao instalar dependencias."; }

if is_sourced; then
    echo
    echo "Setup concluido. O ambiente ficou ativo neste terminal."
    echo "Use: make etl      para popular o warehouse"
    echo "Use: make web      para abrir as visualizacoes OLAP"
    echo "Para sair do ambiente virtual, use: deactivate"
else
    echo
    echo "Setup concluido. Para ativar o ambiente neste terminal, execute:"
    echo "source ./setup.sh"
fi
