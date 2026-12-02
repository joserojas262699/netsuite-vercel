"""NetSuite por consola: menú principal con los mismos módulos que la interfaz web.

La web (app.py) y esta consola llaman exactamente a las mismas funciones de
modulos/. Es la prueba de que la lógica de red está separada de la interfaz.

    python netsuite_cli.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import config
from cliente_tcp import chatear
from modulos import cliente_http, correo, estado, ftp_repo, integrados, notificaciones, presencia_udp

VER_DIALOGO = {"activo": False}


# ------------------------------------------------------------ utilidades de consola

def pedir(texto: str, defecto: str = "") -> str:
    valor = input(f"{texto}{f' [{defecto}]' if defecto else ''}: ").strip()
    return valor or defecto


def resultado(datos: dict, exito: str | None = None) -> bool:
    """Imprime el resultado de cualquier módulo y, si se pidió, el diálogo del protocolo."""
    if VER_DIALOGO["activo"] and datos.get("registro"):
        registro = datos["registro"]
        print(f"\n  --- diálogo {registro['protocolo']} ---")
        if registro.get("conexion"):
            c = registro["conexion"]
            print(f"  {c['origen']} → {c['destino']}  {c.get('tls') or 'sin TLS'}")
        for linea in registro["lineas"]:
            print(f"  {linea['d'] if linea['d'] != 'N' else ' '} {linea['t']}")
        if registro.get("filtro"):
            print(f"  Filtro Wireshark: {registro['filtro']}")
        print()
    if datos.get("ok"):
        if exito:
            print(f"✓ {exito}")
        return True
    print(f"✗ {datos.get('error')}")
    return False


def menu(titulo: str, opciones: list[tuple[str, str]]) -> str:
    print(f"\n{titulo}")
    for clave, texto in opciones:
        print(f"  {clave}) {texto}")
    return input("> ").strip().lower()


# ------------------------------------------------------------ módulos

def modulo_chat() -> None:
    host = config.TCP["host"]
    if pedir("¿Buscar servidores en la red por UDP? (s/n)", "s").lower().startswith("s"):
        hallados = presencia_udp.descubrir().get("servidores", [])
        for i, s in enumerate(hallados, 1):
            print(f"  {i}) {s['ip']}  chat {s['tcp']}/tcp  presencia {s['udp']}/udp  ({s['ms']} ms)")
        if hallados:
            elegido = pedir("Número del servidor", "1")
            if elegido.isdigit() and 1 <= int(elegido) <= len(hallados):
                host = hallados[int(elegido) - 1]["ip"]
        else:
            print("  Nadie respondió al broadcast.")
    host = pedir("Servidor de chat", host or "127.0.0.1")
    chatear(host, config.TCP["puerto"], pedir("Tu nombre en el chat"))


def modulo_drive() -> None:
    ruta = "/"
    print("\nDrive (FTP). Comandos: ls, cd <carpeta>, subir <archivo>, bajar <nombre>, borrar <nombre>,")
    print("mkdir <nombre>, rmdir <nombre>, volver")
    while True:
        try:
            linea = input(f"ftp:{ruta}> ").strip()
        except EOFError:
            return
        comando, _, argumento = linea.partition(" ")
        argumento = argumento.strip()
        if comando in ("volver", "salir", "q"):
            return
        if comando == "ls":
            datos = ftp_repo.listar(ruta)
            if resultado(datos):
                for item in datos["items"]:
                    tamano = "carpeta" if item["tipo"] == "dir" else ftp_repo.tamano_legible(item["tamano"] or 0)
                    print(f"  {item['nombre']:<40} {tamano:>10}  {item['modificado'] or ''}")
        elif comando == "cd":
            destino = "/" if argumento in ("", "/") else (ruta.rsplit("/", 1)[0] or "/") if argumento == ".." \
                else (f"{ruta.rstrip('/')}/{argumento}")
            if resultado(ftp_repo.listar(destino)):
                ruta = ftp_repo.normalizar_ruta(destino)
        elif comando == "subir":
            archivo = Path(argumento).expanduser()
            if not archivo.is_file():
                print("✗ No existe ese archivo local.")
                continue
            resultado(ftp_repo.subir(ruta, archivo.name, archivo.read_bytes()), f"{archivo.name} subido.")
        elif comando == "bajar":
            datos = ftp_repo.descargar(ruta, argumento)
            if resultado(datos):
                destino = Path.cwd() / argumento
                destino.write_bytes(datos["datos"])
                print(f"✓ Guardado en {destino} ({ftp_repo.tamano_legible(len(datos['datos']))}).")
        elif comando in ("borrar", "rmdir"):
            if pedir(f"¿Eliminar {argumento}? (s/n)", "n").lower().startswith("s"):
                resultado(ftp_repo.eliminar(ruta, argumento, "dir" if comando == "rmdir" else "archivo"), "Eliminado.")
        elif comando == "mkdir":
            resultado(ftp_repo.crear_carpeta(ruta, argumento), "Carpeta creada.")
        elif comando:
            print("Comando desconocido.")


def modulo_correo() -> None:
    while True:
        opcion = menu("Correo", [("1", "Enviar correo (SMTP)"), ("2", "Bandeja por IMAP"), ("3", "Descargar por POP3"),
                                  ("0", "Volver")])
        if opcion == "1":
            para = pedir("Para")
            asunto = pedir("Asunto")
            print("Mensaje (termina con una línea que solo tenga un punto):")
            lineas = []
            while (linea := input()) != ".":
                lineas.append(linea)
            adjuntos = []
            for ruta in filter(None, (r.strip() for r in pedir("Adjuntos (rutas separadas por coma)").split(","))):
                archivo = Path(ruta).expanduser()
                if archivo.is_file():
                    adjuntos.append((archivo.name, archivo.read_bytes(), None))
                else:
                    print(f"  (se omite {ruta}: no existe)")
            datos = correo.enviar(para, asunto, "\n".join(lineas), adjuntos)
            if resultado(datos, datos.get("mensaje")):
                print("  Códigos: " + "  ".join(f"{p['paso']} {p['codigo']}" for p in datos["pasos"]))
        elif opcion == "2":
            datos = correo.carpetas()
            if not resultado(datos):
                continue
            print("  Carpetas: " + ", ".join(c["nombre"] for c in datos["carpetas"]))
            carpeta = pedir("Carpeta", "INBOX")
            filtro = pedir("Filtro (todos, no_leidos, leidos)", "todos")
            datos = correo.mensajes_imap(carpeta, filtro, pedir("Buscar texto"))
            if resultado(datos):
                for m in datos["mensajes"]:
                    marca = " " if m["leido"] else "●"
                    print(f"  {marca} {m['uid']:>5}  {m['fecha']:<16}  {m['de']['nombre'][:22]:<22}  {m['asunto'][:50]}")
                uid = pedir("UID para leer (vacío para volver)")
                if uid:
                    leido = correo.leer_imap(carpeta, uid)
                    if resultado(leido):
                        m = leido["mensaje"]
                        print(f"\n  {m['asunto']}\n  De: {m['de']['nombre']} <{m['de']['direccion']}>\n\n{m['cuerpo']}\n")
        elif opcion == "3":
            datos = correo.descargar_pop3(int(pedir("¿Cuántos mensajes?", "5")))
            if resultado(datos):
                for m in datos["mensajes"]:
                    print(f"  #{m['numero']:<4} {m['fecha']:<16}  {m['de']['nombre'][:22]:<22}  {m['asunto'][:50]}")
        elif opcion in ("0", ""):
            return


def modulo_http() -> None:
    metodo = pedir("Método (GET, POST, DELETE)", "GET").upper()
    url = pedir("URL", f"http://127.0.0.1:{config.APP['puerto']}/api/notas")
    cuerpo = pedir("Cuerpo JSON", '{"texto": "desde la consola"}') if metodo == "POST" else ""
    datos = cliente_http.peticion(metodo, url, cuerpo)
    if resultado(datos):
        print(f"  HTTP {datos['estado']} {datos['razon']}  ({datos['ms']} ms, {datos['bytes']} bytes)\n{datos['cuerpo']}")


def modulo_estado() -> None:
    datos = estado.revisar(None)
    for s in datos["servicios"]:
        destino = f"{s['host']}:{s['puerto']}" if s.get("host") else "sin configurar"
        extra = f"{s['ms']} ms" if "ms" in s else s.get("error", "")
        print(f"  {s['protocolo']:<5} {destino:<28} {s['estado']:<15} {extra}")
    if pedir("¿Enviar este reporte por correo? (s/n)", "n").lower().startswith("s"):
        resultado(notificaciones.reporte_estado(datos, usuario=os.environ.get("USERNAME") or os.environ.get("USER", "")),
                  "Reporte enviado.")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print("NetSuite: correo, drive y chat por consola.")
    arrancados = {k: v["puerto"] for k, v in integrados.arrancar().items() if "puerto" in v}
    if arrancados:
        print("Sin IP de servidor en el .env: se usan los servidores integrados en 127.0.0.1 "
              + ", ".join(f"{k.upper()} {p}" for k, p in arrancados.items()) + ".")
    acciones = {"1": modulo_chat, "2": modulo_drive, "3": modulo_correo, "4": modulo_http, "5": modulo_estado}
    try:
        while True:
            opcion = menu("Menú principal", [
                ("1", "Chat (TCP, presencia por UDP)"), ("2", "Drive (FTP)"), ("3", "Correo (SMTP, IMAP, POP3)"),
                ("4", "API REST (HTTP)"), ("5", "Estado de los servidores"),
                ("v", f"Ver diálogo del protocolo: {'sí' if VER_DIALOGO['activo'] else 'no'}"), ("0", "Salir"),
            ])
            if opcion == "0":
                return 0
            if opcion == "v":
                VER_DIALOGO["activo"] = not VER_DIALOGO["activo"]
            elif opcion in acciones:
                acciones[opcion]()
    except (KeyboardInterrupt, EOFError):
        print("\nHasta luego.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
