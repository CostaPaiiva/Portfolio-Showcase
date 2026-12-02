# Define a imagem base oficial do Python 3.11 (versão slim, mais leve e segura)
FROM python:3.11-slim

# PYTHONDONTWRITEBYTECODE=1: evita que o Python gere arquivos .pyc no container
# PYTHONUNBUFFERED=1: garante que os logs (stdout/stderr) apareçam em tempo real sem buffer
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Define o diretório de trabalho padrão dentro do container
WORKDIR /app

# Copia apenas o arquivo de dependências primeiro para aproveitar o cache de camadas do Docker
COPY requirements.txt .
# Instala as dependências Python sem armazenar cache do pip (reduz o tamanho da imagem)
RUN pip install --no-cache-dir -r requirements.txt

# Cria um grupo e um usuário não-root dedicados (princípio do menor privilégio)
RUN groupadd -r appgroup && useradd -r -g appgroup -u 1000 appuser

# Copia o código-fonte da pasta local src/ para /app/src/ dentro do container
COPY src/ ./src/
# Ajusta o proprietário da pasta /app para o usuário e grupo não-root criados
RUN chown -R appuser:appgroup /app

# Define que os próximos comandos e a execução do container usarão o usuário não-root
USER appuser

# Comando padrão executado ao iniciar o container (inicia o módulo src.producer)
CMD ["python", "-m", "src.producer"]
