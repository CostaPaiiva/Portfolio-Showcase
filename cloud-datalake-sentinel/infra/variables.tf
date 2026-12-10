# Declara a variável para o nome do banco PostgreSQL
variable "postgres_db" {
  # Descrição da finalidade da variável
  description = "Nome do banco PostgreSQL do projeto"
  # Tipo esperado (texto)
  type        = string
  # Valor padrão caso não seja informado
  default     = "sentinel_db"
}

# Declara a variável para o usuário do banco PostgreSQL
variable "postgres_user" {
  # Descrição da finalidade da variável
  description = "Usuario do banco PostgreSQL"
  # Tipo esperado (texto)
  type        = string
  # Valor padrão caso não seja informado
  default     = "sentinel_admin"
}

# Declara a variável para a senha do banco PostgreSQL
variable "postgres_password" {
  # Descrição da finalidade da variável
  description = "Senha do PostgreSQL injetada via variavel de ambiente na VPS"
  # Tipo esperado (texto)
  type        = string
  # Marca como sensível para ocultar o valor nos logs do Terraform
  sensitive   = true
}
