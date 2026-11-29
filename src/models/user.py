from pydantic import BaseModel, Field


class UserCreate(BaseModel):
    username: str = Field(min_length=1)
    password: str = Field(min_length=8)


class UserOut(BaseModel):
    username: str
    is_admin: bool = False


class UserPublic(BaseModel):
    email: str
    username: str
    is_admin: bool = False


class UserUpdate(BaseModel):
    username: str | None = Field(default=None, min_length=1)
    is_admin: bool | None = None


class PasswordReset(BaseModel):
    password: str = Field(min_length=8)


class Token(BaseModel):
    access_token: str
    token_type: str
