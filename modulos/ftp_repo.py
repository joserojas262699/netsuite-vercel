import ftplib
from io import BytesIO
import os

REPOSITORIO_FTP_MEMORIA = {
    "/archivos_ftp": {
        "manual_usuario.pdf": b"%PDF-1.4 contenido de prueba",
        "animacion_banner.gif": b"GIF89a contenido de prueba",
        "evidencia_camara.jpg": b"\xff\xd8\xff contenido de prueba",
        "diagrama_red.svg": b"<svg></svg>",
    }
}


def obtener_config_ftp() -> dict:
    puerto_raw = os.environ.get("FTP_PORT", "21")
    try:
        puerto = int(puerto_raw)
    except ValueError:
        puerto = 21

    return {
        "host": os.environ.get("FTP_HOST", ""),
        "user": os.environ.get("FTP_USER", ""),
        "password": os.environ.get("FTP_PASS", ""),
        "port": puerto,
    }


def _conectar_ftp(cfg: dict) -> ftplib.FTP:
    ftp = ftplib.FTP(timeout=10)
    ftp.connect(cfg["host"], cfg["port"])
    ftp.login(cfg["user"], cfg["password"])
    return ftp


def listar_ftp(ruta: str = "/archivos_ftp") -> dict:
    cfg = obtener_config_ftp()
    ruta_limpia = "/archivos_ftp"

    if cfg["host"] and cfg["user"] and cfg["password"]:
        try:
            with _conectar_ftp(cfg) as ftp:
                nombres = ftp.nlst()
                items = [{"nombre": n} for n in nombres]
                return {"ok": True, "ruta": f"...{ruta_limpia}/", "modo": "ftp_real", "items": items}
        except Exception:
            pass

    carpeta = REPOSITORIO_FTP_MEMORIA.get(ruta_limpia, {})
    items = [{"nombre": nombre} for nombre in carpeta.keys()]
    return {"ok": True, "ruta": f"...{ruta_limpia}/", "modo": "simulacion_vercel", "items": items}


def subir_archivo_ftp(nombre: str, datos_binarios: bytes) -> dict:
    nombre_limpio = os.path.basename((nombre or "").strip())
    if not nombre_limpio:
        return {"ok": False, "status": 400, "error": "Selecciona un archivo válido."}

    cfg = obtener_config_ftp()
    if cfg["host"] and cfg["user"] and cfg["password"]:
        try:
            with _conectar_ftp(cfg) as ftp:
                ftp.storbinary(f"STOR {nombre_limpio}", BytesIO(datos_binarios))
                return {"ok": True, "mensaje": f"Archivo '{nombre_limpio}' subido por FTP.", "modo": "ftp_real"}
        except Exception:
            pass

    carpeta = REPOSITORIO_FTP_MEMORIA.setdefault("/archivos_ftp", {})
    carpeta[nombre_limpio] = datos_binarios
    return {
        "ok": True,
        "mensaje": f"Archivo '{nombre_limpio}' subido a .../archivos_ftp/.",
        "modo": "simulacion_vercel",
    }