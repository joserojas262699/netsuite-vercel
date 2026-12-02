"""Cuentas de la interfaz web: registro e inicio de sesión.

Las contraseñas nunca se guardan en texto: se guarda su hash (werkzeug usa
scrypt/pbkdf2 con sal). La cuenta de APP_USER / APP_PASSWORD del .env siempre
existe como administradora. Las demás se guardan en data/usuarios.json
(en Vercel, en /tmp, que se borra cuando la función se recicla).
"""
from __future__ import annotations

import hmac
import json
import threading
from pathlib import Path

from werkzeug.security import check_password_hash, generate_password_hash

import config
from modulos.protocolo_chat import validar_usuario

MIN_PASSWORD = 6
_bloqueo = threading.Lock()


def _archivo() -> Path:
    base = Path("/tmp/netsuite") if config.EN_VERCEL else config.RAIZ / "data"
    base.mkdir(parents=True, exist_ok=True)
    return base / "usuarios.json"


def _cargar() -> dict:
    try:
        datos = json.loads(_archivo().read_text(encoding="utf-8"))
        return datos if isinstance(datos, dict) else {}
    except (OSError, ValueError):
        return {}


def _guardar(datos: dict) -> None:
    archivo = _archivo()
    temporal = archivo.with_suffix(".tmp")
    temporal.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    temporal.replace(archivo)  # reemplazo atómico: nunca queda un archivo a medias


def _es_admin(usuario: str, password: str | None = None) -> bool:
    mismo_nombre = hmac.compare_digest(usuario.lower().encode(), config.APP["usuario"].lower().encode())
    if password is None:
        return mismo_nombre
    return mismo_nombre and hmac.compare_digest(password.encode(), config.APP["password"].encode())


def verificar(usuario: str, password: str) -> str | None:
    """Devuelve el nombre de la cuenta si las credenciales son correctas."""
    usuario = (usuario or "").strip()
    if not usuario or not password:
        return None
    if _es_admin(usuario, password):
        return config.APP["usuario"]
    cuenta = _cargar().get(usuario.lower())
    if cuenta and check_password_hash(cuenta["hash"], password):
        return cuenta["nombre"]
    return None


def registrar(usuario: str, password: str) -> str:
    """Crea la cuenta y devuelve su nombre. Lanza ValueError si no es válida."""
    nombre = validar_usuario(usuario)
    if len(nombre) < 3:
        raise ValueError("El usuario debe tener al menos 3 caracteres.")
    if len(password or "") < MIN_PASSWORD:
        raise ValueError(f"La contraseña debe tener al menos {MIN_PASSWORD} caracteres.")
    with _bloqueo:
        cuentas = _cargar()
        if _es_admin(nombre) or nombre.lower() in cuentas:
            raise ValueError("Ese usuario ya está registrado.")
        cuentas[nombre.lower()] = {"nombre": nombre, "hash": generate_password_hash(password)}
        _guardar(cuentas)
    return nombre
