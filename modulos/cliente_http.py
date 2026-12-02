"""Módulo extra (bono +5%): cliente REST sobre HTTP con http.client.

Hace peticiones GET, POST y DELETE a cualquier API (la API local de notas de
esta misma app o una pública), envía y recibe JSON o XML, y registra la
petición y la respuesta tal como viajan: línea de inicio, encabezados y cuerpo.
"""
from __future__ import annotations

import http.client
import json
import ssl
import time
import urllib.parse
import xml.dom.minidom
import xml.etree.ElementTree as ET

import config
from modulos.errores import respuesta_error
from modulos.registro import Registro

METODOS = ("GET", "POST", "DELETE")


def _formatear(texto: str, tipo: str) -> tuple[str, str]:
    limpio = texto.strip()
    if "json" in tipo or limpio[:1] in ("{", "["):
        try:
            return "json", json.dumps(json.loads(limpio), indent=2, ensure_ascii=False)
        except json.JSONDecodeError:
            pass
    if "xml" in tipo or limpio.startswith("<?xml"):
        try:
            bonito = xml.dom.minidom.parseString(limpio.encode("utf-8")).toprettyxml(indent="  ")
            return "xml", "\n".join(l for l in bonito.splitlines() if l.strip())
        except Exception:  # noqa: BLE001 - si no es XML válido se muestra como texto
            pass
    return "texto", texto


def peticion(metodo: str, url: str, cuerpo: str = "", formato: str = "json", base: str | None = None) -> dict:
    registro = Registro("HTTP")
    conexion = None
    try:
        metodo = (metodo or "GET").upper()
        if metodo not in METODOS:
            raise ValueError(f"Método no permitido: {metodo}. Usa GET, POST o DELETE.")
        url = (url or "").strip()
        if url.startswith("/"):
            if not base:
                raise ValueError("Falta la dirección base para la API local.")
            url = base.rstrip("/") + url
        partes = urllib.parse.urlsplit(url)
        if partes.scheme not in ("http", "https") or not partes.hostname:
            raise ValueError("La URL debe empezar con http:// o https:// e incluir un servidor.")
        segura = partes.scheme == "https"
        puerto = partes.port or (443 if segura else 80)
        ruta = (partes.path or "/") + (f"?{partes.query}" if partes.query else "")

        encabezados = {
            "Host": partes.netloc,
            "User-Agent": "NetSuite/2.0 (Python http.client)",
            "Accept": "application/json, application/xml;q=0.9, */*;q=0.5",
            "Connection": "close",
        }
        datos = None
        if metodo == "POST":
            cuerpo = (cuerpo or "").strip()
            if formato == "xml":
                try:
                    ET.fromstring(cuerpo)
                except ET.ParseError as exc:
                    raise ValueError(f"El cuerpo no es XML válido ({exc}).") from exc
                encabezados["Content-Type"] = "application/xml; charset=utf-8"
            else:
                try:
                    json.loads(cuerpo or "{}")
                except json.JSONDecodeError as exc:
                    raise ValueError(f"El cuerpo no es JSON válido (línea {exc.lineno}, columna {exc.colno}).") from exc
                cuerpo = cuerpo or "{}"
                encabezados["Content-Type"] = "application/json; charset=utf-8"
            datos = cuerpo.encode("utf-8")
            encabezados["Content-Length"] = str(len(datos))

        timeout = config.HTTP["timeout"]
        if segura:
            conexion = http.client.HTTPSConnection(partes.hostname, puerto, timeout=timeout,
                                                   context=ssl.create_default_context())
        else:
            conexion = http.client.HTTPConnection(partes.hostname, puerto, timeout=timeout)

        inicio = time.perf_counter()
        conexion.connect()                                   # 3-way handshake (y TLS si es https)
        registro.anotar_conexion(conexion.sock, partes.hostname)
        conexion.putrequest(metodo, ruta, skip_host=True, skip_accept_encoding=True)
        for nombre, valor in encabezados.items():
            conexion.putheader(nombre, valor)
        conexion.endheaders(datos)

        registro.cliente(f"{metodo} {ruta} HTTP/1.1")
        for nombre, valor in encabezados.items():
            registro.cliente(f"{nombre}: {valor}")
        registro.cliente("")
        if datos:
            for linea in cuerpo.splitlines()[:20]:
                registro.cliente(linea)

        respuesta = conexion.getresponse()
        limite = config.HTTP["max_respuesta_kb"] * 1024
        crudo = respuesta.read(limite + 1)
        recortado = len(crudo) > limite
        crudo = crudo[:limite]
        ms = round((time.perf_counter() - inicio) * 1000, 1)

        version = "1.1" if respuesta.version == 11 else "1.0"
        registro.servidor(f"HTTP/{version} {respuesta.status} {respuesta.reason}")
        for nombre, valor in respuesta.getheaders():
            registro.servidor(f"{nombre}: {valor}")
        registro.servidor("")

        tipo = respuesta.getheader("Content-Type", "") or ""
        juego = respuesta.headers.get_content_charset() or "utf-8"
        texto = crudo.decode(juego, errors="replace")
        for linea in texto.splitlines()[:20]:
            registro.servidor(linea)
        if recortado:
            registro.nota(f"[respuesta recortada a {config.HTTP['max_respuesta_kb']} KB]")
        formato_respuesta, bonito = _formatear(texto, tipo.lower())

        return {
            "ok": True,
            "metodo": metodo,
            "url": url,
            "estado": respuesta.status,
            "razon": respuesta.reason,
            "ms": ms,
            "bytes": len(crudo),
            "tipo": tipo,
            "formato": formato_respuesta,
            "cuerpo": bonito,
            "encabezados": [[n, v] for n, v in respuesta.getheaders()],
            "registro": registro.como_dict(),
        }
    except Exception as exc:  # noqa: BLE001
        return respuesta_error(exc, "HTTP", registro)
    finally:
        if conexion is not None:
            conexion.close()
