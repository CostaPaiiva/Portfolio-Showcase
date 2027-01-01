# Define a imagem base leve oficial do Python 3.11 (slim)
FROM python:3.11-slim

# Evita arquivos .pyc, desativa buffer de logs e define /app no PYTHONPATH
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

# Define /app como diretorio de trabalho dentro do container
WORKDIR /app

# Copia o binario do gerenciador de pacotes uv para instalacao rapida
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# Copia o arquivo de dependencias do servidor MCP
COPY mcp_server/requirements.txt ./requirements.txt
# Instala dependencias usando binarios pre-compilados para duckdb e pyarrow sem cache
RUN uv pip install --system --no-cache \
    --only-binary duckdb \
    --only-binary pyarrow \
    -r requirements.txt

# Copia apenas os modulos necessarios de ingestao (sessao STS e Secrets Manager)
COPY ingestion/__init__.py ./ingestion/__init__.py
COPY ingestion/aws_session.py ./ingestion/aws_session.py
# Copia as regras centralizadas de seguranca, RBAC e FinOps
COPY security/rules.json ./security/rules.json
# Copia o system prompt do copiloto operacional
COPY prompts/ ./prompts/
# Copia todo o codigo-fonte do servidor MCP
COPY mcp_server/ ./mcp_server/

# Cria usuario nao-root (urbanflow) e ajusta permissoes de /app (menor privilegio)
RUN useradd --create-home --shell /bin/false urbanflow \
    && chown -R urbanflow:urbanflow /app

# Passa a executar o container como usuario nao-root
USER urbanflow

# Comando padrao para iniciar o servidor MCP via stdio
CMD ["python", "-m", "mcp_server.server"]
