# ==============================================================================
# Outputs do Terraform para consumo pelos pipelines e validação no LocalStack
# ==============================================================================

# ARN da chave KMS (CMK) usada para criptografia em repouso
output "kms_key_arn" {
  description = "ARN da CMK do UrbanFlow"
  value       = aws_kms_key.urbanflow_data.arn
}

# Mapa com os nomes dos buckets Medallion (bronze, silver, gold)
output "s3_buckets" {
  description = "Mapa dos buckets Medallion"
  value       = { for layer, b in aws_s3_bucket.medallion : layer => b.bucket }
}

# Nome do stream Kinesis de ingestão de eventos
output "kinesis_stream_name" {
  description = "Nome do stream Kinesis de eventos"
  value       = aws_kinesis_stream.urbanflow_events.name
}

# URL da fila SQS DLQ para quarentena de payloads inválidos
output "sqs_dlq_url" {
  description = "URL da fila SQS de quarentena (DLQ)"
  value       = aws_sqs_queue.urbanflow_dlq.url
}

# Nome do segredo no Secrets Manager com as credenciais do catálogo
output "catalog_secret_name" {
  description = "Nome do segredo de credenciais no Secrets Manager"
  value       = aws_secretsmanager_secret.lakehouse_credentials.name
}

# Nome do Log Group de auditoria do Copiloto MCP no CloudWatch Logs
output "mcp_audit_log_group" {
  description = "Log Group de auditoria do Copiloto MCP"
  value       = aws_cloudwatch_log_group.mcp_audit.name
}

# ARNs das 3 roles IAM de menor privilégio para uso com sts:AssumeRole
output "iam_role_arns" {
  description = "ARNs das 3 roles de menor privilegio para sts:AssumeRole"
  value = {
    ingestor     = aws_iam_role.ingestor.arn
    transformer  = aws_iam_role.transformer.arn
    mcp_readonly = aws_iam_role.mcp_readonly.arn
  }
}
