# Importa biblioteca para programação assíncrona (async/await)
import asyncio

# Importa biblioteca para manipular dados no formato JSON
import json

# Importa biblioteca para registrar logs estruturados da aplicação
import logging

# Importa biblioteca para acessar variáveis de ambiente do sistema operacional
import os

# Importa biblioteca para capturar sinais do sistema (como Ctrl+C ou SIGTERM)
import signal

# Importa classes para trabalhar com datas, horários e fuso horário UTC
from datetime import UTC, datetime

# Importa cliente WebSocket assíncrono para conectar na API da Binance
import websockets

# Importa o Producer e a exceção base do Kafka (compatível com Redpanda)
from confluent_kafka import KafkaException, Producer

# Configura o formato e nível padrão dos logs (INFO)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
# Cria um logger específico chamado "binance-producer"
logger = logging.getLogger("binance-producer")

# Lê o endereço do servidor Kafka/Redpanda da variável de ambiente (ou usa "redpanda:9092")
KAFKA_BOOTSTRAP = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "redpanda:9092")
# Lê o nome do tópico Kafka de destino (ou usa "binance.trades")
KAFKA_TOPIC = os.getenv("KAFKA_TOPIC_TRADES", "binance.trades")
# Lê a URL do WebSocket da Binance para os pares BTC, ETH e SOL (ou usa o padrão)
BINANCE_WS_URL = os.getenv(
    "BINANCE_WS_URL",
    "wss://stream.binance.com:9443/stream?streams=btcusdt@trade/ethusdt@trade/solusdt@trade",
)

# Variável global de controle para manter o loop principal rodando
running = True


# Função executada quando o sistema envia um sinal de encerramento (SIGINT/SIGTERM)
def handle_shutdown(signum, _frame):
    # Permite alterar a variável global running
    global running
    # Registra no log que o sinal foi recebido e que o encerramento seguro começou
    logger.info("Sinal %s recebido. Encerrando producer com segurança...", signum)
    # Define running como False para interromper os loops com segurança
    running = False


# Função que cria e configura a instância do Producer Kafka
def build_producer() -> Producer:
    return Producer(
        {
            # Endereço dos brokers Kafka/Redpanda
            "bootstrap.servers": KAFKA_BOOTSTRAP,
            # Identificador deste cliente produtor
            "client.id": "binance-ws-producer",
            # Exige confirmação de todas as réplicas antes de considerar a mensagem entregue
            "acks": "all",
            # Garante entrega idempotente (evita duplicatas em caso de retentativa)
            "enable.idempotence": True,
            # Compactação LZ4 para economizar banda e disco mantendo alta velocidade
            "compression.type": "lz4",
            # Aguarda até 50ms para agrupar mensagens em lote antes de enviar
            "linger.ms": 50,
            # Tamanho máximo do lote em bytes (32 KB)
            "batch.size": 32768,
        }
    )


# Função de callback chamada pelo Kafka quando uma mensagem é confirmada ou falha
def delivery_callback(err, msg):
    # Se houver erro na entrega, registra no log
    if err is not None:
        logger.error("Falha ao entregar mensagem: %s", err)


# Função assíncrona principal que consome trades do WebSocket e envia ao Kafka
async def stream_trades():
    # Instancia o producer Kafka
    producer = build_producer()
    # Tempo inicial de espera (em segundos) antes de tentar reconectar em caso de erro
    backoff = 1
    # Contador de mensagens enviadas na sessão
    sent_count = 0

    try:
        # Loop externo: mantém o serviço tentando reconectar enquanto running for True
        while running:
            try:
                # Registra tentativa de conexão ao WebSocket
                logger.info("Conectando ao WebSocket: %s", BINANCE_WS_URL)
                # Abre conexão WebSocket com ping automático a cada 20s para manter viva
                async with websockets.connect(
                    BINANCE_WS_URL, ping_interval=20, ping_timeout=20
                ) as ws:
                    # Registra sucesso na conexão
                    logger.info("Conectado com sucesso! Transmitindo trades para '%s'...", KAFKA_TOPIC)
                    # Reseta o tempo de backoff após conexão bem-sucedida
                    backoff = 1

                    # Loop interno: recebe e processa cada mensagem enquanto running for True
                    while running:
                        # Aguarda próxima mensagem do WebSocket com timeout de 30 segundos
                        raw_msg = await asyncio.wait_for(ws.recv(), timeout=30)
                        # Converte a string JSON recebida em dicionário Python
                        envelope = json.loads(raw_msg)
                        # Extrai o campo "data" (onde ficam os dados do trade) ou usa o próprio envelope
                        trade = envelope.get("data", envelope)

                        # Obtém o símbolo da criptomoeda (ex: BTCUSDT)
                        symbol = str(trade.get("s", "UNKNOWN"))
                        # Adiciona o timestamp UTC exato em que o dado foi ingerido pelo producer
                        trade["ingested_at_utc"] = datetime.now(UTC).isoformat()

                        # Envia a mensagem de forma assíncrona para o tópico Kafka usando o símbolo como chave
                        producer.produce(
                            topic=KAFKA_TOPIC,
                            key=symbol.encode("utf-8"),
                            value=json.dumps(trade).encode("utf-8"),
                            callback=delivery_callback,
                        )
                        # Processa callbacks de entrega pendentes sem bloquear
                        producer.poll(0)

                        # Incrementa o contador de trades enviados
                        sent_count += 1
                        # A cada 100 trades enviados, registra um resumo no log
                        if sent_count % 100 == 0:
                            logger.info(
                                "Total enviado: %d trades | Último: %s @ %s",
                                sent_count,
                                symbol,
                                trade.get("p"),
                            )

            # Trata timeout caso o WebSocket fique 30s sem enviar nada
            except TimeoutError:
                logger.warning("Timeout aguardando mensagem. Reconectando...")
            # Trata erros esperados de conexão WebSocket, rede, JSON ou Kafka
            except (
                websockets.WebSocketException,
                OSError,
                json.JSONDecodeError,
                KafkaException,
                ValueError,
                TypeError,
            ) as exc:
                logger.warning("Conexão interrompida (%s). Tentando em %ds...", exc, backoff)
                # Aguarda o tempo de backoff antes de tentar novamente
                await asyncio.sleep(backoff)
                # Dobra o tempo de espera (backoff exponencial) até o limite de 30 segundos
                backoff = min(backoff * 2, 30)
    finally:
        # Garante que todas as mensagens em buffer sejam enviadas antes de fechar (timeout 10s)
        logger.info("Descarregando mensagens pendentes (flush)...")
        producer.flush(10)
        # Registra o encerramento e o total de trades enviados na sessão
        logger.info("Producer encerrado. Total enviado na sessão: %d", sent_count)


# Ponto de entrada quando o script é executado diretamente
if __name__ == "__main__":
    # Registra o handler para encerramento gracioso com Ctrl+C (SIGINT)
    signal.signal(signal.SIGINT, handle_shutdown)
    # Registra o handler para encerramento gracioso vindo do Docker/SO (SIGTERM)
    signal.signal(signal.SIGTERM, handle_shutdown)
    # Inicia o loop assíncrono principal
    asyncio.run(stream_trades())
