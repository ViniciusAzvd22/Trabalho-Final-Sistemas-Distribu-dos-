"""Serviço de Notificações (consumidor RabbitMQ).

- Recebe o resultado do pagamento
- Registra a confirmação ou recusa do pedido em log (stdout + arquivo)
"""
import json
import logging
import os
import time

import pika

logging.basicConfig(level=logging.INFO, format="%(asctime)s [notificacoes] %(levelname)s %(message)s")
log = logging.getLogger("notificacoes")

RABBIT_HOST = os.getenv("RABBITMQ_HOST", "rabbitmq")
RABBIT_PORT = int(os.getenv("RABBITMQ_PORT", "5672"))
RABBIT_USER = os.getenv("RABBITMQ_USER", "guest")
RABBIT_PASS = os.getenv("RABBITMQ_PASS", "guest")
QUEUE = os.getenv("RABBITMQ_QUEUE", "pagamentos.resultado")
LOG_FILE = os.getenv("NOTIFICATION_LOG", "/logs/notificacoes.log")

os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)


def registrar(evento: dict):
    if evento.get("status") == "APROVADO":
        msg = (f"PEDIDO CONFIRMADO | pedido={evento['pedido_id']} cliente={evento['cliente']} "
               f"valor=R$ {evento['valor']:.2f} transacao={evento['transacao_id']}")
    else:
        msg = (f"PEDIDO RECUSADO | pedido={evento['pedido_id']} cliente={evento['cliente']} "
               f"valor=R$ {evento['valor']:.2f} motivo={evento.get('motivo', '')}")
    log.info(msg)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"{evento.get('timestamp', '')} {msg}\n")


def on_message(ch, method, properties, body):
    try:
        registrar(json.loads(body))
        ch.basic_ack(delivery_tag=method.delivery_tag)
    except (ValueError, KeyError) as e:
        log.error("Mensagem inválida descartada (%s): %r", e, body)
        ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)


def main():
    params = pika.ConnectionParameters(
        host=RABBIT_HOST, port=RABBIT_PORT,
        credentials=pika.PlainCredentials(RABBIT_USER, RABBIT_PASS), heartbeat=30)
    while True:  # reconecta indefinidamente
        try:
            conn = pika.BlockingConnection(params)
            ch = conn.channel()
            ch.queue_declare(queue=QUEUE, durable=True)
            ch.basic_qos(prefetch_count=10)
            ch.basic_consume(queue=QUEUE, on_message_callback=on_message)
            log.info("Aguardando mensagens na fila '%s'...", QUEUE)
            ch.start_consuming()
        except pika.exceptions.AMQPError as e:
            log.warning("Conexão com RabbitMQ perdida/indisponível: %s. Tentando em 3s...", e)
            time.sleep(3)
        except KeyboardInterrupt:
            break


if __name__ == "__main__":
    main()
