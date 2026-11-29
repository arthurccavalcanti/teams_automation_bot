from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.context import CryptContext

from teams_automation_bot.config import get_settings
from models.user import UserOut
from persistence.sqlite import SQLiteConversationStore, get_conversation_store

ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30


pwd_context = CryptContext(
    schemes=["bcrypt"],
    deprecated="auto",
)
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/token")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)


def create_access_token(data: dict) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, get_settings().jwt_secret, algorithm=ALGORITHM)


def get_current_user(token: str = Depends(oauth2_scheme),
                     store: SQLiteConversationStore = Depends(get_conversation_store)) -> UserOut:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Erro ao validar credenciais",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, get_settings().jwt_secret, algorithms=[ALGORITHM])
        username = payload.get("sub")
        if not username:
            raise credentials_exception
    except JWTError as exc:
        raise credentials_exception from exc

    user = store.get_user_by_username(username)
    if user is None:
        raise credentials_exception

    return UserOut(username=user["username"], is_admin=bool(user.get("is_admin")))


def require_admin(current_user: UserOut = Depends(get_current_user)) -> UserOut:
    if not current_user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Usuário não possui privilégios de admin",
        )
    return current_user


def require_admin_or_same_user(email: str,
                               current_user: UserOut = Depends(get_current_user),
                               store: SQLiteConversationStore = Depends(get_conversation_store)) -> UserOut:
    """Permite acesso a admins ou ao próprio usuário dono do email."""
    if current_user.is_admin:
        return current_user
    alvo = email.strip().lower()
    proprio = store.get_user_public(current_user.username) or {}
    if alvo in {current_user.username.lower(), str(proprio.get("email") or "").lower()}:
        return current_user
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Usuário não possui permissão para acessar estes dados",
    )
