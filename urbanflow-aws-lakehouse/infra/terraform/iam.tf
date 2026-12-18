# ==============================================================================
# Políticas IAM com Menor Privilégio (Least Privilege) e Anti-Confused Deputy
# ==============================================================================

# Trust Policy compartilhada: restringe sts:AssumeRole à própria conta + ExternalId
data "aws_iam_policy_document" "sts_assume_role" {
  statement {
    sid     = "AllowSameAccountAssumeRole"
    effect  = "Allow"
    actions = ["sts:AssumeRole"]

    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${data.aws_caller_identity.current.account_id}:root"]
    }

    condition {
      test     = "StringEquals"
      variable = "sts:ExternalId"
      values   = ["urbanflow-localstack-lab"]
    }
  }
}

# ==============================================================================
# 1. ROLE: INGESTOR (Kinesis -> Bronze S3 + SQS DLQ)
# ==============================================================================
resource "aws_iam_role" "ingestor" {
  name                 = "urbanflow-ingestor-role"
  assume_role_policy   = data.aws_iam_policy_document.sts_assume_role.json
  max_session_duration = 3600

  tags = {
    RoleScope = "ingestion-bronze-only"
  }
}

data "aws_iam_policy_document" "ingestor" {
  # Leitura e escrita no stream Kinesis de eventos
  statement {
    sid    = "KinesisEventsReadWrite"
    effect = "Allow"
    actions = [
      "kinesis:PutRecord",
      "kinesis:PutRecords",
      "kinesis:DescribeStream",
      "kinesis:DescribeStreamSummary",
      "kinesis:ListShards",
      "kinesis:GetShardIterator",
      "kinesis:GetRecords"
    ]
    resources = [aws_kinesis_stream.urbanflow_events.arn]
  }

  # Escrita exclusiva na camada Bronze (sem permissão de leitura ou exclusão)
  statement {
    sid       = "BronzeBucketWriteOnly"
    effect    = "Allow"
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.medallion["bronze"].arn}/*"]
  }

  statement {
    sid       = "BronzeBucketList"
    effect    = "Allow"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.medallion["bronze"].arn]
  }

  # Envio de payloads inválidos para a fila SQS DLQ
  statement {
    sid    = "SqsDlqSend"
    effect = "Allow"
    actions = [
      "sqs:SendMessage",
      "sqs:GetQueueUrl",
      "sqs:GetQueueAttributes"
    ]
    resources = [aws_sqs_queue.urbanflow_dlq.arn]
  }

  statement {
    sid       = "ReadCatalogSecret"
    effect    = "Allow"
    actions   = ["secretsmanager:GetSecretValue"]
    resources = [aws_secretsmanager_secret.lakehouse_credentials.arn]
  }

  statement {
    sid    = "KmsDataKeyUsage"
    effect = "Allow"
    actions = [
      "kms:GenerateDataKey",
      "kms:Encrypt",
      "kms:Decrypt",
      "kms:DescribeKey"
    ]
    resources = [aws_kms_key.urbanflow_data.arn]
  }
}

resource "aws_iam_policy" "ingestor" {
  name        = "urbanflow-ingestor-policy"
  description = "Menor privilegio para pipeline de ingestao (Kinesis, Bronze S3 e SQS DLQ)"
  policy      = data.aws_iam_policy_document.ingestor.json
}

resource "aws_iam_role_policy_attachment" "ingestor" {
  role       = aws_iam_role.ingestor.name
  policy_arn = aws_iam_policy.ingestor.arn
}

# ==============================================================================
# 2. ROLE: TRANSFORMER (Bronze RO -> Silver/Gold RW para fluxo WAP)
# ==============================================================================
resource "aws_iam_role" "transformer" {
  name                 = "urbanflow-transformer-role"
  assume_role_policy   = data.aws_iam_policy_document.sts_assume_role.json
  max_session_duration = 3600

  tags = {
    RoleScope = "lakehouse-wap-transformer"
  }
}

data "aws_iam_policy_document" "transformer" {
  # Somente leitura na camada Bronze
  statement {
    sid       = "BronzeReadOnly"
    effect    = "Allow"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.medallion["bronze"].arn}/*"]
  }

  # Leitura, escrita e exclusão nas camadas Silver e Gold (fluxo Write-Audit-Publish)
  statement {
    sid    = "SilverGoldReadWrite"
    effect = "Allow"
    actions = [
      "s3:GetObject",
      "s3:PutObject",
      "s3:DeleteObject"
    ]
    resources = [
      "${aws_s3_bucket.medallion["silver"].arn}/*",
      "${aws_s3_bucket.medallion["gold"].arn}/*"
    ]
  }

  statement {
    sid     = "MedallionListBuckets"
    effect  = "Allow"
    actions = ["s3:ListBucket"]
    resources = [
      aws_s3_bucket.medallion["bronze"].arn,
      aws_s3_bucket.medallion["silver"].arn,
      aws_s3_bucket.medallion["gold"].arn
    ]
  }

  statement {
    sid       = "ReadCatalogSecret"
    effect    = "Allow"
    actions   = ["secretsmanager:GetSecretValue"]
    resources = [aws_secretsmanager_secret.lakehouse_credentials.arn]
  }

  statement {
    sid    = "KmsDataKeyUsage"
    effect = "Allow"
    actions = [
      "kms:GenerateDataKey",
      "kms:Decrypt",
      "kms:DescribeKey"
    ]
    resources = [aws_kms_key.urbanflow_data.arn]
  }
}

resource "aws_iam_policy" "transformer" {
  name        = "urbanflow-transformer-policy"
  description = "Menor privilegio para Dagster/dbt/Soda (le Bronze, escreve Silver e Gold)"
  policy      = data.aws_iam_policy_document.transformer.json
}

resource "aws_iam_role_policy_attachment" "transformer" {
  role       = aws_iam_role.transformer.name
  policy_arn = aws_iam_policy.transformer.arn
}

# ==============================================================================
# 3. ROLE: MCP-READONLY (Somente leitura Silver/Gold + auditoria CloudWatch; SEM Bronze)
# ==============================================================================
resource "aws_iam_role" "mcp_readonly" {
  name                 = "urbanflow-mcp-readonly-role"
  assume_role_policy   = data.aws_iam_policy_document.sts_assume_role.json
  max_session_duration = 3600

  tags = {
    RoleScope = "mcp-copilot-readonly"
  }
}

data "aws_iam_policy_document" "mcp_readonly" {
  # Somente leitura nas camadas Silver e Gold (sem acesso à Bronze)
  statement {
    sid     = "SilverGoldReadOnly"
    effect  = "Allow"
    actions = ["s3:GetObject"]
    resources = [
      "${aws_s3_bucket.medallion["silver"].arn}/*",
      "${aws_s3_bucket.medallion["gold"].arn}/*"
    ]
  }

  statement {
    sid     = "SilverGoldListBuckets"
    effect  = "Allow"
    actions = ["s3:ListBucket"]
    resources = [
      aws_s3_bucket.medallion["silver"].arn,
      aws_s3_bucket.medallion["gold"].arn
    ]
  }

  statement {
    sid       = "ReadCatalogSecret"
    effect    = "Allow"
    actions   = ["secretsmanager:GetSecretValue"]
    resources = [aws_secretsmanager_secret.lakehouse_credentials.arn]
  }

  # Escrita de logs de auditoria do Copiloto MCP no CloudWatch Logs
  statement {
    sid    = "WriteMcpAuditLogs"
    effect = "Allow"
    actions = [
      "logs:CreateLogStream",
      "logs:PutLogEvents",
      "logs:DescribeLogStreams"
    ]
    resources = ["${aws_cloudwatch_log_group.mcp_audit.arn}:*"]
  }

  statement {
    sid    = "KmsDecryptAndAudit"
    effect = "Allow"
    actions = [
      "kms:Decrypt",
      "kms:GenerateDataKey",
      "kms:DescribeKey"
    ]
    resources = [aws_kms_key.urbanflow_data.arn]
  }
}

resource "aws_iam_policy" "mcp_readonly" {
  name        = "urbanflow-mcp-readonly-policy"
  description = "Menor privilegio para Copiloto MCP (somente leitura Silver/Gold e escrita de auditoria)"
  policy      = data.aws_iam_policy_document.mcp_readonly.json
}

resource "aws_iam_role_policy_attachment" "mcp_readonly" {
  role       = aws_iam_role.mcp_readonly.name
  policy_arn = aws_iam_policy.mcp_readonly.arn
}
