"""Revisa si cada servidor responde: abre una conexión TCP (3-way handshake) y mide cuánto tarda.

Es lo que alimenta los LEDs del panel principal. No se envía ningún comando del
protocolo, solo se comprueba que el puerto acepte conexiones.
"""
from __future__ import annotations

import json
import socket
import time
from concurrent.futures import ThreadPoolExecutor

import config
from modulos import correo, ftp_repo, integrados, tcp_chat
from modulos.errores import describir


def _servicios() -> list[dict]:
    c = config.CORREO
    smtp_imap_pop = "real" if correo.configurado() else "sin_configurar"
    return [
        {"clave": "tcp", "protocolo": "TCP", "host": config.TCP["host"], "puerto": config.TCP["puerto"],
         "modo": tcp_chat.modo(), "integrado": integrados.activo("tcp")},
        {"clave": "udp", "protocolo": "UDP", "host": config.UDP["host"], "puerto": config.UDP["puerto"],
         "modo": "real" if config.UDP["host"] else "demo", "integrado": integrados.activo("udp")},
        {"clave": "ftp", "protocolo": "FTP", "host": config.FTP["host"], "puerto": config.FTP["puerto"],
         "modo": ftp_repo.modo(), "integrado": integrados.activo("ftp")},
        {"clave": "smtp", "protocolo": "SMTP", "host": c["smtp_host"], "puerto": c["smtp_puerto"],
         "modo": smtp_imap_pop, "tls": c["smtp_seguridad"]},
        {"clave": "imap", "protocolo": "IMAP", "host": c["imap_host"], "puerto": c["imap_puerto"],
         "modo": smtp_imap_pop, "tls": "ssl" if c["imap_ssl"] else "ninguna"},
        {"clave": "pop3", "protocolo": "POP3", "host": c["pop3_host"], "puerto": c["pop3_puerto"],
         "modo": smtp_imap_pop, "tls": "ssl" if c["pop3_ssl"] else "ninguna"},
    ]


def _probar_udp(resultado: dict) -> dict:
    """UDP no tiene saludo de tres pasos: se manda un datagrama y se espera la respuesta."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(1.5)
    inicio = time.perf_counter()
    try:
        sock.connect((resultado["host"], resultado["puerto"]))
        sock.send(json.dumps({"tipo": "descubrir"}).encode())
        json.loads(sock.recv(2048).decode("utf-8"))
        resultado["estado"] = "activo"
        resultado["ms"] = round((time.perf_counter() - inicio) * 1000, 1)
    except (ConnectionRefusedError, ConnectionResetError):
        resultado["estado"] = "caido"
        resultado["error"] = "Puerto UDP cerrado: el equipo respondió con ICMP «puerto inalcanzable»."
    except socket.timeout:
        resultado["estado"] = "caido"
        resultado["error"] = "Sin respuesta: UDP no avisa si el servidor está apagado o el firewall lo bloquea."
    except Exception as exc:  # noqa: BLE001
        resultado["estado"] = "caido"
        resultado["error"] = describir(exc)
    finally:
        sock.close()
    return resultado


def _probar(servicio: dict) -> dict:
    resultado = dict(servicio)
    if servicio["modo"] != "real":
        resultado["estado"] = servicio["modo"]      # "demo" o "sin_configurar"
        return resultado
    if servicio["clave"] == "udp":
        return _probar_udp(resultado)
    inicio = time.perf_counter()
    try:
        with socket.create_connection((servicio["host"], servicio["puerto"]), timeout=2.5):
            pass
        resultado["estado"] = "activo"
        resultado["ms"] = round((time.perf_counter() - inicio) * 1000, 1)
    except Exception as exc:  # noqa: BLE001
        resultado["estado"] = "caido"
        resultado["error"] = describir(exc)
    return resultado


def ip_local() -> str:
    """IP de la tarjeta de red con salida (no envía paquetes: UDP no hace handshake)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("10.255.255.255", 1))
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


def revisar(ip_cliente: str | None) -> dict:
    servicios = _servicios()
    with ThreadPoolExecutor(max_workers=len(servicios)) as grupo:
        resultados = list(grupo.map(_probar, servicios))
    return {
        "ok": True,
        "servicios": resultados,
        "equipo": {
            "entorno": "Vercel" if config.EN_VERCEL else "Local",
            "servidor": socket.gethostname(),
            "ip_servidor": None if config.EN_VERCEL else ip_local(),
            "ip_cliente": ip_cliente,
        },
    }
