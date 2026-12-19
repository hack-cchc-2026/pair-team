#!/usr/bin/env bash
# Atajos de Cancha Lista. Uso: bash cancha.sh <orden>
set -eu
cd -- "$(dirname -- "$0")"
if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv
fi
if ! .venv/bin/python -c 'import fastapi, uvicorn, httpx, pydantic, PIL, numpy, dotenv, pytest' 2>/dev/null; then
  .venv/bin/python -m pip install -r requirements.txt
fi
orden="${1:-ayuda}"
[ "$#" -gt 0 ] && shift
case "$orden" in
  demo)      .venv/bin/python -m agente.demo reiniciar demo >/dev/null
             echo "Obra lista: martes 15 de diciembre, 12:35 simulado. Abre la vista con: bash cancha.sh vista" ;;
  vista)     exec .venv/bin/python -m agente.servidor ;;
  whatsapp)  umask 077; exec .venv/bin/python -m canal.whatsapp "$@" ;;
  tunel)     exec .venv/bin/python -m canal.tunel ;;
  evaluar)   exec .venv/bin/python evaluar.py "$@" ;;
  pruebas)   exec .venv/bin/python -m pytest -q "$@" ;;
  escenarios) exec .venv/bin/python -m agente.pruebas pruebas/escenarios_en_vivo/escenarios.json "$@" ;;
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
