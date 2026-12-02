"""Servidor de mensajería instantánea sobre TCP (Módulo 1, UC III).

Servidor concurrente: el hilo principal acepta conexiones y cada cliente se
atiende en su propio hilo (threading). Soporta mensajes a todos (broadcast),
mensajes privados y lista de usuarios, con el protocolo de modulos/protocolo_chat.py.

Uso (en el equipo que hará de servidor):
    python servidor_tcp.py                    # escucha en 0.0.0.0:5050 (o lo que diga .env)
    python servidor_tcp.py --puerto 6000

Ctrl+C lo apaga limpiamente: avisa a los clientes, cierra sus sockets y libera el puerto.
"""
from __future__ import annotations

import argparse
import socket
import sys
import threading
from dataclasses import dataclass, field

import config
from modulos import protocolo_chat as proto


@dataclass
class Cliente:
    usuario: str
    sock: socket.socket
    direccion: tuple
    bloqueo: threading.Lock = field(default_factory=threading.Lock)

    @property
    def origen(self) -> str:
        return f"{self.direccion[0]}:{self.direccion[1]}"


class ServidorChat:
    def __init__(self, host: str = "0.0.0.0", puerto: int = 5050, verbose: bool = True):
        self.host = host
        self.puerto = puerto
        self.verbose = verbose
        self._clientes: dict[str, Cliente] = {}
        self._bloqueo = threading.Lock()
        self._activo = threading.Event()
        self._sock: socket.socket | None = None
        self._siguiente_id = 1
        self._hilo_aceptar: threading.Thread | None = None

    # ------------------------------------------------------------ ciclo de vida

    def iniciar(self) -> None:
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        # Permite reiniciar el servidor de inmediato sin esperar el TIME_WAIT del puerto
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind((self.host, self.puerto))
        self._sock.listen(32)
        self._sock.settimeout(1.0)  # para revisar periódicamente si hay que apagarse
        self.puerto = self._sock.getsockname()[1]
        self._activo.set()
        self._log(f"Servidor de chat escuchando en {self.host}:{self.puerto} (Ctrl+C para detener)")
        self._hilo_aceptar = threading.Thread(target=self._aceptar, name="aceptar", daemon=True)
        self._hilo_aceptar.start()

    def esperar(self) -> None:
        try:
            while self._activo.is_set():
                self._activo.wait(0.5)
                if self._hilo_aceptar and not self._hilo_aceptar.is_alive():
                    break
        except KeyboardInterrupt:
            self._log("Ctrl+C recibido.")
        finally:
            self.detener()

    def detener(self) -> None:
        if not self._activo.is_set() and self._sock is None:
            return
        self._activo.clear()
        with self._bloqueo:
            clientes = list(self._clientes.values())
            self._clientes.clear()
        for cliente in clientes:
            self._enviar(cliente, proto.codificar("sistema", texto="El servidor se está apagando.", hora=proto.hora()))
            self._cerrar_socket(cliente.sock)
        if self._sock:
            self._cerrar_socket(self._sock)
            self._sock = None
        self._log("Servidor detenido y puerto liberado.")

    # ------------------------------------------------------------ conexiones

    def _aceptar(self) -> None:
        while self._activo.is_set():
            try:
                conexion, direccion = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break  # el socket se cerró al detener el servidor
            conexion.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
            hilo = threading.Thread(target=self._atender, args=(conexion, direccion), daemon=True)
            hilo.start()

    def _atender(self, conexion: socket.socket, direccion: tuple) -> None:
        lector = proto.Lector()
        cliente: Cliente | None = None
        motivo = "se desconectó"
        try:
            conexion.settimeout(15)  # el saludo debe llegar pronto
            cliente = self._saludo(conexion, direccion, lector)
            if cliente is None:
                return
            conexion.settimeout(None)
            while self._activo.is_set():
                datos = conexion.recv(4096)
                if not datos:  # el cliente cerró la conexión de forma ordenada (FIN)
                    break
                for trama in lector.alimentar(datos):
                    if not self._procesar(cliente, trama):
                        return
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            motivo = "se desconectó de forma abrupta"
        except socket.timeout:
            motivo = "no envió el saludo a tiempo"
        except ValueError as exc:
            motivo = f"envió datos inválidos ({exc})"
        except OSError as exc:
            if self._activo.is_set():
                motivo = f"perdió la conexión ({exc.strerror or exc})"
        finally:
            if cliente is not None:
                self._retirar(cliente, motivo)
            else:
                self._cerrar_socket(conexion)

    def _saludo(self, conexion, direccion, lector) -> Cliente | None:
        """El primer mensaje debe ser {"tipo": "hola", "usuario": ...}."""
        tramas: list[dict] = []
        while not tramas:
            datos = conexion.recv(4096)
            if not datos:
                return None
            tramas = lector.alimentar(datos)
        trama = tramas[0]
        if trama.get("tipo") != "hola":
            conexion.sendall(proto.codificar("error", motivo="El primer mensaje debe ser 'hola'."))
            self._cerrar_socket(conexion)
            return None
        try:
            usuario = proto.validar_usuario(trama.get("usuario", ""))
        except ValueError as exc:
            conexion.sendall(proto.codificar("error", motivo=str(exc)))
            self._cerrar_socket(conexion)
            return None

        cliente = Cliente(usuario, conexion, direccion)
        with self._bloqueo:
            if usuario.lower() in (u.lower() for u in self._clientes):
                ocupado = True
            else:
                ocupado = False
                self._clientes[usuario] = cliente
                usuarios = sorted(self._clientes)
        if ocupado:
            conexion.sendall(proto.codificar("error", motivo=f"El usuario '{usuario}' ya está conectado."))
            self._cerrar_socket(conexion)
            return None

        self._enviar(cliente, proto.codificar(
            "bienvenida", usuario=usuario, usuarios=usuarios,
            servidor=f"{self.host}:{self.puerto}", hora=proto.hora(),
        ))
        self._log(f"+ {usuario} conectado desde {cliente.origen} ({len(usuarios)} en línea)")
        self._difundir(proto.codificar("sistema", texto=f"{usuario} se unió al chat.", hora=proto.hora()), excepto=usuario)
        self._difundir(proto.codificar("usuarios", lista=usuarios))
        # Si llegaron más tramas junto con el saludo, se procesan
        for extra in tramas[1:]:
            self._procesar(cliente, extra)
        return cliente

    def _procesar(self, cliente: Cliente, trama: dict) -> bool:
        tipo = trama.get("tipo")
        ref = trama.get("ref")

        if tipo == "adios":
            return False
        if tipo == "usuarios":
            with self._bloqueo:
                lista = sorted(self._clientes)
            self._enviar(cliente, proto.codificar("usuarios", lista=lista))
            return True
        if tipo == "invalida":
            self._enviar(cliente, proto.codificar("error", motivo="Trama inválida: no es JSON en UTF-8."))
            return True
        if tipo not in ("mensaje", "privado"):
            self._enviar(cliente, proto.codificar("error", motivo=f"Tipo desconocido: {tipo}", ref=ref))
            return True

        try:
            texto = proto.validar_texto(trama.get("texto", ""))
        except ValueError as exc:
            self._enviar(cliente, proto.codificar("error", motivo=str(exc), ref=ref))
            return True

        with self._bloqueo:
            mensaje_id = self._siguiente_id
            self._siguiente_id += 1

        if tipo == "mensaje":
            self._difundir(proto.codificar(
                "mensaje", id=mensaje_id, de=cliente.usuario, texto=texto, hora=proto.hora(),
            ))
            self._log(f"  {cliente.usuario} → todos: {texto[:60]}")
        else:
            para = (trama.get("para") or "").strip()
            with self._bloqueo:
                destino = next((c for u, c in self._clientes.items() if u.lower() == para.lower()), None)
            if destino is None:
                self._enviar(cliente, proto.codificar("error", motivo=f"'{para}' no está conectado.", ref=ref))
                return True
            trama_privada = proto.codificar(
                "privado", id=mensaje_id, de=cliente.usuario, para=destino.usuario, texto=texto, hora=proto.hora(),
            )
            self._enviar(destino, trama_privada)
            if destino is not cliente:
                self._enviar(cliente, trama_privada)
            self._log(f"  {cliente.usuario} → {destino.usuario} (privado)")

        # Confirmación de aplicación: el servidor recibió y reenvió el mensaje
        self._enviar(cliente, proto.codificar("ack", ref=ref, id=mensaje_id))
        return True

    # ------------------------------------------------------------ utilidades

    def _enviar(self, cliente: Cliente, trama: bytes) -> bool:
        try:
            with cliente.bloqueo:  # evita que dos hilos intercalen bytes en el mismo socket
                cliente.sock.sendall(trama)
            return True
        except OSError:
            return False

    def _difundir(self, trama: bytes, excepto: str | None = None) -> None:
        with self._bloqueo:
            destinos = [c for u, c in self._clientes.items() if u != excepto]
        caidos = [c for c in destinos if not self._enviar(c, trama)]
        for cliente in caidos:
            self._retirar(cliente, "dejó de responder")

    def _retirar(self, cliente: Cliente, motivo: str) -> None:
        with self._bloqueo:
            if self._clientes.get(cliente.usuario) is not cliente:
                eliminado = False
            else:
                del self._clientes[cliente.usuario]
                eliminado = True
                usuarios = sorted(self._clientes)
        self._cerrar_socket(cliente.sock)
        if not eliminado or not self._activo.is_set():
            return
        self._log(f"- {cliente.usuario} {motivo} ({len(usuarios)} en línea)")
        self._difundir(proto.codificar("sistema", texto=f"{cliente.usuario} {motivo}.", hora=proto.hora()))
        self._difundir(proto.codificar("usuarios", lista=usuarios))

    @staticmethod
    def _cerrar_socket(sock: socket.socket) -> None:
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            sock.close()
        except OSError:
            pass

    def _log(self, texto: str) -> None:
        if self.verbose:
            print(f"[{proto.hora()}] {texto}", flush=True)

    @property
    def usuarios(self) -> list[str]:
        with self._bloqueo:
            return sorted(self._clientes)


def main() -> int:
    parser = argparse.ArgumentParser(description="Servidor de chat TCP de NetSuite")
    parser.add_argument("--host", default=config.TCP["escucha"], help="Interfaz donde escuchar (0.0.0.0 = todas)")
    parser.add_argument("--puerto", type=int, default=config.TCP["puerto"], help="Puerto TCP")
    args = parser.parse_args()

    servidor = ServidorChat(args.host, args.puerto)
    try:
        servidor.iniciar()
    except OSError as exc:
        print(f"No se pudo abrir {args.host}:{args.puerto}: {exc.strerror or exc}. "
              "¿Hay otro programa usando ese puerto?", file=sys.stderr)
        return 1
    servidor.esperar()
    return 0


if __name__ == "__main__":
    sys.exit(main())
