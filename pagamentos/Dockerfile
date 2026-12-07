# Build context: raiz do projeto (para acessar ./proto)
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app

COPY pagamentos/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY proto/pagamento.proto proto/
RUN python -m grpc_tools.protoc -I proto --python_out=. --grpc_python_out=. proto/pagamento.proto

COPY pagamentos/server.py .
EXPOSE 50051
CMD ["python", "server.py"]
