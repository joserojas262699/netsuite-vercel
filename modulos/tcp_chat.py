from datetime import datetime

MENSAJES_TCP = [
    {
        "id": 1,
        "autor": "Sistema",
        "texto": "Canal TCP listo (entrega ordenada y confirmada).",
        "hora": "00:00:00",
        "estado": "ACK",
    }
]


def obtener_mensajes_tcp() -> list[dict]:
    return MENSAJES_TCP


def enviar_mensaje_tcp(autor: str, texto: str) -> tuple[bool, dict | str]:
    autor_limpio = (autor or "Usuario").strip() or "Usuario"
    texto_limpio = (texto or "").strip()

    if not texto_limpio:
        return False, "Escribe un mensaje."

    mensaje = {
        "id": len(MENSAJES_TCP) + 1,
        "autor": autor_limpio,
        "texto": texto_limpio,
        "hora": datetime.now().strftime("%H:%M:%S"),
        "estado": "ACK",
    }
    MENSAJES_TCP.append(mensaje)
    return True, mensaje