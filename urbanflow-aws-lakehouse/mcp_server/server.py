"""Entrypoint unificado do Copiloto Operacional UrbanFlow via protocolo MCP (stdio).""" # Docstring do modulo descrevendo o servidor MCP principal

from __future__ import annotations # Habilita avaliacao adiada de anotacoes de tipo

import json # Importa json para serializar as respostas das tools em texto JSON
from typing import Any # Importa Any para anotar dicionarios dinamicos

try: # Tenta importar MCPServer da versao mais recente do SDK MCP
    from mcp.server.mcpserver import MCPServer # Importa a classe MCPServer
except ImportError: # Fallback para versoes que expoem FastMCP
    from mcp.server.fastmcp import FastMCP as MCPServer # Importa FastMCP com alias MCPServer

from mcp_server.catalog_mcp import inspect_catalog # Importa a tool de inspecao de catalogo
from mcp_server.metrics_mcp import get_daily_kpis # Importa a tool de KPIs diarios
from mcp_server.sql_mcp import execute_readonly_sql # Importa a tool de execucao SQL segura
from mcp_server.storage_mcp import inspect_storage_layer # Importa a tool de inspecao de storage S3

mcp = MCPServer("urbanflow-secure-copilot") # Instancia o servidor MCP com o nome do copiloto


def _to_json(payload: dict[str, Any]) -> str: # Helper para formatar dicionarios como JSON legivel
    return json.dumps(payload, ensure_ascii=False, indent=2) # Preserva acentos e aplica indentacao de 2 espacos


@mcp.tool() # Registra a funcao como ferramenta exposta pelo servidor MCP
def catalog_mcp_inspect(actor: str = "copilot", role: str = "analyst") -> str: # Tool MCP de catalogo
    """Inspeciona branches Nessie e metadados das tabelas Iceberg publicadas na main.""" # Descricao exibida ao cliente MCP
    return _to_json(inspect_catalog(actor=actor, role=role)) # Executa inspect_catalog e retorna JSON


@mcp.tool() # Registra a funcao como ferramenta exposta pelo servidor MCP
def sql_mcp_query(sql: str, actor: str = "copilot", role: str = "analyst") -> str: # Tool MCP de SQL seguro
    """Executa SELECT/EXPLAIN somente leitura com firewall sqlglot, RBAC, filtro trip_date e LIMIT 1000.""" # Descricao exibida ao cliente MCP
    return _to_json(execute_readonly_sql(sql=sql, actor=actor, role=role)) # Executa execute_readonly_sql e retorna JSON


@mcp.tool() # Registra a funcao como ferramenta exposta pelo servidor MCP
def storage_mcp_inspect( # Tool MCP de inventario S3 e SSE-KMS
    layer: str = "gold", # Camada padrao a ser inspecionada
    prefix: str = "iceberg/", # Prefixo S3 padrao
    actor: str = "copilot", # Ator padrao da chamada
    role: str = "analyst", # Perfil RBAC padrao
) -> str: # Retorna resposta em formato JSON string
    """Inspeciona inventario e metadados SSE-KMS dos buckets silver ou gold (somente leitura).""" # Descricao exibida ao cliente MCP
    return _to_json(inspect_storage_layer(layer=layer, prefix=prefix, actor=actor, role=role)) # Executa inspect_storage_layer e retorna JSON


@mcp.tool() # Registra a funcao como ferramenta exposta pelo servidor MCP
def metrics_mcp_daily_kpis( # Tool MCP de KPIs operacionais diarios
    trip_date: str, # Data alvo obrigatoria no formato YYYY-MM-DD
    actor: str = "copilot", # Ator padrao da chamada
    role: str = "analyst", # Perfil RBAC padrao
) -> str: # Retorna resposta em formato JSON string
    """Retorna KPIs diarios de mobilidade + clima e top 5 estacoes para trip_date (YYYY-MM-DD).""" # Descricao exibida ao cliente MCP
    return _to_json(get_daily_kpis(trip_date=trip_date, actor=actor, role=role)) # Executa get_daily_kpis e retorna JSON


if __name__ == "__main__": # Executa apenas quando o modulo e chamado diretamente
    mcp.run() # Inicia o servidor MCP escutando via stdio
