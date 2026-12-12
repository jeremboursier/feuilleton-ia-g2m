#!/usr/bin/env bash
# Refuse de continuer si une clé d'API apparaît dans les fichiers suivis ou dans l'historique git.
set -u
PATTERN='sk-ant-[A-Za-z0-9_-]{10,}|AIza[0-9A-Za-z_-]{20,}|eyJhbGciOi[A-Za-z0-9._-]{20,}'
fail=0
if git grep -nE "$PATTERN" -- . ':!docs/TECHNIQUE.md' ':!scripts/check_secrets.sh'; then
  echo "CLÉ TROUVÉE dans les fichiers suivis : ne pas pousser." ; fail=1
fi
if git log -p --all | grep -nE "$PATTERN" >/dev/null; then
  echo "CLÉ TROUVÉE dans l'historique git : la révoquer chez le fournisseur." ; fail=1
fi
[ "$fail" -eq 0 ] && echo "OK : aucune clé détectée."
exit "$fail"
