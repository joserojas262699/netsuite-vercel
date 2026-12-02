"""Traduce excepciones de red a mensajes claros en español.

Cada módulo atrapa la excepción y llama a describir(); así el programa nunca se
cae ante un timeout, un servidor apagado o una contraseña incorrecta, y la
interfaz muestra qué pasó y cómo arreglarlo.
"""
from __future__ import annotations

import ftplib
import imaplib
import poplib
import smtplib
import socket
import ssl


def describir(exc: BaseException, servicio: str = "") -> str:
    p = f"{servicio}: " if servicio else ""

    # --- Errores de transporte (TCP / DNS / TLS) ---
    if isinstance(exc, (socket.timeout, TimeoutError)):
        return f"{p}el servidor no respondió a tiempo (timeout). Revisa la IP, el puerto y el firewall."
    if isinstance(exc, ConnectionRefusedError):
        return f"{p}el servidor rechazó la conexión (ConnectionRefusedError). ¿Está encendido y escuchando en ese puerto?"
    if isinstance(exc, (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
        return f"{p}la conexión se cortó de forma inesperada."
    if isinstance(exc, socket.gaierror):
        return f"{p}no se encontró el host. Revisa la IP o el nombre del servidor."
    if isinstance(exc, ssl.SSLCertVerificationError):
        return f"{p}el certificado TLS del servidor no es válido ({exc.verify_message})."
    if isinstance(exc, ssl.SSLError):
        return f"{p}falló la negociación TLS/SSL ({exc.reason or exc})."

    # --- FTP ---
    if isinstance(exc, ftplib.error_perm):
        texto = str(exc)
        if texto.startswith("530"):
            return f"{p}usuario o contraseña incorrectos ({texto})."
        if texto.startswith("550"):
            return f"{p}el archivo o la carpeta no existe, o no tienes permiso ({texto})."
        if texto.startswith("553"):
            return f"{p}nombre de archivo no permitido por el servidor ({texto})."
        return f"{p}el servidor rechazó el comando ({texto})."
    if isinstance(exc, ftplib.error_temp):
        return f"{p}error temporal del servidor, intenta de nuevo ({exc})."
    if isinstance(exc, ftplib.error_reply):
        return f"{p}respuesta inesperada del servidor ({exc})."

    # --- SMTP ---
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return (f"{p}usuario o contraseña de correo incorrectos (código {exc.smtp_code}). "
                "En Gmail se necesita una contraseña de aplicación.")
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        detalles = ", ".join(f"{dest} ({codigo})" for dest, (codigo, _) in exc.recipients.items())
        return f"{p}el servidor rechazó el destinatario: {detalles}."
    if isinstance(exc, smtplib.SMTPSenderRefused):
        return f"{p}el servidor rechazó el remitente (código {exc.smtp_code})."
    if isinstance(exc, smtplib.SMTPNotSupportedError):
        return f"{p}el servidor no admite esa operación ({exc})."
    if isinstance(exc, smtplib.SMTPServerDisconnected):
        return f"{p}el servidor cerró la conexión antes de terminar."
    if isinstance(exc, smtplib.SMTPResponseException):
        mensaje = exc.smtp_error.decode(errors="replace") if isinstance(exc.smtp_error, bytes) else exc.smtp_error
        return f"{p}el servidor respondió {exc.smtp_code}: {mensaje}"
    if isinstance(exc, smtplib.SMTPException):
        return f"{p}{exc}"

    # --- POP3 / IMAP ---
    if isinstance(exc, poplib.error_proto):
        texto = exc.args[0].decode(errors="replace") if exc.args and isinstance(exc.args[0], bytes) else str(exc)
        if "[AUTH]" in texto.upper() or "authentication failed" in texto.lower():
            return f"{p}usuario o contraseña de correo incorrectos ({texto})."
        return f"{p}el servidor respondió con error: {texto}"
    if isinstance(exc, imaplib.IMAP4.error):
        texto = exc.args[0].decode(errors="replace") if exc.args and isinstance(exc.args[0], bytes) else str(exc)
        if "AUTHENTICATIONFAILED" in texto.upper() or "invalid credentials" in texto.lower():
            return f"{p}usuario o contraseña de correo incorrectos."
        return f"{p}el servidor respondió con error: {texto}"

    # --- Validaciones propias y errores genéricos de sistema ---
    if isinstance(exc, ValueError):
        return f"{p}{exc}"
    if isinstance(exc, OSError):
        return f"{p}error de red ({exc.strerror or exc})."
    return f"{p}error inesperado ({exc.__class__.__name__}: {exc})."


def respuesta_error(exc: BaseException, servicio: str, registro=None, status: int = 502) -> dict:
    """Arma la respuesta JSON estándar para un error de red."""
    if isinstance(exc, ValueError):
        status = 400
    datos = {
        "ok": False,
        "status": status,
        "error": describir(exc, servicio),
        "excepcion": exc.__class__.__name__,
    }
    if registro is not None:
        registro.nota(f"Excepción {exc.__class__.__name__}: {exc}")
        datos["registro"] = registro.como_dict()
    return datos
