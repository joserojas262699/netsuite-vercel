"""Envío automatizado de notificaciones y reportes por correo (Módulo 3, SMTP).

El programa arma y manda estos correos solo, sin que nadie los redacte:
- Reporte de estado de la red: qué servidores responden, con un CSV adjunto.
- Aviso de archivo nuevo en Drive: quién lo subió, dónde y cuánto pesa.
- Historial del chat: el registro de la conversación como adjunto .txt.

Todos usan correo.enviar(), así que pasan por el mismo diálogo SMTP con TLS y
la misma validación de códigos de respuesta.
"""
from __future__ import annotations

import csv
import io

import config
from modulos import correo
from modulos.errores import respuesta_error

ETIQUETAS = {"activo": "Responde", "caido": "Sin respuesta", "demo": "Modo demo", "sin_configurar": "Sin configurar"}


def _destino(para: str | None) -> str:
    destino = (para or "").strip() or config.CORREO["notificar_a"]
    if not destino:
        raise ValueError("No hay a quién enviar el aviso: define NOTIFY_TO o EMAIL_USER.")
    return destino


def reporte_estado(estado: dict, para: str | None = None, usuario: str = "") -> dict:
    """Manda por correo la tabla de servidores que muestra el panel de Inicio."""
    try:
        destino = _destino(para)
    except ValueError as exc:
        return respuesta_error(exc, "Reporte")
    servicios = estado.get("servicios", [])
    responden = sum(1 for s in servicios if s.get("estado") == "activo")
    hora = config.ahora().strftime("%d/%m/%Y %H:%M")

    filas = []
    for s in servicios:
        destino_srv = f"{s['host']}:{s['puerto']}" if s.get("host") else "sin configurar"
        latencia = f"{s['ms']} ms" if s.get("ms") is not None else "-"
        filas.append((s["protocolo"], destino_srv, ETIQUETAS.get(s["estado"], s["estado"]), latencia, s.get("error", "")))

    ancho = max(len(f[1]) for f in filas) if filas else 10
    lineas = [f"Reporte de red generado por NetSuite el {hora}" + (f" a petición de {usuario}" if usuario else "") + ".", "",
              f"{responden} de {len(servicios)} servicios responden.", ""]
    for protocolo, destino_srv, etiqueta, latencia, error in filas:
        lineas.append(f"  {protocolo:<5} {destino_srv:<{ancho}}  {etiqueta:<14} {latencia}")
        if error:
            lineas.append(f"        {error}")
    equipo = estado.get("equipo", {})
    lineas += ["", f"Servidor web: {equipo.get('servidor', '?')} ({equipo.get('ip_servidor') or 'sin IP local'}), "
                   f"entorno {equipo.get('entorno', '?')}.", "", "Se adjunta la misma tabla en CSV."]

    tabla = io.StringIO()
    escritor = csv.writer(tabla)
    escritor.writerow(["protocolo", "destino", "estado", "latencia", "error"])
    escritor.writerows(filas)

    return correo.enviar(
        destino, f"Reporte de red NetSuite: {responden} de {len(servicios)} servicios responden",
        "\n".join(lineas), [("estado_red.csv", tabla.getvalue().encode("utf-8"), "text/csv")],
    )


def aviso_archivo(nombre: str, ruta: str, bytes_: int, usuario: str, para: str | None = None) -> dict:
    """Avisa por correo que alguien subió un archivo al Drive (FTP)."""
    try:
        destino = _destino(para)
    except ValueError as exc:
        return respuesta_error(exc, "Aviso")
    carpeta = ruta if ruta.endswith("/") else ruta + "/"
    cuerpo = (f"{usuario} subió «{nombre}» ({bytes_:,} bytes) a la carpeta {carpeta} del Drive "
              f"el {config.ahora():%d/%m/%Y a las %H:%M}.\n\n"
              f"Servidor FTP: {config.FTP['host'] or 'modo demo'}:{config.FTP['puerto']}.\n"
              "Este aviso lo envió NetSuite de forma automática.")
    return correo.enviar(destino, f"Nuevo archivo en Drive: {nombre}", cuerpo)


def historial_chat(texto: str, usuario: str, para: str | None = None) -> dict:
    """Manda el historial del chat como reporte con el .txt adjunto."""
    try:
        destino = _destino(para)
    except ValueError as exc:
        return respuesta_error(exc, "Historial")
    mensajes = sum(1 for linea in texto.splitlines() if linea.startswith("["))
    nombre = f"historial_chat_{config.ahora():%Y%m%d_%H%M}.txt"
    cuerpo = (f"Historial del chat exportado por {usuario}: {mensajes} líneas registradas.\n"
              "El archivo adjunto tiene la conversación completa en UTF-8.")
    return correo.enviar(destino, "Historial del chat NetSuite", cuerpo, [(nombre, texto.encode("utf-8"), "text/plain")])
