# ==============================================================================
# Segredos (Secrets Manager) e Logs de Auditoria (CloudWatch Logs)
# ==============================================================================

# Gera senha aleatória de 32 caracteres em runtime para evitar segredos hardcoded no Git
resource "random_password" "catalog_secret" {
  length           = 32
  special          = true
  override_special = "!#$%&*()-_=+[]{}?"
}

# Segredo no AWS Secrets Manager protegido pela CMK do projeto
resource "aws_secretsmanager_secret" "lakehouse_credentials" {
  name        = "urbanflow/lakehouse/catalog-credentials"
  description = "Credenciais de acesso ao catalogo e servicos do Lakehouse UrbanFlow"
  kms_key_id  = aws_kms_key.urbanflow_data.arn

  # Em producao: 7 a 30 dias. Mantido 0 apenas para teardown limpo no LocalStack Lab.
  recovery_window_in_days = 0

  tags = {
    Name = "urbanflow-catalog-credentials"
  }
}

# Versão inicial do segredo contendo URI, usuário, senha gerada e alias da chave KMS
resource "aws_secretsmanager_secret_version" "lakehouse_credentials" {
  secret_id = aws_secretsmanager_secret.lakehouse_credentials.id
  secret_string = jsonencode({
    catalog_uri      = "http://nessie:19120/api/v1"
    catalog_user     = "urbanflow_service"
    catalog_password = random_password.catalog_secret.result
    kms_key_alias    = aws_kms_alias.urbanflow_data.name
  })
}

# Log group de auditoria do MCP com retenção de 365 dias e criptografia KMS
resource "aws_cloudwatch_log_group" "mcp_audit" {
  name              = "/urbanflow/mcp-audit"
  retention_in_days = 365
  kms_key_id        = aws_kms_key.urbanflow_data.arn

  tags = {
    Name    = "urbanflow-mcp-audit"
    Purpose = "ai-copilot-security-audit"
  }
}
