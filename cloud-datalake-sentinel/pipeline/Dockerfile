# Imagem base oficial Python 3.12 enxuta (menor superficie de ataque)
FROM python:3.12-slim

# Evita geracao de arquivos .pyc e garante logs em tempo real no stdout/stderr
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Cria usuario e grupo de sistema sem privilegios de root (UID 10001)
RUN groupadd -r -g 10001 appgroup \
    && useradd -r -u 10001 -g appgroup appuser

WORKDIR /app

# Instala dependencias antes de copiar o codigo para aproveitar cache de camadas
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copia o script de ingestao e ajusta permissoes para o usuario nao-root
COPY ingest.py .
RUN chown -R appuser:appgroup /app

# Executa o container como usuario nao-privilegiado
USER appuser

CMD ["python", "ingest.py"]
