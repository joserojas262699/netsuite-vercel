"""Configuración central de NetSuite.

Todo (IPs, puertos, credenciales) se lee de variables de entorno. En local se
cargan desde el archivo .env (copia .env.example a .env y edítalo); en Vercel
se definen en Settings → Environment Variables. Así nunca hay que tocar el
código para cambiar de equipo o de red.
"""
from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).with_name(".env"))
except ImportError:  # python-dotenv es opcional: sin él solo se usan las variables del sistema
    pass


def _texto(nombre: str, defecto: str = "") -> str:
    return os.environ.get(nombre, defecto).strip()


def _entero(nombre: str, defecto: int) -> int:
    try:
        return int(os.environ.get(nombre, defecto))
    except (TypeError, ValueError):
        return defecto


def _booleano(nombre: str, defecto: bool) -> bool:
    valor = os.environ.get(nombre)
    if valor is None or not valor.strip():
        return defecto
    return valor.strip().lower() in {"1", "true", "si", "sí", "yes", "on"}


# En Vercel no hay servidores del laboratorio: la app arranca los suyos dentro del mismo
# proceso (modulos/integrados.py) y no puede hacer broadcast a una red local.
EN_VERCEL = bool(os.environ.get("VERCEL") or os.environ.get("AWS_LAMBDA_FUNCTION_NAME"))
RAIZ = Path(__file__).resolve().parent

# Zona horaria para las horas que muestra la app. En Vercel el servidor está en UTC,
# así que ahí se usa la hora de Sonora salvo que APP_TZ diga otra cosa.
_nombre_zona = os.environ.get("APP_TZ", "").strip() or ("America/Hermosillo" if EN_VERCEL else "")
try:
    from zoneinfo import ZoneInfo

    ZONA = ZoneInfo(_nombre_zona) if _nombre_zona else None
except Exception:  # noqa: BLE001 - sin base de zonas (p. ej. Windows sin tzdata) se usa la hora local
    ZONA = None


def ahora() -> datetime:
    return datetime.now(ZONA) if ZONA else datetime.now()

APP = {
    "usuario": _texto("APP_USER", "admin"),
    "password": _texto("APP_PASSWORD", "1234"),
    "secret_key": _texto("SECRET_KEY", "cambia-esta-clave-en-produccion"),
    # Vercel limita el cuerpo de una petición a 4.5 MB
    "max_subida_mb": _entero("MAX_UPLOAD_MB", 4 if EN_VERCEL else 25),
    "host": _texto("APP_HOST", "0.0.0.0"),
    "puerto": _entero("APP_PORT", 5000),
}

# Si un servidor no tiene IP configurada, la app arranca uno integrado en 127.0.0.1.
# SERVIDORES_INTEGRADOS=0 lo desactiva y ese módulo queda en modo demo (simulado en memoria).
INTEGRADOS = _booleano("SERVIDORES_INTEGRADOS", True)

TCP = {
    # Equipo donde corre servidor_tcp.py. Vacío = servidor integrado en esta misma app.
    "host": _texto("TCP_HOST"),
    "puerto": _entero("TCP_PORT", 5050),
    # Interfaz donde escucha servidor_tcp.py (0.0.0.0 = todas las tarjetas de red)
    "escucha": _texto("TCP_BIND", "0.0.0.0"),
    "timeout": _entero("TCP_TIMEOUT", 5),
}

UDP = {
    # Servidor UDP de presencia y descubrimiento (servidor_udp.py). Por defecto, el mismo equipo del chat.
    "host": _texto("UDP_HOST") or TCP["host"],
    "puerto": _entero("UDP_PORT", 5051),
    "escucha": _texto("UDP_BIND", TCP["escucha"]),
}

FTP = {
    "host": _texto("FTP_HOST"),
    "puerto": _entero("FTP_PORT", 21),
    "usuario": _texto("FTP_USER"),
    "password": _texto("FTP_PASS"),
    "pasivo": _booleano("FTP_PASSIVE", True),
    "timeout": _entero("FTP_TIMEOUT", 10),
    # Solo para servidor_ftp.py
    "escucha": _texto("FTP_BIND", "0.0.0.0"),
    "carpeta_servidor": _texto("FTP_ROOT", str(RAIZ / "ftp_raiz")),
    "puertos_pasivos": _texto("FTP_PASSIVE_PORTS", "60000-60010"),
}


def _seguridad_smtp() -> str:
    valor = _texto("SMTP_SECURITY").lower()
    if valor in {"ssl", "starttls", "ninguna"}:
        return valor
    return "ssl" if _entero("SMTP_PORT", 587) == 465 else "starttls"


CORREO = {
    "usuario": _texto("EMAIL_USER"),
    "password": _texto("EMAIL_APP_PASSWORD"),
    "smtp_host": _texto("SMTP_SERVER", "smtp.gmail.com"),
    "smtp_puerto": _entero("SMTP_PORT", 587),
    "smtp_seguridad": _seguridad_smtp(),
    "imap_host": _texto("IMAP_SERVER", "imap.gmail.com"),
    "imap_ssl": _booleano("IMAP_SSL", True),
    "imap_puerto": _entero("IMAP_PORT", 993 if _booleano("IMAP_SSL", True) else 143),
    "pop3_host": _texto("POP3_SERVER", "pop.gmail.com"),
    "pop3_ssl": _booleano("POP3_SSL", True),
    "pop3_puerto": _entero("POP3_PORT", 995 if _booleano("POP3_SSL", True) else 110),
    # A quién llegan los avisos y reportes automáticos (por defecto, a la misma cuenta)
    "notificar_a": _texto("NOTIFY_TO") or _texto("EMAIL_USER"),
    # Solo desactívalo con servidores de laboratorio que usan certificados autofirmados
    "verificar_tls": _booleano("MAIL_VERIFY_TLS", True),
    "timeout": _entero("MAIL_TIMEOUT", 15),
}

HTTP = {
    "timeout": _entero("HTTP_TIMEOUT", 10),
    "max_respuesta_kb": _entero("HTTP_MAX_KB", 512),
}
