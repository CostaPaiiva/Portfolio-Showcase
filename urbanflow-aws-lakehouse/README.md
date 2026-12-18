# UrbanFlow AWS Lakehouse

Projeto de Lakehouse em arquitetura **Medallion** (`bronze`, `silver`, `gold`) com foco em **Defense in Depth**, **FinOps** e **Infraestrutura como Código (Terraform)** executando localmente sobre **LocalStack**.

---

## O que já foi implementado

### 1. Governança de Repositório e Segurança
- [`.gitignore`](.gitignore): bloqueia o versionamento de arquivos sensíveis (`*.tfstate`, `*.tfvars`, `.env`, caches Python).
- [`docs/adr/001-storage-kms-security.md`](docs/adr/001-storage-kms-security.md): **ADR 001** documentando as decisões de criptografia (CMK), FinOps (S3 Bucket Keys), hardening de S3 e limitações do LocalStack Community.

### 2. Infraestrutura Terraform (`infra/terraform/`)
- [`providers.tf`](infra/terraform/providers.tf): configura os providers `aws` (`~> 5.60`) e `random` (`~> 3.6`) apontando para o endpoint local do LocalStack (`http://127.0.0.1:4566`), com `s3_use_path_style = true` e `default_tags` padronizadas.
- [`kms.tf`](infra/terraform/kms.tf): provisiona uma **Customer Managed Key (CMK)** com rotação automática anual, alias `alias/urbanflow-data-key` e permissão com escopo restrito (`kms:EncryptionContext:aws:logs:arn`) para o CloudWatch Logs (prevenção de *Confused Deputy*).
- [`s3.tf`](infra/terraform/s3.tf): cria os 3 buckets Medallion (`urbanflow-bronze`, `urbanflow-silver`, `urbanflow-gold`) com:
  - `BucketOwnerEnforced` (ACLs legadas desativadas)
  - `Block Public Access` total
  - Versionamento habilitado
  - Criptografia padrão `SSE-KMS` com `bucket_key_enabled = true`
  - Bucket Policy negando tráfego sem TLS (`aws:SecureTransport = false`)
- [`streaming.tf`](infra/terraform/streaming.tf): provisiona o stream **Kinesis** (`urbanflow-events-stream`) e a **Dead Letter Queue SQS** (`urbanflow-dlq`, retenção de 14 dias), ambos criptografados com a CMK do projeto.
- [`secrets_logs.tf`](infra/terraform/secrets_logs.tf): gera senha aleatória em runtime via `random_password`, armazena as credenciais do catálogo no **AWS Secrets Manager** (`urbanflow/lakehouse/catalog-credentials`) e cria o log group `/urbanflow/mcp-audit` no **CloudWatch Logs** com retenção de 365 dias e criptografia KMS.

---

## Como executar localmente (LocalStack)

Com o LocalStack rodando na porta `4566`:

```bash
cd infra/terraform
terraform init -upgrade
terraform validate
terraform apply -auto-approve
```
