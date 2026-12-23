# Imagem base leve do Python 3.11 (menor tamanho e superficie de ataque)
FROM python:3.11-slim

# Variaveis de ambiente:
# - PYTHONDONTWRITEBYTECODE: evita gerar arquivos .pyc no container
# - PYTHONUNBUFFERED: envia logs direto para o stdout/stderr sem buffer
# - PYTHONPATH: permite importar modulos a partir de /app
# - DAGSTER_HOME: diretorio temporario de estado do Dagster
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    DAGSTER_HOME=/tmp/dagster_home

# Define /app como diretorio de trabalho padrao dentro do container
WORKDIR /app

# Binario estatico do uv (~15 MB): resolve dependencias em segundos e baixa wheels em paralelo
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# Copia apenas o requirements.txt primeiro para aproveitar o cache de camadas do Docker
COPY lakehouse/requirements.txt ./requirements.txt
# Instala dependencias via uv sem cache e bloqueando compilacao C++ (exige wheels prontos)
RUN uv pip install --system --no-cache \
    --only-binary duckdb \
    --only-binary pyarrow \
    --only-binary grpcio \
    -r requirements.txt

# Reutiliza o helper de STS/Secrets Manager da ingestao (zero duplicacao de codigo de seguranca)
COPY ingestion/__init__.py ./ingestion/__init__.py
COPY ingestion/aws_session.py ./ingestion/aws_session.py
# Copia o codigo do pacote lakehouse para dentro do container
COPY lakehouse/ ./lakehouse/

# Cria o diretorio do Dagster, cria usuario nao-root (urbanflow) e ajusta permissoes
RUN mkdir -p /tmp/dagster_home \
    && useradd --create-home --shell /bin/false urbanflow \
    && chown -R urbanflow:urbanflow /app /tmp/dagster_home

# Executa o container como usuario nao-root (boa pratica de seguranca)
USER urbanflow

# Comando padrao de verificacao ao iniciar o container sem argumentos
CMD ["python", "-c", "print('UrbanFlow Lakehouse image ready')"]
