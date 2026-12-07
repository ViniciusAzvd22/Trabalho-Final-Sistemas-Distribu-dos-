# Sistema de Pedidos de uma Pizzaria — Microsserviços

```
Cliente --HTTP/REST--> Cardápio e Pedidos --gRPC--> Pagamentos --publica--> RabbitMQ --entrega--> Notificações --> log
```

| Serviço | Tecnologia | Função |
|---|---|---|
| `pedidos` | Python + Flask (porta 5000) | Cardápio, cadastro de pedido, cálculo do total, chama Pagamentos via gRPC |
| `pagamentos` | Python + gRPC (porta 50051, interna) | Simula pagamento (aprova/recusa) e publica o evento no RabbitMQ |
| `rabbitmq` | RabbitMQ 3.13 | Fila durável `pagamentos.resultado` (painel em :15672) |
| `notificacoes` | Python + pika | Consome a fila e registra confirmação/recusa em `/logs/notificacoes.log` |

## Rodar

```bash
cp .env.example .env      # ajuste as credenciais
docker compose up --build -d
./scripts/smoke_test.sh   # opcional: teste de fumaça
```

## Interface web

Abra **http://localhost:5000** no navegador: cardápio, carrinho, pagamento e lista de pedidos.
O painel do RabbitMQ fica em http://localhost:15672.

## API

```bash
curl localhost:5000/cardapio

curl -X POST localhost:5000/pedidos -H 'Content-Type: application/json' -d '{
  "cliente": "Maria",
  "metodo_pagamento": "pix",
  "itens": [{"pizza_id": 1, "quantidade": 2}, {"pizza_id": 6, "quantidade": 1}]
}'

curl localhost:5000/pedidos/<id>
docker compose exec notificacoes cat /logs/notificacoes.log
docker compose logs -f notificacoes
```

`metodo_pagamento`: `cartao`, `pix` ou `dinheiro`. Status do pedido: `CONFIRMADO` ou `RECUSADO`.

## Regras da simulação de pagamento

Recusa se o valor > `PAYMENT_MAX_VALUE` (padrão R$ 500) ou aleatoriamente com probabilidade `PAYMENT_REFUSAL_RATE` (padrão 0.2). Use `0` para sempre aprovar.

## Notas para produção

- Os stubs gRPC são gerados no build do Docker a partir de `proto/pagamento.proto`.
- Pedidos ficam em memória (reiniciar o serviço os apaga); para persistir, troque por um banco (ex.: PostgreSQL).
- Troque as credenciais do RabbitMQ no `.env` e não exponha a porta 15672 publicamente.
- Há reconexão automática ao RabbitMQ em Pagamentos e Notificações; filas e mensagens são duráveis.
