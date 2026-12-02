"""Servidor UDP de NetSuite: descubrimiento en la red y presencia del chat (Módulo 1).

UDP no abre conexión ni confirma la entrega: cada datagrama viaja solo y puede
perderse. Por eso se usa para información ligera que se repite y se corrige sola:

- Descubrimiento: un cliente manda {"tipo": "descubrir"} por broadcast a toda la
  red y el servidor contesta con sus puertos. Así nadie tiene que saber la IP.
- Presencia: cada cliente manda cada pocos segundos su estado (en_linea,
  escribiendo, ausente). El servidor lo reenvía a los demás y cada 10 s manda la
  lista completa; si un datagrama se pierde, el siguiente corrige el estado.

Compárese con el chat (servidor_tcp.py), donde cada mensaje debe llegar completo,
en orden y confirmado: para eso se usa TCP.

Uso:
    python servidor_udp.py                  # escucha en 0.0.0.0:5051
"""
from __future__ import annotations

import argparse
import json
import socket
import sys
import threading
import time

import config
from modulos import protocolo_chat as proto

ESTADOS = ("en_linea", "escribiendo", "ausente")
EXPIRA = 12          # segundos sin latido para dar a alguien por desconectado
RESINCRONIZA = 10    # cada cuánto se reenvía la lista completa
MAX_DATAGRAMA = 1200  # bytes; cabe en un solo paquete Ethernet sin fragmentar


def codificar(tipo: str, **campos) -> bytes:
    return json.dumps({"tipo": tipo, **campos}, ensure_ascii=False).encode("utf-8")


class ServidorUDP:
    def __init__(self, host: str = "0.0.0.0", puerto: int = 5051, verbose: bool = True):
        self.host = host
        self.puerto = puerto
        self.verbose = verbose
        self._sock: socket.socket | None = None
        self._activo = threading.Event()
        self._clientes: dict[tuple, dict] = {}   # (ip, puerto) → {"usuario", "estado", "visto"}
        self._bloqueo = threading.Lock()
        self._ultima_lista = 0.0

    # ------------------------------------------------------------ ciclo de vida

    def iniciar(self) -> None:
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind((self.host, self.puerto))
        self._sock.settimeout(0.5)
        self.puerto = self._sock.getsockname()[1]
        self._activo.set()
        self._log(f"Servidor UDP escuchando en {self.host}:{self.puerto} (Ctrl+C para detener)")
        threading.Thread(target=self._escuchar, name="udp", daemon=True).start()

    def esperar(self) -> None:
        try:
            while self._activo.is_set():
                self._activo.wait(0.5)
        except KeyboardInterrupt:
            self._log("Ctrl+C recibido.")
        finally:
            self.detener()

    def detener(self) -> None:
        if not self._activo.is_set():
            return
        self._activo.clear()
        if self._sock:
            self._sock.close()
            self._sock = None
        self._log("Servidor UDP detenido y puerto liberado.")

    # ------------------------------------------------------------ recepción

    def _escuchar(self) -> None:
        while self._activo.is_set():
            try:
                datos, origen = self._sock.recvfrom(4096)
            except socket.timeout:
                self._mantenimiento()
                continue
            except (ConnectionResetError, ConnectionRefusedError):
                continue  # Windows avisa así un ICMP "puerto inalcanzable" de un cliente que se fue
            except OSError:
                break
            self._procesar(datos, origen)
            self._mantenimiento()

    def _procesar(self, datos: bytes, origen: tuple) -> None:
        if len(datos) > MAX_DATAGRAMA:
            return
        try:
            trama = json.loads(datos.decode("utf-8"))
            tipo = trama["tipo"]
        except (UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError):
            self._log(f"  datagrama inválido de {origen[0]}:{origen[1]} ({len(datos)} bytes), se ignora")
            return

        if tipo == "descubrir":
            self._enviar(codificar(
                "servidor", nombre="NetSuite", tcp=config.TCP["puerto"], udp=self.puerto,
                ftp=config.FTP["puerto"], hora=proto.hora(),
            ), origen)
        elif tipo == "presencia":
            self._presencia(trama, origen)
        elif tipo == "adios":
            self._retirar(origen, "salió")

    def _presencia(self, trama: dict, origen: tuple) -> None:
        try:
            usuario = proto.validar_usuario(trama.get("usuario", ""))
        except ValueError:
            return
        estado = trama.get("estado") if trama.get("estado") in ESTADOS else "en_linea"
        with self._bloqueo:
            anterior = self._clientes.get(origen)
            self._clientes[origen] = {"usuario": usuario, "estado": estado, "visto": time.monotonic()}
            lista = self._lista()
        if anterior is None:
            self._log(f"+ {usuario} anunció presencia desde {origen[0]}:{origen[1]}")
            self._enviar(codificar("lista", usuarios=lista), origen)
        if anterior is None or anterior["estado"] != estado:
            self._difundir(codificar("presencia", usuario=usuario, estado=estado, hora=proto.hora()), excepto=origen)

    def _retirar(self, origen: tuple, motivo: str) -> None:
        with self._bloqueo:
            datos = self._clientes.pop(origen, None)
        if datos:
            self._log(f"- {datos['usuario']} {motivo}")
            self._difundir(codificar("presencia", usuario=datos["usuario"], estado="desconectado", hora=proto.hora()))

    def _mantenimiento(self) -> None:
        ahora = time.monotonic()
        with self._bloqueo:
            vencidos = [o for o, d in self._clientes.items() if ahora - d["visto"] > EXPIRA]
        for origen in vencidos:
            self._retirar(origen, f"dejó de enviar latidos ({EXPIRA} s)")
        if ahora - self._ultima_lista > RESINCRONIZA:
            self._ultima_lista = ahora
            with self._bloqueo:
                lista = self._lista()
            if lista:
                self._difundir(codificar("lista", usuarios=lista))

    # ------------------------------------------------------------ envío

    def _lista(self) -> dict:
        return {d["usuario"]: d["estado"] for d in self._clientes.values()}

    def _enviar(self, datos: bytes, destino: tuple) -> None:
        try:
            self._sock.sendto(datos, destino)
        except OSError:
            pass  # UDP: si no se pudo enviar, el siguiente latido lo corrige

    def _difundir(self, datos: bytes, excepto: tuple | None = None) -> None:
        with self._bloqueo:
            destinos = [o for o in self._clientes if o != excepto]
        for destino in destinos:
            self._enviar(datos, destino)

    def _log(self, texto: str) -> None:
        if self.verbose:
            print(f"[{proto.hora()}] {texto}", flush=True)

    @property
    def usuarios(self) -> dict:
        with self._bloqueo:
            return self._lista()


def main() -> int:
    parser = argparse.ArgumentParser(description="Servidor UDP de presencia y descubrimiento de NetSuite")
    parser.add_argument("--host", default=config.UDP["escucha"])
    parser.add_argument("--puerto", type=int, default=config.UDP["puerto"])
    args = parser.parse_args()
    servidor = ServidorUDP(args.host, args.puerto)
    try:
        servidor.iniciar()
    except OSError as exc:
        print(f"No se pudo abrir {args.host}:{args.puerto}/udp: {exc.strerror or exc}", file=sys.stderr)
        return 1
    servidor.esperar()
    return 0


if __name__ == "__main__":
    sys.exit(main())
