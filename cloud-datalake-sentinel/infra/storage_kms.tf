# 1. Chave CMK (Customer Managed Key) exclusiva para o Data Lake
resource "aws_kms_key" "datalake_pii" {
  # Descrição da finalidade da chave KMS
  description             = "CMK para criptografia SSE-KMS do Data Lake Sentinel"
  # Janela de espera em dias antes da exclusão definitiva da chave
  deletion_window_in_days = 7
  # Habilita a rotação automática anual da chave
  enable_key_rotation     = true

  # Tags de identificação e governança do recurso
  tags = {
    # Nome do projeto
    Project     = "cloud-datalake-sentinel"
    # Ambiente de execução
    Environment = "lab"
    # Ferramenta que gerencia o recurso
    ManagedBy   = "terraform"
  }
}

# Cria um alias amigável para referenciar a chave CMK
resource "aws_kms_alias" "datalake_pii" {
  # Nome do alias no KMS (sempre começa com alias/)
  name          = "alias/sentinel-datalake-pii"
  # ID da chave KMS de destino associada ao alias
  target_key_id = aws_kms_key.datalake_pii.key_id
}

# 2. Bucket principal do Data Lake (camadas raw, curated e quarantine)
resource "aws_s3_bucket" "datalake" {
  # Nome único do bucket S3
  bucket = "sentinel-datalake-core"

  # Tags de identificação e governança do bucket
  tags = {
    # Nome do projeto
    Project     = "cloud-datalake-sentinel"
    # Camada lógica da arquitetura
    Layer       = "datalake"
    # Ferramenta que gerencia o recurso
    ManagedBy   = "terraform"
  }
}

# 3. Camada de defesa 1: Block Public Access (todas as 4 travas)
resource "aws_s3_bucket_public_access_block" "datalake_bpa" {
  # Referencia o ID do bucket principal
  bucket = aws_s3_bucket.datalake.id

  # Bloqueia novas ACLs públicas
  block_public_acls       = true
  # Ignora quaisquer ACLs públicas existentes
  ignore_public_acls      = true
  # Bloqueia novas políticas públicas no bucket
  block_public_policy     = true
  # Restringe o acesso a buckets com políticas públicas
  restrict_public_buckets = true
}

# 4. Camada de defesa 2: Versionamento (protecao contra sobrescrita e ransomware)
resource "aws_s3_bucket_versioning" "datalake_versioning" {
  # Referencia o ID do bucket principal
  bucket = aws_s3_bucket.datalake.id

  # Bloco de configuração do versionamento
  versioning_configuration {
    # Ativa o versionamento de objetos no bucket
    status = "Enabled"
  }
}

# 5. Camada de defesa 3: Criptografia padrao SSE-KMS com a CMK criada acima
resource "aws_s3_bucket_server_side_encryption_configuration" "datalake_sse" {
  # Referencia o ID do bucket principal
  bucket = aws_s3_bucket.datalake.id

  # Regra padrão de criptografia no servidor
  rule {
    # Define a criptografia padrão aplicada aos objetos
    apply_server_side_encryption_by_default {
      # ARN da chave CMK criada no KMS
      kms_master_key_id = aws_kms_key.datalake_pii.arn
      # Algoritmo de criptografia utilizando AWS KMS
      sse_algorithm     = "aws:kms"
    }
    # Habilita S3 Bucket Key para reduzir chamadas e custos no KMS
    bucket_key_enabled = true
  }
}

# 6. Camada de defesa 4: Bucket Policy bloqueando qualquer acesso sem HTTPS (TLS)
resource "aws_s3_bucket_policy" "enforce_tls" {
  # Referencia o ID do bucket principal
  bucket = aws_s3_bucket.datalake.id

  # Converte a estrutura HCL da política para JSON
  policy = jsonencode({
    # Versão da linguagem de políticas IAM
    Version = "2012-10-17"
    # Lista de declarações (regras) da política
    Statement = [
      {
        # Identificador único da regra
        Sid       = "DenyInsecureTransport"
        # Efeito explícito de negação
        Effect    = "Deny"
        # Aplica a qualquer entidade/usuário
        Principal = "*"
        # Aplica a todas as ações do S3
        Action    = "s3:*"
        # Recursos alvo: o bucket e todos os objetos dentro dele
        Resource = [
          aws_s3_bucket.datalake.arn,
          "${aws_s3_bucket.datalake.arn}/*"
        ]
        # Condição que dispara a negação
        Condition = {
          # Verifica valor booleano
          Bool = {
            # Nega quando a conexão não usa HTTPS/TLS
            "aws:SecureTransport" = "false"
          }
        }
      }
    ]
  })
}
