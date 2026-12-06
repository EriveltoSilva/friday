# Instalar o BAIO num servidor do banco

O kit põe a correr a base de dados, a API (com o worker) e a aplicação web. Opcionalmente, põe também o modelo do
banco numa GPU NVIDIA, com vLLM ou Ollama. Todas as imagens estão fixadas por digest.

## O que é preciso

- Linux (ou Windows Server) com Docker e `docker compose` v2.
- Para o modelo do banco: uma GPU NVIDIA com o [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/).
  Um modelo de 8B precisa de uns 16 GB de memória na GPU; um de 32B, de 2 GPUs de 48 GB ou equivalente.
- Um proxy reverso com o certificado do banco à frente da porta 3000. A web só ouve em `127.0.0.1`.

## Passos

```bash
git clone <repositório> /opt/baio && cd /opt/baio
cp deploy/.env.example deploy/.env && chmod 600 deploy/.env    # preencher
docker compose -f deploy/docker-compose.yml up -d --build
```

No primeiro arranque, a API aplica as migrações e cria o administrador (`BAIO_ADMIN_*`). Para ver se está pronta:

```bash
docker compose -f deploy/docker-compose.yml exec backend /app/.venv/bin/python -m src.health
```

O comando responde em JSON e sai com erro se alguma verificação falhar.

## O modelo do banco (opcional)

Primeiro descarrega-se o modelo, uma vez, para o volume:

```bash
deploy/scripts/download-model.sh vllm Qwen/Qwen3-8B       # vLLM, do Hugging Face
deploy/scripts/download-model.sh ollama qwen3:8b          # ou Ollama
```

Depois, em `deploy/.env`:

- `BAIO_LOCAL_LLM_URL=http://vllm:8000/v1` (ou `http://ollama:11434/v1`);
- com vLLM, `BAIO_VLLM_MODEL`, que é a pasta descarregada.

Arranca-se com o perfil:

```bash
docker compose -f deploy/docker-compose.yml --profile vllm up -d --build
```

Os modelos aparecem aos utilizadores como `local:<nome>`, ao lado dos da nuvem. Sem chaves da nuvem, use-se
`BAIO_CHAT_PROVIDER` e `BAIO_ROUTE_*` para que o modelo do banco seja o de sempre. O custo destes modelos é 0 no
separador **Uso** da administração.

## Arrancar com o servidor

**Linux (systemd):** o repositório tem de estar em `/opt/baio`.

```bash
sudo cp deploy/systemd/baio.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now baio
```

Para o modelo do banco, `Environment=BAIO_PROFILES=vllm` no ficheiro do serviço.

**Windows:** num PowerShell de administrador. O comando regista uma tarefa que corre como SYSTEM no arranque, sem
ninguém ligado, e que se repete se falhar.

```powershell
powershell -ExecutionPolicy Bypass -File deploy\windows\baio-service.ps1 install -Root C:\baio -Llm vllm
powershell -ExecutionPolicy Bypass -File deploy\windows\baio-service.ps1 status
```

## Atualizar

```bash
git pull && docker compose -f deploy/docker-compose.yml up -d --build
```

As imagens base só mudam quando se mudam os digests. `deploy/scripts/pin-images.sh` mostra os digests atuais. Lê-se
o que mudou nessas versões antes de os copiar para `docker-compose.yml` e para os Dockerfiles.

## Dados

Ficam nos volumes do Docker:

- `baio-db`: a base de dados (faz-se cópia com `pg_dump`);
- `baio-data`: os ficheiros dos utilizadores e o estado;
- `baio-models` e `baio-ollama`: os modelos.

`docker compose down` não apaga os volumes.
