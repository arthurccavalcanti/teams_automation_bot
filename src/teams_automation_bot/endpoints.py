from __future__ import annotations

from typing import Any
import logging

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.responses import JSONResponse
from fastapi.security import OAuth2PasswordRequestForm

import jwt
from botbuilder.schema import Activity

from teams_automation_bot.config import get_settings
from teams_automation_bot.bot_adapter import get_bot_adapter
from teams_automation_bot.teams_bot import TeamsBot
from teams_automation_bot.conversation_manager import ConversationManager
from teams_automation_bot.auth import (
    get_password_hash,
    verify_password,
    create_access_token,
    require_admin,
    require_admin_or_same_user,
)

from parsers.jira_parser import validate_jira_webook_payload
from documentation_pipeline.pipeline import DocumentationPipeline, serialize_run
from persistence.redis_store import get_run_store
from persistence.sqlite import conversation_store, get_conversation_store, SQLiteConversationStore
from models.user import UserCreate, UserOut, UserPublic, UserUpdate, PasswordReset, Token


router = APIRouter()

logger = logging.getLogger(__name__)


conversation_store = get_conversation_store()

@router.api_route("/api/messages", methods=["POST", "HEAD"])
async def messages_endpoint(request: Request) -> JSONResponse:
    if request.method == "HEAD":
        return JSONResponse(status_code=200, content={})

    if "application/json" not in request.headers.get("Content-Type", ""):
        raise HTTPException(status_code=415, detail="Content-Type deve ser application/json")

    adapter = get_bot_adapter()
    bot = TeamsBot(settings=get_settings(), adapter=adapter)

    body = await request.json()
    activity = Activity().deserialize(body)
    auth_header = request.headers.get("Authorization", "")

    try:
        await adapter.process_activity(activity, auth_header, bot.on_turn)
        return JSONResponse(status_code=201, content={"message": "Mensagem do bot do Teams recebida"})
    except (PermissionError, jwt.PyJWTError) as exc:
        # Token do Bot Framework ausente/inválido: rejeita sem expor detalhes internos.
        logger.warning("Requisição /api/messages não autorizada: %s", exc)
        raise HTTPException(status_code=401, detail="Não autorizado") from exc
    except Exception as exc:
        logger.exception("Falha ao processar atividade do Bot Framework")
        raise HTTPException(status_code=500, detail=str(exc)) from exc

# TODO: Tratar mensagens de erro, status 500
@router.post("/webhooks/jira")
async def jira_webhook(request: Request,
                       x_webhook_secret: str | None = Header(default=None)) -> Any:

    webhook_secret = get_settings().webhook_shared_secret
    if webhook_secret is None or x_webhook_secret != webhook_secret:
        raise HTTPException(status_code=401, detail="Webhook secret inválido")

    payload = await request.json()
    logger.info("Payload: %s", payload)

    jira_ticket = validate_jira_webook_payload(payload)

    if not jira_ticket.pull_requests:
        logger.info("Nenhum PR mergeado encontrado. Pulando execução.")
        return {"run": None}

    email = jira_ticket.assignee_email or jira_ticket.reporter_email
    if not conversation_store.is_cadastrado_pipeline(email=email):
        logger.info("Usuário %s não cadastrado ou não cadastrado para notificações. Pulando execução", email)
        return {"run": None}

    pipeline = DocumentationPipeline()
    try:
        run = pipeline.create_run(jira_ticket)
    finally:
        pipeline.close()

    conversation_manager = ConversationManager()
    await conversation_manager.start_conversation(run)

    return JSONResponse(status_code=200, content={"message": "Execução de automação iniciada"})


@router.get("/automation_runs")
async def list_runs(_admin: UserOut = Depends(require_admin)) -> dict[str, Any]:
    return {"runs": [serialize_run(r) for r in get_run_store().list_runs()]}


@router.get("/automation_runs/{run_id}")
async def get_run(run_id: str, _admin: UserOut = Depends(require_admin)) -> dict[str, Any]:
    run = get_run_store().get(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Execução não encontrada")
    return {"run": serialize_run(run)}


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


# ========== USER ENDPOINTS ============

@router.post("/admin/set_admin")
async def set_admin(email: str, is_admin: bool,
                    _admin: UserOut = Depends(require_admin)) -> dict[str, str]:
    try:
        conversation_store.set_admin(email, is_admin)
    except ValueError as exc:
        msg = str(exc)
        status_code = 400 if "administrador" in msg.lower() else 404
        raise HTTPException(status_code=status_code, detail=msg) from exc
    return {"message": f"Admin atualizado para {email}"}


@router.get("/users", response_model=list[UserPublic])
def list_users(
    _admin: UserOut = Depends(require_admin),
    store: SQLiteConversationStore = Depends(get_conversation_store),
) -> list[UserPublic]:
    return [UserPublic(**row) for row in store.list_users()]


@router.get("/users/{username}", response_model=UserPublic)
def get_user(
    username: str,
    _admin: UserOut = Depends(require_admin),
    store: SQLiteConversationStore = Depends(get_conversation_store),
) -> UserPublic:
    user = store.get_user_public(username)
    if not user:
        raise HTTPException(status_code=404, detail="Usuário não encontrado")
    return UserPublic(**user)


@router.patch("/users/{username}", response_model=UserPublic)
def update_user(
    username: str,
    body: UserUpdate,
    _admin: UserOut = Depends(require_admin),
    store: SQLiteConversationStore = Depends(get_conversation_store),
) -> UserPublic:
    try:
        store.update_user(
            username,
            new_username=body.username,
            is_admin=body.is_admin,
        )
    except ValueError as exc:
        msg = str(exc)
        status_code = 400 if "administrador" in msg.lower() else 404
        raise HTTPException(status_code=status_code, detail=msg) from exc
    key = (body.username or username).lower()
    user = store.get_user_public(key)
    if not user:
        raise HTTPException(status_code=404, detail="Usuário não encontrado")
    return UserPublic(**user)


@router.post("/users/{username}/reset-password")
def reset_user_password(
    username: str,
    body: PasswordReset,
    _admin: UserOut = Depends(require_admin),
    store: SQLiteConversationStore = Depends(get_conversation_store),
) -> dict[str, str]:
    try:
        store.reset_password(username, get_password_hash(body.password))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"message": f"Senha atualizada para {username.lower()}"}


@router.delete("/users/{username}")
def delete_user(
    username: str,
    _admin: UserOut = Depends(require_admin),
    store: SQLiteConversationStore = Depends(get_conversation_store),
) -> dict[str, str]:
    try:
        store.delete_user(username)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"message": f"Usuário {username.lower()} removido"}


@router.post("/register", response_model=UserOut)
def register(user: UserCreate,
             _admin: UserOut = Depends(require_admin),
             store: SQLiteConversationStore = Depends(get_conversation_store)):
    existing = store.get_user_by_username(user.username)
    if existing:
        raise HTTPException(status_code=400, detail="Usuário já cadastrado")

    hashed = get_password_hash(user.password)
    store.create_user(username=user.username, hashed_password=hashed, is_admin=0)

    return UserOut(username=user.username.lower(), is_admin=0)


@router.post("/token", response_model=Token)
def login(form_data: OAuth2PasswordRequestForm = Depends(),
          store: SQLiteConversationStore = Depends(get_conversation_store)):

    user = store.get_user_by_username(form_data.username)
    if not user or not verify_password(form_data.password, user["hashed_password"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuário ou senha inválidos",
            headers={"WWW-Authenticate": "Bearer"},
        )

    access_token = create_access_token(data={"sub": user["username"]})
    return {"access_token": access_token, "token_type": "bearer"}


@router.get("/users/{email}/usage/{billing_month}")
def get_usage(email: str, billing_month: str,
              _user: UserOut = Depends(require_admin_or_same_user)):
    # formato esperado: YYYY-MM (ex. '2023-10')
    usage = conversation_store.get_monthly_token_usage(email, billing_month)
    return {
        "email": email,
        "billing_month": billing_month,
        "usage": usage
    }
