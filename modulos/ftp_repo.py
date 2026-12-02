"""Módulo 2: repositorio de archivos por FTP (cliente con ftplib).

Operaciones: listar carpetas y archivos, navegar rutas, subir (STOR), descargar
(RETR), eliminar (DELE / RMD) y crear carpetas (MKD). Todo en modo binario
(TYPE I), así que sirve igual para texto que para PDF, imágenes o ZIP.

Si no hay FTP_HOST configurado (por ejemplo en Vercel) se usa el modo demo: los
archivos se guardan en una carpeta del servidor web, sin protocolo FTP.
"""
from __future__ import annotations

import ftplib
import io
import shutil
from datetime import datetime, timezone
from pathlib import Path

import config
from modulos.errores import respuesta_error
from modulos.registro import FTPRegistrado, Registro

_INVALIDOS = set('<>:"|?*')


def modo() -> str:
    return "real" if (config.FTP["host"] and config.FTP["usuario"]) else "demo"


# ------------------------------------------------------------ validaciones

def normalizar_ruta(ruta: str | None) -> str:
    ruta = (ruta or "/").replace("\\", "/").strip()
    if any(ord(c) < 32 for c in ruta):
        raise ValueError("La ruta contiene caracteres no válidos.")
    partes = [p for p in ruta.split("/") if p not in ("", ".")]
    if ".." in partes:
        raise ValueError("La ruta no puede salir de la carpeta raíz (..).")
    return "/" + "/".join(partes)


def validar_nombre(nombre: str | None) -> str:
    nombre = (nombre or "").strip()
    if not nombre:
        raise ValueError("Falta el nombre del archivo o carpeta.")
    if nombre in (".", "..") or "/" in nombre or "\\" in nombre:
        raise ValueError("El nombre no puede contener / ni \\.")
    if any(ord(c) < 32 for c in nombre) or _INVALIDOS & set(nombre):
        raise ValueError('El nombre no puede contener < > : " | ? *')
    if len(nombre) > 150:
        raise ValueError("El nombre admite máximo 150 caracteres.")
    return nombre


def tamano_legible(bytes_: int) -> str:
    if bytes_ < 1024:
        return f"{bytes_} B"
    if bytes_ < 1024 ** 2:
        return f"{bytes_ / 1024:.1f} KB"
    return f"{bytes_ / 1024 ** 2:.1f} MB"


# ------------------------------------------------------------ sesión FTP real

def _conectar(registro: Registro) -> ftplib.FTP:
    cfg = config.FTP
    ftp = FTPRegistrado(registro, timeout=cfg["timeout"], encoding="utf-8")
    ftp.connect(cfg["host"], cfg["puerto"])          # 220 bienvenida
    registro.anotar_conexion(ftp.sock, cfg["host"])
    try:
        ftp.login(cfg["usuario"], cfg["password"])   # USER / PASS → 230
    except BaseException:
        _cerrar(ftp)                                 # no dejar el socket abierto si falla el login
        raise
    ftp.set_pasv(cfg["pasivo"])
    return ftp


def _cerrar(ftp: ftplib.FTP) -> None:
    try:
        ftp.quit()                                   # QUIT → 221
    except (OSError, EOFError, ftplib.Error):
        ftp.close()


def _ejecutar(accion) -> dict:
    """Abre la sesión, ejecuta la acción y la cierra, pase lo que pase."""
    registro = Registro("FTP")
    ftp = None
    try:
        ftp = _conectar(registro)
        resultado = accion(ftp, registro)
        _cerrar(ftp)
        ftp = None
        resultado.update(ok=True, modo="real", registro=registro.como_dict(), **_datos_servidor())
        return resultado
    except Exception as exc:  # noqa: BLE001 - toda falla de red se reporta a la interfaz
        if ftp is not None:
            _cerrar(ftp)
        es_550 = isinstance(exc, ftplib.error_perm) and str(exc).startswith("550")
        return respuesta_error(exc, "FTP", registro, status=404 if es_550 else 502)


def _datos_servidor() -> dict:
    if modo() == "demo":
        return {"servidor": None, "usuario_ftp": None}
    return {"servidor": f"{config.FTP['host']}:{config.FTP['puerto']}", "usuario_ftp": config.FTP["usuario"]}


def _fecha_mlsd(valor: str | None) -> str | None:
    if not valor:
        return None
    try:
        fecha = datetime.strptime(valor[:14], "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return fecha.astimezone(config.ZONA).strftime("%Y-%m-%d %H:%M")


def _listar_basico(ftp: ftplib.FTP) -> list[dict]:
    """Para servidores sin MLSD: NLST + SIZE (si SIZE falla, es una carpeta)."""
    ftp.voidcmd("TYPE I")
    items = []
    for nombre in ftp.nlst():
        nombre = nombre.rsplit("/", 1)[-1]
        if nombre in (".", ".."):
            continue
        try:
            items.append({"nombre": nombre, "tipo": "archivo", "tamano": ftp.size(nombre), "modificado": None})
        except ftplib.error_perm:
            items.append({"nombre": nombre, "tipo": "dir", "tamano": None, "modificado": None})
    return items


# ------------------------------------------------------------ modo demo

def _carpeta_demo() -> Path:
    base = Path("/tmp/netsuite_ftp_demo") if config.EN_VERCEL else config.RAIZ / "archivos_demo"
    base.mkdir(parents=True, exist_ok=True)
    return base.resolve()


def _ruta_demo(ruta: str, nombre: str | None = None) -> Path:
    base = _carpeta_demo()
    destino = (base / ruta.lstrip("/") / (nombre or "")).resolve()
    if destino != base and base not in destino.parents:
        raise ValueError("Ruta fuera del repositorio.")
    return destino


def _registro_demo() -> Registro:
    registro = Registro("FTP")
    registro.nota("Modo demo: no hay FTP_HOST configurado. Los archivos se guardan en el servidor web, "
                  "sin protocolo FTP. Ejecuta servidor_ftp.py y configura FTP_HOST para la versión real.")
    return registro


def _demo(accion) -> dict:
    try:
        resultado = accion()
    except FileNotFoundError:
        return {"ok": False, "status": 404, "error": "FTP: el archivo o la carpeta no existe."}
    except OSError as exc:
        return respuesta_error(exc, "FTP", status=500)
    except ValueError as exc:
        return respuesta_error(exc, "FTP")
    resultado.update(ok=True, modo="demo", registro=_registro_demo().como_dict(), **_datos_servidor())
    return resultado


# ------------------------------------------------------------ operaciones públicas

def listar(ruta: str | None = "/") -> dict:
    try:
        ruta = normalizar_ruta(ruta)
    except ValueError as exc:
        return respuesta_error(exc, "FTP")

    if modo() == "demo":
        def demo():
            carpeta = _ruta_demo(ruta)
            if not carpeta.is_dir():
                raise FileNotFoundError(ruta)
            items = []
            for p in carpeta.iterdir():
                info = p.stat()
                items.append({
                    "nombre": p.name,
                    "tipo": "dir" if p.is_dir() else "archivo",
                    "tamano": None if p.is_dir() else info.st_size,
                    "modificado": datetime.fromtimestamp(info.st_mtime, config.ZONA).strftime("%Y-%m-%d %H:%M"),
                })
            items.sort(key=lambda i: (i["tipo"] != "dir", i["nombre"].lower()))
            return {"ruta": ruta, "items": items}
        return _demo(demo)

    def accion(ftp, registro):
        ftp.cwd(ruta)                                              # CWD → 250
        try:
            items = []
            for nombre, hechos in ftp.mlsd(facts=["type", "size", "modify"]):  # MLSD (RFC 3659)
                tipo = hechos.get("type", "")
                if tipo in ("cdir", "pdir") or nombre in (".", ".."):
                    continue
                items.append({
                    "nombre": nombre,
                    "tipo": "dir" if tipo == "dir" else "archivo",
                    "tamano": int(hechos["size"]) if hechos.get("size", "").isdigit() else None,
                    "modificado": _fecha_mlsd(hechos.get("modify")),
                })
        except ftplib.error_perm as exc:
            if not str(exc).startswith(("500", "502")):
                raise
            items = _listar_basico(ftp)
        items.sort(key=lambda i: (i["tipo"] != "dir", i["nombre"].lower()))
        return {"ruta": ruta, "items": items}

    return _ejecutar(accion)


def subir(ruta: str | None, nombre: str | None, datos: bytes) -> dict:
    try:
        ruta, nombre = normalizar_ruta(ruta), validar_nombre(nombre)
    except ValueError as exc:
        return respuesta_error(exc, "FTP")
    mensaje = f"'{nombre}' subido ({tamano_legible(len(datos))})."

    if modo() == "demo":
        def demo():
            carpeta = _ruta_demo(ruta)
            if not carpeta.is_dir():
                raise FileNotFoundError(ruta)
            _ruta_demo(ruta, nombre).write_bytes(datos)
            return {"mensaje": mensaje, "nombre": nombre}
        return _demo(demo)

    def accion(ftp, registro):
        ftp.cwd(ruta)
        respuesta = ftp.storbinary(f"STOR {nombre}", io.BytesIO(datos))   # TYPE I, PASV, STOR → 226
        registro.nota(f"[{len(datos)} bytes enviados por la conexión de datos]")
        return {"mensaje": mensaje, "nombre": nombre, "respuesta": respuesta}

    return _ejecutar(accion)


def descargar(ruta: str | None, nombre: str | None) -> dict:
    """Devuelve {"ok", "datos": bytes, "nombre", "registro"}."""
    try:
        ruta, nombre = normalizar_ruta(ruta), validar_nombre(nombre)
    except ValueError as exc:
        return respuesta_error(exc, "FTP")

    if modo() == "demo":
        def demo():
            archivo = _ruta_demo(ruta, nombre)
            if not archivo.is_file():
                raise FileNotFoundError(nombre)
            return {"datos": archivo.read_bytes(), "nombre": nombre}
        return _demo(demo)

    def accion(ftp, registro):
        ftp.cwd(ruta)
        buffer = io.BytesIO()
        respuesta = ftp.retrbinary(f"RETR {nombre}", buffer.write)       # RETR → 226
        registro.nota(f"[{buffer.tell()} bytes recibidos por la conexión de datos]")
        return {"datos": buffer.getvalue(), "nombre": nombre, "respuesta": respuesta}

    return _ejecutar(accion)


def eliminar(ruta: str | None, nombre: str | None, tipo: str = "archivo") -> dict:
    try:
        ruta, nombre = normalizar_ruta(ruta), validar_nombre(nombre)
    except ValueError as exc:
        return respuesta_error(exc, "FTP")
    es_carpeta = tipo == "dir"
    mensaje = f"{'Carpeta' if es_carpeta else 'Archivo'} '{nombre}' eliminado."

    if modo() == "demo":
        def demo():
            objetivo = _ruta_demo(ruta, nombre)
            if es_carpeta:
                if any(objetivo.iterdir()):
                    raise ValueError("La carpeta no está vacía.")
                objetivo.rmdir()
            else:
                if not objetivo.is_file():
                    raise FileNotFoundError(nombre)
                objetivo.unlink()
            return {"mensaje": mensaje}
        return _demo(demo)

    def accion(ftp, registro):
        ftp.cwd(ruta)
        respuesta = ftp.rmd(nombre) if es_carpeta else ftp.delete(nombre)  # RMD / DELE → 250
        return {"mensaje": mensaje, "respuesta": respuesta}

    return _ejecutar(accion)


def crear_carpeta(ruta: str | None, nombre: str | None) -> dict:
    try:
        ruta, nombre = normalizar_ruta(ruta), validar_nombre(nombre)
    except ValueError as exc:
        return respuesta_error(exc, "FTP")
    mensaje = f"Carpeta '{nombre}' creada."

    if modo() == "demo":
        def demo():
            _ruta_demo(ruta, nombre).mkdir()
            return {"mensaje": mensaje}
        return _demo(demo)

    def accion(ftp, registro):
        ftp.cwd(ruta)
        respuesta = ftp.mkd(nombre)                                        # MKD → 257
        return {"mensaje": mensaje, "respuesta": respuesta}

    return _ejecutar(accion)


def vaciar_demo() -> None:
    """Solo para pruebas."""
    shutil.rmtree(_carpeta_demo(), ignore_errors=True)
