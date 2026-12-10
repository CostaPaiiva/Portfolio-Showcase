# Exporta o nome do bucket principal do Data Lake
output "datalake_bucket_name" {
  # Descrição do valor exportado
  description = "Nome do bucket principal do Data Lake"
  # Valor obtido do recurso aws_s3_bucket.datalake
  value       = aws_s3_bucket.datalake.bucket
}

# Exporta o ARN do bucket principal do Data Lake
output "datalake_bucket_arn" {
  # Descrição do valor exportado
  description = "ARN do bucket principal do Data Lake"
  # Valor obtido do recurso aws_s3_bucket.datalake
  value       = aws_s3_bucket.datalake.arn
}

# Exporta o ID da chave CMK criada no KMS
output "kms_key_id" {
  # Descrição do valor exportado
  description = "ID da chave CMK no KMS"
  # Valor obtido do recurso aws_kms_key.datalake_pii
  value       = aws_kms_key.datalake_pii.key_id
}

# Exporta o ARN da chave CMK criada no KMS
output "kms_key_arn" {
  # Descrição do valor exportado
  description = "ARN da chave CMK no KMS"
  # Valor obtido do recurso aws_kms_key.datalake_pii
  value       = aws_kms_key.datalake_pii.arn
}

# Exporta o ARN da IAM Role assumida pelo pipeline ETL
output "etl_role_arn" {
  # Descrição do valor exportado
  description = "ARN da IAM Role assumida pelo pipeline ETL"
  # Valor obtido do recurso aws_iam_role.etl_pipeline
  value       = aws_iam_role.etl_pipeline.arn
}

# Exporta o nome do segredo do PostgreSQL no Secrets Manager
output "postgres_secret_name" {
  # Descrição do valor exportado
  description = "Nome do segredo do PostgreSQL no Secrets Manager"
  # Valor obtido do recurso aws_secretsmanager_secret.postgres_etl
  value       = aws_secretsmanager_secret.postgres_etl.name
}

# Exporta o ARN do segredo do PostgreSQL no Secrets Manager
output "postgres_secret_arn" {
  # Descrição do valor exportado
  description = "ARN do segredo do PostgreSQL no Secrets Manager"
  # Valor obtido do recurso aws_secretsmanager_secret.postgres_etl
  value       = aws_secretsmanager_secret.postgres_etl.arn
}
