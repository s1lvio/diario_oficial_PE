#!/bin/bash
# Envia por e-mail o relatorio diario de portarias (portaria_YYYY-MM-DD.md)
# gerado por portarias.py. Chamado pelo cron apos a geracao do relatorio.
set -euo pipefail

PORTARIA_DIR="/home/<nome_usuario>/portaria"
REPORT="$PORTARIA_DIR/portaria_$(date +%Y-%m-%d).md"
LOG="$PORTARIA_DIR/portaria_email.log"
HIMALAYA="/home/<nome_usuario>/.local/bin/himalaya"
ACCOUNT="pessoal"

if [ ! -f "$REPORT" ]; then
    echo "$(date '+%F %T') ERRO: relatorio nao encontrado: $REPORT" >> "$LOG"
    exit 1
fi

if [ ! -x "$HIMALAYA" ]; then
    echo "$(date '+%F %T') ERRO: himalaya nao encontrado em $HIMALAYA" >> "$LOG"
    exit 1
fi

ASSUNTO="Portarias DOE-PE - $(date +%d/%m/%Y)"

CORPO="Relatorio diario de portarias do Diario Oficial de Pernambuco (DOE-PE) referente a $(date +%d/%m/%Y).
Segue em anexo o relatorio Markdown gerado automaticamente pelo portarias.py."

"$HIMALAYA" --account "$ACCOUNT" message compose \
    --to "<EMAIL PARA O ENVIO>" \
    --subject "$ASSUNTO" \
    --body "$CORPO" \
    --attach "$REPORT" \
    --send >> "$LOG" 2>&1

echo "$(date '+%F %T') envio tentado para $REPORT" >> "$LOG"
