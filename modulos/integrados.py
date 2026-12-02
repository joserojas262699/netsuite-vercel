"""Servidores integrados.

Cuando no se configura la IP de un servidor (TCP_HOST, FTP_HOST), la app arranca
dentro de su propio proceso los mismos servidores del laboratorio y se conecta a
ellos por 127.0.0.1:

    chat       servidor_tcp.ServidorChat   (TCP, multihilo)
    presencia  servidor_udp.ServidorUDP    (UDP)
    drive      pyftpdlib                   (FTP, modo pasivo)

Así funciona igual en Vercel o en una sola computadora: el tráfico es real
(saludo de tres pasos, tramas, datagramas, comandos FTP), solo que cliente y
servidor están en la misma máquina. Con las IP del laboratorio en el .env, la
app usa esos servidores y aquí no se arranca nada.

SERVIDORES_INTEGRADOS=0 desactiva esto (la app vuelve al modo demo en memoria).
"""
from __future__ import annotations

import logging
import secrets
import tempfile
import threading
from pathlib import Path

import config

_bloqueo = threading.Lock()
_arrancado = False
ESTADO: dict[str, dict] = {}   # servicio → {"puerto": int} o {"error": str}

LOCAL = "127.0.0.1"
LEEME = (
    "Drive de NetSuite\n\n"
    "Esta carpeta vive en un servidor FTP. Cada archivo que subes viaja por una\n"
    "conexión de datos aparte (modo pasivo) y se guarda con STOR; al descargarlo\n"
    "se pide con RETR.\n"
)


def activo(servicio: str) -> bool:
    """True si ese servicio usa el servidor integrado (y arrancó bien)."""
    return "puerto" in ESTADO.get(servicio, {})


def _escuchar(crear, *puertos: int):
    """Prueba los puertos en orden; si todos están ocupados o piden permisos, usa uno libre."""
    for puerto in puertos:
        try:
            return crear(puerto)
        except OSError:
            continue
    return crear(0)


def _arrancar_tcp() -> None:
    from servidor_tcp import ServidorChat

    def crear(puerto):
        servidor = ServidorChat(LOCAL, puerto, verbose=False)
        servidor.iniciar()
        return servidor

    servidor = _escuchar(crear, config.TCP["puerto"])
    config.TCP.update(host=LOCAL, puerto=servidor.puerto)
    ESTADO["tcp"] = {"puerto": servidor.puerto, "servidor": servidor}


def _arrancar_udp() -> None:
    from servidor_udp import ServidorUDP

    def crear(puerto):
        servidor = ServidorUDP(LOCAL, puerto, verbose=False)
        servidor.iniciar()
        return servidor

    servidor = _escuchar(crear, config.UDP["puerto"])
    config.UDP.update(host=LOCAL, puerto=servidor.puerto)
    ESTADO["udp"] = {"puerto": servidor.puerto, "servidor": servidor}


def _carpeta_ftp() -> Path:
    if config.EN_VERCEL:
        return Path(tempfile.gettempdir()) / "netsuite_ftp"
    return Path(config.FTP["carpeta_servidor"])


def _arrancar_ftp() -> None:
    from pyftpdlib.authorizers import DummyAuthorizer
    from pyftpdlib.handlers import FTPHandler
    from pyftpdlib.ioloop import IOLoop
    from pyftpdlib.servers import ThreadedFTPServer

    from pyftpdlib.log import config_logging

    config_logging(level=logging.WARNING)  # sin una línea de log por cada comando FTP
    carpeta = _carpeta_ftp().resolve()
    carpeta.mkdir(parents=True, exist_ok=True)
    if not any(carpeta.iterdir()):  # primera vez: carpetas de inicio para que Drive no se vea vacío
        for nombre in ("Entregas", "Documentos"):
            (carpeta / nombre).mkdir(exist_ok=True)
        (carpeta / "LEEME.txt").write_text(LEEME, encoding="utf-8")

    # Cliente y servidor viven en el mismo proceso: si no hay credenciales, se inventan
    usuario = config.FTP["usuario"] or "netsuite"
    password = config.FTP["password"] or secrets.token_urlsafe(12)
    autorizador = DummyAuthorizer()
    autorizador.add_user(usuario, password, str(carpeta), perm="elradfmwMT",
                         msg_login="Bienvenido al Drive de NetSuite.", msg_quit="Hasta luego.")

    class Manejador(FTPHandler):
        banner = "NetSuite FTP listo."

    Manejador.authorizer = autorizador

    class ServidorFTP(ThreadedFTPServer):
        # pyftpdlib guarda la señal de apagado a nivel de clase: con la suya propia,
        # cerrar otro servidor FTP del mismo proceso no apaga este
        _lock = threading.Lock()
        _exit = threading.Event()
    inicio, _, fin = config.FTP["puertos_pasivos"].partition("-")
    if int(inicio or 0):  # 0 = que el sistema elija el puerto de datos
        Manejador.passive_ports = range(int(inicio), int(fin or inicio) + 1)

    # El 21 necesita permisos de administrador en Linux y en Vercel; ahí se usa el 2121
    # Con su propio ciclo de eventos, por la misma razón
    servidor = _escuchar(lambda puerto: ServidorFTP((LOCAL, puerto), Manejador, ioloop=IOLoop()),
                         config.FTP["puerto"], 2121)
    puerto = servidor.socket.getsockname()[1]
    threading.Thread(target=servidor.serve_forever, kwargs={"timeout": 1.0, "handle_exit": False},
                     name="ftp-integrado", daemon=True).start()
    config.FTP.update(host=LOCAL, puerto=puerto, usuario=usuario, password=password)
    ESTADO["ftp"] = {"puerto": puerto, "servidor": servidor}


def arrancar() -> dict:
    """Arranca (una sola vez por proceso) los servidores que no tengan IP configurada."""
    global _arrancado
    with _bloqueo:
        if _arrancado or not config.INTEGRADOS:
            return ESTADO
        _arrancado = True
        pendientes = []
        if not config.TCP["host"]:
            pendientes.append(("tcp", _arrancar_tcp))
            if not config.UDP["host"]:
                pendientes.append(("udp", _arrancar_udp))
        if not config.FTP["host"]:
            pendientes.append(("ftp", _arrancar_ftp))
        for servicio, funcion in pendientes:
            try:
                funcion()
            except Exception as exc:  # noqa: BLE001 - si falla, ese servicio queda en modo demo
                ESTADO[servicio] = {"error": f"{type(exc).__name__}: {exc}"}
        return ESTADO
