"""Executor CLI do pipeline Dagster Write-Audit-Publish (WAP) em processo unico (baixo uso de RAM)."""

# Permite anotações de tipo modernas como strings (compatibilidade entre versões do Python)
from __future__ import annotations

# Biblioteca padrão para leitura de argumentos de linha de comando
import argparse
# Biblioteca padrão para serializar a saída estruturada em JSON
import json
# Biblioteca padrão para encerrar o processo com código de saída específico
import sys

# Função do Dagster para materializar assets em memória/processo único
from dagster import materialize

# Importa a lista ordenada dos 6 assets do pipeline WAP
from lakehouse.orchestration.wap_assets import wap_assets


# Função principal que processa argumentos e executa o pipeline WAP
def main() -> None:
    # Cria o parser de argumentos da CLI com descrição do script
    parser = argparse.ArgumentParser(description="Executa pipeline Dagster WAP do UrbanFlow")
    # Adiciona a flag booleana opcional --simulate-audit-failure
    parser.add_argument(
        "--simulate-audit-failure",
        # Quando presente na CLI, define args.simulate_audit_failure = True
        action="store_true",
        # Texto de ajuda exibido ao usar --help
        help="Simula falha no Soda Core para provar bloqueio de merge na branch main",
    )
    # Lê e interpreta os argumentos passados na linha de comando
    args = parser.parse_args()

    # Executa todos os assets do pipeline WAP em processo único
    result = materialize(
        # Lista de assets que serão materializados em ordem de dependência
        assets=wap_assets,
        # Passa a configuração em tempo de execução para o asset soda_quality_audit
        run_config={
            "ops": {
                "soda_quality_audit": {
                    # Injeta o valor booleano da flag --simulate-audit-failure
                    "config": {"simulate_audit_failure": args.simulate_audit_failure}
                }
            }
        },
        # Não lança exceção imediatamente em caso de falha, permitindo tratar o retorno
        raise_on_error=False,
    )

    # Verifica se algum asset falhou (incluindo bloqueio pela auditoria Soda Core)
    if not result.success:
        # Imprime um JSON padronizado informando que o publish foi bloqueado
        print(
            json.dumps(
                {
                    "status": "BLOCKED",
                    "run_id": result.run_id,
                    "message": "Pipeline WAP abortado antes do publish — branch main intacta.",
                },
                indent=2,
            )
        )
        # Encerra o processo com código 1 (erro)
        sys.exit(1)

    # Recupera o dicionário de saída retornado pelo último asset (nessie_publish_main)
    publish_output = result.output_for_node("nessie_publish_main")
    # Imprime um JSON padronizado confirmando a publicação na branch main
    print(
        json.dumps(
            {
                "status": "PUBLISHED",
                "run_id": result.run_id,
                **publish_output,
            },
            indent=2,
        )
    )


# Garante que main() só execute quando o script for chamado diretamente
if __name__ == "__main__":
    main()
