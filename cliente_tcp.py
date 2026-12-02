"""Cliente de chat por consola (útil para la demo entre dos equipos).

Uso:
    python cliente_tcp.py --host 192.168.1.20 --usuario yahir

Comandos dentro del chat:
    texto normal          mensaje para todos
    /p usuario texto      mensaje privado
    /u                    usuarios conectados y su estado (presencia UDP)
    /salir                cerrar la conexión
"""
from __future__ import annotations

import argparse
import sys
import threading
import time

import config
from modulos.errores import describir
from modulos.presencia_udp import ClientePresencia
from modulos.tcp_chat import ClienteChat


def mostrar(evento: dict) -> None:
    tipo = evento["tipo"]
    if tipo == "mensaje":
        quien = "tú" if evento.get("propio") else evento.get("de")
        print(f"\r[{evento.get('hora')}] {quien}: {evento.get('texto')}")
    elif tipo == "privado":
        print(f"\r[{evento.get('hora')}] {evento.get('de')} → {evento.get('para')} (privado): {evento.get('texto')}")
    elif tipo == "sistema":
        print(f"\r* {evento.get('texto')}")
    elif tipo == "error":
        print(f"\r! {evento.get('texto')}")
    print("> ", end="", flush=True)


def chatear(host: str, puerto: int, usuario: str) -> int:
    """Sesión de chat interactiva. La usan este archivo y netsuite_cli.py."""
    try:
        cliente = ClienteChat(host, puerto, usuario, al_evento=mostrar)
        cliente.conectar()
    except Exception as exc:  # noqa: BLE001
        print(describir(exc, "Chat"), file=sys.stderr)
        return 1

    # Presencia por UDP: un latido cada pocos segundos mientras la sesión está abierta
    presencia = None
    try:
        presencia = ClientePresencia(config.UDP["host"] or host, config.UDP["puerto"], cliente.usuario)
    except Exception as exc:  # noqa: BLE001 - el chat funciona aunque no haya servidor UDP
        print(f"(Sin presencia UDP: {describir(exc)})")

    def latidos():
        while cliente.conectado and presencia:
            presencia.latido("en_linea")
            time.sleep(3)
    threading.Thread(target=latidos, daemon=True).start()

    print(f"Conectado a {host}:{puerto} como {cliente.usuario}. Escribe /salir para terminar.")
    try:
        while cliente.conectado:
            linea = input("> ").strip()
            if not linea:
                continue
            if linea == "/salir":
                break
            if linea == "/u":
                estados = presencia.estados if presencia else {}
                for nombre in cliente.usuarios:
                    print(f"  {nombre:<20} {estados.get(nombre, 'sin dato UDP').replace('_', ' ')}")
                continue
            try:
                if linea.startswith("/p "):
                    partes = linea.split(" ", 2)
                    if len(partes) < 3:
                        print("Uso: /p usuario texto")
                        continue
                    cliente.enviar(partes[2], para=partes[1])
                else:
                    cliente.enviar(linea)
            except (ValueError, OSError) as exc:
                print(describir(exc, "Chat"))
    except (KeyboardInterrupt, EOFError):
        print()
    finally:
        cliente.cerrar()
        if presencia:
            presencia.cerrar()
        print("Conexión cerrada.")
    return 0


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # acentos y eñes en la consola de Windows
    parser = argparse.ArgumentParser(description="Cliente de chat TCP de NetSuite")
    parser.add_argument("--host", default=config.TCP["host"] or "127.0.0.1")
    parser.add_argument("--puerto", type=int, default=config.TCP["puerto"])
    parser.add_argument("--usuario", required=True)
    args = parser.parse_args()
    return chatear(args.host, args.puerto, args.usuario)


if __name__ == "__main__":
    sys.exit(main())
