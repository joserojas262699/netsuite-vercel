from datetime import datetime
import ftplib
import imaplib
import os
import poplib
import smtplib
from email.header import decode_header
from email.message import EmailMessage
from functools import wraps
from flask import Flask, jsonify, render_template, request, session

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "cambia-esta-clave-en-produccion")

MENSAJES_TCP = [
    {
        "id": 1,
        "autor": "Sistema",
        "texto": "Canal TCP listo (entrega ordenada y confirmada).",
        "hora": "00:00:00",
        "estado": "ACK",
    }
]


def obtener_config_auth() -> dict:
    return {
        "app_user": os.environ.get("APP_USER", "admin"),
        "app_password": os.environ.get("APP_PASSWORD", "1234"),
    }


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


def requiere_login(fn):
    @wraps(fn)
    def envoltura(*args, **kwargs):
        if not session.get("usuario"):
            return jsonify({"ok": False, "error": "No autenticado. Inicia sesión primero."}), 401
        return fn(*args, **kwargs)

    return envoltura


def decodificar_texto_cabecera(valor: str | None) -> str:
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


def enviar_smtp(cfg: dict, para: str, asunto: str, cuerpo: str) -> None:
    mensaje = EmailMessage()
    mensaje["From"] = cfg["email_user"]
    mensaje["To"] = para
    mensaje["Subject"] = asunto
    mensaje.set_content(cuerpo)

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


def listar_correos_imap(cfg: dict, limite: int = 5) -> list[dict]:
    correos = []
    with imaplib.IMAP4_SSL(cfg["imap_server"]) as buzon:
        buzon.login(cfg["email_user"], cfg["email_password"])
        estado, _ = buzon.select("INBOX")
        if estado != "OK":
            return correos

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
                    (decodificar_texto_cabecera(l.split(":", 1)[1].strip()) for l in lineas if l.lower().startswith("subject:")),
                    "(Sin asunto)",
                )
                remitente = next(
                    (decodificar_texto_cabecera(l.split(":", 1)[1].strip()) for l in lineas if l.lower().startswith("from:")),
                    "(Desconocido)",
                )
                correos.append({
                    "id": msg_id.decode("utf-8", errors="replace"),
                    "from": remitente,
                    "subject": asunto,
                })
    return correos


def listar_correos_pop3(cfg: dict, limite: int = 5) -> list[dict]:
    mensajes = []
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
                    asunto = decodificar_texto_cabecera(texto.split(":", 1)[1].strip())
                elif texto.lower().startswith("from:"):
                    remitente = decodificar_texto_cabecera(texto.split(":", 1)[1].strip())
            mensajes.append({"numero": num, "from": remitente, "subject": asunto})
    return mensajes


def listar_archivos_ftp(cfg: dict, ruta: str = "/") -> list[str]:
    with ftplib.FTP(timeout=15) as ftp:
        ftp.connect(cfg["host"], cfg["port"])
        ftp.login(cfg["user"], cfg["password"])
        ftp.cwd(ruta or "/")
        return ftp.nlst()


@app.get("/")
def inicio():
    return render_template("index.html")


@app.get("/api/sesion")
def api_sesion():
    usuario = session.get("usuario")
    return jsonify({"ok": True, "autenticado": bool(usuario), "usuario": usuario})


@app.post("/api/login")
def api_login():
    payload = request.get_json(silent=True) or {}
    usuario = (payload.get("usuario") or "").strip()
    password = (payload.get("password") or "").strip()
    auth = obtener_config_auth()

    if usuario == auth["app_user"] and password == auth["app_password"]:
        session["usuario"] = usuario
        return jsonify({"ok": True, "usuario": usuario})
    return jsonify({"ok": False, "error": "Usuario o contraseña incorrectos."}), 401


@app.post("/api/logout")
def api_logout():
    session.pop("usuario", None)
    return jsonify({"ok": True})


@app.get("/api/tcp/mensajes")
@requiere_login
def api_tcp_mensajes():
    return jsonify({"ok": True, "mensajes": MENSAJES_TCP})


@app.post("/api/tcp/enviar")
@requiere_login
def api_tcp_enviar():
    payload = request.get_json(silent=True) or {}
    autor = (payload.get("autor") or session.get("usuario") or "Usuario").strip()
    texto = (payload.get("texto") or "").strip()
    if not texto:
        return jsonify({"ok": False, "error": "Escribe un mensaje."}), 400

    nuevo_id = len(MENSAJES_TCP) + 1
    msg = {
        "id": nuevo_id,
        "autor": autor or "Usuario",
        "texto": texto,
        "hora": datetime.now().strftime("%H:%M:%S"),
        "estado": "ACK",
    }
    MENSAJES_TCP.append(msg)
    return jsonify({"ok": True, "mensaje": msg, "mensajes": MENSAJES_TCP})


@app.get("/api/ftp/listar")
@requiere_login
def api_ftp_listar():
    cfg = obtener_config_ftp()
    if not cfg["host"] or not cfg["user"] or not cfg["password"]:
        return jsonify({"ok": False, "error": "Faltan FTP_HOST, FTP_USER o FTP_PASS en variables de entorno."}), 400
    ruta = (request.args.get("ruta") or "/").strip()
    try:
        archivos = listar_archivos_ftp(cfg, ruta)
        return jsonify({"ok": True, "ruta": ruta, "archivos": archivos})
    except Exception as exc:
        return jsonify({"ok": False, "error": f"Fallo FTP: {exc}"}), 500


@app.post("/api/correo/enviar")
@requiere_login
def api_enviar_correo():
    cfg = obtener_config_correo()
    if not cfg["email_user"] or not cfg["email_password"]:
        return jsonify({"ok": False, "error": "Faltan EMAIL_USER o EMAIL_APP_PASSWORD en variables de entorno."}), 400

    payload = request.get_json(silent=True) or {}
    para = (payload.get("para") or "").strip()
    asunto = (payload.get("asunto") or "").strip()
    cuerpo = (payload.get("cuerpo") or "").strip()
    if not para or not cuerpo:
        return jsonify({"ok": False, "error": "Indica al menos 'para' y 'cuerpo'."}), 400

    try:
        enviar_smtp(cfg, para, asunto or "Aviso NetSuite", cuerpo)
        return jsonify({"ok": True, "mensaje": "Correo enviado por SMTP."})
    except Exception as exc:
        return jsonify({"ok": False, "error": f"Fallo SMTP: {exc}"}), 500


@app.get("/api/correo/imap")
@requiere_login
def api_consultar_imap():
    cfg = obtener_config_correo()
    if not cfg["email_user"] or not cfg["email_password"]:
        return jsonify({"ok": False, "error": "Faltan EMAIL_USER o EMAIL_APP_PASSWORD en variables de entorno."}), 400
    try:
        return jsonify({"ok": True, "correos": listar_correos_imap(cfg, limite=5)})
    except Exception as exc:
        return jsonify({"ok": False, "error": f"Fallo IMAP: {exc}"}), 500


@app.get("/api/correo/pop3")
@requiere_login
def api_consultar_pop3():
    cfg = obtener_config_correo()
    if not cfg["email_user"] or not cfg["email_password"]:
        return jsonify({"ok": False, "error": "Faltan EMAIL_USER o EMAIL_APP_PASSWORD en variables de entorno."}), 400
    try:
        return jsonify({"ok": True, "correos": listar_correos_pop3(cfg, limite=5)})
    except Exception as exc:
        return jsonify({"ok": False, "error": f"Fallo POP3: {exc}"}), 500


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)