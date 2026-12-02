"""Protocolo de aplicación del chat (lo usan el servidor y todos los clientes).

Formato de trama: un objeto JSON codificado en UTF-8 y terminado en "\\n".

    {"tipo": "mensaje", "texto": "Hola, ¿cómo están?", "ref": 3}\\n

TCP entrega un flujo continuo de bytes, no mensajes: un solo recv() puede traer
media trama o tres tramas pegadas. La clase Lector acumula los bytes y solo
entrega tramas completas, así nunca se mezclan ni se cortan los mensajes.

Tipos que envía el cliente:  hola, mensaje, privado, usuarios, adios
Tipos que envía el servidor: bienvenida, error, mensaje, privado, ack, usuarios, sistema
"""
from __future__ import annotations

import json

import config

SEPARADOR = b"\n"
MAX_TRAMA = 16 * 1024      # bytes por trama; más que eso se considera abuso
MAX_TEXTO = 1000           # caracteres por mensaje
MAX_USUARIO = 20


def codificar(tipo: str, **campos) -> bytes:
    trama = {"tipo": tipo, **campos}
    return json.dumps(trama, ensure_ascii=False).encode("utf-8") + SEPARADOR


def hora() -> str:
    return config.ahora().strftime("%H:%M:%S")


class Lector:
    """Convierte el flujo de bytes de TCP en tramas JSON completas."""

    def __init__(self):
        self._buffer = bytearray()

    def alimentar(self, datos: bytes) -> list[dict]:
        self._buffer.extend(datos)
        tramas = []
        while True:
            fin = self._buffer.find(SEPARADOR)
            if fin == -1:
                break
            linea = bytes(self._buffer[:fin])
            del self._buffer[: fin + 1]
            if not linea.strip():
                continue
            try:
                trama = json.loads(linea.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                tramas.append({"tipo": "invalida", "bytes": len(linea)})
                continue
            if isinstance(trama, dict) and isinstance(trama.get("tipo"), str):
                tramas.append(trama)
            else:
                tramas.append({"tipo": "invalida", "bytes": len(linea)})
        if len(self._buffer) > MAX_TRAMA:
            self._buffer.clear()
            raise ValueError("Trama demasiado grande o sin separador de línea.")
        return tramas


def validar_usuario(nombre: str) -> str:
    nombre = (nombre or "").strip()
    if not nombre:
        raise ValueError("Escribe un nombre de usuario.")
    if len(nombre) > MAX_USUARIO:
        raise ValueError(f"El nombre admite máximo {MAX_USUARIO} caracteres.")
    if not all(c.isalnum() or c in "._-" for c in nombre):
        raise ValueError("Usa solo letras, números, punto, guion o guion bajo en el nombre.")
    if nombre.lower() in {"todos", "sistema", "servidor"}:
        raise ValueError("Ese nombre está reservado.")
    return nombre


def validar_texto(texto: str) -> str:
    texto = (texto or "").strip()
    if not texto:
        raise ValueError("El mensaje está vacío.")
    if len(texto) > MAX_TEXTO:
        raise ValueError(f"El mensaje admite máximo {MAX_TEXTO} caracteres.")
    return texto
