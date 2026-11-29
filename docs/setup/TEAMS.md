# Teams

Testes exigem uma conta na Azure, um app no Entra ID, um Azure Bot, um pacote `.zip` e o canal do Teams.

O endpoint do bot é `POST /api/messages` na porta **8083**.

```text
MICROSOFT_APP_ID=
MICROSOFT_APP_PASSWORD=
MICROSOFT_APP_TENANT_ID=
```

`MICROSOFT_APP_TENANT_ID` é o diretório do Entra que **detém o app registration**:
- Copie-o de **Microsoft Entra ID** → **Overview** → **Tenant ID** no mesmo diretório em que você criou o app.
- Se a conta Azure do bot e a organização do Teams estiverem em diretórios diferentes, esses dois GUIDs não serão iguais.

---

## Testes locais

1. Inicie a aplicação na porta 8083 (`uvicorn teams_automation_bot.app:app --host 0.0.0.0 --port 8083 --reload`).
2. Mantenha `MICROSOFT_APP_ID` e `MICROSOFT_APP_PASSWORD` vazios para que o adaptador do Bot Framework não exija credenciais do Azure.
3. Instale e inicie o playground:

```bash
npm install -g @microsoft/m365agentsplayground
agentsplayground -e http://localhost:8083/api/messages -c msteams
```

Execute o playground na raiz do repositório para que ele carregue `.m365agentsplayground.yml`.
- Esse arquivo define o tenant mock, o ID do bot e os usuários (incluindo o email do usuário atual).
  - Edite-o quando precisar de um usuário de teste diferente.
  - O email configurado lá deve corresponder ao assignee do Jira se você quiser que o webhook encontre um usuário cadastrado.

4. No playground, abra o chat pessoal e envie `1` para se cadastrar nas notificações do pipeline ([USERS.md](USERS.md)).

---
## Azure

### Conta Azure

1. Abra [https://portal.azure.com](https://portal.azure.com) e entre com a conta Microsoft que será dona do bot.
- Você precisa de uma assinatura ativa para criar o recurso do bot.

### Entra ID app

1. Na caixa de busca do portal, abra **Microsoft Entra ID** → **App registrations** → **New registration**.
2. Dê um nome ao app.
3. Supported account types:
   - **Accounts in this organizational directory only** (single tenant) quando o app do Entra, o Azure Bot e os usuários do Teams estiverem no mesmo diretório.
   - **Accounts in any organizational directory** (multi-tenant) enquanto o bot estiver registrado em uma conta Azure diferente da organização do Teams.
4. Clique em **Register**. Copie o **Application (client) ID**. Esse GUID é `MICROSOFT_APP_ID`.
5. **Certificates & secrets** → **New client secret**. Adicione uma descrição e validade e crie-o.
6. Copie o **Value** do segredo. Esse valor é `MICROSOFT_APP_PASSWORD`. O Secret ID não é a senha.

O manifesto do zip usa `MICROSOFT_APP_ID` como ID do app no Teams e como `botId`, portanto empacote o zip somente após definir o app id.

---
### Azure Bot resource

1. Na busca do portal, abra **Azure Bot** → **Create**.
2. Defina um **Bot handle** globalmente único, sua assinatura e um resource group.
3. Data residency: **Global**, a menos que precise fixar uma região.
4. Em Microsoft App ID, escolha **Use existing app registration** e cole o Application ID do Entra da seção anterior. Não crie um segundo app registration aqui.
   - Tenant ID para o `.env`: **Entra ID** → **Overview** no diretório dono deste app registration (não o tenant do Teams, a menos que sejam o mesmo).
   - App type: **Single Tenant** quando tudo estiver no mesmo diretório; **Multi Tenant** quando os usuários do Teams estiverem em outro diretório.
5. **Review + create**, depois **Create**. Abra o recurso quando a implantação terminar.

---
## Empacotar o app do Teams

```bash
python deploy/scripts/build_teams_app.py
```

Isso gera `dist/teams-app.zip` (`manifest.json` e os dois ícones). O ID do manifesto e `bots[].botId` são ambos `MICROSOFT_APP_ID`. O script falha se o app id ou algum dos ícones estiver ausente.

---
## Habilitar o bot e carregar o zip

### No Azure

1. Abra o recurso **Azure Bot** → **Settings** → **Configuration**.
2. **Messaging endpoint:**
   - Testes: `https://<ngrok-host>/api/messages` ([NGROK.md](NGROK.md))
   - Produção: `https://<production-host>/api/messages`
3. Clique em **Apply** / **Save**. O Microsoft App ID nesta página deve ser o mesmo GUID de `MICROSOFT_APP_ID`.
4. **Settings** → **Channels** → **Microsoft Teams** → aplique / habilite o canal. É isso que ativa o bot para o Teams.

O processo da aplicação deve estar em execução e acessível nesse endpoint antes que o Teams envie mensagens.

> Para mapear o Azure para a URL do bot: `https://portal.azure.com/#youraccount.onmicrosoft.com/resource/subscriptions/.../resourceGroups/bot-teams-grupo/providers/Microsoft.BotService/botServices/my-bot-teams/config`


### No Teams

O sideloading precisa estar permitido para a conta que instalará o zip:

1. [Teams admin center](https://admin.teams.microsoft.com) → **Teams apps** → **Setup policies**.
2. Edite a política para esse usuário (ou crie uma) e ative **Upload custom apps**.
3. Atribua a política ao usuário (pode levar até um dia para entrar em vigor).

Instalar o pacote:

1. Abra o Microsoft Teams → **Apps** → **Manage your apps** → **Upload an app** → **Upload a custom app**.
2. Selecione `dist/teams-app.zip`.
3. Adicione o app e abra um chat com o bot.

Para instalação em toda a organização, um administrador do Teams faz upload do mesmo zip em **Teams apps** → **Manage apps** e o publica no catálogo da organização ou o fixa com uma setup policy.
