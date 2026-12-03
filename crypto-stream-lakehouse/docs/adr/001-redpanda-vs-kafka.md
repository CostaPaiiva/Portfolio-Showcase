# ADR-001: Redpanda em vez de Apache Kafka tradicional

## Status
Aceita

## Contexto
O pipeline precisa ingerir milhares de trades reais por minuto via WebSocket da Binance e distribuí-los para consumo desacoplado, operando em uma VPS de recursos enxutos junto com PostgreSQL, MinIO e aplicações Python.

## Decisão
Adotar **Redpanda** como broker compatível com a API do Apache Kafka, limitado a `512M` de RAM (`--memory 512M --smp 1`) e teto de container de `700m` no `docker-compose.yml`.

## Consequências
- **Positivas:** escrito em C++, dispensa JVM e Zookeeper/KRaft separado, mantendo 100% de compatibilidade com clientes Kafka padrão (`confluent-kafka`).
- **Trade-offs:** em clusters multi-nó de grande porte corporativo, Kafka gerenciado (MSK/Confluent Cloud) pode oferecer ecossistema mais amplo, porém a arquitetura construída aqui é portável para Kafka sem alterar o código Python.
