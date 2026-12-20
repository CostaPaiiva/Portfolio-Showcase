"""Sessao AWS segura via STS AssumeRole + leitura de segredos em runtime."""

# Permite usar anotações de tipo modernas (ex: dict[str, Any]) mesmo em versões anteriores do Python
from __future__ import annotations

# Importa o módulo padrão json para converter strings JSON em dicionários Python
import json
# Importa o módulo os para ler variáveis de ambiente
import os
# Importa Any para tipar retornos genéricos (como clientes boto3 criados dinamicamente)
from typing import Any

# Importa o SDK oficial da AWS para Python
import boto3

# Define a região AWS padrão lendo da variável de ambiente ou usando "us-east-1"
DEFAULT_REGION = os.getenv("AWS_DEFAULT_REGION", "us-east-1")
# Define o endpoint padrão (LocalStack por padrão) lendo da variável de ambiente
DEFAULT_ENDPOINT = os.getenv("AWS_ENDPOINT_URL", "http://127.0.0.1:4566")
# Define o External ID padrão usado para proteger o AssumeRole contra ataque confused deputy
DEFAULT_EXTERNAL_ID = os.getenv("URBANFLOW_EXTERNAL_ID", "urbanflow-localstack-lab")


# Declara a função que assume uma IAM Role via STS e devolve uma sessão temporária
def create_assumed_role_session(
    # ARN completo da role IAM que será assumida
    role_arn: str,
    # Nome identificador desta sessão nos logs de auditoria (CloudTrail)
    session_name: str,
    # External ID exigido na política de confiança da role
    external_id: str = DEFAULT_EXTERNAL_ID,
    # Tempo de validade das credenciais temporárias em segundos (padrão: 1 hora)
    duration_seconds: int = 3600,
    # Região AWS onde a chamada ao STS será feita
    region_name: str = DEFAULT_REGION,
    # Endpoint da AWS (LocalStack no laboratório ou None/AWS real)
    endpoint_url: str = DEFAULT_ENDPOINT,
# Indica que a função retorna um objeto boto3.Session
) -> boto3.Session:
    """Assume uma role IAM de menor privilegio via STS e retorna sessao temporaria.

    Na AWS real, o cliente STS usa automaticamente a cadeia padrao (OIDC/Instance Profile).
    No LocalStack, usa as variaveis de bootstrap do ambiente apenas para solicitar o token STS.
    """
    # Cria o cliente STS (Security Token Service) para solicitar credenciais temporárias
    sts_client = boto3.client(
        # Nome do serviço AWS
        "sts",
        # Região configurada
        region_name=region_name,
        # Endpoint configurado (LocalStack ou AWS)
        endpoint_url=endpoint_url,
    )

    # Chama assume_role para trocar as credenciais atuais por credenciais temporárias da role
    response = sts_client.assume_role(
        # ARN da role alvo
        RoleArn=role_arn,
        # Nome da sessão temporária
        RoleSessionName=session_name,
        # External ID para validação de segurança
        ExternalId=external_id,
        # Duração da sessão temporária
        DurationSeconds=duration_seconds,
    )
    # Extrai o dicionário Credentials da resposta do STS
    creds = response["Credentials"]

    # Cria e retorna uma nova sessão boto3 usando apenas as credenciais temporárias
    return boto3.Session(
        # Access Key temporária
        aws_access_key_id=creds["AccessKeyId"],
        # Secret Key temporária
        aws_secret_access_key=creds["SecretAccessKey"],
        # Token de sessão temporário
        aws_session_token=creds["SessionToken"],
        # Região da sessão
        region_name=region_name,
    )


# Declara a função auxiliar para criar clientes de serviços AWS a partir da sessão temporária
def get_client(
    # Sessão boto3 já autenticada via STS
    session: boto3.Session,
    # Nome do serviço AWS desejado (ex: "s3", "secretsmanager")
    service_name: str,
    # Endpoint da AWS/LocalStack
    endpoint_url: str = DEFAULT_ENDPOINT,
# Tipo de retorno genérico pois depende do serviço solicitado
) -> Any:
    """Cria cliente boto3 a partir da sessao temporaria apontando para o endpoint configurado."""
    # Retorna o cliente do serviço configurado com o endpoint informado
    return session.client(service_name, endpoint_url=endpoint_url)


# Declara a função que busca e converte um segredo JSON do AWS Secrets Manager
def fetch_json_secret(
    # Sessão boto3 temporária com permissão de leitura no segredo
    session: boto3.Session,
    # Nome ou ARN do segredo no Secrets Manager
    secret_name: str,
    # Endpoint da AWS/LocalStack
    endpoint_url: str = DEFAULT_ENDPOINT,
# Indica que o retorno será um dicionário Python
) -> dict[str, Any]:
    """Busca e decodifica um segredo JSON no Secrets Manager em runtime (nunca logar o retorno)."""
    # Cria um cliente para o serviço secretsmanager usando a sessão temporária
    sm_client = get_client(session, "secretsmanager", endpoint_url=endpoint_url)
    # Busca o valor atual do segredo pelo SecretId
    response = sm_client.get_secret_value(SecretId=secret_name)
    # Converte o texto JSON retornado (SecretString) em dicionário e devolve
    return json.loads(response["SecretString"])
