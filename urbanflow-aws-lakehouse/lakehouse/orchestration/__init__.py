# Reexporta os objetos principais do módulo wap_assets para facilitar a importação do pacote
from lakehouse.orchestration.wap_assets import defs, wap_assets, wap_pipeline_job

# Define explicitamente a API pública exposta ao fazer "from lakehouse.orchestration import *"
__all__ = ["defs", "wap_assets", "wap_pipeline_job"]
