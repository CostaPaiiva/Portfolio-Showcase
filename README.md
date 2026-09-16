<div align="center">

# CineLake AI

[![CI](https://github.com/CostaPaiiva/CineLake-AI/actions/workflows/ci.yml/badge.svg)](https://github.com/CostaPaiiva/CineLake-AI/actions/workflows/ci.yml)
[![Deploy](https://github.com/CostaPaiiva/CineLake-AI/actions/workflows/deploy.yml/badge.svg)](https://github.com/CostaPaiiva/CineLake-AI/actions/workflows/deploy.yml)

**Engenharia de Dados · Sistemas de Recomendação · IA Agêntica**

Do dado bruto à API: uma plataforma de portfólio com ingestão, modelagem analítica, avaliação e operação automatizada.

[Arquitetura](#arquitetura) · [Início rápido](#início-rápido) · [CI/CD](#cicd) · [Segurança](#segurança-e-proxy-reverso) · [Documentação](#documentação)

</div>

## Status

**Projeto de portfólio concluído.** O escopo entregue reúne pipelines batch e streaming, recomendações, RAG+MCP, API com Redis, CI/CD, Terraform, benchmarks, avaliação do agente, Chaos Lab e configuração de proxy reverso com guias de segurança.

As sugestões de evolução estão registradas ao final. Os badges apresentam os resultados do CI e do Deploy; a configuração de domínio, certificados e saúde dos serviços pertence à operação de cada ambiente.

## Destaques técnicos

| Competência | Evidência no projeto |
| --- | --- |
| Engenharia de dados | Ingestão idempotente MovieLens/TMDb, auditoria de execuções e Bronze em Parquet/MinIO |
| Analytics engineering | Modelos dimensionais dbt, validação de dados e views para Power BI |
| Machine Learning | Quatro estratégias de recomendação, avaliação offline e tracking MLflow |
| IA aplicada | Busca vetorial com pgvector, ferramentas HTTP autenticadas e avaliação RAG+MCP |
| Entrega e operação | GitHub Actions, imagem no GHCR, deploy SSH, métricas e configuração Nginx |
| Experimentação | Benchmarks e cenários de falha com limitações e metodologia documentadas |

As decisões de arquitetura estão registradas em ADRs; os resultados quantitativos devem ser consultados nos relatórios gerados, sem tratar templates como medições realizadas.

## O que é o CineLake AI?

O CineLake AI é uma plataforma completa de dados que utiliza dados reais de filmes para demonstrar:

- Engenharia e arquitetura de dados
- Processamento batch e streaming com Kafka
- Data Lake e Data Warehouse
- Modelagem dimensional
- Qualidade, contratos e linhagem de dados
- Orquestração e observabilidade
- Machine Learning e sistemas de recomendação
- MLOps com MLflow
- APIs, incluindo API principal com cache Redis
- RAG + MCP
- CI/CD com GitHub Actions
- Deploy automatizado via SSH
- Infraestrutura como código com Terraform e cloud-init para Hetzner Cloud
- Views analíticas para Power BI
- Benchmarks de formatos, índices, cache e ingestão
- Avaliação do agente: seleção de ferramentas, recuperação de documentos e latência
- Chaos Lab com sete cenários de injeção de falhas para explorar resiliência
- Proxy reverso Nginx, configuração TLS e guias de credenciais e hardening da VPS

## Ambiente de desenvolvimento

A plataforma roda em uma única VPS Ubuntu. O PC local é usado para PowerShell/SSH, navegador e Power BI.

## Serviços Docker

| Serviço | Descrição | Porta (host) |
| --- | --- | --- |
| Nginx | Proxy reverso HTTP/HTTPS, após configurar domínio e certificados | `80`, `443` (públicas) |
| API | Aplicação principal | `127.0.0.1:8002` |
| PostgreSQL | Banco principal com pgvector | `127.0.0.1:5432` |
| MinIO | Armazenamento de objetos | `127.0.0.1:9000` |
| MLflow | Tracking server | `127.0.0.1:5000` |
| Redis | Cache em memória | `127.0.0.1:6379` |
| Kafka | Streaming de eventos | `127.0.0.1:9092` |
| ZooKeeper | Coordenação do Kafka | `127.0.0.1:2181` |
| Prometheus | Monitoramento | `127.0.0.1:9090` |
| Grafana | Dashboards | `127.0.0.1:3000` |
| Node Exporter | Métricas do host | `127.0.0.1:9100` |
| PostgreSQL Exporter | Métricas do banco | `127.0.0.1:9187` |

O MinIO utiliza `quay.io/minio/minio:latest`; o console fica em `127.0.0.1:9001`. Airflow não está definido no Compose: há uma DAG para uma instalação externa. O servidor de ferramentas HTTP também é iniciado separadamente, na porta `8010`.

## Configuração inicial

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
cp .env.example .env
```

## CI/CD

O projeto possui CI configurado no GitHub Actions:

- **Lint**: Ruff
- **Type check**: Mypy
- **Testes unitários**: Pytest com cobertura publicada como artefato
- **Testes de integração**: PostgreSQL e MinIO temporários
- **dbt**: compile + run + test contra PostgreSQL temporário
- **SQLFluff**: lint dos modelos com templater dbt e PostgreSQL temporário
- **Segurança**: pip-audit para dependências Python
- **Docker**: build da imagem e análise com Trivy

O CI roda em pushes para `main` e pull requests direcionados a `main`. O Deploy roda em pushes para `main` ou acionamento manual. Atualmente são workflows independentes: o Deploy não espera o CI passar.

### Deploy na VPS

O workflow publica a imagem `ghcr.io/costapaiiva/cinelake-ai` com tags `latest` e hash curto do commit. Depois conecta via SSH à VPS e executa `scripts/deploy.sh` em `~/CineLake-AI`. O script atualiza o repositório, baixa imagens, inicia os containers, aplica Alembic, executa dbt e verifica `/health` da API.

Configure os secrets `VPS_HOST`, `VPS_USER` e `VPS_SSH_KEY` no GitHub Actions. A chave pública correspondente deve estar autorizada na VPS; a chave privada fica no secret. Para imagens privadas, a VPS também precisa de autenticação no GHCR.

No fluxo normal, faça commit e push no PC e acompanhe **Actions → Deploy**. Não é necessário executar `git pull` nem reinstalar dependências manualmente na VPS: as dependências da API são instaladas no build Docker. A `.venv` só precisa ser atualizada quando for usada para executar comandos fora dos containers.

```bash
# Conferência na VPS após o deploy
docker compose ps
curl http://127.0.0.1:8002/health
docker compose logs --tail=100 api
```

O healthcheck da API informa seu status e a conexão Redis; não comprova a saúde de todos os serviços. Grafana e MLflow devem ser verificados pelos respectivos logs.

Há um script de rollback, mas ele ainda precisa de revisão: usa `CINELAKE_IMAGE_TAG`, enquanto o Compose fixa a API em `latest`, e interrompe os serviços com `docker compose down`. Não considere a restauração de versão garantida pela existência desse script.

> Atualização: o projeto também conta com API principal FastAPI, cache Redis e tracking de experimentos dos modelos com MLflow. Consulte a seção [API principal](#api-principal-e-mlflow).

## API principal e MLflow

A API principal é iniciada com:

```bash
python -m cinelake serve-main-api --host 127.0.0.1 --port 8002
```

Ela expõe `GET /health`, `GET /movies`, `GET /movies/{movie_id}`, `GET /movies/trending`, `GET /users/{user_id}/recommendations` e `POST /ratings`. A documentação Swagger fica em `http://127.0.0.1:8002/docs`.

Detalhes de filmes usam Redis como cache, com TTL de cinco minutos. Configure `REDIS_HOST` e `REDIS_PORT` no `.env`; o serviço é iniciado pelo Docker Compose.

O MLflow é iniciado pelo Compose em `http://127.0.0.1:5000`. Os recomendadores registram parâmetros, métricas e artefatos dos treinamentos e avaliações. PostgreSQL é usado como backend de tracking e MinIO como armazenamento de artefatos.

## Streaming de eventos com Kafka

O projeto agora possui um fluxo de eventos com Apache Kafka e ZooKeeper. O produtor gera eventos sintéticos de interação no tópico `movie-events`; o consumidor valida o schema, persiste eventos válidos em `event_log` e encaminha mensagens inválidas ou com falha de processamento para `movie-events-dlq`.

```bash
# Iniciar Kafka e ZooKeeper
docker compose up -d zookeeper kafka

# Produzir eventos sintéticos
python -m cinelake produce-events --quantidade 10

# Consumir, validar e persistir eventos
python -m cinelake consume-events --max-mensagens 100
```

O consumidor utiliza commit manual de offsets, grupo `cinelake-consumer` e gravação idempotente por `event_id`. Configure o broker pela variável `KAFKA_BOOTSTRAP_SERVERS` (padrão: `127.0.0.1:9092`). A migração `0007_create_event_log.py` cria a tabela de auditoria dos eventos.

---

## Visão geral

O **CineLake AI** é um projeto de portfólio que constrói uma plataforma de dados end-to-end usando o catálogo do [MovieLens](https://grouplens.org/datasets/movielens/) e metadados do [TMDb](https://www.themoviedb.org/). O foco é demonstrar decisões de engenharia aplicáveis a um ambiente de produção: pipelines idempotentes, rastreabilidade de execuções, armazenamento em camadas, contratos de dados, modelo dimensional e observabilidade.

O ambiente-alvo é uma VPS Ubuntu. As portas diretas dos serviços internos são vinculadas a `127.0.0.1`, com acesso remoto por túnel SSH. O Nginx é a exceção: publica as portas 80 e 443 para acesso por domínio após a configuração do proxy e dos certificados.

O escopo reúne a fundação de dados, a camada de recomendação e as ferramentas de entrega, observabilidade e avaliação descritas neste README.

## Arquitetura

```mermaid
flowchart LR
    RAGAPI["API RAG + MCP"]
    ML["MovieLens CSV"] --> ING["Ingestão Python"]
    TMDB["TMDb API"] --> ING
    ING --> PG[("PostgreSQL")]
    ING --> RAW["JSON bruto"]
    ML --> BRONZE["Bronze - Parquet"]
    RAW --> BRONZE
    BRONZE --> MINIO[("MinIO / S3")]
    PG --> DBT["dbt"]
    DBT --> MARTS["Staging e Marts"]
    PG --> GE["Great Expectations"]
    MOVIES["Filmes e gêneros"] --> CB["Content-based"]
    PG --> CF["Filtragem colaborativa"]
    PG --> REC["Baseline de popularidade"]
    CB --> HY["Modelo híbrido"]
    CF --> HY
    REC --> RECS[("Recomendações")]
    CB --> RECS
    CF --> RECS
    HY --> RECS
    RECS --> RAGAPI
    PG --> OBS["API de observabilidade"]
    OBS --> MCP["MCP Server"]
    DOCS["ADRs - dbt - contratos - banco"] --> RAG["Coleta e indexação RAG"]
    RAG --> VDB[("PostgreSQL + pgvector")]
    VDB --> RAGAPI
    MCP --> RAGAPI
    RAGAPI --> RAGLOG[("Auditoria de consultas RAG")]
    EVAL["Avaliação Recall - MRR - Hit Rate"] --> VDB
    EXP["Exporter Prometheus"] --> PROM["Prometheus"]
    PROM --> GRAF["Grafana"]
    CLIENT["Cliente HTTP"] --> NGINX["Nginx / TLS configurável"]
    NGINX --> API["API principal"]
    API --> PG
    API --> REDIS[("Redis")]
```

| Camada | Implementação atual |
| --- | --- |
| Fontes | MovieLens e TMDb |
| Ingestão | CLI Python, auditoria em `ingestion_batch` e reexecução idempotente |
| Persistência operacional | PostgreSQL 16 com pgvector + Alembic |
| Data Lake | MinIO compatível com S3, dados Bronze em Parquet |
| Transformação | dbt: staging e marts com esquema dimensional |
| Qualidade | Contrato de `ratings` e validação com Great Expectations |
| Recomendação | Popularidade, conteúdo, colaborativa e híbrida; persistência, API e avaliação offline |
| Observabilidade | API FastAPI, exporter Prometheus, Prometheus e Grafana |
| IA agêntica | API de ferramentas HTTP com Bearer token, auditoria e limite de requisições; integração local RAG+MCP |
| RAG | Coleta, embeddings, busca vetorial, avaliação e contexto para LLM |
| Avaliação do agente | Chamadas à API `/ask`, dataset versionado, métricas de ferramentas/documentos e registro no MLflow |
| Chaos Lab | Cenários de indisponibilidade, falha de pipeline, evento inválido e atraso local |

## Evidências visuais

As capturas abaixo documentam as principais superfícies operacionais e analíticas da plataforma: catálogo de dados, transformação com dbt, APIs e monitoramento.

### Catálogo e linhagem de dados

![Catálogo dbt da tabela bruta raw.movies](docs/assets/screenshots/dbt-raw-movies-catalog.png)

<p align="center"><em>Catálogo da tabela <code>raw.movies</code>: origem MovieLens, metadados e descrição da camada bruta.</em></p>

![Linhagem dos modelos dbt](docs/assets/screenshots/dbt-lineage.png)

<p align="center"><em>Linhagem dbt das fontes <code>raw</code>, modelos de staging e marts dimensionais consumidos pela camada analítica.</em></p>

### APIs da plataforma

![Documentação da API principal](docs/assets/screenshots/api-principal.png)

<p align="center"><em>API principal: catálogo, filmes em alta, avaliações e recomendações personalizadas.</em></p>

![Documentação da API RAG e MCP](docs/assets/screenshots/api-rag-mcp.png)

<p align="center"><em>API RAG + MCP: busca semântica, recomendações e ferramentas de IA expostas via HTTP.</em></p>

![Documentação da API de observabilidade](docs/assets/screenshots/api-observabilidade.png)

<p align="center"><em>API de observabilidade: healthcheck, métricas operacionais e freshness das fontes de dados.</em></p>

### Observabilidade analítica

![Dashboard DataOps no Power BI](docs/assets/screenshots/power-bi-dataops.png)

<p align="center"><em>Dashboard DataOps no Power BI: volume processado, pipelines monitorados, freshness, falhas, qualidade e histórico de execuções.</em></p>

## Principais capacidades

- Ingestão do MovieLens no PostgreSQL com `ON CONFLICT`: filmes e links são atualizados; ratings e tags não são duplicados.
- Ingestão incremental do TMDb com watermark persistido, limite de taxa, timeout e retentativas com backoff exponencial.
- Auditoria de cada execução com status, timestamps, volume processado e mensagem de erro.
- Conversão de CSV e JSON para Parquet e publicação na camada Bronze do MinIO.
- Modelos dbt para dimensões `dim_date`, `dim_movie`, `dim_user` e fato `fact_rating`.
- Contrato de dados para ratings — campos obrigatórios e faixa de nota entre `0.5` e `5.0`.
- Endpoints de saúde e freshness; métricas de pipeline compatíveis com Prometheus.
- Ferramentas MCP para saúde, execução de pipelines, qualidade, esquema e linhagem simplificada.
- Coleta de contexto para RAG a partir de ADRs, runbooks, contratos, modelos dbt e metadados operacionais.
- Indexação idempotente de documentos RAG no PostgreSQL/pgvector com embeddings de 384 dimensões.
- Endpoint `POST /ask` que combina busca vetorial e ferramenta MCP adequada ao contexto da pergunta.
- Auditoria de perguntas RAG, documentos recuperados, ferramentas acionadas, latência, erros e status HTTP.
- Avaliação da recuperação com Recall@k, MRR e Hit Rate@k, com resultado detalhado em JSON.
- Quatro estratégias de recomendação: popularidade, conteúdo por gêneros, colaborativa e híbrida.
- Persistência dos rankings por usuário, endpoints de consulta e avaliação offline comparativa.
- Avaliação ponta a ponta do contexto RAG+MCP, com relatório por pergunta e métricas agregadas.

## Stack

`Python` · `PostgreSQL + pgvector` · `Docker Compose` · `MinIO` · `Apache Parquet` · `SQLAlchemy` · `Alembic` · `dbt` · `Great Expectations` · `scikit-learn` · `scikit-surprise` · `FastAPI` · `Prometheus` · `Grafana` · `Sentence Transformers` · `Model Context Protocol`

## Pré-requisitos

- Python 3.10 ou superior
- Docker Engine com Docker Compose v2
- PostgreSQL, MinIO, Prometheus e Grafana são iniciados pelo Compose
- Uma chave de API do TMDb para a ingestão de metadados

## Início rápido

### 1. Preparar o ambiente

```bash
git clone https://github.com/CostaPaiiva/CineLake-AI.git
cd CineLake-AI

python -m venv .venv
source .venv/bin/activate        # Linux/macOS
# .venv\Scripts\Activate.ps1     # Windows PowerShell

python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
cp .env.example .env
```

No Windows PowerShell, use `Copy-Item .env.example .env` em vez de `cp` caso necessário.

### 2. Configurar variáveis de ambiente

Edite o arquivo `.env`. Para uso local, os valores de `POSTGRES_HOST` e `MINIO_ENDPOINT` já apontam para `127.0.0.1`. Antes de executar a ingestão TMDb, defina uma chave válida:

```dotenv
TMDB_API_KEY=sua_chave_do_tmdb
```

Nunca envie o `.env` ao repositório. Ele contém credenciais e já está ignorado pelo Git.

### Política de publicação segura

Este README contém apenas valores locais, placeholders e nomes de variáveis. Antes de publicar alterações, confirme que nenhum valor real foi inserido na documentação ou em arquivos versionados:

- não inclua `.env`, `terraform.tfvars`, arquivos `.pem`, chaves SSH privadas ou tokens;
- use `*.example` para configurações de referência, sempre com valores fictícios;
- mantenha senhas, tokens e chaves em secrets do GitHub, no ambiente da VPS ou em um cofre de segredos;
- revise `git diff` antes do commit e remova qualquer credencial que apareça no histórico.

Os endereços `127.0.0.1` usados nos exemplos são interfaces locais da máquina onde os serviços estão executando. Substitua-os por placeholders como `<IP_DA_VPS>` ou `<DOMINIO>` em exemplos destinados a ambientes externos.

### 3. Iniciar a infraestrutura e criar o schema

```bash
docker compose up -d
docker compose ps

alembic upgrade head
python -m cinelake check-db
```

### 4. Baixar e ingerir o MovieLens

```bash
mkdir -p data/raw/movielens
curl -L -o data/raw/movielens/ml-latest-small.zip \
  https://files.grouplens.org/datasets/movielens/ml-latest-small.zip
unzip data/raw/movielens/ml-latest-small.zip -d data/raw/movielens

python -m cinelake ingest-movielens
```

### 5. Enriquecer com TMDb e publicar a camada Bronze

```bash
# Teste com um lote pequeno
python -m cinelake ingest-tmdb --max-filmes 10

# Gera Parquet e envia para s3://data-lake/bronze/
python -m cinelake ingest-datalake-bronze
```

> A ingestão do TMDb depende de `links.tmdb_id`, preenchido pela ingestão anterior do MovieLens. O watermark permite continuar de onde a execução anterior parou.

### 6. Construir a camada analítica

```bash
cd dbt_project
dbt debug
dbt run
dbt test
```

### 7. Criar o índice de conhecimento RAG

```bash
cd ..

# Coleta contexto do repositório e do banco em JSON normalizado
python -m cinelake collect-rag-documents

# Gera embeddings e faz upsert em rag_documents (pgvector)
python -m cinelake index-rag-documents
```

Na primeira execução, o modelo `all-MiniLM-L6-v2` será baixado. As migrações aplicadas no passo 3 habilitam a extensão `vector` e criam as tabelas `rag_documents` e `rag_query_log`.

### 8. Gerar e avaliar recomendações

```bash
# Exibe os filmes com maior score de popularidade ponderada
python -m cinelake train-popularity-model

# Persiste recomendações globais para os usuários existentes
python -m cinelake generate-popular-recommendations --top-n 100

# Recomendação personalizada por gêneros
python -m cinelake train-content-based-model
python -m cinelake generate-content-recommendations --top-n 100

# Filtragem colaborativa item-item baseada nas avaliações
python -m cinelake train-collaborative-model
python -m cinelake generate-collaborative-recommendations --top-n 100

# Combina content-based e colaborativa
python -m cinelake generate-hybrid-recommendations \
  --top-n 100 --peso-content 0.4 --peso-collab 0.6

# Compara os modelos usando métricas offline
python -m cinelake evaluate-all-models --top-k 10
```

A tabela `recommendations` é criada pelas migrações do passo 3. O modelo de popularidade é global; os modelos content-based, colaborativo e híbrido são personalizados por usuário.

## Comandos da CLI

| Comando | Finalidade |
| --- | --- |
| `python -m cinelake check-db` | Verifica a conexão com PostgreSQL |
| `python -m cinelake ingest-movielens [--data-dir CAMINHO]` | Carrega os CSVs do MovieLens de forma idempotente |
| `python -m cinelake ingest-tmdb [--max-filmes N]` | Busca metadados incrementais no TMDb |
| `python -m cinelake ingest-datalake-bronze` | Converte dados brutos em Parquet e os envia ao MinIO |
| `python -m cinelake serve-observability` | Inicia a API FastAPI de observabilidade |
| `python -m cinelake run-metrics-exporter` | Inicia o endpoint Prometheus na porta 8000 |
| `python -m cinelake collect-rag-documents` | Coleta e normaliza documentos de contexto para RAG |
| `python -m cinelake index-rag-documents` | Gera embeddings e indexa documentos no pgvector |
| `python -m cinelake serve-rag-mcp` | Inicia a API que combina RAG e MCP na porta 8001 |
| `python -m cinelake evaluate-rag [--dataset CAMINHO] [--k N]` | Avalia a recuperação semântica do RAG |
| `python -m cinelake train-popularity-model` | Calcula e mostra o ranking de popularidade ponderada |
| `python -m cinelake generate-popular-recommendations [--top-n N]` | Gera e persiste recomendações populares |
| `python -m cinelake train-content-based-model` | Calcula similaridade item-item a partir dos gêneros |
| `python -m cinelake generate-content-recommendations [--top-n N]` | Gera recomendações personalizadas por conteúdo |
| `python -m cinelake train-collaborative-model` | Calcula similaridade item-item a partir das avaliações |
| `python -m cinelake generate-collaborative-recommendations [--top-n N]` | Gera recomendações colaborativas personalizadas |
| `python -m cinelake generate-hybrid-recommendations [--peso-content X] [--peso-collab Y]` | Combina os rankings content-based e colaborativo |
| `python -m cinelake evaluate-all-models [--top-k N]` | Compara os modelos de recomendação offline |
| `python -m cinelake serve-main-api` | Inicia a API principal na porta 8002 |
| `python -m cinelake produce-events --quantidade 10` | Publica eventos sintéticos no Kafka |
| `python -m cinelake consume-events --max-mensagens 10` | Consome e persiste eventos válidos |
| `python -m cinelake serve-mcp` | Inicia o servidor HTTP de ferramentas na porta 8010 |
| `python -m cinelake run-benchmarks` | Executa os benchmarks integrados ao runner |
| `python -m cinelake evaluate-agent [--dataset CAMINHO] [--top-k N]` | Avalia seleção de ferramentas, documentos recuperados e latência da API RAG+MCP |
| `python -m cinelake chaos-lab --cenario NOME` | Executa um cenário de falha; `all` executa os sete cenários e é o padrão se o argumento for omitido |

## Operação

### Segurança e proxy reverso

O Compose inclui `nginx:alpine` com configurações em `infrastructure/nginx/`. O virtual host usa o domínio de exemplo `cinelake.seudominio.com`, redireciona HTTP para HTTPS e reserva `/.well-known/acme-challenge/` para validação ACME.

| Rota pública configurada | Destino interno |
| --- | --- |
| `/api/` | `api:8002` |
| `/rag/` | `api:8001` |
| `/mcp/` | `api:8010` |
| `/grafana/` | `grafana:3000` |
| `/mlflow/` | `mlflow:5000` |

A rota `/api/` aplica limite de 20 requisições por segundo por IP, com tolerância de pico de 40. A configuração não adiciona autenticação no proxy; cada serviço precisa de seus próprios controles de acesso. Grafana e MLflow também precisam ser configurados para funcionamento sob subcaminhos.

Antes de iniciar o Nginx, substitua o domínio de exemplo e disponibilize `fullchain.pem` e `privkey.pem` em `infrastructure/nginx/certs/`. Sem esses arquivos, o bloco HTTPS não inicia. O Dockerfile atual inicia apenas a API principal; as rotas `/rag/` e `/mcp/` dependem de processos acessíveis nos destinos configurados e não são ativadas somente pela presença das rotas.

```bash
# Na VPS, após preparar domínio e certificados
docker compose run --rm --no-deps nginx nginx -t
docker compose up -d nginx
```

O [guia Nginx/TLS](docs/security/nginx_tls.md) descreve a emissão com Certbot. A renovação exige manter os certificados montados sincronizados: se forem copiados do diretório do Let's Encrypt, o processo de renovação deve atualizar essas cópias antes de recarregar o Nginx. No modo standalone, a porta 80 precisa estar disponível para o Certbot.

Os guias de [credenciais](docs/security/credentials.md) e [hardening](docs/security/hardening.md) cobrem senhas, SSH, UFW, Fail2ban e atualizações do sistema. São procedimentos de configuração, não confirmação de que foram aplicados na VPS. Para bancos já inicializados, alterar apenas o `.env` não altera a senha persistida: a rotação também precisa ser realizada no serviço.

```bash
# Verificação básica no host Linux, na raiz do repositório
bash scripts/security_check.sh
```

O script consulta UFW, Fail2ban, sockets em escuta, permissões do `.env` e usuários configurados nos containers. Requer `sudo`, systemd e Docker; pode parar se uma verificação falhar. Seu relatório é uma inspeção operacional, não uma certificação de segurança.

### Observabilidade

Há dois processos distintos que podem usar a porta `8000`. Execute **apenas um por vez**.

#### API de observabilidade

```bash
python -m cinelake serve-observability --host 127.0.0.1 --port 8000
curl http://127.0.0.1:8000/health
curl http://127.0.0.1:8000/metrics
curl http://127.0.0.1:8000/freshness
```

Os endpoints retornam JSON com conectividade, contagens de tabelas e freshness das fontes.

#### Exporter Prometheus

```bash
python -m cinelake run-metrics-exporter --port 8000
curl http://127.0.0.1:8000/metrics
```

Neste modo, `/metrics` retorna o formato de texto do Prometheus. O serviço `prometheus` do Compose coleta `host.docker.internal:8000`; portanto, o exporter precisa permanecer em execução na VPS. O Compose não inicializa esse processo Python automaticamente.

Prometheus e Grafana ficam disponíveis somente no host:

| Serviço | Porta na VPS | Acesso recomendado |
| --- | --- | --- |
| Grafana | `127.0.0.1:3000` | Túnel SSH |
| Prometheus | `127.0.0.1:9090` | Túnel SSH |
| MinIO Console | `127.0.0.1:9001` | Túnel SSH |

Exemplo de túnel para o Grafana:

```bash
ssh -L 3000:127.0.0.1:3000 <USUARIO>@<IP_DA_VPS>
```

Depois, abra `http://127.0.0.1:3000` no navegador local.

### Qualidade de dados

O contrato de `ratings` é definido em `src/cinelake/data_quality/data_contracts/ratings_contract.py`. A primeira configuração cria o datasource e a suíte de expectativas; em seguida, a validação consulta até mil registros de `ratings`.

```bash
python -c "from cinelake.data_quality.setup import configurar_ge; from cinelake.data_quality.validate import criar_data_context; configurar_ge(criar_data_context())"
python -c "from cinelake.data_quality.validate import validar_ratings; print(validar_ratings())"
```

Também existe a DAG `run_data_quality`, preparada para executar a validação diariamente em uma instalação externa do Apache Airflow.

### MCP Server

O módulo atual expõe ferramentas por uma API FastAPI HTTP. Trata-se de uma interface própria com `POST /tools/{tool_name}`, não de um transporte MCP padrão via `stdio` ou Streamable HTTP. As ferramentas permitem consultar:

- Saúde e freshness dos dados
- Histórico e detalhes de pipelines
- Falhas de qualidade
- Esquema e linhagem simplificada

```bash
python -m cinelake serve-mcp --host 127.0.0.1 --port 8010
```

Defina `MCP_TOKEN` no ambiente e envie `Authorization: Bearer <token>` nas chamadas às ferramentas. O corpo recebe `{"argumentos": {}}`. O servidor tem `GET /health` sem autenticação, limite em memória de 60 chamadas por minuto por nome de token e auditoria em `mcp_audit_log` (migração 0008). O limite não é compartilhado entre processos. Use túnel SSH para acesso remoto ao endereço local.

### Power BI

O script `scripts/create_powerbi_views.sql` cria as views `mart_powerbi_executive_overview`, `mart_powerbi_recommendation_analytics` e `mart_powerbi_data_engineering_monitoring`. `scripts/populate_model_metrics.py` popula as métricas de modelos.

A avaliação unificada em `cinelake.recommender.evaluate_models` compara `popularity_baseline`, `content_based`, `collaborative_item_item` e `hybrid`. O script de população usa `top_k=10` e grava `model_name`, `precision_medio`, `recall_medio` e `hit_rate` em `model_metrics`, descartando resultados com erro.

```bash
# Na VPS, usando a .venv com dependências instaladas e recomendações disponíveis
python scripts/populate_model_metrics.py
```

O script usa `if_exists="replace"`: substitui a tabela, sem preservar histórico. Se as views já dependerem de `model_metrics`, o PostgreSQL pode impedir essa substituição; a atualização incremental dessa tabela ainda precisa ser implementada. Na configuração inicial, execute a população antes da criação das views.

```bash
# Na VPS, com o banco e as tabelas de origem disponíveis
docker exec -i cinelake-postgres psql -v ON_ERROR_STOP=1 -U cinelake -d cinelake < scripts/create_powerbi_views.sql
```

No PowerShell do PC, mantenha aberto um túnel SSH:

```powershell
ssh -N -L 15432:127.0.0.1:5432 USUARIO@IP_DA_VPS
```

No conector PostgreSQL do Power BI, informe servidor `localhost:15432`, banco `cinelake` e as credenciais do banco.

### Infraestrutura como código

`infrastructure/terraform/` contém configuração para uma **nova VPS na Hetzner Cloud**, chave SSH, firewall e bootstrap com cloud-init. Ela não gerencia automaticamente a VPS Contabo existente. O código requer Terraform >= 1.5 e o provider `hetznercloud/hcloud`.

```bash
cd infrastructure/terraform
terraform init
terraform validate
```

Use `terraform.tfvars.example` como referência para token, servidor, localização, chave pública e CIDR SSH. Antes de provisionar, revise `terraform plan`: aplicar essa configuração cria recursos na Hetzner e pode gerar cobrança. O backend remoto está apenas comentado como exemplo; não há estado remoto configurado por padrão.

### Benchmarks

```bash
python -m cinelake run-benchmarks
```

O runner compara CSV/Parquet, consultas com/sem índice, Redis/consulta direta e ingestão full/incremental. Salva os resultados em `docs/benchmarks/resultados.json` e tenta registrar métricas no experimento `benchmarks` do MLflow. Requer dados MovieLens locais, PostgreSQL e Redis conforme o cenário.

Há também um módulo de partition pruning, ainda não integrado ao runner. Os resultados Markdown são um template sem medições preenchidas; não representam ganhos comprovados. Execute benchmarks em uma base de testes, pois os cenários de índice e ingestão podem alterar o banco.

### RAG + MCP API

O módulo `cinelake.rag` coleta ADRs, runbooks, modelos e schemas dbt, contratos de dados, esquema do PostgreSQL e o histórico de pipelines. Os documentos são normalizados em JSON, vetorizados pelo modelo `all-MiniLM-L6-v2` e indexados com upsert idempotente em `rag_documents`.

Inicie a API RAG+MCP:

```bash
python -m cinelake serve-rag-mcp --host 127.0.0.1 --port 8001
```

Envie uma pergunta:

```bash
curl -X POST http://127.0.0.1:8001/ask \
  -H "Content-Type: application/json" \
  -d '{"texto":"Qual é o status da plataforma?", "top_k": 5}'
```

O endpoint recupera documentos semanticamente similares e seleciona, quando aplicável, uma ferramenta MCP local para obter contexto operacional atual. A resposta devolve o contexto estruturado; a geração final por um LLM ainda não é implementada.

Cada requisição é registrada em `rag_query_log`, incluindo documentos recuperados, ferramenta MCP, latência, status e possível erro. Consulte as métricas agregadas e as dez últimas consultas:

```bash
curl http://127.0.0.1:8001/rag/metrics
```

O mesmo serviço expõe recomendações globais, personalizadas e rankings persistidos:

```bash
curl "http://127.0.0.1:8001/recommendations/popular?top_n=10"
curl "http://127.0.0.1:8001/recommendations/user/1?modelo=hybrid&top_n=10"
curl "http://127.0.0.1:8001/recommendations/model/content_based?user_id=1&top_n=10"
```

### Avaliação do RAG

O comando de avaliação recebe um dataset JSON com a chave `perguntas`; cada item deve conter `id`, `texto` e `documentos_relevantes` (títulos esperados). Ele calcula Recall@k, MRR e Hit Rate@k, registra a execução em `ingestion_batch` e salva o detalhamento em `data/rag/evaluation/results.json`.

```bash
python -m cinelake evaluate-rag \
  --dataset data/rag/evaluation/eval_dataset.json \
  --k 5
```

O dataset RAG versionado contém cinco perguntas e usa `documentos_relevantes`. Ele é distinto do dataset de avaliação do agente abaixo.

### Avaliação do agente RAG + MCP

O módulo `cinelake.agent_eval` consulta `POST http://127.0.0.1:8001/ask` e compara a ferramenta escolhida e os títulos dos documentos retornados com o dataset esperado. Prepare o índice RAG e mantenha a API RAG+MCP em execução:

```bash
# Terminal 1, na VPS, com a .venv ativa
python -m cinelake serve-rag-mcp --host 127.0.0.1 --port 8001
```

```bash
# Terminal 2, na raiz do projeto, com a .venv ativa
python -m cinelake evaluate-agent \
  --dataset data/agent_evaluation/eval_dataset.json \
  --top-k 5
```

O dataset padrão contém seis perguntas. Cada item usa `id`, `texto`, `ferramenta_esperada` e `documentos_esperados` (títulos exatos; a lista pode estar vazia). Os cenários cobrem pipelines, saúde, freshness, schema, qualidade e linhagem.

| Métrica | Cálculo atual |
| --- | --- |
| `tool_selection_accuracy` | Acertos de ferramenta divididos pelo total de perguntas |
| `document_hit_rate` | Perguntas com ao menos um documento esperado recuperado, divididas pelo total de perguntas |
| `document_recall_medio` | Média do recall nas respostas bem-sucedidas com documentos esperados |
| `latencia_media_ms` | Latência média das chamadas bem-sucedidas |

O relatório em `docs/agent_evaluation/resultados.json` inclui resumo, detalhes por pergunta e erros de chamada. O avaliador também tenta enviar as métricas ao experimento `agent_evaluation` do MLflow; falhas nesse envio geram um aviso sem impedir o relatório local.

Na implementação atual, perguntas sem documentos esperados e chamadas com erro entram no denominador do hit rate. Com o dataset padrão, apenas três das seis perguntas têm documentos esperados, limitando esse indicador a 0,5. Consulte os detalhes antes de comparar resultados ou aplicar metas. Essa avaliação mede ferramentas e recuperação de contexto, não a qualidade de uma resposta final gerada por LLM.

### Chaos Lab

O módulo `cinelake.chaos` permite executar sete cenários de falha. Use uma instalação Linux de laboratório, com dependências Python, Docker acessível e os serviços do projeto disponíveis. Os nomes dos containers são fixos no código; os cenários de queda atuam sobre `cinelake-postgres`, `cinelake-minio` e `cinelake-kafka`.

**A execução pode interromper serviços e inserir dados de teste.** O cenário `mcp_down` encerra processos que correspondam a `serve-mcp` via `pkill` e exige reinício manual. Não execute o conjunto completo durante um deploy ou em uma VPS atendendo usuários.

| Cenário | Comportamento implementado |
| --- | --- |
| `postgres_down` | Para e inicia o PostgreSQL; verifica a reconexão com `SELECT 1` |
| `minio_down` | Para e inicia o MinIO, com espera fixa após a inicialização |
| `kafka_down` | Para e inicia o Kafka, com espera fixa após a inicialização |
| `mcp_down` | Encerra o servidor de ferramentas local; não o reinicia automaticamente |
| `pipeline_failure` | Insere uma falha sintética com origem `chaos_test` em `ingestion_batch` |
| `dlq_event` | Publica um evento inválido em `movie-events`; depende do consumidor para encaminhamento à DLQ |
| `high_latency` | Pausa o próprio processo do teste; não injeta atraso na API nem na rede |

```bash
# Exemplo individual: atraso apenas no processo do laboratório
python -m cinelake chaos-lab --cenario high_latency

# Somente em ambiente de laboratório: executa TODOS os cenários
python -m cinelake chaos-lab --cenario all
```

No modo individual, PostgreSQL, MinIO e Kafka ficam parados por 30 segundos; o MCP aguarda 20 segundos, e a pausa local é de 3000 ms. O modo `all` usa 20 segundos nos cenários de queda e 1000 ms na pausa local, além das esperas de inicialização.

A execução individual exibe o resultado nos logs. O modo `all` salva `docs/chaos_lab/resultados.json`, incluindo erros por cenário. O laboratório ainda não comprova recuperação completa: MinIO e Kafka não têm sondas de recuperação nesses cenários, o envio à DLQ não é verificado e os comandos Docker não validam o código de saída. Também não há garantia de reinício em caso de interrupção do teste. Os timestamps do modo `all` são preenchidos após cada cenário e não devem ser usados como duração real.

### Sistema de recomendação

O CineLake AI possui quatro estratégias:

- **Popularidade:** ranking global com média ponderada.
- **Content-based:** recomenda filmes semelhantes aos que o usuário avaliou positivamente, com base em gêneros.
- **Colaborativa:** usa padrões de avaliações para recomendar itens similares aos já consumidos pelo usuário.
- **Híbrida:** normaliza e combina os scores content-based e colaborativo; os pesos padrão são `0.4` e `0.6`, respectivamente.

As recomendações são persistidas por modelo em `recommendations`. A avaliação usa divisão temporal dos ratings e mede Precision@k, Recall@k e Hit Rate. O comando `evaluate-all-models` compara as estratégias disponíveis.

#### Baseline por popularidade

O baseline usa a fórmula de popularidade ponderada do IMDb:

```text
(v / (v + m)) × R + (m / (v + m)) × C
```

Onde `v` é o número de avaliações do filme, `R` é sua nota média, `m` é o mínimo de votos configurado e `C` é a média global.

## Testes e qualidade de código

```bash
# Testes unitários e de integração (requerem infraestrutura ativa para os marcados como integration)
pytest

# Apenas testes unitários
pytest -m "not integration"

ruff check .
ruff format --check .
mypy src
```

## Estrutura do repositório

```text
.
├── airflow/                 # DAGs de orquestração
├── alembic/                 # Migrações do PostgreSQL
├── dbt_project/             # Modelos staging e marts
├── docs/                    # Guia operacional e ADRs
├── infrastructure/          # Configuração de Prometheus e Grafana
│   ├── nginx/               # Proxy reverso e configuração HTTP/TLS
│   └── terraform/           # Hetzner Cloud, firewall e cloud-init
├── scripts/                 # Deploy, rollback, CI e views Power BI
├── src/cinelake/
│   ├── ingestion/           # MovieLens e TMDb
│   ├── datalake/            # Bronze e cliente MinIO
│   ├── data_quality/        # Contratos e Great Expectations
│   ├── observability/       # API, health e métricas
│   ├── benchmarks/          # Experimentos de desempenho
│   ├── agent_eval/          # Avaliação HTTP do agente RAG+MCP
│   ├── chaos/               # Cenários e runner de injeção de falhas
│   ├── mlops/               # Tracking MLflow
│   ├── streaming/           # Kafka, validação e DLQ
│   ├── mcp_server/          # Servidor e ferramentas MCP
│   ├── rag/                 # Coleta, recuperação, avaliação e observabilidade RAG
│   ├── recommender/          # Popularidade, conteúdo, colaborativa, híbrida e avaliação
│   └── api/                 # API RAG + MCP
└── tests/                   # Testes unitários e de integração
```

## Documentação

- [Guia operacional](docs/GUIA_OPERACIONAL.md)
- [Nginx e certificados TLS](docs/security/nginx_tls.md)
- [Hardening da VPS](docs/security/hardening.md)
- [Gerenciamento de credenciais](docs/security/credentials.md)
- [Benchmarks e metodologia](docs/benchmarks/README.md)
- [Template de resultados](docs/benchmarks/resultados.md)
- [Guia de avaliação do agente](docs/agent_evaluation/README.md)
- [Guia do Chaos Lab](docs/chaos_lab/README.md)
- [Dataset de avaliação do agente](data/agent_evaluation/eval_dataset.json)
- [Dataset de recuperação RAG](data/rag/evaluation/eval_dataset.json)
- [Configuração Terraform](infrastructure/terraform/main.tf)
- [ADR-001 — Desenvolvimento em VPS remota](docs/adr/ADR-001-remote-vps-development.md)
- [ADR-002 — RAG e MCP como camada de IA](docs/adr/ADR-002-rag-mcp-as-ai-layer.md)
- [ADR-003 — Infraestrutura PostgreSQL em Docker](docs/adr/ADR-003-docker-postgresql-infra.md)
- [ADR-004 — Ingestão idempotente](docs/adr/ADR-004-ingestion-pipeline-idempotency.md)

## Próximos passos e sugestões de evolução

Se você quiser continuar evoluindo este projeto, sugestões recomendadas:

- **Adicionar PySpark para escala:** Processamento distribuído de grandes volumes de dados no Data Lake.
- **Implementar Model Registry completo no MLflow:** Gerenciamento do ciclo de vida, estágios (*Staging*, *Production*, *Archived*) e versionamento formal de modelos.
- **Adicionar OpenTelemetry:** Rastreamento distribuído (*distributed tracing*) de ponta a ponta entre APIs, banco, streaming e chamadas MCP.
- **Criar alertas com Alertmanager:** Integração do Prometheus Alertmanager com Slack/Discord/Email para notificações de incidentes.
- **Adicionar data contracts versionados:** Validação rigorosa de schemas e contratos de dados antes da ingestão e transformação.
- **Implementar multi-tenant no RAG:** Isolamento lógico e controle de acesso por tenant/usuário na busca vetorial do `pgvector`.
- **Criar CLI interativa para o agente:** Interface conversacional interativa no terminal (estilo chat REPL) com suporte a streaming de tokens.

---

### Melhorias técnicas contínuas

- Supervisionar os processos ainda externos ao Compose, incluindo o servidor de ferramentas HTTP.
- Evoluir a orquestração do Airflow para os pipelines de ingestão e transformação.
- Condicionar o deploy ao sucesso do CI e revisar rollback e versionamento efetivo das imagens.
- Evoluir o tracking MLflow com versionamento de modelos e retreinamento automatizado.
- Registrar resultados reproduzíveis de benchmarks e integrar partition pruning ao runner.
- Ampliar os datasets de avaliação e revisar denominadores e metas das métricas do agente.
- Evoluir o Chaos Lab com recuperação garantida, sondas de saúde, verificação da DLQ e medição correta de duração.
- Atualizar `model_metrics` sem substituir a tabela e preservar histórico de avaliações.
- Integrar um provedor LLM para transformar o contexto RAG+MCP em respostas finais.
- Ampliar o dataset de avaliação e adicionar métricas de relevância e segurança ao fluxo RAG.
- Gerar linhagem automaticamente a partir dos artefatos do dbt.

## Licença

Este projeto é distribuído sob a [Apache License 2.0](LICENSE).

Copyright 2026 CineLake AI Contributors.

O código do projeto e os dados/serviços de terceiros utilizados pela plataforma podem estar sujeitos a licenças e termos próprios. Consulte as condições do MovieLens, TMDb, modelos de embeddings e dependências antes de redistribuir esses componentes.
