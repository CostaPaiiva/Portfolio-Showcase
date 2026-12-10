# Bloco principal de configuração do Terraform
terraform {
  # Define a versão mínima exigida do Terraform CLI
  required_version = ">= 1.5.0"

  # Declara os provedores necessários para a infraestrutura
  required_providers {
    # Configura o provedor oficial da AWS
    aws = {
      # Origem do provedor no Terraform Registry
      source  = "hashicorp/aws"
      # Restringe a versão para a família 5.70+
      version = "~> 5.70"
    }
  }
}

# Configura o provedor AWS apontando para o LocalStack local
provider "aws" {
  # Região padrão utilizada nas requisições
  region                      = "us-east-1"
  # Chave de acesso fictícia exigida pelo LocalStack
  access_key                  = "test"
  # Chave secreta fictícia exigida pelo LocalStack
  secret_key                  = "test"
  # Ignora a validação real de credenciais na AWS
  skip_credentials_validation = true
  # Ignora a consulta ao serviço de metadados EC2
  skip_metadata_api_check     = true
  # Ignora a solicitação do ID da conta AWS via STS
  skip_requesting_account_id  = true
  # Força o estilo de caminho (path-style) nas URLs do S3 para compatibilidade local
  s3_use_path_style           = true

  # Redireciona os endpoints dos serviços AWS para o LocalStack
  endpoints {
    # Endpoint local do serviço S3
    s3             = "http://127.0.0.1:4567"
    # Endpoint local do serviço KMS
    kms            = "http://127.0.0.1:4567"
    # Endpoint local do serviço IAM
    iam            = "http://127.0.0.1:4567"
    # Endpoint local do serviço STS
    sts            = "http://127.0.0.1:4567"
    # Endpoint local do serviço Secrets Manager
    secretsmanager = "http://127.0.0.1:4567"
  }
}
