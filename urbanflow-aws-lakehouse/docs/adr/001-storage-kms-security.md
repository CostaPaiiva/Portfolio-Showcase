# ADR 001 — Arquitetura de Storage Medallion e Criptografia no LocalStack

- **Status:** Aceito
- **Data:** 2026-12-18

## Contexto
O Lakehouse UrbanFlow armazena dados em 3 camadas (`bronze`, `silver`, `gold`) no Amazon S3 emulado via LocalStack Community v3.8.1 em uma VPS com recursos limitados (Swap 0B). Precisamos aplicar *Defense in Depth* aderente a ambientes AWS de produção mantendo teardown 100% limpo.

## Decisões
1. **CMK no AWS KMS (`aws_kms_key`) com rotação automática anual:** em vez de usar chaves padrão gerenciadas pela AWS (`AES256`), usamos uma Customer Managed Key para ter controle granular de auditoria e políticas de acesso.
2. **S3 Bucket Keys (`bucket_key_enabled = true`):** decisão de FinOps que reduz chamadas diretas à API do KMS em até 99% em cargas de alto volume no Lakehouse.
3. **Hardening de S3 por padrão:** `Block Public Access` total, `BucketOwnerEnforced` (desativa ACLs legadas), versionamento ativo (proteção contra sobrescrita/ransomware) e Bucket Policy negando tráfego sem TLS (`aws:SecureTransport = false`).
4. **Teardown descartável (`force_destroy = true`):** habilitado conscientemente apenas neste laboratório; em produção seria `false` acompanhado de `prevent_destroy = true`.

## Limitações Conhecidas e Compensação
O LocalStack Community não aplica enforcement de políticas IAM/S3 em runtime (`ENFORCE_IAM=1` é recurso Pro). Por isso, a Bucket Policy de TLS não bloqueia chamadas locais em `http://127.0.0.1:4566`, mas será validada estaticamente pelo **Checkov** no repositório, complementada por controles de acesso em runtime na Fase 4.
