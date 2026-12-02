"""Módulo 3: correo corporativo.

- SMTP (smtplib): envío con asunto, cuerpo y adjuntos MIME, cifrado con STARTTLS
  o SSL, revisando el código de respuesta de cada paso (EHLO 250, STARTTLS 220,
  AUTH 235, MAIL FROM 250, RCPT TO 250, DATA 354/250, QUIT 221).
- IMAP (imaplib): lista carpetas, filtra por estado (leídos / no leídos) y texto,
  lee mensajes sin marcarlos (BODY.PEEK) y cambia la bandera \\Seen.
- POP3 (poplib): descarga los mensajes completos al cliente (RETR).

Diferencia clave: IMAP trabaja sobre el buzón que vive en el servidor (carpetas,
estados, búsquedas); POP3 está pensado para bajar los correos y leerlos en local.
"""
from __future__ import annotations

import base64
import email.utils
import html
import imaplib
import io
import mimetypes
import re
import smtplib
import ssl
from email.generator import BytesGenerator
from email.message import EmailMessage
from email.parser import BytesParser
from email.policy import default as POLITICA

import config
from modulos.errores import respuesta_error
from modulos.registro import (
    IMAPRegistrado, IMAPSSLRegistrado, POP3Registrado, POP3SSLRegistrado,
    Registro, SMTPRegistrado, SMTPSSLRegistrado,
)

_DIRECCION = re.compile(r"^[^@\s<>,;\"]+@[^@\s<>,;\"]+\.[^@\s<>,;\"]{2,}$")
MAX_DESTINATARIOS = 10
MAX_CUERPO = 30_000
FILTROS_IMAP = {"todos": "ALL", "no_leidos": "UNSEEN", "leidos": "SEEN"}


def configurado() -> bool:
    return bool(config.CORREO["usuario"] and config.CORREO["password"])


def _exigir_configuracion() -> None:
    if not configurado():
        raise ValueError("Faltan EMAIL_USER y EMAIL_APP_PASSWORD en la configuración (.env o Vercel).")


def _contexto_tls() -> ssl.SSLContext:
    # create_default_context respeta la variable SSLKEYLOGFILE: con ella Wireshark
    # puede descifrar las sesiones TLS de SMTP, IMAP y POP3 (ver README).
    contexto = ssl.create_default_context()
    if not config.CORREO["verificar_tls"]:
        contexto.check_hostname = False
        contexto.verify_mode = ssl.CERT_NONE
    return contexto


# ================================================================ utilidades

def destinatarios(texto: str | None) -> list[str]:
    lista = [d.strip() for d in re.split(r"[,;]", texto or "") if d.strip()]
    if not lista:
        raise ValueError("Escribe al menos un destinatario.")
    if len(lista) > MAX_DESTINATARIOS:
        raise ValueError(f"Máximo {MAX_DESTINATARIOS} destinatarios por correo.")
    invalidos = [d for d in lista if not _DIRECCION.match(d)]
    if invalidos:
        raise ValueError(f"Dirección no válida: {invalidos[0]}")
    return lista


def _aplanar(mensaje: EmailMessage) -> bytes:
    """Convierte el mensaje a bytes con saltos CRLF, como exige SMTP."""
    salida = io.BytesIO()
    BytesGenerator(salida, policy=mensaje.policy.clone(linesep="\r\n")).flatten(mensaje)
    return salida.getvalue()


def construir_mensaje(remitente: str, para: list[str], asunto: str, cuerpo: str,
                      adjuntos: list[tuple[str, bytes, str | None]]) -> EmailMessage:
    mensaje = EmailMessage()
    mensaje["From"] = remitente
    mensaje["To"] = ", ".join(para)
    mensaje["Subject"] = (asunto or "").strip() or "(Sin asunto)"
    mensaje["Date"] = email.utils.formatdate(localtime=True)
    mensaje["Message-ID"] = email.utils.make_msgid(domain="netsuite.local")
    mensaje["X-Mailer"] = "NetSuite (Python smtplib)"
    mensaje.set_content(cuerpo or "(Mensaje sin texto, revisa los adjuntos.)", cte="quoted-printable")
    for nombre, datos, tipo in adjuntos:
        tipo = tipo or mimetypes.guess_type(nombre)[0] or "application/octet-stream"
        principal, _, secundario = tipo.partition("/")
        mensaje.add_attachment(datos, maintype=principal, subtype=secundario or "octet-stream", filename=nombre)
    return mensaje


def _decodificar_utf7(nombre: str) -> str:
    """Los nombres de carpeta IMAP usan UTF-7 modificado (RFC 3501): 'Categor&AO0-as' → 'Categorías'."""
    def reemplazar(m):
        contenido = m.group(1)
        if not contenido:
            return "&"
        datos = contenido.replace(",", "/")
        datos += "=" * (-len(datos) % 4)
        try:
            return base64.b64decode(datos).decode("utf-16-be")
        except (ValueError, UnicodeDecodeError):
            return m.group(0)
    return re.sub(r"&([^-]*)-", reemplazar, nombre)


def _entre_comillas(nombre: str) -> str:
    if "\r" in nombre or "\n" in nombre:
        raise ValueError("Nombre de carpeta no válido.")
    return '"' + nombre.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _html_a_texto(contenido: str) -> str:
    contenido = re.sub(r"(?is)<(script|style).*?</\1>", "", contenido)
    contenido = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>|</h\d>", "\n", contenido)
    contenido = re.sub(r"<[^>]+>", "", contenido)
    contenido = html.unescape(contenido)
    return re.sub(r"\n\s*\n+", "\n\n", contenido)


def _fecha(valor: str | None) -> str:
    if not valor:
        return ""
    try:
        return email.utils.parsedate_to_datetime(str(valor)).astimezone(config.ZONA).strftime("%d/%m/%Y %H:%M")
    except (TypeError, ValueError, IndexError):
        return str(valor)


def _remitente(valor) -> dict:
    nombre, direccion = email.utils.parseaddr(str(valor or ""))
    return {"nombre": nombre or direccion or "(desconocido)", "direccion": direccion}


def _contenido(mensaje) -> tuple[str, list[dict]]:
    texto = ""
    cuerpo = mensaje.get_body(preferencelist=("plain", "html"))
    if cuerpo is not None:
        try:
            texto = cuerpo.get_content()
        except (LookupError, UnicodeDecodeError, KeyError):
            texto = (cuerpo.get_payload(decode=True) or b"").decode("utf-8", errors="replace")
        if cuerpo.get_content_subtype() == "html":
            texto = _html_a_texto(texto)
    adjuntos = []
    for parte in mensaje.iter_attachments():
        datos = parte.get_payload(decode=True) or b""
        adjuntos.append({"nombre": parte.get_filename() or "(sin nombre)",
                         "tamano": len(datos), "tipo": parte.get_content_type()})
    texto = texto.replace("\r\n", "\n").strip()
    if len(texto) > MAX_CUERPO:
        texto = texto[:MAX_CUERPO] + "\n[…recortado]"
    return texto, adjuntos


def _vista_previa(mensaje, limite: int = 140) -> str:
    """Primeras líneas del cuerpo en una sola línea, como en la bandeja de Gmail."""
    try:
        texto, _ = _contenido(mensaje)
    except Exception:  # noqa: BLE001 - un mensaje recortado o mal formado no debe romper la lista
        return ""
    texto = re.sub(r"\s+", " ", texto).strip()
    return texto if len(texto) <= limite else texto[:limite].rstrip() + "…"


def _resumen(mensaje, **extra) -> dict:
    return {
        "de": _remitente(mensaje["from"]),
        "para": str(mensaje["to"] or ""),
        "asunto": str(mensaje["subject"] or "(Sin asunto)"),
        "fecha": _fecha(mensaje["date"]),
        **extra,
    }


# ================================================================ SMTP

def _exigir(codigo: int, esperados: tuple, paso: str) -> None:
    if codigo not in esperados:
        raise smtplib.SMTPResponseException(codigo, f"{paso} devolvió un código inesperado.".encode())


def enviar(para: str, asunto: str, cuerpo: str, adjuntos: list | None = None) -> dict:
    """Envía un correo y devuelve los códigos de cada paso del diálogo SMTP."""
    registro = Registro("SMTP")
    servidor = None
    pasos: list[dict] = []
    adjuntos = adjuntos or []
    try:
        _exigir_configuracion()
        cfg = config.CORREO
        lista = destinatarios(para)
        cuerpo = (cuerpo or "").strip()
        if not cuerpo and not adjuntos:
            raise ValueError("Escribe el mensaje o agrega un adjunto.")
        crudo = _aplanar(construir_mensaje(cfg["usuario"], lista, asunto, cuerpo, adjuntos))
        contexto = _contexto_tls()

        if cfg["smtp_seguridad"] == "ssl":
            servidor = SMTPSSLRegistrado(registro, cfg["smtp_host"], cfg["smtp_puerto"],
                                         timeout=cfg["timeout"], context=contexto)
        else:
            servidor = SMTPRegistrado(registro, cfg["smtp_host"], cfg["smtp_puerto"], timeout=cfg["timeout"])
        pasos.append({"paso": "Conexión", "codigo": 220})  # smtplib ya validó el 220 de bienvenida

        codigo, _ = servidor.ehlo()
        _exigir(codigo, (250,), "EHLO")
        pasos.append({"paso": "EHLO", "codigo": codigo})

        if cfg["smtp_seguridad"] == "starttls":
            if not servidor.has_extn("starttls"):
                raise smtplib.SMTPNotSupportedError("El servidor no ofrece STARTTLS.")
            codigo, _ = servidor.starttls(context=contexto)
            _exigir(codigo, (220,), "STARTTLS")
            pasos.append({"paso": "STARTTLS", "codigo": codigo})
            codigo, _ = servidor.ehlo()  # tras cifrar hay que volver a saludar
            _exigir(codigo, (250,), "EHLO")
        registro.anotar_conexion(servidor.sock, cfg["smtp_host"])

        if servidor.has_extn("auth"):
            codigo, _ = servidor.login(cfg["usuario"], cfg["password"])
            pasos.append({"paso": "AUTH", "codigo": codigo})
        else:
            registro.nota("El servidor no pide autenticación (AUTH no anunciado).")

        codigo, _ = servidor.mail(cfg["usuario"])
        _exigir(codigo, (250,), "MAIL FROM")
        pasos.append({"paso": "MAIL FROM", "codigo": codigo})

        for destino in lista:
            codigo, respuesta = servidor.rcpt(destino)
            if codigo not in (250, 251):
                raise smtplib.SMTPRecipientsRefused({destino: (codigo, respuesta)})
            pasos.append({"paso": "RCPT TO", "codigo": codigo})

        codigo, _ = servidor.data(crudo)  # DATA → 354, contenido, "." → 250
        _exigir(codigo, (250,), "DATA")
        pasos.append({"paso": "DATA", "codigo": codigo})

        codigo, _ = servidor.quit()
        pasos.append({"paso": "QUIT", "codigo": codigo})
        servidor = None
        return {
            "ok": True,
            "mensaje": f"Correo enviado a {', '.join(lista)}.",
            "pasos": pasos,
            "bytes": len(crudo),
            "adjuntos": [nombre for nombre, _, _ in adjuntos],
            "registro": registro.como_dict(),
        }
    except Exception as exc:  # noqa: BLE001
        if servidor is not None:
            try:
                servidor.quit()
            except (smtplib.SMTPException, OSError):
                servidor.close()
        return respuesta_error(exc, "SMTP", registro)


# ================================================================ IMAP

def _abrir_imap(registro: Registro):
    cfg = config.CORREO
    if cfg["imap_ssl"]:
        buzon = IMAPSSLRegistrado(registro, cfg["imap_host"], cfg["imap_puerto"],
                                  ssl_context=_contexto_tls(), timeout=cfg["timeout"])
    else:
        buzon = IMAPRegistrado(registro, cfg["imap_host"], cfg["imap_puerto"], timeout=cfg["timeout"])
    registro.anotar_conexion(buzon.sock, cfg["imap_host"])
    try:
        buzon.login(cfg["usuario"], cfg["password"])
    except BaseException:
        _cerrar_imap(buzon)
        raise
    return buzon


def _cerrar_imap(buzon) -> None:
    try:
        buzon.logout()
    except (imaplib.IMAP4.error, OSError, EOFError):
        try:
            buzon.shutdown()
        except OSError:
            pass


def _ejecutar_imap(accion) -> dict:
    registro = Registro("IMAP")
    buzon = None
    try:
        _exigir_configuracion()
        buzon = _abrir_imap(registro)
        resultado = accion(buzon)
        _cerrar_imap(buzon)
        buzon = None
        resultado.update(ok=True, registro=registro.como_dict())
        return resultado
    except Exception as exc:  # noqa: BLE001
        if buzon is not None:
            _cerrar_imap(buzon)
        return respuesta_error(exc, "IMAP", registro)


def _exigir_ok(estado: str, datos, paso: str) -> None:
    if estado != "OK":
        detalle = datos[0].decode(errors="replace") if datos and isinstance(datos[0], bytes) else datos
        raise imaplib.IMAP4.error(f"{paso}: {detalle}")


def _seleccionar(buzon, carpeta: str, solo_lectura: bool = True) -> int:
    estado, datos = buzon.select(_entre_comillas(carpeta or "INBOX"), readonly=solo_lectura)
    _exigir_ok(estado, datos, "SELECT")
    return int(datos[0] or 0)


_LISTA = re.compile(rb'\((?P<banderas>[^)]*)\) (?P<sep>"(?:[^"\\]|\\.)*"|NIL) (?P<nombre>.+)$')
_ESPECIALES = {"\\sent": "enviados", "\\trash": "papelera", "\\drafts": "borradores",
               "\\junk": "spam", "\\all": "todos", "\\flagged": "destacados", "\\important": "importantes"}


def carpetas() -> dict:
    def accion(buzon):
        estado, datos = buzon.list('""', "*")
        _exigir_ok(estado, datos, "LIST")
        resultado = []
        for item in datos:
            if isinstance(item, tuple):          # nombre enviado como literal {n}
                cabecera, nombre = item[0], item[1]
                coincidencia = _LISTA.match(cabecera.rstrip() + b" x")
            else:
                coincidencia = _LISTA.match(item or b"")
                nombre = coincidencia.group("nombre") if coincidencia else None
            if not coincidencia or nombre is None:
                continue
            banderas = coincidencia.group("banderas").decode(errors="replace").lower().split()
            if "\\noselect" in banderas or "\\nonexistent" in banderas:
                continue
            crudo = nombre.decode("utf-8", errors="replace").strip()
            if crudo.startswith('"') and crudo.endswith('"'):
                crudo = crudo[1:-1].replace('\\"', '"').replace("\\\\", "\\")
            especial = next((_ESPECIALES[b] for b in banderas if b in _ESPECIALES), None)
            resultado.append({"id": crudo, "nombre": _decodificar_utf7(crudo), "especial": especial})
        resultado.sort(key=lambda c: (c["id"].upper() != "INBOX", c["nombre"].lower()))
        return {"carpetas": resultado}

    return _ejecutar_imap(accion)


def mensajes_imap(carpeta: str = "INBOX", filtro: str = "todos", texto: str = "", limite: int = 15) -> dict:
    criterio = FILTROS_IMAP.get(filtro, "ALL")
    texto = (texto or "").strip()[:80]

    def accion(buzon):
        total = _seleccionar(buzon, carpeta)
        if texto:
            buzon.literal = texto.encode("utf-8")   # se manda como literal {n} para admitir acentos
            estado, datos = buzon.uid("SEARCH", "CHARSET", "UTF-8", criterio, "TEXT")
        else:
            estado, datos = buzon.uid("SEARCH", criterio)
        _exigir_ok(estado, datos, "SEARCH")
        uids = (datos[0] or b"").split()
        encontrados = len(uids)
        recientes = list(reversed(uids[-limite:]))
        lista = []
        if recientes:
            estado, datos = buzon.uid(
                "FETCH", b",".join(recientes).decode(),
                # Solo los primeros 12 KB de cada mensaje: alcanza para cabeceras y vista previa
                "(UID FLAGS RFC822.SIZE BODY.PEEK[]<0.12288>)",
            )
            _exigir_ok(estado, datos, "FETCH")
            lista = _parsear_fetch(datos)
            orden = {u.decode(): i for i, u in enumerate(recientes)}
            lista.sort(key=lambda m: orden.get(m["uid"], 0))
        return {"carpeta": carpeta, "total": total, "encontrados": encontrados, "filtro": filtro, "mensajes": lista}

    return _ejecutar_imap(accion)


def _parsear_fetch(datos: list) -> list[dict]:
    """Une cada respuesta FETCH (metadatos + literal con cabeceras) en un diccionario."""
    mensajes = []
    i = 0
    while i < len(datos):
        item = datos[i]
        if isinstance(item, tuple):
            meta = item[0].decode(errors="replace")
            if i + 1 < len(datos) and isinstance(datos[i + 1], bytes):
                meta += datos[i + 1].decode(errors="replace")  # algunos servidores mandan FLAGS al final
            uid = re.search(r"UID (\d+)", meta)
            banderas = re.search(r"FLAGS \(([^)]*)\)", meta)
            tamano = re.search(r"RFC822\.SIZE (\d+)", meta)
            parcial = BytesParser(policy=POLITICA).parsebytes(item[1])
            mensajes.append(_resumen(
                parcial,
                vista_previa=_vista_previa(parcial),
                uid=uid.group(1) if uid else "",
                leido="\\seen" in (banderas.group(1).lower() if banderas else ""),
                tamano=int(tamano.group(1)) if tamano else None,
            ))
        i += 1
    return mensajes


def leer_imap(carpeta: str, uid: str) -> dict:
    if not str(uid).isdigit():
        return respuesta_error(ValueError("UID no válido."), "IMAP")

    def accion(buzon):
        _seleccionar(buzon, carpeta)
        estado, datos = buzon.uid("FETCH", str(uid), "(UID FLAGS BODY.PEEK[])")  # PEEK: no cambia \Seen
        _exigir_ok(estado, datos, "FETCH")
        parte = next((d for d in datos if isinstance(d, tuple)), None)
        if parte is None:
            raise ValueError("El mensaje ya no existe en el servidor.")
        meta = parte[0].decode(errors="replace")
        banderas = re.search(r"FLAGS \(([^)]*)\)", meta + "".join(
            d.decode(errors="replace") for d in datos if isinstance(d, bytes)))
        mensaje = BytesParser(policy=POLITICA).parsebytes(parte[1])
        cuerpo, adjuntos = _contenido(mensaje)
        return {"mensaje": _resumen(mensaje, uid=str(uid), cuerpo=cuerpo, adjuntos=adjuntos,
                                    leido="\\seen" in (banderas.group(1).lower() if banderas else ""))}

    return _ejecutar_imap(accion)


def marcar_imap(carpeta: str, uid: str, leido: bool) -> dict:
    if not str(uid).isdigit():
        return respuesta_error(ValueError("UID no válido."), "IMAP")

    def accion(buzon):
        _seleccionar(buzon, carpeta, solo_lectura=False)
        estado, datos = buzon.uid("STORE", str(uid), "+FLAGS" if leido else "-FLAGS", "(\\Seen)")
        _exigir_ok(estado, datos, "STORE")
        return {"uid": str(uid), "leido": leido}

    return _ejecutar_imap(accion)


# ================================================================ POP3

def descargar_pop3(limite: int = 5) -> dict:
    registro = Registro("POP3")
    servidor = None
    try:
        _exigir_configuracion()
        cfg = config.CORREO
        if cfg["pop3_ssl"]:
            servidor = POP3SSLRegistrado(registro, cfg["pop3_host"], cfg["pop3_puerto"],
                                         timeout=cfg["timeout"], context=_contexto_tls())
        else:
            servidor = POP3Registrado(registro, cfg["pop3_host"], cfg["pop3_puerto"], timeout=cfg["timeout"])
        registro.anotar_conexion(servidor.sock, cfg["pop3_host"])
        servidor.user(cfg["usuario"])                  # USER → +OK
        servidor.pass_(cfg["password"])                # PASS → +OK
        cantidad, tamano_total = servidor.stat()       # STAT → +OK n tamaño
        mensajes = []
        for numero in range(cantidad, max(0, cantidad - limite), -1):
            _, lineas, octetos = servidor.retr(numero)  # RETR n → mensaje completo
            mensaje = BytesParser(policy=POLITICA).parsebytes(b"\r\n".join(lineas))
            cuerpo, adjuntos = _contenido(mensaje)
            mensajes.append(_resumen(mensaje, numero=numero, tamano=octetos, cuerpo=cuerpo, adjuntos=adjuntos,
                                     vista_previa=_vista_previa(mensaje)))
        servidor.quit()                                # QUIT → +OK
        servidor = None
        return {"ok": True, "total": cantidad, "tamano_total": tamano_total,
                "mensajes": mensajes, "registro": registro.como_dict()}
    except Exception as exc:  # noqa: BLE001
        if servidor is not None:
            try:
                servidor.quit()
            except Exception:  # noqa: BLE001
                servidor.close()
        return respuesta_error(exc, "POP3", registro)
