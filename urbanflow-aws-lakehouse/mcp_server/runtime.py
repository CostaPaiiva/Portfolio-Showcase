"""Sessao STS somente leitura (urbanflow-mcp-readonly-role) e leitura da branch main no Nessie.""" # Docstring do modulo descrevendo o runtime STS somente leitura

from __future__ import annotations # Habilita avaliacao adiada de anotacoes de tipo

import os # Importa os para leitura de variaveis de ambiente
from dataclasses import dataclass # Importa dataclass para criar estruturas de dados imutaveis
from typing import Any # Importa Any para anotacoes de tipo genericas
from urllib.parse import urlparse # Importa urlparse para extrair esquema e host da URI do catalogo

import boto3 # Importa o SDK oficial da AWS para Python
from pyiceberg.catalog import Catalog, load_catalog # Importa o tipo Catalog e a funcao load_catalog do PyIceberg

from ingestion.aws_session import ( # Importa utilitarios internos de sessao STS e Secrets Manager
    DEFAULT_ENDPOINT, # Endpoint padrao da AWS/LocalStack
    create_assumed_role_session, # Funcao que assume uma role IAM via STS
    fetch_json_secret, # Funcao que busca e faz parse de um segredo JSON no Secrets Manager
) # Fim da importacao de ingestion.aws_session

MCP_ROLE_ARN = os.getenv( # Le da variavel de ambiente o ARN da role IAM somente leitura do MCP
    "URBANFLOW_MCP_ROLE_ARN", # Nome da variavel de ambiente
    "arn:aws:iam::000000000000:role/urbanflow-mcp-readonly-role", # ARN padrao (ex: LocalStack/dev)
) # Fim da definicao de MCP_ROLE_ARN
SECRET_NAME = os.getenv( # Le da variavel de ambiente o nome do segredo do catalogo
    "URBANFLOW_CATALOG_SECRET", # Nome da variavel de ambiente
    "urbanflow/lakehouse/catalog-credentials", # Nome padrao no Secrets Manager
) # Fim da definicao de SECRET_NAME


@dataclass(frozen=True) # Define a classe como dataclass imutavel (somente leitura)
class McpReadOnlyContext: # Armazena credenciais temporarias STS e URL base do Nessie
    """Credenciais temporarias STS de menor privilegio para o Copiloto MCP.""" # Docstring da classe

    aws_endpoint: str # URL do endpoint AWS/LocalStack
    aws_region: str # Regiao AWS configurada
    access_key: str # Access key temporaria da sessao STS
    secret_key: str # Secret key temporaria da sessao STS
    session_token: str # Session token temporario da sessao STS
    nessie_base_url: str # URL base do catalogo Project Nessie (esquema + host:porta)


def build_mcp_readonly_context(session_name: str = "urbanflow-mcp-readonly") -> McpReadOnlyContext: # Cria o contexto STS somente leitura
    """Assume a role urbanflow-mcp-readonly-role via STS e resolve a URI do Nessie via Secrets Manager.""" # Docstring da funcao
    endpoint_url = os.getenv("AWS_ENDPOINT_URL", DEFAULT_ENDPOINT) # Resolve o endpoint AWS via env var ou padrao
    region = os.getenv("AWS_DEFAULT_REGION", "us-east-1") # Resolve a regiao AWS via env var ou padrao

    session = create_assumed_role_session( # Cria a sessao boto3 assumindo a role somente leitura
        role_arn=MCP_ROLE_ARN, # ARN da role IAM de menor privilegio
        session_name=session_name, # Nome identificador da sessao STS
        region_name=region, # Regiao AWS da sessao
        endpoint_url=endpoint_url, # Endpoint AWS/LocalStack
    ) # Fim da criacao da sessao STS
    creds = session.get_credentials().get_frozen_credentials() # Congela e extrai as credenciais temporarias

    # Resolve apenas a URI do catalogo (nunca propaga ou loga catalog_password)
    secret = fetch_json_secret(session, SECRET_NAME, endpoint_url=endpoint_url) # Busca o segredo JSON do catalogo em runtime
    parsed = urlparse(secret["catalog_uri"]) # Faz o parse da URI do catalogo
    nessie_base_url = f"{parsed.scheme}://{parsed.netloc}" # Monta a URL base sem caminho adicional

    return McpReadOnlyContext( # Retorna o contexto imutavel preenchido
        aws_endpoint=endpoint_url, # Endpoint AWS/LocalStack
        aws_region=region, # Regiao AWS
        access_key=creds.access_key, # Chave de acesso temporaria
        secret_key=creds.secret_key, # Chave secreta temporaria
        session_token=creds.token or "", # Token de sessao temporario (ou vazio se ausente)
        nessie_base_url=nessie_base_url, # URL base do Nessie
    ) # Fim do retorno de build_mcp_readonly_context


def get_readonly_s3_client(ctx: McpReadOnlyContext) -> Any: # Cria um cliente boto3 do S3 usando as credenciais do contexto
    return boto3.client( # Instancia o cliente S3
        "s3", # Nome do servico AWS
        endpoint_url=ctx.aws_endpoint, # Endpoint AWS/LocalStack
        region_name=ctx.aws_region, # Regiao AWS
        aws_access_key_id=ctx.access_key, # Access key temporaria STS
        aws_secret_access_key=ctx.secret_key, # Secret key temporaria STS
        aws_session_token=ctx.session_token, # Session token temporario STS
    ) # Fim da criacao do cliente S3


def load_main_iceberg_catalog(ctx: McpReadOnlyContext, warehouse: str) -> Catalog: # Conecta o PyIceberg ao catalogo Nessie na branch main
    """Conecta o PyIceberg EXCLUSIVAMENTE a branch 'main' (nunca expoe branches WAP nao auditadas).""" # Docstring da funcao
    if warehouse not in {"silver", "gold"}: # Bloqueia qualquer warehouse fora de silver/gold
        raise ValueError(f"Warehouse nao autorizado para leitura MCP: {warehouse!r}") # Levanta erro explicito

    return load_catalog( # Carrega e retorna o catalogo Iceberg REST
        f"urbanflow_mcp_{warehouse}_main", # Nome logico do catalogo no PyIceberg
        **{ # Dicionario de configuracoes de conexao
            "type": "rest", # Tipo de catalogo: Iceberg REST
            "uri": f"{ctx.nessie_base_url}/iceberg/main", # Aponta exclusivamente para a branch 'main'
            "warehouse": warehouse, # Define o warehouse (silver ou gold)
            "py-io-impl": "pyiceberg.io.pyarrow.PyArrowFileIO", # Usa PyArrow para I/O de arquivos Parquet/Iceberg
            "s3.endpoint": ctx.aws_endpoint, # Endpoint S3/LocalStack
            "s3.region": ctx.aws_region, # Regiao S3
            "s3.access-key-id": ctx.access_key, # Access key temporaria STS
            "s3.secret-access-key": ctx.secret_key, # Secret key temporaria STS
            "s3.session-token": ctx.session_token, # Session token temporario STS
            "s3.path-style-access": "true", # Usa acesso path-style (obrigatorio no LocalStack)
        }, # Fim das configuracoes
    ) # Fim da chamada load_catalog
