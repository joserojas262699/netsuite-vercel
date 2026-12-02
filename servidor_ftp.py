"""Servidor FTP de laboratorio (para la demo del Módulo 2 entre dos equipos).

Usa pyftpdlib. Las credenciales y la carpeta compartida salen del .env
(FTP_USER, FTP_PASS, FTP_ROOT). Cada cliente se atiende en su propio hilo.

Uso:
    python servidor_ftp.py                  # 0.0.0.0:21 (o FTP_PORT del .env)
    python servidor_ftp.py --puerto 2121    # en Linux/macOS los puertos < 1024 requieren sudo

Firewall: abre el puerto de control (21) y el rango pasivo (FTP_PASSIVE_PORTS,
por defecto 60000-60010), que es por donde viajan los datos de cada archivo.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import config

try:
    from pyftpdlib.authorizers import DummyAuthorizer
    from pyftpdlib.handlers import FTPHandler
    from pyftpdlib.servers import ThreadedFTPServer
except ImportError:
    print("Falta pyftpdlib. Instálalo con: pip install -r requirements.txt", file=sys.stderr)
    sys.exit(1)


class ManejadorNetSuite(FTPHandler):
    banner = "NetSuite FTP listo."

    def on_login(self, username):
        print(f"+ {username} inició sesión desde {self.remote_ip}:{self.remote_port}", flush=True)

    def on_file_received(self, file):
        print(f"  recibido: {Path(file).name}", flush=True)

    def on_file_sent(self, file):
        print(f"  enviado: {Path(file).name}", flush=True)

    def on_disconnect(self):
        print(f"- desconexión de {self.remote_ip}:{self.remote_port}", flush=True)


def _rango(texto: str) -> range:
    inicio, _, fin = texto.partition("-")
    return range(int(inicio), int(fin or inicio) + 1)


def main() -> int:
    cfg = config.FTP
    parser = argparse.ArgumentParser(description="Servidor FTP de laboratorio de NetSuite")
    parser.add_argument("--host", default=cfg["escucha"])
    parser.add_argument("--puerto", type=int, default=cfg["puerto"])
    parser.add_argument("--carpeta", default=cfg["carpeta_servidor"])
    args = parser.parse_args()

    if not cfg["usuario"] or not cfg["password"]:
        print("Define FTP_USER y FTP_PASS en el archivo .env antes de iniciar el servidor.", file=sys.stderr)
        return 1

    carpeta = Path(args.carpeta).resolve()
    carpeta.mkdir(parents=True, exist_ok=True)

    autorizador = DummyAuthorizer()
    # e=cambiar dir, l=listar, r=descargar, a=anexar, d=borrar, f=renombrar, m=crear dir, w=subir, M=permisos, T=fecha
    autorizador.add_user(cfg["usuario"], cfg["password"], str(carpeta), perm="elradfmwMT",
                         msg_login="Bienvenido al repositorio NetSuite.", msg_quit="Hasta luego.")

    ManejadorNetSuite.authorizer = autorizador
    ManejadorNetSuite.passive_ports = _rango(cfg["puertos_pasivos"])

    try:
        servidor = ThreadedFTPServer((args.host, args.puerto), ManejadorNetSuite)
    except OSError as exc:
        print(f"No se pudo abrir {args.host}:{args.puerto}: {exc.strerror or exc}", file=sys.stderr)
        return 1
    servidor.max_cons = 64
    servidor.max_cons_per_ip = 10

    print(f"Servidor FTP en {args.host}:{args.puerto}, carpeta {carpeta}")
    print(f"Puertos pasivos {cfg['puertos_pasivos']}. Ctrl+C para detener.")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        servidor.close_all()
        print("Servidor FTP detenido.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
