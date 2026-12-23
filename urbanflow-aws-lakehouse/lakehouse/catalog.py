"""Cliente Nessie (Git-like WAP) + PyIceberg REST autenticado via AWS STS e Secrets Manager."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote, urlparse

import requests
from pyiceberg.catalog import Catalog, load_catalog

# Reutiliza o helper de autenticacao AWS criado na etapa de ingestao
from ingestion.aws_session import (
    DEFAULT_ENDPOINT,
    create_assumed_role_session,
    fetch_json_secret,
)

# ARN da role IAM que o transformador assume para ler bronze e gravar silver/gold
TRANSFORMER_ROLE_ARN = os.getenv(
    "URBANFLOW_TRANSFORMER_ROLE_ARN",
    "arn:aws:iam::000000000000:role/urbanflow-transformer-role",
)
# Nome do segredo no AWS Secrets Manager com a URI do catalogo e alias KMS
SECRET_NAME = os.getenv(
    "URBANFLOW_CATALOG_SECRET",
    "urbanflow/lakehouse/catalog-credentials",
)


@dataclass(frozen=True)
class LakehouseRuntimeContext:
    """Credenciais temporarias STS + configuracao do catalogo resolvidas em runtime."""

    aws_endpoint: str
    aws_region: str
    access_key: str
    secret_key: str
    session_token: str
    nessie_base_url: str
    kms_key_alias: str


def build_transformer_context(session_name: str = "urbanflow-transformer") -> LakehouseRuntimeContext:
    """Assume a role urbanflow-transformer-role via STS e resolve o catalogo via Secrets Manager."""
    # Le endpoint e regiao do ambiente (no lab aponta para o LocalStack)
    endpoint_url = os.getenv("AWS_ENDPOINT_URL", DEFAULT_ENDPOINT)
    region = os.getenv("AWS_DEFAULT_REGION", "us-east-1")

    # Cria sessao AWS assumindo a role via STS (credenciais temporarias)
    session = create_assumed_role_session(
        role_arn=TRANSFORMER_ROLE_ARN,
        session_name=session_name,
        region_name=region,
        endpoint_url=endpoint_url,
    )
    # Congela as credenciais temporarias para passar ao PyIceberg/PyArrow
    frozen_creds = session.get_credentials().get_frozen_credentials()

    # Busca no Secrets Manager a URI do catalogo Nessie e o alias da chave KMS
    secret = fetch_json_secret(session, SECRET_NAME, endpoint_url=endpoint_url)
    # Extrai apenas scheme://host:porta da URI completa do catalogo
    parsed = urlparse(secret["catalog_uri"])
    nessie_base_url = f"{parsed.scheme}://{parsed.netloc}"

    return LakehouseRuntimeContext(
        aws_endpoint=endpoint_url,
        aws_region=region,
        access_key=frozen_creds.access_key,
        secret_key=frozen_creds.secret_key,
        session_token=frozen_creds.token or "",
        nessie_base_url=nessie_base_url,
        kms_key_alias=secret["kms_key_alias"],
    )


class NessieBranchClient:
    """Controla branches e merges no Project Nessie (API v2) para o padrao Write-Audit-Publish."""

    def __init__(self, base_url: str, timeout: int = 15) -> None:
        # Monta a URL base da API v2 do Nessie e define timeout das requisicoes
        self.api_v2 = f"{base_url.rstrip('/')}/api/v2"
        self.timeout = timeout

    def get_branch_hash(self, branch: str) -> str:
        """Retorna o hash atual (commit mais recente) de uma branch no Nessie."""
        resp = requests.get(f"{self.api_v2}/trees/{quote(branch, safe='')}", timeout=self.timeout)
        resp.raise_for_status()
        return resp.json()["reference"]["hash"]

    def create_branch(self, branch: str, from_branch: str = "main") -> str:
        """Cria uma nova branch isolada a partir de outra (padrao: main) para a etapa Write."""
        base_hash = self.get_branch_hash(from_branch)
        resp = requests.post(
            f"{self.api_v2}/trees",
            params={"name": branch, "type": "BRANCH"},
            json={"type": "BRANCH", "name": from_branch, "hash": base_hash},
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return resp.json()["reference"]["hash"]

    def merge_branch(self, source_branch: str, target_branch: str = "main") -> dict[str, Any]:
        """Faz o merge da branch validada na branch de destino (etapa Publish do WAP)."""
        source_hash = self.get_branch_hash(source_branch)
        target_hash = self.get_branch_hash(target_branch)
        # Nessie exige o formato target_branch@target_hash para controle otimista de concorrencia
        ref = quote(f"{target_branch}@{target_hash}", safe="")
        resp = requests.post(
            f"{self.api_v2}/trees/{ref}/history/merge",
            json={"fromRefName": source_branch, "fromHash": source_hash},
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return resp.json()

    def delete_branch(self, branch: str) -> None:
        """Remove uma branch temporaria apos merge ou falha na auditoria."""
        branch_hash = self.get_branch_hash(branch)
        ref = quote(f"{branch}@{branch_hash}", safe="")
        resp = requests.delete(f"{self.api_v2}/trees/{ref}", timeout=self.timeout)
        resp.raise_for_status()


def load_iceberg_catalog(
    ctx: LakehouseRuntimeContext,
    warehouse: str,
    branch: str = "main",
) -> Catalog:
    """Conecta o PyIceberg ao Nessie REST Catalog em uma branch e warehouse especificos."""
    return load_catalog(
        f"urbanflow_{warehouse}_{branch}",
        **{
            "type": "rest",
            # Endpoint Iceberg REST Catalog especifico da branch desejada
            "uri": f"{ctx.nessie_base_url}/iceberg/{branch}",
            # Define o warehouse alvo (ex.: silver ou gold)
            "warehouse": warehouse,
            # Usa PyArrow para leitura/escrita dos arquivos Parquet no S3
            "py-io-impl": "pyiceberg.io.pyarrow.PyArrowFileIO",
            # Configuracoes de acesso ao S3/LocalStack usando as credenciais temporarias STS
            "s3.endpoint": ctx.aws_endpoint,
            "s3.region": ctx.aws_region,
            "s3.access-key-id": ctx.access_key,
            "s3.secret-access-key": ctx.secret_key,
            "s3.session-token": ctx.session_token,
            "s3.path-style-access": "true",
        },
    )
