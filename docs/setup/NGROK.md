# ngrok (apenas para testes)

O ngrok publica o app local para que o Jira Automation e o endpoint de mensagens do Azure Bot consigam alcançá-lo.

## 1. Criar uma conta e copiar o authtoken

1. Cadastre-se em [https://dashboard.ngrok.com/signup](https://dashboard.ngrok.com/signup).
2. Abra [https://dashboard.ngrok.com/get-started/your-authtoken](https://dashboard.ngrok.com/get-started/your-authtoken).
3. Copie o authtoken para o `.env`:

```text
NGROK_AUTHTOKEN=seu-authtoken
```

## 2. Usar o agente do ngrok

Instale o agente em [https://ngrok.com/download](https://ngrok.com/download) e execute:

```bash
ngrok config add-authtoken <SEU_AUTH_TOKEN>
ngrok http 8083
```

A aplicação já deve estar escutando na porta **8083**.
A URL de encaminhamento é exibida no terminal e no inspetor na porta 4040.
