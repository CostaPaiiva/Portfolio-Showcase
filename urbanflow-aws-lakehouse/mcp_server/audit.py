"""Trilha de auditoria JSON estruturada no CloudWatch Logs (/urbanflow/mcp-audit) via STS.""" # Docstring do modulo descrevendo a auditoria no CloudWatch Logs

from __future__ import annotations # Habilita avaliacao adiada de anotacoes de tipo

import hashlib # Importa hashlib para gerar hash SHA-256 das consultas
import json # Importa json para serializar o registro de auditoria
import os # Importa os para ler variaveis de ambiente
import time # Importa time para obter o timestamp em milissegundos exigido pelo CloudWatch
from datetime import datetime, timezone # Importa datetime e timezone para gerar timestamps em UTC
from typing import Any # Importa Any para anotacoes de tipo genericas

from botocore.exceptions import ClientError # Importa a excecao padrao de erros de cliente da AWS

from ingestion.aws_session import DEFAULT_ENDPOINT, create_assumed_role_session, get_client # Importa utilitarios de sessao STS e cliente AWS

MCP_ROLE_ARN = os.getenv( # Le da variavel de ambiente o ARN da role IAM do servidor MCP
    "URBANFLOW_MCP_ROLE_ARN", # Nome da variavel de ambiente para o ARN da role
    "arn:aws:iam::000000000000:role/urbanflow-mcp-readonly-role", # Valor padrao (ex: LocalStack/dev)
) # Fim da definicao de MCP_ROLE_ARN
AUDIT_LOG_GROUP = os.getenv("URBANFLOW_MCP_AUDIT_LOG_GROUP", "/urbanflow/mcp-audit") # Nome do Log Group de auditoria no CloudWatch


def hash_query(raw_text: str) -> str: # Funcao que gera o hash SHA-256 de um texto bruto
    return hashlib.sha256(raw_text.encode("utf-8", errors="replace")).hexdigest() # Codifica em UTF-8 e retorna o digest hexadecimal


class CloudWatchAuditLogger: # Classe responsavel por enviar eventos de auditoria ao CloudWatch Logs
    """Grava eventos ALLOW/DENY no CloudWatch Logs sem expor payload bruto ou segredos.""" # Docstring da classe

    def __init__( # Construtor da classe de auditoria
        self, # Referencia a instancia
        log_group: str = AUDIT_LOG_GROUP, # Nome do grupo de logs de destino
        role_arn: str = MCP_ROLE_ARN, # ARN da role STS a ser assumida
        endpoint_url: str | None = None, # Endpoint customizado opcional (ex: LocalStack)
    ) -> None: # Construtor nao retorna valor
        self.log_group = log_group # Armazena o nome do log group na instancia
        self.role_arn = role_arn # Armazena o ARN da role na instancia
        self.endpoint_url = endpoint_url or os.getenv("AWS_ENDPOINT_URL", DEFAULT_ENDPOINT) # Define o endpoint usando parametro, env var ou padrao

    def _get_logs_client(self) -> Any: # Metodo interno para criar um cliente boto3 do CloudWatch Logs via STS
        session = create_assumed_role_session( # Cria uma sessao temporaria assumindo a role IAM
            role_arn=self.role_arn, # Role IAM a ser assumida
            session_name="urbanflow-mcp-audit", # Nome identificador da sessao STS
            endpoint_url=self.endpoint_url, # Endpoint AWS/LocalStack
        ) # Fim da criacao da sessao
        return get_client(session, "logs", endpoint_url=self.endpoint_url) # Retorna o cliente do servico "logs"

    def _ensure_stream(self, logs_client: Any, stream_name: str) -> None: # Garante que o log stream diario exista no CloudWatch
        try: # Tenta criar o log stream
            logs_client.create_log_stream(logGroupName=self.log_group, logStreamName=stream_name) # Cria o stream dentro do log group
        except ClientError as exc: # Captura erros retornados pela API da AWS
            if exc.response.get("Error", {}).get("Code") != "ResourceAlreadyExistsException": # Se o erro nao for "ja existe"
                raise # Relanca a excecao para nao ocultar falhas reais

    def log_event( # Metodo publico para registrar um evento de auditoria ALLOW/DENY
        self, # Referencia a instancia
        *, # Obriga que os parametros seguintes sejam passados por nome (keyword-only)
        decision: str, # Decisao tomada (ALLOW ou DENY)
        actor: str, # Identificador de quem executou a acao
        role: str, # Perfil RBAC utilizado na chamada
        tool: str, # Nome da ferramenta MCP invocada
        raw_input: str, # Entrada bruta (usada apenas para gerar o hash SHA-256)
        reason: str, # Motivo da decisao (ex: OK ou codigo de bloqueio)
        redactions: int = 0, # Quantidade de segredos/PII mascarados pelo sanitizer
        injection_flags: int = 0, # Quantidade de alertas de prompt injection detectados
    ) -> dict[str, Any]: # Retorna o registro estruturado gravado
        now = datetime.now(timezone.utc) # Obtem a data/hora atual em UTC
        stream_name = f"mcp-audit-{now.strftime('%Y-%m-%d')}" # Define o nome do stream particionado por dia
        record = { # Monta o dicionario JSON estruturado do evento de auditoria
            "timestamp": now.isoformat(), # Timestamp em formato ISO 8601 UTC
            "decision": decision.upper(), # Decisao padronizada em maiusculas
            "actor": actor[:64], # Limita o identificador do ator a 64 caracteres
            "role": role[:32], # Limita o nome do perfil a 32 caracteres
            "tool": tool[:64], # Limita o nome da tool a 64 caracteres
            "query_sha256": hash_query(raw_input), # Armazena apenas o hash SHA-256 (nunca o texto bruto)
            "reason": reason[:240], # Limita a justificativa a 240 caracteres
            "redactions": int(redactions), # Converte o total de mascaramentos para inteiro
            "injection_flags": int(injection_flags), # Converte o total de alertas de injecao para inteiro
        } # Fim do dicionario record

        logs_client = self._get_logs_client() # Obtem o cliente do CloudWatch Logs autenticado via STS
        self._ensure_stream(logs_client, stream_name) # Garante a existencia do stream diario
        event_payload = { # Monta o payload no formato exigido por put_log_events
            "timestamp": int(time.time() * 1000), # Timestamp epoch em milissegundos
            "message": json.dumps(record, ensure_ascii=False), # Serializa o registro em JSON preservando acentos
        } # Fim do event_payload

        try: # Tenta enviar o evento de log para o CloudWatch
            logs_client.put_log_events( # Chama a API put_log_events
                logGroupName=self.log_group, # Grupo de logs de destino
                logStreamName=stream_name, # Stream diario de destino
                logEvents=[event_payload], # Lista contendo o evento de auditoria
            ) # Fim da chamada put_log_events
        except ClientError as exc: # Captura possiveis erros da API do CloudWatch
            if exc.response.get("Error", {}).get("Code") != "InvalidSequenceTokenException": # Se nao for erro de token de sequencia desatualizado
                raise # Relanca a excecao
            streams = logs_client.describe_log_streams( # Consulta os detalhes do stream para obter o token atualizado
                logGroupName=self.log_group, # Grupo de logs
                logStreamNamePrefix=stream_name, # Prefixo com o nome do stream diario
            ).get("logStreams", []) # Extrai a lista de streams retornados
            kwargs: dict[str, Any] = { # Monta os argumentos para nova tentativa de envio
                "logGroupName": self.log_group, # Grupo de logs de destino
                "logStreamName": stream_name, # Stream diario de destino
                "logEvents": [event_payload], # Evento a ser gravado
            } # Fim do dicionario kwargs
            if streams and streams[0].get("uploadSequenceToken"): # Se o stream retornar um uploadSequenceToken valido
                kwargs["sequenceToken"] = streams[0]["uploadSequenceToken"] # Inclui o token exigido na requisicao
            logs_client.put_log_events(**kwargs) # Reenvia o evento com o token de sequencia atualizado

        return record # Retorna o registro estruturado que foi auditado
