# Define um bloco de variáveis locais reutilizáveis neste arquivo
locals {
  # Cria um conjunto único (set) com as três camadas da arquitetura Medallion
  medallion_layers = toset(["bronze", "silver", "gold"])
}

# Cria um recurso de bucket S3 para cada camada definida em medallion_layers
resource "aws_s3_bucket" "medallion" {
  # Itera sobre cada item do conjunto (bronze, silver, gold)
  for_each = local.medallion_layers

  # Define o nome do bucket dinamicamente (ex: urbanflow-bronze)
  bucket = "urbanflow-${each.key}"

  # Em producao: false. Mantido true apenas para teardown limpo no LocalStack Lab.
  force_destroy = true

  # Adiciona tags de identificação ao bucket
  tags = {
    # Tag Name com o mesmo nome do bucket
    Name  = "urbanflow-${each.key}"
    # Tag Layer indicando a camada (bronze, silver ou gold)
    Layer = each.key
  }
}

# Configura o controle de propriedade dos objetos de cada bucket S3
resource "aws_s3_bucket_ownership_controls" "medallion" {
  # Itera sobre cada camada da arquitetura Medallion
  for_each = local.medallion_layers

  # Associa esta configuração ao ID do bucket correspondente
  bucket = aws_s3_bucket.medallion[each.key].id

  # Define a regra de propriedade dos objetos
  rule {
    # Desativa ACLs e garante que o dono do bucket sempre seja dono de todos os objetos
    object_ownership = "BucketOwnerEnforced"
  }
}

# Bloqueia qualquer tipo de acesso público aos buckets S3
resource "aws_s3_bucket_public_access_block" "medallion" {
  # Itera sobre cada camada da arquitetura Medallion
  for_each = local.medallion_layers

  # Associa o bloqueio ao ID do bucket correspondente
  bucket = aws_s3_bucket.medallion[each.key].id

  # Bloqueia novas ACLs públicas
  block_public_acls       = true
  # Bloqueia novas políticas de bucket que concedam acesso público
  block_public_policy     = true
  # Ignora todas as ACLs públicas já existentes
  ignore_public_acls      = true
  # Restringe políticas de bucket públicas a usuários autorizados e serviços da AWS
  restrict_public_buckets = true
}

# Habilita o versionamento de objetos em cada bucket S3
resource "aws_s3_bucket_versioning" "medallion" {
  # Itera sobre cada camada da arquitetura Medallion
  for_each = local.medallion_layers

  # Associa o versionamento ao ID do bucket correspondente
  bucket = aws_s3_bucket.medallion[each.key].id

  # Bloco de configuração do status do versionamento
  versioning_configuration {
    # Ativa o versionamento para manter histórico e permitir recuperação de arquivos
    status = "Enabled"
  }
}

# Configura a criptografia em repouso (server-side) padrão dos buckets S3
resource "aws_s3_bucket_server_side_encryption_configuration" "medallion" {
  # Itera sobre cada camada da arquitetura Medallion
  for_each = local.medallion_layers

  # Associa a configuração de criptografia ao ID do bucket correspondente
  bucket = aws_s3_bucket.medallion[each.key].id

  # Define a regra de criptografia padrão
  rule {
    # Aplica criptografia automática a todos os objetos gravados no bucket
    apply_server_side_encryption_by_default {
      # Usa a chave KMS personalizada definida no recurso aws_kms_key.urbanflow_data
      kms_master_key_id = aws_kms_key.urbanflow_data.arn
      # Define o algoritmo de criptografia como AWS KMS
      sse_algorithm     = "aws:kms"
    }
    # Habilita o S3 Bucket Key para reduzir custos e chamadas ao KMS
    bucket_key_enabled = true
  }
}

# Aplica uma política de segurança que obriga o uso de HTTPS/TLS em cada bucket
resource "aws_s3_bucket_policy" "enforce_tls" {
  # Itera sobre cada camada da arquitetura Medallion
  for_each = local.medallion_layers

  # Associa a política ao ID do bucket correspondente
  bucket     = aws_s3_bucket.medallion[each.key].id
  # Garante que o bloqueio de acesso público seja aplicado antes da política
  depends_on = [aws_s3_bucket_public_access_block.medallion]

  # Codifica o documento JSON da política IAM do bucket
  policy = jsonencode({
    # Versão da linguagem de política IAM da AWS
    Version = "2012-10-17"
    # Lista de declarações (regras) da política
    Statement = [
      {
        # Identificador único da regra: nega transporte inseguro (HTTP)
        Sid       = "DenyInsecureTransport"
        # Efeito da regra: negar explicitamente a ação
        Effect    = "Deny"
        # Aplica-se a qualquer usuário ou serviço (*)
        Principal = "*"
        # Aplica-se a todas as ações do S3
        Action    = "s3:*"
        # Lista de recursos protegidos (o bucket em si e todos os objetos dentro dele)
        Resource = [
          # ARN do bucket
          aws_s3_bucket.medallion[each.key].arn,
          # ARN de todos os objetos dentro do bucket
          "${aws_s3_bucket.medallion[each.key].arn}/*"
        ]
        # Condição para que a negação seja acionada
        Condition = {
          # Avaliação booleana
          Bool = {
            # Nega se a conexão NÃO estiver usando TLS/HTTPS (aws:SecureTransport == false)
            "aws:SecureTransport" = "false"
          }
        }
      }
    ]
  })
}
