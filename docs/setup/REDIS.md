# Redis

## Servidor local (processo no host + container Redis)

Redis local não utiliza senha (`REDIS_PASSWORD` vazio).

```bash
docker run -d --name redis-server -p 6379:6379 redis:7-alpine

# checar serviço (deve retonrar PONG)
docker exec redis-server redis-cli ping
```


No `.env`, configure:

```text
USE_IN_MEMORY_RUN_STORE=false
REDIS_HOST=localhost
REDIS_PORT=6379
REDIS_DB=0
# REDIS_PASSWORD=   # opcional, caso o servidor Redis exija autenticação
```

O lock por execução (`run_id`) fica em memória do processo. 
Com múltiplos workers do `uvicorn` ou réplicas usando Redis, utilize um lock distribuído no Redis.
