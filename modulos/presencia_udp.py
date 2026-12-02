"""Cliente UDP del chat: presencia (en línea / escribiendo / ausente) y descubrimiento de servidores.

Cada sesión web tiene su propio socket UDP. No hay conexión: cada latido es un
datagrama independiente que se manda con sendto() y puede perderse sin problema,
porque el siguiente latido vuelve a decir el estado.
"""
from __future__ import annotations

import ipaddress
import json
import socket
import threading
import time
from collections import deque

import config
from modulos import protocolo_chat as proto
from modulos.errores import describir

ESTADOS = ("en_linea", "escribiendo", "ausente")
LATIDO = 3.0  # segundos entre latidos si el estado no cambia


def _codificar(tipo: str, **campos) -> bytes:
    return json.dumps({"tipo": tipo, **campos}, ensure_ascii=False).encode("utf-8")


class ClientePresencia:
    def __init__(self, host: str, puerto: int, usuario: str):
        self.usuario = proto.validar_usuario(usuario)
        self.puerto = puerto
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        # connect() en UDP no manda nada: solo fija el destino y filtra lo que llega de otros
        self.sock.connect((socket.gethostbyname(host), puerto))
        self.sock.settimeout(1.0)
        self.estados: dict[str, str] = {}
        self.datagramas: deque = deque(maxlen=120)
        self._estado = None
        self._ultimo = 0.0
        self._inicio = time.perf_counter()
        self._activo = True
        local, remoto = self.sock.getsockname(), self.sock.getpeername()
        self.conexion = {
            "origen": f"{local[0]}:{local[1]}", "destino": f"{remoto[0]}:{remoto[1]}",
            "host": host, "ip": remoto[0], "puerto": remoto[1],
            "transporte": "UDP (sin conexión)", "tls": None, "cifrado": None,
        }
        threading.Thread(target=self._recibir, name=f"udp-{self.usuario}", daemon=True).start()

    def _anotar(self, direccion: str, datos: bytes) -> None:
        self.datagramas.append({
            "d": direccion,
            "t": f"[{len(datos)} B] " + datos.decode("utf-8", errors="replace"),
            "s": round(time.perf_counter() - self._inicio, 3),
        })

    def _enviar(self, datos: bytes) -> None:
        try:
            self.sock.send(datos)
            self._anotar("C", datos)
        except OSError:
            pass  # sin conexión no hay error que reportar: el datagrama simplemente no salió

    def latido(self, estado: str = "en_linea") -> None:
        estado = estado if estado in ESTADOS else "en_linea"
        if estado != self._estado or time.monotonic() - self._ultimo >= LATIDO:
            self._estado = estado
            self._ultimo = time.monotonic()
            self._enviar(_codificar("presencia", usuario=self.usuario, estado=estado))

    def _recibir(self) -> None:
        while self._activo:
            try:
                datos = self.sock.recv(4096)
            except socket.timeout:
                continue
            except (ConnectionRefusedError, ConnectionResetError):
                # ICMP "puerto inalcanzable": no hay servidor UDP en ese puerto
                self.datagramas.append({"d": "N", "t": "ICMP: puerto UDP inalcanzable (¿servidor_udp.py apagado?)",
                                        "s": round(time.perf_counter() - self._inicio, 3)})
                time.sleep(1)
                continue
            except OSError:
                break
            self._anotar("S", datos)
            try:
                trama = json.loads(datos.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            if trama.get("tipo") == "lista" and isinstance(trama.get("usuarios"), dict):
                self.estados = dict(trama["usuarios"])
            elif trama.get("tipo") == "presencia" and trama.get("usuario"):
                if trama.get("estado") == "desconectado":
                    self.estados.pop(trama["usuario"], None)
                else:
                    self.estados[trama["usuario"]] = trama.get("estado", "en_linea")

    def cerrar(self) -> None:
        self._enviar(_codificar("adios", usuario=self.usuario))
        self._activo = False
        self.sock.close()

    def registro(self) -> dict:
        return {"protocolo": "UDP", "conexion": self.conexion, "filtro": f"udp.port == {self.puerto}",
                "lineas": list(self.datagramas)[-60:]}


# ================================================================ descubrimiento

def descubrir(espera: float = 1.2) -> dict:
    """Manda {"tipo": "descubrir"} por broadcast y junta las respuestas que lleguen a tiempo."""
    puerto = config.UDP["puerto"]
    # Broadcast a toda la red, más este equipo y el servidor configurado (sin repetir).
    # En Vercel no hay red local: solo se pregunta al servidor integrado.
    difusion = [] if config.EN_VERCEL else ["255.255.255.255"]
    destinos = list(dict.fromkeys(difusion + ["127.0.0.1"] + ([config.UDP["host"]] if config.UDP["host"] else [])))
    inicio = time.perf_counter()
    lineas: list[dict] = []
    servidores: dict[str, dict] = {}
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.bind(("", 0))
        sock.settimeout(0.15)
        datos = _codificar("descubrir")
        for destino in destinos:
            try:
                sock.sendto(datos, (destino, puerto))
                lineas.append({"d": "C", "t": f"→ {destino}:{puerto} [{len(datos)} B] {datos.decode()}",
                               "s": round(time.perf_counter() - inicio, 3)})
            except OSError as exc:
                lineas.append({"d": "N", "t": f"No se pudo enviar a {destino}: {describir(exc)}", "s": None})
        while time.perf_counter() - inicio < espera:
            try:
                respuesta, origen = sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                continue
            ms = round((time.perf_counter() - inicio) * 1000, 1)
            lineas.append({"d": "S", "t": f"← {origen[0]}:{origen[1]} [{len(respuesta)} B] "
                                          + respuesta.decode("utf-8", errors="replace"),
                           "s": round(time.perf_counter() - inicio, 3)})
            try:
                trama = json.loads(respuesta.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            if trama.get("tipo") == "servidor" and origen[0] not in servidores:
                servidores[origen[0]] = {"ip": origen[0], "nombre": trama.get("nombre", "NetSuite"),
                                         "tcp": trama.get("tcp"), "udp": trama.get("udp"),
                                         "ftp": trama.get("ftp"), "ms": ms}
    finally:
        sock.close()
    lineas.append({"d": "N", "t": f"[{len(servidores)} servidor(es) respondieron en {espera} s]", "s": None})
    return {
        "ok": True, "modo": "real", "servidores": list(servidores.values()),
        "registro": {"protocolo": "UDP", "conexion": None, "filtro": f"udp.port == {puerto}", "lineas": lineas},
    }


def validar_host(host: str) -> str:
    """Solo se aceptan IPv4 literales (vienen del descubrimiento)."""
    try:
        return str(ipaddress.IPv4Address((host or "").strip()))
    except ValueError as exc:
        raise ValueError("La dirección del servidor no es una IPv4 válida.") from exc


# ================================================================ por sesión web

_clientes: dict[str, ClientePresencia] = {}
_demo: dict[str, dict] = {}       # sid → {"usuario", "estado", "visto"} en modo demo
_bloqueo = threading.Lock()


def iniciar(sid: str, usuario: str, host: str | None) -> str | None:
    """Abre el socket UDP de la sesión. Devuelve un aviso si no se pudo (el chat TCP sigue igual)."""
    cerrar(sid)
    if host is None:
        with _bloqueo:
            _demo[sid] = {"usuario": usuario, "estado": "en_linea", "visto": time.time()}
        return None
    try:
        cliente = ClientePresencia(host, config.UDP["puerto"], usuario)
        cliente.latido("en_linea")
    except Exception as exc:  # noqa: BLE001 - la presencia es opcional
        return describir(exc, "Presencia UDP")
    with _bloqueo:
        _clientes[sid] = cliente
    return None


def latido(sid: str, estado: str) -> None:
    with _bloqueo:
        cliente = _clientes.get(sid)
        demo = _demo.get(sid)
        if demo:
            demo.update(estado=estado if estado in ESTADOS else "en_linea", visto=time.time())
    if cliente:
        cliente.latido(estado)


def estados(sid: str) -> dict:
    with _bloqueo:
        cliente = _clientes.get(sid)
        if cliente:
            resultado = dict(cliente.estados)
            resultado[cliente.usuario] = cliente._estado or "en_linea"
            return resultado
        limite = time.time() - 30
        return {d["usuario"]: d["estado"] for d in _demo.values() if d["visto"] > limite}


def registro(sid: str) -> dict | None:
    with _bloqueo:
        cliente = _clientes.get(sid)
    return cliente.registro() if cliente else None


def cerrar(sid: str) -> None:
    with _bloqueo:
        cliente = _clientes.pop(sid, None)
        _demo.pop(sid, None)
    if cliente:
        cliente.cerrar()
