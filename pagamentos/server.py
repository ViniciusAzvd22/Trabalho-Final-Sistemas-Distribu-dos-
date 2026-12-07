"""Serviço de Pagamentos (gRPC).

- Simula o pagamento e aprova/recusa o pedido
- Retorna o resultado via gRPC
- Publica o evento (aprovado/recusado) no RabbitMQ
"""
import json
import logging
import os
import random
import time
import uuid
from concurrent import futures
from datetime import datetime, timezone

import grpc
import pika

import pagamento_pb2
import pagamento_pb2_grpc

logging.basicConfig(level=logging.INFO, format="%(asctime)s [pagamentos] %(levelname)s %(message)s")
log = logging.getLogger("pagamentos")

PORT = os.getenv("GRPC_PORT", "50051")
RABBIT_HOST = os.getenv("RABBITMQ_HOST", "rabbitmq")
RABBIT_PORT = int(os.getenv("RABBITMQ_PORT", "5672"))
RABBIT_USER = os.getenv("RABBITMQ_USER", "guest")
RABBIT_PASS = os.getenv("RABBITMQ_PASS", "guest")
QUEUE = os.getenv("RABBITMQ_QUEUE", "pagamentos.resultado")
REFUSAL_RATE = float(os.getenv("PAYMENT_REFUSAL_RATE", "0.2"))
LIMITE_VALOR = float(os.getenv("PAYMENT_MAX_VALUE", "500"))


def conectar_rabbit(tentativas=30, espera=2):
    params = pika.ConnectionParameters(
        host=RABBIT_HOST, port=RABBIT_PORT,
        credentials=pika.PlainCredentials(RABBIT_USER, RABBIT_PASS),
        heartbeat=30, blocked_connection_timeout=30,
    )
    for i in range(1, tentativas + 1):
        try:
            conn = pika.BlockingConnection(params)
            ch = conn.channel()
            ch.queue_declare(queue=QUEUE, durable=True)
            log.info("Conectado ao RabbitMQ em %s:%s", RABBIT_HOST, RABBIT_PORT)
            return conn, ch
        except pika.exceptions.AMQPError as e:
            log.warning("RabbitMQ indisponível (%s/%s): %s", i, tentativas, e)
            time.sleep(espera)
    raise RuntimeError("Não foi possível conectar ao RabbitMQ")


class Publisher:
    """Publisher com reconexão automática (conexões pika não são thread-safe, então usamos lock)."""

    def __init__(self):
        import threading
        self._lock = threading.Lock()
        self._conn, self._ch = conectar_rabbit()

    def publicar(self, evento: dict):
        corpo = json.dumps(evento, ensure_ascii=False).encode()
        props = pika.BasicProperties(delivery_mode=2, content_type="application/json")
        with self._lock:
            for tentativa in (1, 2):
                try:
                    if self._conn.is_closed or self._ch.is_closed:
                        self._conn, self._ch = conectar_rabbit(tentativas=5)
                    self._ch.basic_publish(exchange="", routing_key=QUEUE, body=corpo, properties=props)
                    return
                except pika.exceptions.AMQPError as e:
                    log.warning("Falha ao publicar (tentativa %s): %s", tentativa, e)
                    self._conn, self._ch = conectar_rabbit(tentativas=5)
            raise RuntimeError("Falha ao publicar evento")


def simular(req):
    """Retorna (status, motivo)."""
    if req.valor <= 0:
        return "RECUSADO", "Valor inválido"
    if req.valor > LIMITE_VALOR:
        return "RECUSADO", f"Valor acima do limite de R$ {LIMITE_VALOR:.2f}"
    if random.random() < REFUSAL_RATE:
        return "RECUSADO", "Pagamento não autorizado pela operadora"
    return "APROVADO", ""


class PagamentosService(pagamento_pb2_grpc.PagamentosServicer):
    def __init__(self, publisher):
        self.publisher = publisher

    def ProcessarPagamento(self, request, context):
        time.sleep(random.uniform(0.1, 0.4))  # latência simulada
        status, motivo = simular(request)
        transacao = uuid.uuid4().hex[:16]
        log.info("Pedido %s: %s (R$ %.2f via %s)", request.pedido_id, status, request.valor, request.metodo)

        evento = {
            "pedido_id": request.pedido_id,
            "cliente": request.cliente,
            "valor": request.valor,
            "metodo": request.metodo,
            "status": status,
            "motivo": motivo,
            "transacao_id": transacao,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        try:
            self.publisher.publicar(evento)
        except Exception as e:  # noqa: BLE001
            log.error("Erro ao publicar evento: %s", e)
            context.abort(grpc.StatusCode.UNAVAILABLE, "Broker de mensagens indisponível")

        return pagamento_pb2.PagamentoResponse(
            pedido_id=request.pedido_id, status=status, transacao_id=transacao, motivo=motivo)


def main():
    publisher = Publisher()
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
    pagamento_pb2_grpc.add_PagamentosServicer_to_server(PagamentosService(publisher), server)
    server.add_insecure_port(f"[::]:{PORT}")
    server.start()
    log.info("Servidor gRPC ouvindo na porta %s", PORT)
    server.wait_for_termination()


if __name__ == "__main__":
    main()
