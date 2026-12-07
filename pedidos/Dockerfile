# Build context: raiz do projeto (para acessar ./proto)
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app

COPY pedidos/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY proto/pagamento.proto proto/
RUN python -m grpc_tools.protoc -I proto --python_out=. --grpc_python_out=. proto/pagamento.proto

COPY pedidos/app.py .
COPY pedidos/static static
EXPOSE 5000
CMD ["gunicorn", "-b", "0.0.0.0:5000", "-w", "1", "--threads", "8", "app:app"]
