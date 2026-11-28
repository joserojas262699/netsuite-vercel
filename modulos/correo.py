from email.header import decode_header
from email.message import EmailMessage
import imaplib
import os
import poplib
import smtplib


def obtener_config_correo() -> dict:
    smtp_port_raw = os.environ.get("SMTP_PORT", "587")
    try:
        smtp_port = int(smtp_port_raw)
    except ValueError:
        smtp_port = 587

    return {
        "email_user": os.environ.get("EMAIL_USER", ""),
        "email_password": os.environ.get("EMAIL_APP_PASSWORD", ""),
        "smtp_server": os.environ.get("SMTP_SERVER", "smtp.gmail.com"),
        "smtp_port": smtp_port,
        "imap_server": os.environ.get("IMAP_SERVER", "imap.gmail.com"),
        "pop3_server": os.environ.get("POP3_SERVER", "pop.gmail.com"),
    }


def _decodificar_texto(valor: str | None) -> str:
    if not valor:
        return "(Sin asunto)"
    partes = decode_header(valor)
    resultado = []
    for texto, codificacion in partes:
        if isinstance(texto, bytes):
            resultado.append(texto.decode(codificacion or "utf-8", errors="replace"))
        else:
            resultado.append(texto)
    return "".join(resultado)


def _validar_credenciales(cfg: dict) -> str | None:
    if not cfg["email_user"] or not cfg["email_password"]:
        return "Faltan EMAIL_USER o EMAIL_APP_PASSWORD en variables de entorno."
    return None


def enviar_correo_smtp(para: str, asunto: str, cuerpo: str) -> dict:
    cfg = obtener_config_correo()
    error_cfg = _validar_credenciales(cfg)
    if error_cfg:
        return {"ok": False, "status": 400, "error": error_cfg}

    para_limpio = (para or "").strip()
    asunto_limpio = (asunto or "").strip() or "Aviso NetSuite"
    cuerpo_limpio = (cuerpo or "").strip()

    if not para_limpio or not cuerpo_limpio:
        return {"ok": False, "status": 400, "error": "Indica al menos 'para' y 'cuerpo'."}

    mensaje = EmailMessage()
    mensaje["From"] = cfg["email_user"]
    mensaje["To"] = para_limpio
    mensaje["Subject"] = asunto_limpio
    mensaje.set_content(cuerpo_limpio)

    try:
        if cfg["smtp_port"] == 465:
            with smtplib.SMTP_SSL(cfg["smtp_server"], cfg["smtp_port"], timeout=15) as servidor:
                servidor.login(cfg["email_user"], cfg["email_password"])
                servidor.send_message(mensaje)
        else:
            with smtplib.SMTP(cfg["smtp_server"], cfg["smtp_port"], timeout=15) as servidor:
                servidor.ehlo()
                servidor.starttls()
                servidor.ehlo()
                servidor.login(cfg["email_user"], cfg["email_password"])
                servidor.send_message(mensaje)
        return {"ok": True, "mensaje": "Correo enviado por SMTP."}
    except Exception as exc:
        return {"ok": False, "status": 500, "error": f"Fallo SMTP: {exc}"}


def consultar_correos_imap(limite: int = 5) -> dict:
    cfg = obtener_config_correo()
    error_cfg = _validar_credenciales(cfg)
    if error_cfg:
        return {"ok": False, "status": 400, "error": error_cfg}

    correos = []
    try:
        with imaplib.IMAP4_SSL(cfg["imap_server"]) as buzon:
            buzon.login(cfg["email_user"], cfg["email_password"])
            estado, _ = buzon.select("INBOX")
            if estado != "OK":
                return {"ok": True, "correos": []}

            _, datos = buzon.search(None, "ALL")
            ids = datos[0].split() if datos and datos[0] else []
            for msg_id in reversed(ids[-limite:]):
                _, msg_data = buzon.fetch(msg_id, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
                if not msg_data or not msg_data[0]:
                    continue
                raw_header = msg_data[0][1]
                if isinstance(raw_header, bytes):
                    lineas = [l.strip() for l in raw_header.decode("utf-8", errors="replace").splitlines() if l.strip()]
                    asunto = next(
                        (_decodificar_texto(l.split(":", 1)[1].strip()) for l in lineas if l.lower().startswith("subject:")),
                        "(Sin asunto)",
                    )
                    remitente = next(
                        (_decodificar_texto(l.split(":", 1)[1].strip()) for l in lineas if l.lower().startswith("from:")),
                        "(Desconocido)",
                    )
                    correos.append({
                        "id": msg_id.decode("utf-8", errors="replace"),
                        "from": remitente,
                        "subject": asunto,
                    })
        return {"ok": True, "correos": correos}
    except Exception as exc:
        return {"ok": False, "status": 500, "error": f"Fallo IMAP: {exc}"}


def consultar_correos_pop3(limite: int = 5) -> dict:
    cfg = obtener_config_correo()
    error_cfg = _validar_credenciales(cfg)
    if error_cfg:
        return {"ok": False, "status": 400, "error": error_cfg}

    mensajes = []
    try:
        with poplib.POP3_SSL(cfg["pop3_server"], 995, timeout=15) as servidor:
            servidor.user(cfg["email_user"])
            servidor.pass_(cfg["email_password"])
            total_mensajes, _ = servidor.stat()
            inicio = max(1, total_mensajes - limite + 1)

            for num in range(total_mensajes, inicio - 1, -1):
                _, lineas_raw, _ = servidor.top(num, 0)
                asunto = "(Sin asunto)"
                remitente = "(Desconocido)"
                for linea in lineas_raw:
                    texto = linea.decode("utf-8", errors="replace")
                    if texto.lower().startswith("subject:"):
                        asunto = _decodificar_texto(texto.split(":", 1)[1].strip())
                    elif texto.lower().startswith("from:"):
                        remitente = _decodificar_texto(texto.split(":", 1)[1].strip())
                mensajes.append({"numero": num, "from": remitente, "subject": asunto})
        return {"ok": True, "correos": mensajes}
    except Exception as exc:
        return {"ok": False, "status": 500, "error": f"Fallo POP3: {exc}"}