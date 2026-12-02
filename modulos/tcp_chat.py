"""Cliente del chat TCP y su conexión con la interfaz web.

- ClienteChat: cliente TCP real (socket + hilo receptor). Lo usan la web y cliente_tcp.py.
- La web mantiene un ClienteChat por cada sesión del navegador (PasarelaChat).
- Si no hay TCP_HOST configurado, o la app corre en Vercel (que no permite sockets
  persistentes), se usa ChatDemo: simula el servidor en memoria con la misma interfaz.
"""
from __future__ import annotations

import socket
import threading
import time
from collections import deque

import config
from modulos import presencia_udp
from modulos import protocolo_chat as proto
from modulos.errores import respuesta_error

MAX_EVENTOS = 500


class ClienteChat:
    def __init__(self, host: str, puerto: int, usuario: str, timeout: float = 5, al_evento=None):
        self.host = host
        self.puerto = puerto
        self.usuario = proto.validar_usuario(usuario)
        self.timeout = timeout
        self.al_evento = al_evento          # callback opcional (lo usa el cliente de consola)
        self.sock: socket.socket | None = None
        self.conectado = False
        self.usuarios: list[str] = []
        self.eventos: deque = deque(maxlen=MAX_EVENTOS)
        self.tramas: deque = deque(maxlen=300)   # bytes crudos enviados (C) y recibidos (S)
        self.confirmados: deque = deque(maxlen=100)  # ids de mensajes con ACK del servidor
        self.conexion: dict | None = None
        self._n = 0
        self._ref = 0
        self._inicio = time.perf_counter()
        self._lector = proto.Lector()
        self._bloqueo_envio = threading.Lock()
        self._bloqueo_eventos = threading.Lock()

    # ------------------------------------------------------------ conexión

    def conectar(self) -> None:
        self.sock = socket.create_connection((self.host, self.puerto), timeout=self.timeout)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        local, remoto = self.sock.getsockname(), self.sock.getpeername()
        self.conexion = {
            "origen": f"{local[0]}:{local[1]}",
            "destino": f"{remoto[0]}:{remoto[1]}",
            "host": self.host, "ip": remoto[0], "puerto": remoto[1],
            "transporte": "TCP", "tls": None, "cifrado": None,
        }
        try:
            self._enviar_trama("hola", usuario=self.usuario)
            sobrantes = self._esperar_bienvenida()
        except BaseException:
            self._cerrar_socket()
            raise
        self.sock.settimeout(None)
        self.conectado = True
        for trama in sobrantes:
            self._procesar(trama)
        threading.Thread(target=self._recibir, name=f"chat-{self.usuario}", daemon=True).start()

    def _esperar_bienvenida(self) -> list[dict]:
        while True:
            datos = self.sock.recv(4096)
            if not datos:
                raise ConnectionResetError("El servidor cerró la conexión durante el saludo.")
            tramas = self._lector.alimentar(datos)
            for i, trama in enumerate(tramas):
                self._anotar("S", trama)
                if trama.get("tipo") == "error":
                    raise ValueError(trama.get("motivo", "El servidor rechazó la conexión."))
                if trama.get("tipo") == "bienvenida":
                    self.usuarios = trama.get("usuarios", [])
                    self._evento("sistema", texto=f"Conectado como {self.usuario}.", hora=trama.get("hora"))
                    return tramas[i + 1:]

    def cerrar(self) -> None:
        if self.sock and self.conectado:
            try:
                self._enviar_trama("adios")
            except OSError:
                pass
        self.conectado = False
        self._cerrar_socket()

    def _cerrar_socket(self) -> None:
        if not self.sock:
            return
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()

    # ------------------------------------------------------------ envío

    def enviar(self, texto: str, para: str | None = None) -> int:
        if not self.conectado:
            raise ConnectionResetError("No hay conexión con el servidor de chat.")
        texto = proto.validar_texto(texto)
        self._ref += 1
        if para and para.lower() != "todos":
            self._enviar_trama("privado", para=para, texto=texto, ref=self._ref)
        else:
            self._enviar_trama("mensaje", texto=texto, ref=self._ref)
        return self._ref

    def pedir_usuarios(self) -> None:
        self._enviar_trama("usuarios")

    def _enviar_trama(self, tipo: str, **campos) -> None:
        datos = proto.codificar(tipo, **campos)
        with self._bloqueo_envio:
            self.sock.sendall(datos)
        self.tramas.append({"d": "C", "t": datos.decode("utf-8").rstrip("\n"),
                            "s": round(time.perf_counter() - self._inicio, 3), "b": len(datos)})

    # ------------------------------------------------------------ recepción

    def _recibir(self) -> None:
        motivo = "El servidor cerró la conexión."
        try:
            while self.conectado:
                datos = self.sock.recv(4096)
                if not datos:
                    break
                for trama in self._lector.alimentar(datos):
                    self._anotar("S", trama)
                    self._procesar(trama)
        except (ConnectionResetError, ConnectionAbortedError):
            motivo = "La conexión con el servidor se cortó de forma abrupta."
        except (OSError, ValueError) as exc:
            if not self.conectado:
                return  # cierre solicitado por nosotros
            motivo = f"Se perdió la conexión ({exc})."
        if self.conectado:
            self.conectado = False
            self._evento("sistema", texto=motivo, hora=proto.hora())
            self._cerrar_socket()

    def _anotar(self, direccion: str, trama: dict) -> None:
        texto = proto.codificar(**trama).decode("utf-8").rstrip("\n") if "tipo" in trama else str(trama)
        self.tramas.append({"d": direccion, "t": texto,
                            "s": round(time.perf_counter() - self._inicio, 3), "b": len(texto.encode()) + 1})

    def _procesar(self, trama: dict) -> None:
        tipo = trama.get("tipo")
        if tipo == "usuarios":
            self.usuarios = trama.get("lista", [])
        elif tipo == "mensaje":
            self._evento("mensaje", id=trama.get("id"), de=trama.get("de"), texto=trama.get("texto"),
                         hora=trama.get("hora"), propio=trama.get("de") == self.usuario)
        elif tipo == "privado":
            self._evento("privado", id=trama.get("id"), de=trama.get("de"), para=trama.get("para"),
                         texto=trama.get("texto"), hora=trama.get("hora"), propio=trama.get("de") == self.usuario)
        elif tipo == "ack":
            with self._bloqueo_eventos:
                self.confirmados.append(trama.get("id"))
                for evento in reversed(self.eventos):
                    if evento.get("id") == trama.get("id"):
                        evento["ack"] = True
                        break
        elif tipo == "sistema":
            self._evento("sistema", texto=trama.get("texto"), hora=trama.get("hora"))
        elif tipo == "error":
            self._evento("error", texto=trama.get("motivo"), hora=proto.hora())

    def _evento(self, tipo: str, **datos) -> None:
        with self._bloqueo_eventos:
            self._n += 1
            evento = {"n": self._n, "tipo": tipo, **datos}
            self.eventos.append(evento)
        if self.al_evento:
            self.al_evento(evento)

    def eventos_desde(self, desde: int) -> list[dict]:
        with self._bloqueo_eventos:
            return [dict(e) for e in self.eventos if e["n"] > desde]


# ================================================================ modo demo

class ChatDemo:
    """Imita al servidor en memoria. Se usa en Vercel o cuando no hay TCP_HOST."""

    def __init__(self):
        self._eventos: deque = deque(maxlen=MAX_EVENTOS)
        self._usuarios: dict[str, dict] = {}   # sid -> {"usuario", "visto"}
        self._n = 0
        self._siguiente_id = 1
        self._bloqueo = threading.Lock()

    def _agregar(self, **evento) -> None:
        self._n += 1
        self._eventos.append({"n": self._n, **evento})

    def _activos(self) -> dict[str, dict]:
        limite = time.time() - 120
        for sid in [s for s, u in self._usuarios.items() if u["visto"] < limite]:
            del self._usuarios[sid]
        return self._usuarios

    def conectar(self, sid: str, usuario: str) -> None:
        usuario = proto.validar_usuario(usuario)
        with self._bloqueo:
            activos = self._activos()
            if any(u["usuario"].lower() == usuario.lower() and s != sid for s, u in activos.items()):
                raise ValueError(f"El usuario '{usuario}' ya está conectado.")
            activos[sid] = {"usuario": usuario, "visto": time.time()}
            self._agregar(tipo="sistema", texto=f"{usuario} se unió al chat.", hora=proto.hora())

    def usuario(self, sid: str) -> str | None:
        with self._bloqueo:
            datos = self._activos().get(sid)
            if datos:
                datos["visto"] = time.time()
            return datos["usuario"] if datos else None

    def usuarios(self) -> list[str]:
        with self._bloqueo:
            return sorted(u["usuario"] for u in self._activos().values())

    def enviar(self, sid: str, texto: str, para: str | None) -> None:
        usuario = self.usuario(sid)
        if not usuario:
            raise ConnectionResetError("No estás conectado al chat.")
        texto = proto.validar_texto(texto)
        with self._bloqueo:
            mensaje_id = self._siguiente_id
            self._siguiente_id += 1
            if para and para.lower() != "todos":
                if not any(u["usuario"].lower() == para.lower() for u in self._activos().values()):
                    raise ValueError(f"'{para}' no está conectado.")
                self._agregar(tipo="privado", id=mensaje_id, de=usuario, para=para, texto=texto,
                              hora=proto.hora(), ack=True)
            else:
                self._agregar(tipo="mensaje", id=mensaje_id, de=usuario, texto=texto, hora=proto.hora(), ack=True)

    def eventos(self, sid: str, desde: int) -> list[dict]:
        usuario = self.usuario(sid)
        with self._bloqueo:
            visibles = []
            for evento in self._eventos:
                if evento["n"] <= desde:
                    continue
                if evento["tipo"] == "privado" and usuario not in (evento.get("de"), evento.get("para")):
                    continue
                visibles.append({**evento, "propio": evento.get("de") == usuario})
            return visibles

    def desconectar(self, sid: str) -> None:
        with self._bloqueo:
            datos = self._usuarios.pop(sid, None)
            if datos:
                self._agregar(tipo="sistema", texto=f"{datos['usuario']} salió del chat.", hora=proto.hora())


# ================================================================ pasarela web

_clientes: dict[str, dict] = {}   # sid -> {"cliente": ClienteChat, "visto": float}
_hosts: dict[str, str] = {}       # sid -> IP elegida con el descubrimiento UDP
_avisos_udp: dict[str, str] = {}  # sid -> aviso si la presencia UDP no pudo iniciar
_bloqueo = threading.Lock()
_demo = ChatDemo()


def _host(sid: str | None = None) -> str:
    return (_hosts.get(sid) if sid else None) or config.TCP["host"]


def modo(sid: str | None = None) -> str:
    """Real si hay un servidor TCP (del laboratorio, elegido por descubrimiento o integrado)."""
    return "real" if _host(sid) else "demo"


def _limpiar_inactivos() -> None:
    """Cierra los sockets de pestañas que ya no consultan (navegador cerrado)."""
    limite = time.time() - 120
    with _bloqueo:
        viejos = [sid for sid, d in _clientes.items() if d["visto"] < limite]
        cerrar = [(sid, _clientes.pop(sid)["cliente"]) for sid in viejos]
    for sid, cliente in cerrar:
        cliente.cerrar()
        presencia_udp.cerrar(sid)


def _cliente(sid: str) -> ClienteChat | None:
    with _bloqueo:
        datos = _clientes.get(sid)
        if datos:
            datos["visto"] = time.time()
            return datos["cliente"]
    return None


def _registro(sid: str, cliente: ClienteChat | None) -> dict:
    if modo(sid) == "demo":
        return {
            "protocolo": "TCP", "conexion": None, "filtro": None,
            "lineas": [{"d": "N", "t": "Modo demo: no hay socket TCP. Configura TCP_HOST y ejecuta "
                                   "servidor_tcp.py para usar el servidor real.", "s": None}],
        }
    if cliente is None:
        return {"protocolo": "TCP", "conexion": None, "filtro": None, "lineas": []}
    return {
        "protocolo": "TCP",
        "conexion": cliente.conexion,
        "filtro": f"tcp.port == {cliente.puerto}" if cliente.conexion else None,
        "lineas": list(cliente.tramas)[-80:],
    }


def conectar(sid: str, usuario: str, host: str | None = None) -> dict:
    _limpiar_inactivos()
    if host:
        try:
            _hosts[sid] = presencia_udp.validar_host(host)
        except ValueError as exc:
            return respuesta_error(exc, "Chat")

    if modo(sid) == "demo":
        try:
            _demo.conectar(sid, usuario)
        except ValueError as exc:
            return respuesta_error(exc, "Chat")
        presencia_udp.iniciar(sid, _demo.usuario(sid), None)
        return estado(sid, 0)

    anterior = _cliente(sid)
    if anterior:
        anterior.cerrar()
    try:
        cliente = ClienteChat(_host(sid), config.TCP["puerto"], usuario, timeout=config.TCP["timeout"])
        cliente.conectar()
    except Exception as exc:  # noqa: BLE001 - se traduce a mensaje para la interfaz
        return respuesta_error(exc, "Chat")
    with _bloqueo:
        _clientes[sid] = {"cliente": cliente, "visto": time.time()}
    # La presencia viaja por UDP al mismo equipo del chat (o a UDP_HOST si se configuró otro)
    host_udp = _hosts.get(sid) or config.UDP["host"] or _host(sid)
    aviso = presencia_udp.iniciar(sid, cliente.usuario, host_udp)
    if aviso:
        _avisos_udp[sid] = aviso
    else:
        _avisos_udp.pop(sid, None)
    return estado(sid, 0)


def estado(sid: str, desde: int, presencia: str = "en_linea") -> dict:
    presencia_udp.latido(sid, presencia)
    if modo(sid) == "demo":
        usuario = _demo.usuario(sid)
        return {
            "ok": True, "modo": "demo", "conectado": bool(usuario), "usuario": usuario,
            "usuarios": _demo.usuarios(), "eventos": _demo.eventos(sid, desde) if usuario else [],
            "confirmados": [], "servidor": None, "registro": _registro(sid, None),
            "presencia": presencia_udp.estados(sid), "registro_udp": None, "aviso_udp": None,
        }
    cliente = _cliente(sid)
    return {
        "ok": True, "modo": "real",
        "conectado": bool(cliente and cliente.conectado),
        "usuario": cliente.usuario if cliente else None,
        "usuarios": cliente.usuarios if cliente else [],
        "eventos": cliente.eventos_desde(desde) if cliente else [],
        "confirmados": list(cliente.confirmados) if cliente else [],
        "servidor": f"{_host(sid)}:{config.TCP['puerto']}",
        "registro": _registro(sid, cliente),
        "presencia": presencia_udp.estados(sid) if cliente else {},
        "registro_udp": presencia_udp.registro(sid) if cliente else None,
        "aviso_udp": _avisos_udp.get(sid),
    }


def enviar(sid: str, texto: str, para: str | None) -> dict:
    try:
        if modo(sid) == "demo":
            _demo.enviar(sid, texto, para)
        else:
            cliente = _cliente(sid)
            if not cliente:
                raise ConnectionResetError("No estás conectado al chat.")
            cliente.enviar(texto, para)
    except Exception as exc:  # noqa: BLE001
        return respuesta_error(exc, "Chat")
    presencia_udp.latido(sid, "en_linea")  # deja de "escribir" en cuanto envía
    return {"ok": True}


def desconectar(sid: str) -> dict:
    presencia_udp.cerrar(sid)
    if modo(sid) == "demo":
        _demo.desconectar(sid)
    else:
        with _bloqueo:
            datos = _clientes.pop(sid, None)
        if datos:
            datos["cliente"].cerrar()
    _hosts.pop(sid, None)
    return {"ok": True}


def historial_texto(sid: str) -> str:
    """Historial visible para la sesión, listo para exportar o subir por FTP."""
    if modo(sid) == "demo":
        eventos = _demo.eventos(sid, 0)
        usuario = _demo.usuario(sid) or "?"
    else:
        cliente = _cliente(sid)
        eventos = cliente.eventos_desde(0) if cliente else []
        usuario = cliente.usuario if cliente else "?"
    lineas = [f"Historial del chat NetSuite — exportado por {usuario} a las {proto.hora()}", ""]
    for e in eventos:
        if e["tipo"] == "mensaje":
            lineas.append(f"[{e.get('hora')}] {e.get('de')}: {e.get('texto')}")
        elif e["tipo"] == "privado":
            lineas.append(f"[{e.get('hora')}] {e.get('de')} → {e.get('para')} (privado): {e.get('texto')}")
        elif e["tipo"] == "sistema":
            lineas.append(f"[{e.get('hora')}] * {e.get('texto')}")
    return "\n".join(lineas) + "\n"
