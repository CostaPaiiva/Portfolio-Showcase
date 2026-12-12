# Cloud DataLake Sentinel

Pipeline de Engenharia de Dados na nuvem (AWS via LocalStack + Terraform + Python + PostgreSQL) projetado com **Defesa em Profundidade**, **DevSecOps (Shift-Left)**, **Simulação de Ataques CloudTrail** e **Detection Engineering em SQL**.

O objetivo do projeto é demonstrar como construir um Data Lake resiliente onde ingestão, governança de contratos de dados, blindagem de infraestrutura e detecção de invasões operam de forma integrada — reproduzível localmente com custo zero.

---

## Arquitetura

```mermaid
flowchart LR
    subgraph Sources["Fontes & Simulação"]
        API["Kraken Public API\n(Cotações Reais)"]
        PROBES["Payloads Inválidos / Ataques\n(SQLi, SSRF, Poisoning)"]
        SIM["Simulador CloudTrail\n(23 eventos: VPC + 3 ataques)"]
    end

    subgraph Runtime["Execução Blindada (Docker)"]
        ETL["Pipeline Python\n(non-root UID 10001 | read-only | cap_drop ALL)\nPydantic extra=forbid"]
    end

    subgraph AWS["Infraestrutura AWS via Terraform (LocalStack)"]
        STS["IAM Role + STS\n(Menor Privilégio | Sem DeleteObject)"]
        SM["Secrets Manager\n(Credenciais PostgreSQL)"]
        KMS["KMS CMK\n(Rotação Automática)"]
        S3["S3 Data Lake\n(SSE-KMS | BPA | Versioning | TLS)\nraw/ • curated/ • quarantine/"]
    end

    subgraph DB["PostgreSQL 16 (3 Schemas)"]
        PG_A["analytics.market_events\n(Idempotente + CHECK)"]
        PG_Q["quarantine.rejected_events\n(Forense JSONB)"]
        PG_S["security.cloudtrail_events\n(INET + GIN + Índice Parcial)"]
    end

    subgraph BlueTeam["Detection Engineering"]
        SIEM["detect.py (SQL SIEM)\nRole Read-Only: sentinel_analyst_ro"]
    end

    API --> ETL
    PROBES --> ETL
    ETL --> STS
    STS --> SM
    STS --> S3
    KMS -. "Criptografia" .-> S3
    KMS -. "Criptografia" .-> SM
    ETL -- "Válidos" --> PG_A
    ETL -- "Bloqueados" --> PG_Q
    SIM --> S3
    SIM --> PG_S
    PG_S --> SIEM
    PG_Q --> SIEM
```

---

## Pilares Implementados

### 1. Engenharia de Dados
* **Arquitetura Medallion no S3:** particionamento Hive-style (`raw/dt=YYYY-MM-DD/`, `curated/dt=YYYY-MM-DD/` e `quarantine/dt=YYYY-MM-DD/`).
* **Contratos de Dados Rígidos:** validação com Pydantic (`ConfigDict(extra="forbid")`), rejeitando tipos inválidos, valores negativos e campos inesperados sem derrubar o lote.
* **Idempotência e Integridade:** geração determinística de `event_id` (SHA-256) combinada com `ON CONFLICT (event_id) DO NOTHING` e constraints `CHECK` no PostgreSQL.
* **Modelagem Separada por Domínio:** schemas dedicados (`analytics`, `quarantine` e `security`) com índices compostos, índice `GIN` para payloads `JSONB` e índice parcial para erros de acesso (`WHERE error_code IS NOT NULL`).

### 2. Cloud Security & DevSecOps (Shift-Left)
* **Infraestrutura como Código (Terraform):** provisionamento declarativo de chave **KMS CMK** com rotação ativa, bucket **S3** com **SSE-KMS**, **Bucket Key**, **4 travas de Block Public Access**, **Versionamento** e **Bucket Policy** exigindo HTTPS (`aws:SecureTransport`).
* **Zero Senhas no Código:** o pipeline assume a IAM Role (`sentinel-etl-pipeline-role`) via **STS (`AssumeRole`)** com sessão de 15 minutos e recupera a senha do banco em memória pelo **Secrets Manager** (sem permissão `s3:DeleteObject` nem `secretsmanager:ListSecrets`).
* **Container Hardening:** `Dockerfile` enxuto (`python:3.12-slim`) executando como usuário não-root (`UID 10001`), sistema de arquivos somente leitura (`read_only: true`), `cap_drop: ALL` e `no-new-privileges:true`.
* **Auditoria Automatizada com Trivy:**
  * Scan de segredos (`trivy fs --scanners secret`): **0 vazamentos**.
  * Scan de misconfiguração IaC e Dockerfile (`trivy config --severity HIGH,CRITICAL`): **0 falhas** em Terraform e Dockerfile.
  * Scan de dependências da imagem (`trivy image`): **0 CVEs** nas 19 bibliotecas Python instaladas e **0 CVEs críticos**.

### 3. Ethical Hacking & Detection Engineering (Blue Team)
* **Testes de Ingestão Ofensiva:** injeção controlada de tentativa de **SQL Injection**, **SSRF Probe** (`169.254.169.254`) e **Data Poisoning** desviados para a camada de quarentena.
* **Simulação CloudTrail:** geração de 23 eventos JSON compatíveis com AWS CloudTrail combinando baseline legítimo (`10.0.2.15`) com 3 ataques reais de nuvem.
* **Motor SIEM em SQL sob Menor Privilégio:** `detection/detect.py` reduz a sessão do banco para `SET ROLE sentinel_analyst_ro` (somente `SELECT`, bloqueando `DELETE`/`TRUNCATE` em logs de auditoria) e executa 4 regras de correlação:

| Regra | Severidade | Detecção | Técnica SQL Aplicada |
| :--- | :--- | :--- | :--- |
| `RULE-001` | `CRITICAL` | Escalação de privilégio IAM (`AttachUserPolicy`, `CreateAccessKey`) | Extração `JSONB` (`->>`) + filtro de ações críticas |
| `RULE-002` | `HIGH` | Uso de token STS interno fora da VPC (`10.0.0.0/16`) + exfiltração S3/KMS | Operador de rede `INET` (`<<=`) + `COUNT(*) FILTER` |
| `RULE-003` | `HIGH` | Rajada de `AccessDenied` (enumeração / reconhecimento) | Janela temporal + `HAVING COUNT(*) >= 3` + `STRING_AGG` |
| `RULE-004` | `MEDIUM` | Correlação de ameaças bloqueadas na ingestão | Agregação forense em `quarantine.rejected_events` |

---

## Estrutura do Repositório

```text
cloud-datalake-sentinel/
├── docker-compose.yml         # LocalStack (4567), PostgreSQL 16 (5439) e perfil ETL blindado
├── .env.example               # Template de variáveis (sem segredos reais)
├── .gitignore                 # Bloqueia .env, chaves e *.tfstate
├── infra/
│   ├── providers.tf           # Provider AWS apontando para LocalStack
│   ├── storage_kms.tf         # KMS CMK + S3 Data Lake blindado
│   ├── iam_secrets.tf         # IAM Role de menor privilégio + Secrets Manager
│   ├── variables.tf           # Variáveis sensíveis injetadas via TF_VAR_
│   └── outputs.tf             # ARNs e identificadores provisionados
├── sql/
│   └── 01_init_schema.sql     # Schemas analytics/quarantine/security + role read-only
├── pipeline/
│   ├── Dockerfile             # Imagem Python 3.12-slim não-root
│   ├── requirements.txt       # boto3, pydantic, psycopg, requests
│   └── ingest.py              # Ingestão STS + Secrets Manager + Pydantic + S3 KMS + Postgres
├── security/
│   └── simulate_attack.py     # Gerador de logs CloudTrail (tráfego normal + 3 ataques)
└── detection/
    └── detect.py              # Motor SIEM SQL rodando sob role read-only
```

---

## Como Reproduzir

### 1. Subir ambiente base (LocalStack + PostgreSQL)
```bash
cp .env.example .env
sed -i "s/TROQUE_ESTA_SENHA_NA_VPS/$(openssl rand -hex 16)/" .env
chmod 600 .env
docker compose up -d
```

### 2. Provisionar infraestrutura AWS com Terraform
```bash
set -a && source .env && set +a
cd infra
terraform init
TF_VAR_postgres_db="$POSTGRES_DB" \
TF_VAR_postgres_user="$POSTGRES_USER" \
TF_VAR_postgres_password="$POSTGRES_PASSWORD" \
terraform apply -auto-approve
cd ..
```

### 3. Aplicar modelagem SQL e Role Read-Only
```bash
docker exec -i sentinel-postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" < sql/01_init_schema.sql
```

### 4. Executar o pipeline ETL containerizado e endurecido
```bash
docker compose --profile etl build pipeline
docker compose --profile etl run --rm pipeline
```

### 5. Simular ataques CloudTrail e rodar o motor de detecção SIEM
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r pipeline/requirements.txt
python3 security/simulate_attack.py
python3 detection/detect.py
```

### 6. Auditoria DevSecOps com Trivy
```bash
trivy fs --scanners secret --skip-dirs .venv --skip-dirs infra/.terraform --skip-files .env .
trivy config --severity HIGH,CRITICAL --skip-dirs .venv --skip-dirs infra/.terraform .
trivy image --ignore-unfixed --severity HIGH,CRITICAL sentinel-pipeline:1.0
```

---

## Exemplo de Saída Real do Motor SIEM (`detection/detect.py`)

```text
[SIEM/POSTGRES] Motor de deteccao ativo sob role read-only: sentinel_analyst_ro

[CRITICAL] RULE-001 - Tentativa de Escalacao de Privilegio no IAM => ALERTA DISPARADO
   -> {"user_identity_arn": "arn:aws:iam::000000000000:user/dev-contractor", "ip_origem": "185.220.101.42", "event_name": "CreateAccessKey", "detalhe": "target_user=admin-infra"}
   -> {"user_identity_arn": "arn:aws:iam::000000000000:user/dev-contractor", "ip_origem": "185.220.101.42", "event_name": "AttachUserPolicy", "detalhe": "arn:aws:iam::aws:policy/AdministratorAccess"}

[HIGH] RULE-002 - Uso de Credencial STS Interna Fora da VPC (10.0.0.0/16) => ALERTA DISPARADO
   -> {"user_identity_arn": "arn:aws:sts::000000000000:assumed-role/sentinel-etl-pipeline-role/prod-job", "ip_externo": "91.214.124.77", "total_chamadas": 13, "leituras_s3": 6, "chamadas_kms": 6, "tentativas_delete": 1}

[HIGH] RULE-003 - Rajada de AccessDenied (Reconhecimento / Enumeracao) => ALERTA DISPARADO
   -> {"user_identity_arn": "arn:aws:iam::000000000000:user/svc-readonly-legacy", "ip_origem": "45.155.205.99", "erros_acesso_negado": 5, "acoes_tentadas": "GetBucketPolicy, GetSecretValue, ListKeys, ListSecrets, ListUsers"}

[MEDIUM] RULE-004 - Correlacao de Ameaças Bloqueadas na Ingestao (Quarentena) => ALERTA DISPARADO
   -> DATA_QUALITY_OR_POISONING | SQL_INJECTION_ATTEMPT | SSRF_PROBE

[RESUMO SIEM] Total de achados de seguranca detectados: 7
```

---

## Migração para AWS Real

Todo o código Terraform (`aws_*`) e Python (`boto3`) usa APIs oficiais da AWS. Para promover para produção na AWS real:
1. Remova o bloco `endpoints` e as credenciais `test` de `infra/providers.tf`.
2. Remova a variável `AWS_ENDPOINT_URL` do ambiente do container.
3. Substitua o container PostgreSQL por **Amazon RDS** em subnet privada e aponte a tabela `security.cloudtrail_events` para os logs reais do CloudTrail no S3.
