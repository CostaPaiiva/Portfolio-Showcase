# ==============================================================================
# Chave KMS (CMK) para criptografia dos buckets Medallion e segredos
# ==============================================================================

# Obtém o account_id atual (simulado no LocalStack) para compor a política da chave
data "aws_caller_identity" "current" {}

# Customer Managed Key (CMK) com rotação automática anual habilitada
resource "aws_kms_key" "urbanflow_data" {
  description             = "CMK para criptografia SSE-KMS dos buckets Medallion e segredos do UrbanFlow"
  deletion_window_in_days = 7
  enable_key_rotation     = true

  # Política base concedendo administração total da chave à conta raiz
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "EnableRootAccountPermissions"
        Effect = "Allow"
        Principal = {
          AWS = "arn:aws:iam::${data.aws_caller_identity.current.account_id}:root"
        }
        Action   = "kms:*"
        Resource = "*"
      },
      # Permite que o CloudWatch Logs cifre apenas o log group /urbanflow/mcp-audit (previne Confused Deputy)
      {
        Sid    = "AllowCloudWatchLogsUseOfTheKey"
        Effect = "Allow"
        Principal = {
          Service = "logs.us-east-1.amazonaws.com"
        }
        Action = [
          "kms:Encrypt*",
          "kms:Decrypt*",
          "kms:ReEncrypt*",
          "kms:GenerateDataKey*",
          "kms:Describe*"
        ]
        Resource = "*"
        Condition = {
          ArnEquals = {
            "kms:EncryptionContext:aws:logs:arn" = "arn:aws:logs:us-east-1:${data.aws_caller_identity.current.account_id}:log-group:/urbanflow/mcp-audit"
          }
        }
      }
    ]
  })

  tags = {
    Name = "urbanflow-data-cmk"
  }
}

# Alias amigável para referenciar a chave KMS sem depender do ID bruto
resource "aws_kms_alias" "urbanflow_data" {
  name          = "alias/urbanflow-data-key"
  target_key_id = aws_kms_key.urbanflow_data.key_id
}
