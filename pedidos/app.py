"""Serviço Cardápio e Pedidos (Flask).

- Consulta pizzas e preços
- Cadastra pedido
- Calcula valor total
- Solicita pagamento ao serviço de Pagamentos via gRPC
"""
import logging
import os
import threading
import uuid
from datetime import datetime, timezone

import grpc
from flask import Flask, jsonify, request

import pagamento_pb2
import pagamento_pb2_grpc

logging.basicConfig(level=logging.INFO, format="%(asctime)s [pedidos] %(levelname)s %(message)s")
log = logging.getLogger("pedidos")

PAGAMENTOS_ADDR = os.getenv("PAGAMENTOS_ADDR", "pagamentos:50051")
GRPC_TIMEOUT = float(os.getenv("GRPC_TIMEOUT", "10"))
METODOS_VALIDOS = {"cartao", "pix", "dinheiro"}

CARDAPIO = {
    1: {"id": 1, "nome": "Margherita", "preco": 39.90},
    2: {"id": 2, "nome": "Calabresa", "preco": 42.90},
    3: {"id": 3, "nome": "Portuguesa", "preco": 46.90},
    4: {"id": 4, "nome": "Quatro Queijos", "preco": 49.90},
    5: {"id": 5, "nome": "Frango com Catupiry", "preco": 47.90},
    6: {"id": 6, "nome": "Pepperoni", "preco": 52.90},
}

PEDIDOS = {}
_lock = threading.Lock()

app = Flask(__name__)
app.json.ensure_ascii = False
app.json.sort_keys = False

_channel = grpc.insecure_channel(PAGAMENTOS_ADDR)
_stub = pagamento_pb2_grpc.PagamentosStub(_channel)


def erro(msg, codigo=400):
    return jsonify({"erro": msg}), codigo


@app.get("/")
def interface():
    return app.send_static_file("index.html")


@app.get("/health")
def health():
    return jsonify({"status": "ok", "servico": "pedidos"})


@app.get("/cardapio")
def listar_cardapio():
    return jsonify(list(CARDAPIO.values()))


@app.get("/cardapio/<int:pizza_id>")
def obter_pizza(pizza_id):
    pizza = CARDAPIO.get(pizza_id)
    return jsonify(pizza) if pizza else erro("Pizza não encontrada", 404)


@app.get("/pedidos")
def listar_pedidos():
    with _lock:
        return jsonify(list(PEDIDOS.values()))


@app.get("/pedidos/<pedido_id>")
def obter_pedido(pedido_id):
    with _lock:
        pedido = PEDIDOS.get(pedido_id)
    return jsonify(pedido) if pedido else erro("Pedido não encontrado", 404)


@app.post("/pedidos")
def criar_pedido():
    dados = request.get_json(silent=True)
    if not isinstance(dados, dict):
        return erro("Corpo JSON inválido")

    cliente = str(dados.get("cliente", "")).strip()
    itens_in = dados.get("itens")
    metodo = str(dados.get("metodo_pagamento", "pix")).lower()

    if not cliente:
        return erro("Campo 'cliente' é obrigatório")
    if metodo not in METODOS_VALIDOS:
        return erro(f"metodo_pagamento deve ser um de: {sorted(METODOS_VALIDOS)}")
    if not isinstance(itens_in, list) or not itens_in:
        return erro("Campo 'itens' deve ser uma lista não vazia")

    itens, total = [], 0.0
    for item in itens_in:
        try:
            pizza_id = int(item["pizza_id"])
            qtd = int(item.get("quantidade", 1))
        except (KeyError, TypeError, ValueError, AttributeError):
            return erro("Cada item precisa de 'pizza_id' e 'quantidade' numéricos")
        pizza = CARDAPIO.get(pizza_id)
        if not pizza:
            return erro(f"Pizza {pizza_id} não existe no cardápio", 404)
        if qtd < 1 or qtd > 50:
            return erro("quantidade deve estar entre 1 e 50")
        subtotal = round(pizza["preco"] * qtd, 2)
        total = round(total + subtotal, 2)
        itens.append({"pizza_id": pizza_id, "nome": pizza["nome"], "quantidade": qtd,
                      "preco_unitario": pizza["preco"], "subtotal": subtotal})

    pedido_id = uuid.uuid4().hex[:12]
    pedido = {
        "id": pedido_id,
        "cliente": cliente,
        "itens": itens,
        "valor_total": total,
        "metodo_pagamento": metodo,
        "status": "AGUARDANDO_PAGAMENTO",
        "criado_em": datetime.now(timezone.utc).isoformat(),
    }
    with _lock:
        PEDIDOS[pedido_id] = pedido

    # Passo 2/3: solicita o pagamento via gRPC e recebe o resultado.
    try:
        resp = _stub.ProcessarPagamento(
            pagamento_pb2.PagamentoRequest(
                pedido_id=pedido_id, cliente=cliente, valor=total, metodo=metodo),
            timeout=GRPC_TIMEOUT,
        )
    except grpc.RpcError as e:
        log.error("Falha gRPC no pedido %s: %s", pedido_id, e)
        with _lock:
            pedido["status"] = "ERRO_PAGAMENTO"
        return jsonify({"erro": "Serviço de pagamentos indisponível", "pedido": pedido}), 503

    with _lock:
        pedido["status"] = "CONFIRMADO" if resp.status == "APROVADO" else "RECUSADO"
        pedido["pagamento"] = {"status": resp.status, "transacao_id": resp.transacao_id,
                               "motivo": resp.motivo}
    log.info("Pedido %s -> %s", pedido_id, pedido["status"])
    return jsonify(pedido), 201


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")))
