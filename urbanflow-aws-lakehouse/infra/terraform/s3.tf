# ==============================================================================
# Buckets S3 da arquitetura Medallion (Bronze, Silver, Gold) com Hardening
# ==============================================================================

locals {
  # Camadas do Lakehouse criadas de forma uniforme via for_each
  medallion_layers = toset(["bronze", "silver", "gold"])
}

# Criação dos buckets S3 para cada camada Medallion
resource "aws_s3_bucket" "medallion" {
  for_each = local.medallion_layers

  bucket = "urbanflow-${each.value}"

  # Em producao: false. Mantido true apenas para teardown limpo no LocalStack Lab.
  force_destroy = true

  tags = {
    Name  = "urbanflow-${each.value}"
    Layer = each.value
  }
}

# Desativa ACLs legadas garantindo que o dono do bucket seja dono de todos os objetos
resource "aws_s3_bucket_ownership_controls" "medallion" {
  for_each = aws_s3_bucket.medallion

  bucket = each.value.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

# Bloqueia qualquer acesso público (ACLs e Bucket Policies públicas)
resource "aws_s3_bucket_public_access_block" "medallion" {
  for_each = aws_s3_bucket.medallion

  bucket = each.value.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# Habilita versionamento para proteção contra sobrescrita acidental ou ransomware
resource "aws_s3_bucket_versioning" "medallion" {
  for_each = aws_s3_bucket.medallion

  bucket = each.value.id

  versioning_configuration {
    status = "Enabled"
  }
}

# Criptografia padrão SSE-KMS usando a CMK do projeto e S3 Bucket Key (FinOps)
resource "aws_s3_bucket_server_side_encryption_configuration" "medallion" {
  for_each = aws_s3_bucket.medallion

  bucket = each.value.id

  rule {
    apply_server_side_encryption_by_default {
      kms_master_key_id = aws_kms_key.urbanflow_data.arn
      sse_algorithm     = "aws:kms"
    }
    bucket_key_enabled = true
  }
}

# Bucket Policy que nega qualquer requisição S3 sem criptografia em trânsito (TLS)
resource "aws_s3_bucket_policy" "enforce_tls" {
  for_each = aws_s3_bucket.medallion

  bucket     = each.value.id
  depends_on = [aws_s3_bucket_public_access_block.medallion]

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "DenyInsecureTransport"
        Effect    = "Deny"
        Principal = "*"
        Action    = "s3:*"
        Resource = [
          each.value.arn,
          "${each.value.arn}/*"
        ]
        Condition = {
          Bool = {
            "aws:SecureTransport" = "false"
          }
        }
      }
    ]
  })
}
