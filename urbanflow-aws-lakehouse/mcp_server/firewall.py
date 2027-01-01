"""Firewall SQL baseado em AST (sqlglot) para o servidor sql_mcp.""" # Docstring do modulo descrevendo o firewall SQL baseado em arvore sintatica (AST)

from __future__ import annotations # Habilita avaliacao adiada de anotacoes de tipo (Python 3.7+)

import json # Importa o modulo padrao para leitura e manipulacao de arquivos JSON
import re # Importa o modulo de expressoes regulares para detectar EXPLAIN ANALYZE
from dataclasses import dataclass # Importa o decorador dataclass para criar classes de dados imutaveis
from pathlib import Path # Importa Path para manipulacao segura e multiplataforma de caminhos de arquivo
from typing import Any # Importa o tipo generico Any para anotacoes de dicionarios dinamicos

import sqlglot # Importa a biblioteca sqlglot para fazer parse e reescrita de SQL via AST
from sqlglot import exp # Importa o modulo exp contendo os nos de expressao da AST do sqlglot
from sqlglot.errors import ParseError # Importa a excecao lancada quando ha erro de sintaxe SQL

DEFAULT_RULES_PATH = Path(__file__).resolve().parent.parent / "security" / "rules.json" # Define o caminho padrao para o arquivo rules.json

_FORBIDDEN_NODE_NAMES = ( # Tupla com os nomes dos nos da AST que representam operacoes proibidas
    "Insert", # Bloqueia insercao de dados (INSERT)
    "Update", # Bloqueia atualizacao de dados (UPDATE)
    "Delete", # Bloqueia remocao de dados (DELETE)
    "Merge", # Bloqueia operacao de mesclagem (MERGE)
    "Drop", # Bloqueia exclusao de tabelas/objetos (DROP)
    "Create", # Bloqueia criacao de tabelas/objetos (CREATE)
    "Alter", # Bloqueia alteracao de estrutura (ALTER)
    "TruncateTable", # Bloqueia esvaziamento de tabela (TRUNCATE)
    "Copy", # Bloqueia comando COPY (exportacao/importacao de arquivos)
    "Command", # Bloqueia comandos genericos nao estruturados
    "Pragma", # Bloqueia comandos PRAGMA de configuracao
    "Set", # Bloqueia alteracao de variaveis de sessao (SET)
    "Use", # Bloqueia troca de banco/schema (USE)
    "LoadData", # Bloqueia carregamento externo de dados (LOAD DATA)
    "Attach", # Bloqueia anexacao de bancos externos (ATTACH)
    "Detach", # Bloqueia desanexacao de bancos (DETACH)
    "Grant", # Bloqueia concessao de permissoes (GRANT)
    "Revoke", # Bloqueia revogacao de permissoes (REVOKE)
    "Transaction", # Bloqueia inicio de transacoes
    "Commit", # Bloqueia efetivacao de transacoes (COMMIT)
    "Rollback", # Bloqueia reversao de transacoes (ROLLBACK)
    "Export", # Bloqueia comando de exportacao (EXPORT)
    "Import", # Bloqueia comando de importacao (IMPORT)
) # Fim da tupla de nomes de nos proibidos
_FORBIDDEN_NODES = tuple( # Converte os nomes dos nos em classes reais do sqlglot.exp
    cls for name in _FORBIDDEN_NODE_NAMES if (cls := getattr(exp, name, None)) is not None # Ignora nomes que nao existam na versao instalada
) # Fim da tupla de classes de nos proibidos
_COMPARISON_NODES = (exp.EQ, exp.GT, exp.GTE, exp.LT, exp.LTE, exp.Between, exp.In) # Tupla de nos de comparacao aceitos no filtro de particao


class SqlFirewallError(ValueError): # Excecao customizada para violacoes do firewall SQL
    """Levantada quando uma consulta viola politica de seguranca, RBAC ou FinOps.""" # Docstring da excecao

    def __init__(self, code: str, message: str) -> None: # Construtor que recebe codigo e mensagem do erro
        self.code = code # Armazena o codigo identificador da violacao
        self.message = message # Armazena a mensagem descritiva do erro
        super().__init__(f"{code}: {message}") # Chama o construtor de ValueError com o texto formatado


@dataclass(frozen=True) # Define a classe como dataclass imutavel (somente leitura)
class FirewallDecision: # Classe que representa a decisao final do firewall para uma consulta
    allowed: bool # Indica se a consulta foi permitida (True)
    sql: str # Armazena o SQL canonico e reescrito sem comentarios
    tables: tuple[str, ...] # Tupla com os nomes qualificados das tabelas acessadas
    statement_type: str # Tipo da instrucao permitida (SELECT ou EXPLAIN)
    limit_applied: int | None # Valor do LIMIT efetivamente aplicado a consulta


def load_rules(rules_path: Path | str = DEFAULT_RULES_PATH) -> dict[str, Any]: # Funcao para carregar as regras de seguranca do JSON
    with Path(rules_path).open("r", encoding="utf-8") as fh: # Abre o arquivo JSON em modo leitura com UTF-8
        return json.load(fh) # Faz o parse do JSON e retorna como dicionario


def _is_partition_comparison(node: exp.Expr, partition_col: str) -> bool: # Verifica se um no compara a coluna de particao com valor literal
    """Confirma comparacao real de trip_date com literal/expressao sem colunas do lado oposto.""" # Docstring da funcao
    if isinstance(node, exp.Between): # Caso a comparacao seja do tipo BETWEEN
        target = node.this # Obtem a expressao alvo (lado esquerdo do BETWEEN)
        low = node.args.get("low") # Obtem o limite inferior do intervalo
        high = node.args.get("high") # Obtem o limite superior do intervalo
        return ( # Retorna True apenas se todas as condicoes abaixo forem atendidas
            isinstance(target, exp.Column) # Garante que o alvo e uma coluna
            and target.name.lower() == partition_col # Garante que a coluna e a de particao configurada
            and low is not None # Garante que o limite inferior existe
            and high is not None # Garante que o limite superior existe
            and not any(low.find_all(exp.Column)) # Impede comparacao com outra coluna no limite inferior
            and not any(high.find_all(exp.Column)) # Impede comparacao com outra coluna no limite superior
        ) # Fim do retorno para BETWEEN

    if isinstance(node, exp.In): # Caso a comparacao seja do tipo IN
        target = node.this # Obtem a coluna alvo do IN
        expressions = node.expressions or [] # Obtem a lista de valores dentro do IN
        return ( # Retorna True apenas se todas as condicoes forem atendidas
            isinstance(target, exp.Column) # Garante que o alvo e uma coluna
            and target.name.lower() == partition_col # Garante que e a coluna de particao
            and len(expressions) > 0 # Garante que a lista do IN nao esta vazia
            and not any(any(e.find_all(exp.Column)) for e in expressions) # Garante que nenhum item do IN referencia outra coluna
        ) # Fim do retorno para IN

    if isinstance(node, (exp.EQ, exp.GT, exp.GTE, exp.LT, exp.LTE)): # Caso seja igual, maior, maior ou igual, menor ou menor ou igual
        left, right = node.this, node.expression # Separa o lado esquerdo e o lado direito da comparacao
        left_is_col = isinstance(left, exp.Column) and left.name.lower() == partition_col # Verifica se o lado esquerdo e a coluna de particao
        right_is_col = isinstance(right, exp.Column) and right.name.lower() == partition_col # Verifica se o lado direito e a coluna de particao
        if left_is_col and right is not None and not any(right.find_all(exp.Column)): # Se particao estiver na esquerda e direita nao tiver colunas
            return True # Comparacao valida
        if right_is_col and left is not None and not any(left.find_all(exp.Column)): # Se particao estiver na direita e esquerda nao tiver colunas
            return True # Comparacao valida

    return False # Qualquer outro caso nao e considerado um filtro de particao valido


def _has_conjunctive_partition_filter(expr: exp.Expr | None, partition_col: str) -> bool: # Verifica recursivamente se o WHERE exige filtro de particao
    """Exige filtro de particao obrigatorio (bloqueia bypass via 'OR 1=1' ou 'trip_date = trip_date').""" # Docstring da funcao
    if expr is None: # Se nao houver expressao de filtro (WHERE ausente)
        return False # Filtro obrigatorio nao atendido
    while isinstance(expr, exp.Paren): # Remove parenteses externos redundantes
        expr = expr.this # Desce para a expressao interna
    if isinstance(expr, exp.And): # Se o operador logico for AND
        return _has_conjunctive_partition_filter(expr.this, partition_col) or _has_conjunctive_partition_filter( # Basta um dos lados do AND ter filtro valido
            expr.expression, partition_col # Avalia o lado direito do AND
        ) # Fim da chamada recursiva para AND
    if isinstance(expr, exp.Or): # Se o operador logico for OR
        return _has_conjunctive_partition_filter(expr.this, partition_col) and _has_conjunctive_partition_filter( # Ambos os lados do OR precisam ter filtro valido
            expr.expression, partition_col # Avalia o lado direito do OR
        ) # Fim da chamada recursiva para OR
    if isinstance(expr, _COMPARISON_NODES): # Se for um no de comparacao suportado
        return _is_partition_comparison(expr, partition_col) # Delega a validacao para _is_partition_comparison
    return False # Qualquer outra expressao nao satisfaz o filtro de particao


def _direct_tables(select_node: exp.Select) -> list[exp.Table]: # Coleta tabelas diretamente no FROM/JOIN de um SELECT
    """Extrai apenas tabelas ligadas diretamente ao FROM/JOIN deste SELECT (sem subqueries).""" # Docstring da funcao
    tables: list[exp.Table] = [] # Inicializa a lista de tabelas encontradas
    from_clause = select_node.args.get("from_") or select_node.args.get("from") # Obtem a clausula FROM compativel com versoes do sqlglot
    sources: list[exp.Expr] = [] # Inicializa a lista de fontes de dados do SELECT
    if from_clause is not None and from_clause.this is not None: # Se existir clausula FROM com origem definida
        sources.append(from_clause.this) # Adiciona a origem do FROM na lista
    for join in select_node.args.get("joins") or []: # Percorre todos os JOINs presentes no SELECT
        if join.this is not None: # Se o JOIN possuir uma origem definida
            sources.append(join.this) # Adiciona a origem do JOIN na lista
    for src in sources: # Percorre todas as fontes coletadas
        if isinstance(src, exp.Table): # Se a fonte for uma tabela fisica ou CTE (nao subquery)
            tables.append(src) # Adiciona a tabela na lista de retorno
    return tables # Retorna apenas as tabelas diretas deste SELECT


def _enforce_limit(select_node: exp.Select, max_limit: int) -> int: # Garante que o SELECT possua LIMIT dentro do teto maximo
    limit_node = select_node.args.get("limit") # Obtem o no LIMIT atual do SELECT, se existir
    if limit_node is not None and isinstance(limit_node.expression, exp.Literal): # Verifica se ha LIMIT com valor literal
        raw_val = limit_node.expression.this # Extrai o valor bruto informado no LIMIT
        if str(raw_val).isdigit(): # Verifica se o valor e um numero inteiro nao negativo
            requested = int(raw_val) # Converte o valor para inteiro
            if 0 < requested <= max_limit: # Se estiver entre 1 e o limite maximo permitido
                return requested # Mantem o LIMIT solicitado pelo usuario
    select_node.set("limit", exp.Limit(expression=exp.Literal.number(max_limit))) # Caso contrario, forca o LIMIT para o maximo permitido
    return max_limit # Retorna o limite aplicado


def validate_and_rewrite_sql( # Funcao principal que valida e reescreve a consulta SQL
    sql: str, # Consulta SQL original recebida
    role: str, # Perfil RBAC do usuario/agente que fez a requisicao
    rules_path: Path | str = DEFAULT_RULES_PATH, # Caminho opcional para o arquivo de regras JSON
) -> FirewallDecision: # Retorna um objeto FirewallDecision se a consulta for aprovada
    """Valida AST, aplica RBAC + filtro de particao + LIMIT 1000 e retorna SQL canonico sem comentarios.""" # Docstring da funcao
    if not isinstance(sql, str) or not sql.strip(): # Verifica se o SQL e uma string nao vazia
        raise SqlFirewallError("EMPTY_QUERY", "Consulta SQL vazia.") # Rejeita consultas vazias ou invalidas

    rules = load_rules(rules_path) # Carrega as regras de seguranca do arquivo JSON
    max_len = int(rules.get("max_sql_length", 4096)) # Obtem o tamanho maximo permitido para o texto SQL
    if len(sql) > max_len: # Verifica se o tamanho da consulta excede o limite
        raise SqlFirewallError("QUERY_TOO_LONG", f"Consulta excede limite de {max_len} caracteres.") # Rejeita consultas muito longas

    role_key = role.strip().lower() # Normaliza o nome do perfil para minusculas e sem espacos extras
    role_cfg = rules.get("roles", {}).get(role_key) # Busca a configuracao RBAC correspondente ao perfil
    if role_cfg is None: # Se o perfil nao existir nas regras
        raise SqlFirewallError("UNKNOWN_ROLE", f"Perfil RBAC desconhecido: {role!r}.") # Rejeita perfil desconhecido

    allowed_tables = {t.lower() for t in role_cfg.get("allowed_tables", [])} # Conjunto de tabelas permitidas para o perfil
    denied_schemas = {s.lower() for s in role_cfg.get("denied_schemas", [])} # Conjunto de schemas bloqueados para o perfil
    blocked_funcs = {f.lower() for f in rules.get("blocked_functions", [])} # Conjunto de funcoes SQL proibidas
    partition_col = str(rules.get("required_partition_column", "trip_date")).lower() # Nome da coluna de particao obrigatoria
    max_limit = int(rules.get("max_limit", 1000)) # Limite maximo de linhas permitido por consulta

    try: # Tenta fazer o parse do SQL usando o dialeto duckdb
        parsed = sqlglot.parse(sql, read="duckdb") # Converte o texto SQL em uma lista de ASTs
    except ParseError as exc: # Captura erros de sintaxe do sqlglot
        raise SqlFirewallError("PARSE_ERROR", f"SQL invalido no dialeto duckdb: {exc}") from exc # Converte em erro do firewall

    statements = [stmt for stmt in parsed if stmt is not None] # Remove instrucoes vazias (ex: ponto e virgula final)
    if len(statements) != 1: # Garante que ha exatamente uma instrucao SQL
        raise SqlFirewallError( # Rejeita multiplas instrucoes ou nenhuma instrucao
            "MULTI_STATEMENT", # Codigo do erro de multiplas instrucoes
            f"Apenas uma instrucao por chamada e permitida (recebidas: {len(statements)}).", # Mensagem detalhada
        ) # Fim do raise

    root = statements[0] # Obtem o no raiz da unica instrucao SQL
    statement_type = "SELECT" # Define o tipo padrao como SELECT
    target_query: exp.Expr = root # Define a consulta alvo inicial como o proprio no raiz

    explain_cls = getattr(exp, "Explain", None) # Obtem a classe Explain de forma segura conforme a versao do sqlglot
    if explain_cls is not None and isinstance(root, explain_cls): # Verifica se a instrucao e um EXPLAIN tipado
        if root.args.get("analyze"): # Verifica se possui a flag ANALYZE (que executa a query)
            raise SqlFirewallError( # Bloqueia EXPLAIN ANALYZE
                "EXPLAIN_ANALYZE_DENIED", # Codigo de erro
                "EXPLAIN ANALYZE nao e permitido (somente EXPLAIN estatico).", # Mensagem descritiva
            ) # Fim do raise
        statement_type = "EXPLAIN" # Atualiza o tipo da instrucao para EXPLAIN
        target_query = root.this # Aponta a validacao para a consulta dentro do EXPLAIN
        root = target_query # Atualiza a raiz para validar a consulta interna
    elif isinstance(root, exp.Command) and str(root.this).strip().upper() == "EXPLAIN": # Trata EXPLAIN parseado como exp.Command em versoes do sqlglot
        inner_raw = ( # Extrai o SQL interno do comando EXPLAIN
            root.expression.name # Se for literal, usa o atributo name
            if isinstance(root.expression, exp.Literal) # Verifica se expression e literal
            else (root.expression.sql(dialect="duckdb") if root.expression else "") # Caso contrario, gera o SQL no dialeto duckdb
        ) # Fim da extracao de inner_raw
        inner_sql = inner_raw.strip() # Remove espacos extras nas extremidades
        if not inner_sql: # Verifica se o EXPLAIN possui uma consulta interna
            raise SqlFirewallError("EMPTY_QUERY", "EXPLAIN sem consulta interna.") # Rejeita EXPLAIN vazio
        if re.match(r"^(?:ANALYZE\b|\([^)]*\bANALYZE\b[^)]*\))", inner_sql, flags=re.IGNORECASE): # Detecta EXPLAIN ANALYZE ou EXPLAIN (ANALYZE ...)
            raise SqlFirewallError( # Bloqueia EXPLAIN ANALYZE
                "EXPLAIN_ANALYZE_DENIED", # Codigo de erro
                "EXPLAIN ANALYZE nao e permitido (somente EXPLAIN estatico).", # Mensagem descritiva
            ) # Fim do raise
        try: # Tenta fazer o parse da consulta interna
            inner_parsed = [s for s in sqlglot.parse(inner_sql, read="duckdb") if s is not None] # Converte a consulta interna em AST
        except ParseError as exc: # Captura erro de sintaxe dentro do EXPLAIN
            raise SqlFirewallError("PARSE_ERROR", f"SQL invalido dentro de EXPLAIN: {exc}") from exc # Converte em erro do firewall
        if len(inner_parsed) != 1: # Garante exatamente uma instrucao dentro do EXPLAIN
            raise SqlFirewallError( # Rejeita multiplas instrucoes
                "MULTI_STATEMENT", # Codigo de erro
                f"Apenas uma instrucao por chamada e permitida (recebidas: {len(inner_parsed)}).", # Mensagem detalhada
            ) # Fim do raise
        statement_type = "EXPLAIN" # Atualiza o tipo da instrucao para EXPLAIN
        target_query = inner_parsed[0] # Aponta a validacao para a consulta interna
        root = target_query # Atualiza a raiz para validar e reescrever a consulta interna

    if not isinstance(target_query, (exp.Select, exp.Union)): # Garante que a consulta e apenas SELECT ou UNION
        raise SqlFirewallError( # Bloqueia qualquer outro tipo de instrucao
            "READ_ONLY_VIOLATION", # Codigo de violacao de somente leitura
            f"Apenas SELECT ou EXPLAIN sao permitidos (recebido: {type(target_query).__name__}).", # Mensagem com o tipo recebido
        ) # Fim do raise

    if _FORBIDDEN_NODES and any(node for node in root.walk() if isinstance(node, _FORBIDDEN_NODES)): # Percorre toda a AST buscando nos proibidos
        raise SqlFirewallError("FORBIDDEN_STATEMENT", "Instrucao DDL, DML ou administrativa detectada na AST.") # Bloqueia se encontrar DDL/DML/admin

    # Bloqueia funcoes de acesso a arquivo/ambiente/sistema (read_csv, read_parquet, getenv, etc.)
    for fn in root.find_all(exp.Func): # Percorre todas as chamadas de funcao na AST
        fn_name = fn.sql_name().lower() if hasattr(fn, "sql_name") else "" # Obtem o nome SQL da funcao em minusculas
        if isinstance(fn, exp.Anonymous): # Se for uma funcao customizada/desconhecida pelo sqlglot
            fn_name = fn.name.lower() # Usa o atributo name em minusculas
        if fn_name in blocked_funcs or type(fn).__name__.lower() in blocked_funcs: # Verifica se a funcao esta na lista de bloqueio
            raise SqlFirewallError("BLOCKED_FUNCTION", f"Funcao bloqueada pela politica: {fn_name or type(fn).__name__}.") # Bloqueia a consulta

    cte_names = {cte.alias_or_name.lower() for cte in root.find_all(exp.CTE) if cte.alias_or_name} # Coleta os nomes de todas as CTEs definidas
    referenced_tables: list[str] = [] # Lista para armazenar tabelas qualificadas autorizadas e referenciadas

    for tbl in root.find_all(exp.Table): # Percorre todas as referencias de tabela na AST
        if not isinstance(tbl.this, exp.Identifier): # Garante que a tabela e um identificador literal (nao funcao)
            raise SqlFirewallError( # Bloqueia fontes dinamicas como read_parquet(...)
                "UNSAFE_TABLE_SOURCE", # Codigo de erro de fonte insegura
                f"Fonte de tabela nao-literal/funcao bloqueada: {type(tbl.this).__name__}.", # Mensagem com o tipo encontrado
            ) # Fim do raise
        if tbl.catalog: # Verifica se ha referencia a catalogo externo
            raise SqlFirewallError("CROSS_CATALOG_DENIED", "Referencias entre catalogos externos nao sao permitidas.") # Bloqueia acesso cross-catalog

        table_name = tbl.name.lower() # Nome da tabela em minusculas
        schema_name = (tbl.db or "").lower() # Nome do schema em minusculas (ou string vazia)

        if not schema_name and table_name in cte_names: # Se nao tiver schema e corresponder a uma CTE
            continue # Ignora pois CTE nao e tabela fisica
        if not schema_name: # Se nao tiver schema e nao for CTE
            raise SqlFirewallError( # Exige nome totalmente qualificado schema.tabela
                "UNQUALIFIED_TABLE", # Codigo de erro de tabela sem schema
                f"Use nome qualificado schema.tabela (recebido: {table_name!r}).", # Mensagem orientando o usuario
            ) # Fim do raise
        if schema_name in denied_schemas: # Se o schema estiver explicitamente negado ao perfil
            raise SqlFirewallError( # Bloqueia acesso ao schema negado
                "RBAC_SCHEMA_DENIED", # Codigo de erro RBAC de schema
                f"Perfil '{role_key}' nao tem permissao de acesso ao schema '{schema_name}'.", # Mensagem detalhada
            ) # Fim do raise

        fq_name = f"{schema_name}.{table_name}" # Monta o nome qualificado no formato schema.tabela
        if fq_name not in allowed_tables: # Verifica se a tabela esta na allowlist do perfil
            raise SqlFirewallError( # Bloqueia acesso a tabela nao autorizada
                "RBAC_TABLE_DENIED", # Codigo de erro RBAC de tabela
                f"Perfil '{role_key}' nao esta autorizado a consultar '{fq_name}'.", # Mensagem detalhada
            ) # Fim do raise
        if fq_name not in referenced_tables: # Evita duplicatas na lista de tabelas referenciadas
            referenced_tables.append(fq_name) # Adiciona a tabela na lista de retorno

    if not referenced_tables: # Garante que pelo menos uma tabela fisica autorizada foi consultada
        raise SqlFirewallError("NO_APPROVED_TABLE", "A consulta deve referenciar ao menos uma tabela autorizada.") # Bloqueia consultas sem tabela

    # Exige filtro conjuntivo por trip_date em todo SELECT que le tabela fisica (nao-CTE)
    for sel in target_query.find_all(exp.Select): # Percorre todos os SELECTs (incluindo subqueries)
        direct_physical = [ # Filtra apenas tabelas fisicas ligadas diretamente a este SELECT
            t for t in _direct_tables(sel) if (t.db or "") or t.name.lower() not in cte_names # Ignora CTEs sem schema
        ] # Fim da compreensao de lista
        if direct_physical: # Se este SELECT le diretamente alguma tabela fisica
            where_node = sel.args.get("where") # Obtem a clausula WHERE deste SELECT
            predicate = where_node.this if isinstance(where_node, exp.Where) else None # Extrai a expressao logica do WHERE
            if not _has_conjunctive_partition_filter(predicate, partition_col): # Verifica se o filtro de particao e valido e obrigatorio
                raise SqlFirewallError( # Rejeita consultas sem filtro de particao (FinOps)
                    "MISSING_PARTITION_FILTER", # Codigo de erro de filtro de particao ausente
                    f"Filtro obrigatorio '{partition_col}' ausente ou invalido (ex: WHERE {partition_col} = '2026-12-30').", # Mensagem com exemplo
                ) # Fim do raise

    limit_applied: int | None = None # Inicializa a variavel que guarda o LIMIT aplicado
    if isinstance(target_query, exp.Select): # Se a consulta alvo for um SELECT simples
        limit_applied = _enforce_limit(target_query, max_limit) # Aplica/valida o LIMIT diretamente
    elif isinstance(target_query, exp.Union): # Se a consulta alvo for um UNION
        limit_node = target_query.args.get("limit") # Obtem o no LIMIT atual do UNION
        if limit_node is None or not isinstance(limit_node.expression, exp.Literal) or not str(limit_node.expression.this).isdigit() or int(limit_node.expression.this) > max_limit: # Se nao houver LIMIT valido ou exceder o maximo
            target_query.set("limit", exp.Limit(expression=exp.Literal.number(max_limit))) # Define o LIMIT para o maximo permitido
            limit_applied = max_limit # Registra que o limite maximo foi aplicado
        else: # Se o UNION ja tiver um LIMIT valido dentro do teto
            limit_applied = int(limit_node.expression.this) # Registra o valor solicitado

    canonical_sql = root.sql(dialect="duckdb", comments=False) # Gera o SQL canonico no dialeto duckdb removendo comentarios
    if statement_type == "EXPLAIN": # Se a instrucao original era um EXPLAIN
        canonical_sql = f"EXPLAIN {canonical_sql}" # Recoloca o prefixo EXPLAIN na consulta reescrita
    return FirewallDecision( # Retorna o objeto com a decisao de aprovacao e metadados
        allowed=True, # Indica que a consulta foi aprovada pelo firewall
        sql=canonical_sql, # SQL reescrito e sanitizado
        tables=tuple(referenced_tables), # Tupla imutavel de tabelas acessadas
        statement_type=statement_type, # Tipo da instrucao (SELECT ou EXPLAIN)
        limit_applied=limit_applied, # Limite efetivamente aplicado
    ) # Fim do retorno de validate_and_rewrite_sql
