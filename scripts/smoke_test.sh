#!/usr/bin/env bash
# Teste de fumaça: com o compose no ar, cria pedidos e confere o log de notificações.
set -euo pipefail
API="${API:-http://localhost:5000}"

echo "== Cardápio"; curl -fsS "$API/cardapio"; echo
for i in 1 2 3 4 5; do
  echo "== Pedido $i"
  curl -fsS -X POST "$API/pedidos" -H 'Content-Type: application/json' \
    -d '{"cliente":"Cliente '"$i"'","metodo_pagamento":"pix","itens":[{"pizza_id":1,"quantidade":2},{"pizza_id":6,"quantidade":1}]}'
  echo
done
sleep 2
echo "== Log de notificações"
docker compose exec -T notificacoes cat /logs/notificacoes.log
