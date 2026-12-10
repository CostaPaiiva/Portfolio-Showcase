# 1. Cofre no Secrets Manager para credenciais do PostgreSQL (criptografado com nossa CMK)
resource "aws_secretsmanager_secret" "postgres_etl" {
  # Nome do segredo no AWS Secrets Manager
  name                    = "sentinel/postgres/etl"
  # Descrição da finalidade do segredo
  description             = "Credenciais de conexao do pipeline ETL com o PostgreSQL"
  # ARN da chave CMK no KMS usada para criptografar o segredo
  kms_key_id              = aws_kms_key.datalake_pii.arn
  # Permite exclusão imediata sem janela de recuperação (ideal para laboratório)
  recovery_window_in_days = 0

  # Tags de identificação e governança
  tags = {
    # Nome do projeto
    Project   = "cloud-datalake-sentinel"
    # Ferramenta que gerencia o recurso
    ManagedBy = "terraform"
  }
}

# Armazena a versão inicial (valores) do segredo do PostgreSQL
resource "aws_secretsmanager_secret_version" "postgres_etl_v1" {
  # Referencia o ID do segredo criado acima
  secret_id = aws_secretsmanager_secret.postgres_etl.id

  # Serializa as credenciais de conexão em JSON
  secret_string = jsonencode({
    # Endereço do servidor PostgreSQL
    host     = "127.0.0.1"
    # Porta mapeada do container PostgreSQL
    port     = 5439
    # Nome do banco obtido da variável
    dbname   = var.postgres_db
    # Usuário obtido da variável
    username = var.postgres_user
    # Senha sensível obtida da variável
    password = var.postgres_password
  })
}

# 2. IAM Role exclusiva do pipeline ETL (com Trust Policy restrita a conta)
resource "aws_iam_role" "etl_pipeline" {
  # Nome da IAM Role
  name                 = "sentinel-etl-pipeline-role"
  # Duração máxima da sessão temporária em segundos (1 hora)
  max_session_duration = 3600

  # Política de confiança (Trust Policy) que define quem pode assumir esta Role
  assume_role_policy = jsonencode({
    # Versão da linguagem de políticas IAM
    Version = "2012-10-17"
    # Lista de declarações da política
    Statement = [
      {
        # Identificador único da regra
        Sid    = "AllowLocalLabAssumeRole"
        # Efeito explícito de permissão
        Effect = "Allow"
        # Entidade autorizada a assumir a Role (conta raiz local do LocalStack)
        Principal = {
          AWS = "arn:aws:iam::000000000000:root"
        }
        # Ação permitida: assumir a Role via STS
        Action = "sts:AssumeRole"
      }
    ]
  })

  # Tags de identificação e governança
  tags = {
    # Nome do projeto
    Project   = "cloud-datalake-sentinel"
    # Ferramenta que gerencia o recurso
    ManagedBy = "terraform"
  }
}

# 3. Politica IAM de menor privilegio (sem wildcard '*' e sem permissao de Delete)
resource "aws_iam_policy" "etl_least_privilege" {
  # Nome da política IAM
  name        = "sentinel-etl-least-privilege"
  # Descrição do escopo mínimo da política
  description = "Permissoes minimas para o pipeline gravar no Data Lake e ler apenas seu proprio segredo"

  # Converte a política de permissões para JSON
  policy = jsonencode({
    # Versão da linguagem de políticas IAM
    Version = "2012-10-17"
    # Lista de declarações de permissão
    Statement = [
      {
        # Permite listar apenas o bucket do Data Lake
        Sid      = "ListOnlyDataLakeBucket"
        Effect   = "Allow"
        Action   = ["s3:ListBucket"]
        Resource = [aws_s3_bucket.datalake.arn]
      },
      {
        # Permite ler e gravar objetos nas camadas do Data Lake, sem DeleteObject
        Sid    = "ReadWriteDataLayersNoDelete"
        Effect = "Allow"
        Action = [
          "s3:GetObject",
          "s3:PutObject"
        ]
        # Restringe às pastas raw, curated e quarantine
        Resource = [
          "${aws_s3_bucket.datalake.arn}/raw/*",
          "${aws_s3_bucket.datalake.arn}/curated/*",
          "${aws_s3_bucket.datalake.arn}/quarantine/*"
        ]
      },
      {
        # Permite descriptografar e gerar chaves de dados apenas com a CMK do Data Lake
        Sid    = "UseOnlyDataLakeKmsKey"
        Effect = "Allow"
        Action = [
          "kms:Decrypt",
          "kms:GenerateDataKey"
        ]
        Resource = [aws_kms_key.datalake_pii.arn]
      },
      {
        # Permite ler apenas o segredo do PostgreSQL no Secrets Manager
        Sid      = "ReadOnlyPostgresSecret"
        Effect   = "Allow"
        Action   = ["secretsmanager:GetSecretValue"]
        Resource = [aws_secretsmanager_secret.postgres_etl.arn]
      }
    ]
  })
}

# 4. Anexa a politica de menor privilegio na Role do pipeline
resource "aws_iam_role_policy_attachment" "etl_attach" {
  # Nome da IAM Role de destino
  role       = aws_iam_role.etl_pipeline.name
  # ARN da política de menor privilégio
  policy_arn = aws_iam_policy.etl_least_privilege.arn
}
