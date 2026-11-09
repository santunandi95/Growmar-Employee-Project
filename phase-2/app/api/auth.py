from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import CurrentUser, authenticate, create_access_token, get_current_user

router = APIRouter(prefix="/auth", tags=["Auth"])


class LoginIn(BaseModel):
    username: str
    password: str


@router.post("/login", summary="Log in and get a bearer token")
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = authenticate(db, body.username, body.password)
    token, expires_in = create_access_token(user)
    return {"access_token": token, "token_type": "bearer", "expires_in": expires_in,
            "employee_id": user.employee_id, "role": user.role}


@router.get("/me", summary="Who am I")
def me(user: CurrentUser = Depends(get_current_user)):
    return {"user_id": user.user_id, "employee_id": user.employee_id, "role": user.role}
