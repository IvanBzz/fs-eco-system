"""Роутер аутентификации: вход, регистрация и выход из системы."""

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.config import SESSION_COOKIE_NAME
from app.database import get_db
from app.models import User
from app.security import (
    create_session_token,
    get_optional_user,
    hash_password,
    verify_password,
)
from app.services.audit import log_action

router = APIRouter(tags=["auth"])


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, db: Session = Depends(get_db)):
    user = get_optional_user(request, db)
    if user:
        return RedirectResponse(url="/", status_code=303)
    return request.app.state.templates.TemplateResponse(
        request, "login.html", {"error": None, "user": None}
    )


@router.post("/login")
def login_submit(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    clean_name = username.strip()
    user = db.query(User).filter(User.username == clean_name).first()
    if not user or not verify_password(password, user.password_hash):
        return request.app.state.templates.TemplateResponse(
            request,
            "login.html",
            {"error": "Неверное имя пользователя или пароль.", "user": None},
            status_code=400,
        )
    token = create_session_token(user.id)
    log_action(db, user.id, "login", "user", user.id, f"Вход пользователя {user.username}")
    response = RedirectResponse(url="/", status_code=303)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
    )
    return response


@router.get("/register", response_class=HTMLResponse)
def register_page(request: Request, db: Session = Depends(get_db)):
    user = get_optional_user(request, db)
    if user:
        return RedirectResponse(url="/", status_code=303)
    return request.app.state.templates.TemplateResponse(
        request, "register.html", {"error": None, "user": None}
    )


@router.post("/register")
def register_submit(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    password_confirm: str = Form(...),
    db: Session = Depends(get_db),
):
    clean_name = username.strip()
    if len(clean_name) < 3 or len(clean_name) > 64:
        return request.app.state.templates.TemplateResponse(
            request,
            "register.html",
            {"error": "Имя пользователя должно быть от 3 до 64 символов.", "user": None},
            status_code=400,
        )
    if len(password) < 6:
        return request.app.state.templates.TemplateResponse(
            request,
            "register.html",
            {"error": "Пароль должен содержать не менее 6 символов.", "user": None},
            status_code=400,
        )
    if password != password_confirm:
        return request.app.state.templates.TemplateResponse(
            request,
            "register.html",
            {"error": "Пароли не совпадают.", "user": None},
            status_code=400,
        )
    exists = db.query(User).filter(User.username == clean_name).first()
    if exists:
        return request.app.state.templates.TemplateResponse(
            request,
            "register.html",
            {"error": "Пользователь с таким именем уже существует.", "user": None},
            status_code=400,
        )
    new_user = User(
        username=clean_name,
        password_hash=hash_password(password),
        role="auditor",
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    log_action(db, new_user.id, "register", "user", new_user.id, f"Регистрация {new_user.username} (auditor)")
    token = create_session_token(new_user.id)
    response = RedirectResponse(url="/", status_code=303)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
    )
    return response


@router.post("/logout")
def logout(request: Request, db: Session = Depends(get_db)):
    user = get_optional_user(request, db)
    if user:
        log_action(db, user.id, "logout", "user", user.id, f"Выход пользователя {user.username}")
    response = RedirectResponse(url="/login", status_code=303)
    response.delete_cookie(SESSION_COOKIE_NAME)
    return response
