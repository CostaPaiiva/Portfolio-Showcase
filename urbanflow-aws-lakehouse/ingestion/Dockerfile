# Usa a imagem oficial enxuta (slim) do Python 3.12 como base
FROM python:3.12-slim

# Define variáveis de ambiente para o Python dentro do container:
# PYTHONDONTWRITEBYTECODE=1 evita gerar arquivos .pyc
# PYTHONUNBUFFERED=1 envia logs direto para o terminal sem buffer
# PYTHONPATH=/app garante que imports do pacote "ingestion" funcionem
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

# Define /app como diretório de trabalho padrão dentro do container
WORKDIR /app

# Copia apenas o requirements.txt primeiro para aproveitar o cache de layers do Docker
COPY ingestion/requirements.txt ./requirements.txt
# Instala as dependências Python sem guardar cache do pip (mantém a imagem menor)
RUN pip install --no-cache-dir -r requirements.txt

# Copia todo o código da pasta ingestion para /app/ingestion dentro do container
COPY ingestion/ ./ingestion/

# Cria um usuário sem privilégios (non-root) sem shell de login e transfere a posse de /app para ele
RUN useradd --create-home --shell /bin/false urbanflow \
    && chown -R urbanflow:urbanflow /app

# Muda o usuário ativo para "urbanflow" (boa prática de segurança: não rodar como root)
USER urbanflow

# Comando padrão executado ao iniciar o container: roda o módulo ingestion.producer
CMD ["python", "-m", "ingestion.producer"]
