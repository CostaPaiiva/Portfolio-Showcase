# ==============================================================================
# Configuração do Terraform e do Provider AWS apontando para o LocalStack
# ==============================================================================
terraform {
  # Versão mínima exigida do Terraform CLI
  required_version = ">= 1.6.0"

  required_providers {
    # Provider oficial da AWS
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.60"
    }
    # Provider random para gerar senhas seguras em runtime (sem hardcoded secrets)
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }
}

provider "aws" {
  region = "us-east-1"

  # Credenciais dummy exclusivas para o endpoint local do LocalStack.
  # Em runtime, os pipelines e o MCP usarão sts:AssumeRole com menor privilégio.
  access_key = "test"
  secret_key = "test"

  # Desabilita validações que tentariam consultar a AWS real
  skip_credentials_validation = true
  skip_metadata_api_check     = true
  skip_requesting_account_id  = true

  # Obrigatório no LocalStack para evitar resolução DNS de subdomínio por bucket
  s3_use_path_style = true

  # Redireciona os serviços AWS usados no projeto para o LocalStack local
  endpoints {
    s3             = "http://127.0.0.1:4566"
    kms            = "http://127.0.0.1:4566"
    iam            = "http://127.0.0.1:4566"
    sts            = "http://127.0.0.1:4566"
    secretsmanager = "http://127.0.0.1:4566"
    kinesis        = "http://127.0.0.1:4566"
    sqs            = "http://127.0.0.1:4566"
    cloudwatchlogs = "http://127.0.0.1:4566"
  }

  # Tags padrão aplicadas automaticamente a todos os recursos criados
  default_tags {
    tags = {
      Project      = "urbanflow-aws"
      Environment  = "localstack-lab"
      ManagedBy    = "terraform"
      SecurityTier = "defense-in-depth"
    }
  }
}
