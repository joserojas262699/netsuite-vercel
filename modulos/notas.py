"""API REST local de ejemplo (/api/notas) para probar el cliente HTTP.

Guarda notas en memoria y responde en JSON o en XML (?formato=xml).
Acepta notas nuevas en JSON o XML:
    {"autor": "yahir", "texto": "Revisar firewall"}
    <nota><autor>yahir</autor><texto>Revisar firewall</texto></nota>
"""
from __future__ import annotations

import threading
import xml.etree.ElementTree as ET

import config

MAX_NOTAS = 50
MAX_TEXTO = 500

_bloqueo = threading.Lock()
_siguiente = 3
_notas: list[dict] = [
    {"id": 1, "autor": "sistema", "texto": "Puerto del chat: 5050/TCP", "creada": "2026-12-01 09:00"},
    {"id": 2, "autor": "sistema", "texto": "Rango pasivo FTP: 60000-60010", "creada": "2026-12-01 09:05"},
]


def listar() -> list[dict]:
    with _bloqueo:
        return [dict(n) for n in _notas]


def obtener(nota_id: int) -> dict | None:
    with _bloqueo:
        return next((dict(n) for n in _notas if n["id"] == nota_id), None)


def crear(datos: dict) -> dict:
    global _siguiente
    texto = str(datos.get("texto") or "").strip()
    autor = str(datos.get("autor") or "anónimo").strip()[:30]
    if not texto:
        raise ValueError("El campo 'texto' es obligatorio.")
    if len(texto) > MAX_TEXTO:
        raise ValueError(f"El texto admite máximo {MAX_TEXTO} caracteres.")
    with _bloqueo:
        nota = {"id": _siguiente, "autor": autor, "texto": texto,
                "creada": config.ahora().strftime("%Y-%m-%d %H:%M")}
        _siguiente += 1
        _notas.append(nota)
        del _notas[:-MAX_NOTAS]
        return dict(nota)


def eliminar(nota_id: int) -> bool:
    with _bloqueo:
        for i, nota in enumerate(_notas):
            if nota["id"] == nota_id:
                del _notas[i]
                return True
    return False


def desde_xml(texto: str) -> dict:
    try:
        raiz = ET.fromstring(texto)
    except ET.ParseError as exc:
        raise ValueError(f"XML no válido: {exc}") from exc
    return {"autor": raiz.findtext("autor"), "texto": raiz.findtext("texto")}


def a_xml(contenido: list[dict] | dict) -> str:
    def nota_xml(padre, nota):
        elemento = ET.SubElement(padre, "nota", id=str(nota["id"]))
        for campo in ("autor", "texto", "creada"):
            ET.SubElement(elemento, campo).text = str(nota.get(campo, ""))

    if isinstance(contenido, list):
        raiz = ET.Element("notas", total=str(len(contenido)))
        for nota in contenido:
            nota_xml(raiz, nota)
    else:
        raiz = ET.Element("respuesta")
        nota_xml(raiz, contenido)
    return '<?xml version="1.0" encoding="UTF-8"?>' + ET.tostring(raiz, encoding="unicode")
