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
