import ftplib
from io import BytesIO
import os
from pathlib import Path


def _obtener_carpeta_local() -> Path:
    # En Vercel se usa /tmp porque el sistema de archivos del proyecto es de solo lectura
    if os.environ.get("VERCEL") or os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
        base = Path("/tmp")
    else:
        base = Path(__file__).resolve().parent.parent

    carpeta = base / "archivos_ftp"
    carpeta.mkdir(parents=True, exist_ok=True)
    return carpeta


def obtener_config_ftp() -> dict:
    puerto_raw = os.environ.get("FTP_PORT", "21")
    try:
        puerto = int(puerto_raw)
    except ValueError:
        puerto = 21

    return {
        "host": os.environ.get("FTP_HOST", "").strip(),
        "user": os.environ.get("FTP_USER", "").strip(),
        "password": os.environ.get("FTP_PASS", "").strip(),
        "port": puerto,
    }


def _tiene_ftp_configurado(cfg: dict) -> bool:
    return bool(cfg["host"] and cfg["user"] and cfg["password"])


def _conectar_ftp(cfg: dict) -> ftplib.FTP:
    ftp = ftplib.FTP(timeout=8)
    ftp.connect(cfg["host"], cfg["port"])
    ftp.login(cfg["user"], cfg["password"])
    return ftp


def listar_ftp() -> dict:
    try:
        carpeta_local = _obtener_carpeta_local()
        archivos_locales = sorted(
            p.name for p in carpeta_local.iterdir() if p.is_file()
        )

        cfg = obtener_config_ftp()
        nombres_finales = list(archivos_locales)

        if _tiene_ftp_configurado(cfg):
            try:
                with _conectar_ftp(cfg) as ftp:
                    remotos = [os.path.basename(n) for n in ftp.nlst() if n]
                    nombres_finales = sorted(set(archivos_locales + remotos))
            except Exception:
                # Si el servidor FTP externo no responde o rechaza conexión, sigue devolviendo los locales
                pass

        return {
            "ok": True,
            "ruta": ".../archivos_ftp/",
            "items": [{"nombre": nombre} for nombre in nombres_finales],
        }
    except Exception as exc:
        return {
            "ok": False,
            "status": 500,
            "error": f"No se pudo listar el repositorio FTP: {exc}",
            "items": [],
        }


def subir_archivo_ftp(nombre: str, datos_binarios: bytes) -> dict:
    try:
        nombre_limpio = os.path.basename((nombre or "").strip())
        if not nombre_limpio:
            return {"ok": False, "status": 400, "error": "Selecciona un archivo válido."}

        if not datos_binarios:
            return {"ok": False, "status": 400, "error": "El archivo está vacío."}

        carpeta_local = _obtener_carpeta_local()
        destino = carpeta_local / nombre_limpio
        destino.write_bytes(datos_binarios)

        cfg = obtener_config_ftp()
        if _tiene_ftp_configurado(cfg):
            try:
                with _conectar_ftp(cfg) as ftp:
                    ftp.storbinary(f"STOR {nombre_limpio}", BytesIO(datos_binarios))
            except Exception:
                pass

        return {
            "ok": True,
            "mensaje": f"Archivo '{nombre_limpio}' guardado en .../archivos_ftp/.",
            "nombre": nombre_limpio,
        }
    except Exception as exc:
        return {
            "ok": False,
            "status": 500,
            "error": f"Error al subir archivo: {exc}",
        }


def obtener_ruta_descarga_ftp(nombre: str) -> tuple[bool, str | Path]:
    try:
        nombre_limpio = os.path.basename((nombre or "").strip())
        if not nombre_limpio:
            return False, "Nombre de archivo inválido."

        carpeta_local = _obtener_carpeta_local()
        ruta_archivo = carpeta_local / nombre_limpio

        if ruta_archivo.exists() and ruta_archivo.is_file():
            return True, ruta_archivo

        cfg = obtener_config_ftp()
        if _tiene_ftp_configurado(cfg):
            try:
                buffer = BytesIO()
                with _conectar_ftp(cfg) as ftp:
                    ftp.retrbinary(f"RETR {nombre_limpio}", buffer.write)
                contenido = buffer.getvalue()
                if contenido:
                    ruta_archivo.write_bytes(contenido)
                    return True, ruta_archivo
            except Exception:
                pass

        return False, f"El archivo '{nombre_limpio}' no existe en .../archivos_ftp/."
    except Exception as exc:
        return False, f"Error al preparar descarga: {exc}"