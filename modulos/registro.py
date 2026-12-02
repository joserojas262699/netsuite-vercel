"""Registro del diálogo de cada protocolo, al estilo "Follow TCP Stream" de Wireshark.

Las clases de abajo heredan de ftplib, smtplib, poplib e imaplib y solo agregan
un paso: anotar cada línea que el cliente envía (C) y cada respuesta del
servidor (S) antes de seguir con el comportamiento normal de la librería. Así
la vista técnica muestra los comandos y códigos reales (USER, STOR, 226, EHLO,
250, +OK...) y se pueden comparar con la captura de Wireshark.

Las contraseñas nunca se guardan: se reemplazan por ********.
"""
from __future__ import annotations

import ftplib
import imaplib
import poplib
import re
import smtplib
import ssl
import time

MAX_LINEAS = 500
MAX_LARGO = 400

# Filtro de visualización de Wireshark según el protocolo de aplicación
_FILTROS = {"FTP": "ftp || ftp-data", "SMTP": "smtp", "IMAP": "imap", "POP3": "pop", "HTTP": "http"}


def _formato_direccion(direccion) -> str:
    ip, puerto = direccion[0], direccion[1]
    return f"[{ip}]:{puerto}" if ":" in ip else f"{ip}:{puerto}"


class Registro:
    """Acumula las líneas de una sesión de red y los datos de la conexión."""

    def __init__(self, protocolo: str):
        self.protocolo = protocolo
        self.lineas: list[dict] = []
        self.conexion: dict | None = None
        self._inicio = time.perf_counter()
        self._recortado = False

    def _agregar(self, direccion: str, texto: str) -> None:
        if len(self.lineas) >= MAX_LINEAS:
            self._recortado = True
            return
        if len(texto) > MAX_LARGO:
            texto = texto[:MAX_LARGO] + "…"
        self.lineas.append({
            "d": direccion,
            "t": texto,
            "s": round(time.perf_counter() - self._inicio, 3),
        })

    def cliente(self, texto: str) -> None:
        self._agregar("C", texto)

    def servidor(self, texto: str) -> None:
        self._agregar("S", texto)

    def nota(self, texto: str) -> None:
        self._agregar("N", texto)

    def anotar_conexion(self, sock, host: str | None = None) -> None:
        """Guarda IP:puerto de origen y destino del socket real, y la versión TLS si aplica."""
        if sock is None:
            return
        try:
            local = sock.getsockname()
            remoto = sock.getpeername()
        except OSError:
            return
        datos = {
            "origen": _formato_direccion(local),
            "destino": _formato_direccion(remoto),
            "host": host or remoto[0],
            "ip": remoto[0],
            "puerto": remoto[1],
            "transporte": "TCP",
            "tls": None,
            "cifrado": None,
        }
        if isinstance(sock, ssl.SSLSocket):
            datos["tls"] = sock.version()
            cifrado = sock.cipher()
            datos["cifrado"] = cifrado[0] if cifrado else None
        self.conexion = datos

    def filtro_wireshark(self) -> str | None:
        if not self.conexion:
            return None
        ip, puerto = self.conexion["ip"], self.conexion["puerto"]
        base = _FILTROS.get(self.protocolo)
        if self.conexion["tls"] or not base:
            return f"ip.addr == {ip} && tcp.port == {puerto}"
        return f"ip.addr == {ip} && ({base})"

    def como_dict(self) -> dict:
        lineas = list(self.lineas)
        if self._recortado:
            lineas.append({"d": "N", "t": f"[registro recortado a {MAX_LINEAS} líneas]", "s": None})
        return {
            "protocolo": self.protocolo,
            "conexion": self.conexion,
            "filtro": self.filtro_wireshark(),
            "lineas": lineas,
        }


def _texto(dato) -> str:
    if isinstance(dato, (bytes, bytearray)):
        return bytes(dato).decode("utf-8", errors="replace")
    return str(dato)


# ---------------------------------------------------------------- FTP

class FTPRegistrado(ftplib.FTP):
    def __init__(self, registro: Registro, **kwargs):
        self.registro = registro
        super().__init__(**kwargs)

    def putline(self, line):
        visible = "PASS ********" if line.upper().startswith("PASS ") else line
        self.registro.cliente(visible)
        super().putline(line)

    def getmultiline(self):
        respuesta = super().getmultiline()
        for linea in respuesta.split("\n"):
            self.registro.servidor(linea)
        return respuesta


# ---------------------------------------------------------------- SMTP

class _SMTPRegistro:
    def _preparar(self, registro: Registro) -> None:
        self.registro = registro
        self._ocultar = False  # durante AUTH las líneas del cliente llevan credenciales
        self._datos = False    # después de "354" el cliente manda el mensaje completo

    def send(self, s):
        if self._datos:
            self.registro.cliente(f"[contenido del mensaje: {len(s)} bytes, termina con <CRLF>.<CRLF>]")
            self._datos = False
        else:
            for linea in _texto(s).rstrip("\r\n").split("\r\n"):
                if linea.upper().startswith("AUTH "):
                    partes = linea.split(" ", 2)
                    visible = " ".join(partes[:2]) + (" ********" if len(partes) > 2 else "")
                    self._ocultar = True
                elif self._ocultar:
                    visible = "********"
                else:
                    visible = linea
                self.registro.cliente(visible)
        return super().send(s)

    def getreply(self):
        codigo, mensaje = super().getreply()
        lineas = _texto(mensaje).split("\n")
        for i, linea in enumerate(lineas):
            separador = "-" if i < len(lineas) - 1 else " "
            self.registro.servidor(f"{codigo}{separador}{linea}")
        if codigo != 334:
            self._ocultar = False
        if codigo == 354:
            self._datos = True
        return codigo, mensaje


class SMTPRegistrado(_SMTPRegistro, smtplib.SMTP):
    def __init__(self, registro: Registro, *args, **kwargs):
        self._preparar(registro)
        super().__init__(*args, **kwargs)


class SMTPSSLRegistrado(_SMTPRegistro, smtplib.SMTP_SSL):
    def __init__(self, registro: Registro, *args, **kwargs):
        self._preparar(registro)
        super().__init__(*args, **kwargs)


# ---------------------------------------------------------------- POP3

class _POP3Registro:
    def _putcmd(self, line):
        visible = "PASS ********" if line.upper().startswith("PASS ") else line
        self.registro.cliente(visible)
        return super()._putcmd(line)

    def _getresp(self):
        respuesta, _ = self._getline()
        self.registro.servidor(_texto(respuesta))
        if not respuesta.startswith(b"+"):
            raise poplib.error_proto(respuesta)
        return respuesta

    def _getlongresp(self):
        respuesta, lineas, octetos = super()._getlongresp()
        self.registro.nota(f"[{len(lineas)} líneas, {octetos} bytes recibidos, termina con '.']")
        return respuesta, lineas, octetos


class POP3Registrado(_POP3Registro, poplib.POP3):
    def __init__(self, registro: Registro, *args, **kwargs):
        self.registro = registro
        super().__init__(*args, **kwargs)


class POP3SSLRegistrado(_POP3Registro, poplib.POP3_SSL):
    def __init__(self, registro: Registro, *args, **kwargs):
        self.registro = registro
        super().__init__(*args, **kwargs)


# ---------------------------------------------------------------- IMAP

_LOGIN_IMAP = re.compile(r"^(\S+ LOGIN \S+) .*$", re.IGNORECASE)


class _IMAPRegistro:
    def send(self, data):
        for linea in _texto(data).rstrip("\r\n").split("\r\n"):
            self.registro.cliente(_LOGIN_IMAP.sub(r"\1 ********", linea))
        return super().send(data)

    def readline(self):
        linea = super().readline()
        self.registro.servidor(_texto(linea).rstrip("\r\n"))
        return linea

    def read(self, size):
        datos = super().read(size)
        self.registro.nota(f"[literal de {size} bytes]")
        return datos


class IMAPRegistrado(_IMAPRegistro, imaplib.IMAP4):
    def __init__(self, registro: Registro, *args, **kwargs):
        self.registro = registro
        super().__init__(*args, **kwargs)


class IMAPSSLRegistrado(_IMAPRegistro, imaplib.IMAP4_SSL):
    def __init__(self, registro: Registro, *args, **kwargs):
        self.registro = registro
        super().__init__(*args, **kwargs)
