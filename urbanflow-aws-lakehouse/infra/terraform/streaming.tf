# ==============================================================================
# Camada de Streaming e Quarentena (Kinesis Data Streams + SQS DLQ)
# ==============================================================================

# Stream Kinesis para ingestão de eventos em tempo real com criptografia SSE-KMS
resource "aws_kinesis_stream" "urbanflow_events" {
  name             = "urbanflow-events-stream"
  shard_count      = 1
  retention_period = 24

  # Criptografia em repouso usando a CMK do projeto
  encryption_type = "KMS"
  kms_key_id      = aws_kms_key.urbanflow_data.arn

  stream_mode_details {
    stream_mode = "PROVISIONED"
  }

  tags = {
    Name = "urbanflow-events-stream"
  }
}

# Dead Letter Queue (SQS) para quarentena de payloads inválidos com criptografia KMS
resource "aws_sqs_queue" "urbanflow_dlq" {
  name                              = "urbanflow-dlq"
  message_retention_seconds         = 1209600 # 14 dias para auditoria e reprocessamento
  visibility_timeout_seconds        = 60
  kms_master_key_id                 = aws_kms_key.urbanflow_data.arn
  kms_data_key_reuse_period_seconds = 300

  tags = {
    Name    = "urbanflow-dlq"
    Purpose = "quarantine-invalid-payloads"
  }
}
