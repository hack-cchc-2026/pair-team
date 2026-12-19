#!/usr/bin/env bash
# Atajos de Cancha Lista. Uso: bash cancha.sh <orden>
set -eu
cd -- "$(dirname -- "$0")"
# Windows (Git Bash) usa .venv/Scripts/python.exe; Linux y Mac, .venv/bin/python.
if [ -x .venv/Scripts/python.exe ]; then PY=.venv/Scripts/python.exe; else PY=.venv/bin/python; fi
if [ ! -x "$PY" ]; then
  python3 -m venv .venv
  PY=.venv/bin/python
fi
if ! "$PY" -c 'import fastapi, uvicorn, httpx, pydantic, PIL, numpy, dotenv, pytest' 2>/dev/null; then
  "$PY" -m pip install -r requirements.txt
fi
# La clave del modelo vive en el .env de la carpeta de arriba: se lee desde ahí, no se copia ni se muestra.
if [ -f ../.env ]; then export CANCHA_ENV_FILE="$(cd .. && pwd)/.env"; fi
export PYTHONIOENCODING=utf-8
orden="${1:-ayuda}"
[ "$#" -gt 0 ] && shift
case "$orden" in
  demo)      "$PY" -m agente.demo reiniciar demo >/dev/null
             echo "Obra lista: martes 15 de diciembre, 12:35 simulado. Abre la vista con: bash cancha.sh vista" ;;
  vista)     exec "$PY" -m agente.servidor ;;
  whatsapp)  umask 077; exec "$PY" -m canal.whatsapp "$@" ;;
  tunel)     exec "$PY" -m canal.tunel ;;
  evaluar)   exec "$PY" evaluar.py "$@" ;;
  pruebas)   IA_APAGADA=1 exec "$PY" -m pytest -q "$@" ;;
  escenarios) exec "$PY" -m agente.pruebas pruebas/escenarios_en_vivo/escenarios.json "$@" ;;
  *) cat <<'AYUDA'
bash cancha.sh demo         crea la obra simulada (martes 12:35) desde schema.sql y seed.sql
bash cancha.sh vista        vista y mando de la demo en http://127.0.0.1:8770 (solo este computador)
bash cancha.sh whatsapp     webhook de WhatsApp (verificar | apertura | servir)
bash cancha.sh tunel        túnel de Cloudflare hacia el webhook (temporal, o dominio fijo con CLOUDFLARE_TUNEL_TOKEN)
bash cancha.sh evaluar      marcador contra los problemas sembrados (--correr hace la corrida completa antes)
bash cancha.sh escenarios   corre la batería de escenarios (opcional: ids, por ejemplo G07 G08)
bash cancha.sh pruebas      pruebas automáticas
AYUDA
  ;;
esac
