import imaplib
import os
import smtplib
from email.header import decode_header
from email.message import EmailMessage
from flask import Flask, jsonify, render_template_string, request

app = Flask(__name__)

HTML_PANEL = """
<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <title>NetSuite Web (Vercel)</title>
  <style>
    body { font-family: Arial, sans-serif; max-width: 760px; margin: 40px auto; padding: 0 16px; }
    .card { border: 1px solid #ddd; border-radius: 8px; padding: 16px; margin-bottom: 20px; }
    input, textarea, button { width: 100%; margin-top: 8px; padding: 8px; box-sizing: border-box; }
    button { cursor: pointer; font-weight: bold; }
    pre { background: #f4f4f4; padding: 12px; border-radius: 6px; overflow-x: auto; }
  </style>
</head>
<body>
  <h1>NetSuite — Panel Web</h1>
  <p>Módulo de correo (SMTP / IMAP) adaptado a peticiones HTTP para Vercel.</p>

  <div class="card">
    <h2>Enviar correo (SMTP)</h2>
    <input id="para" type="email" placeholder="Destinatario (ej. correo@ejemplo.com)">
    <input id="asunto" type="text" placeholder="Asunto">
    <textarea id="cuerpo" rows="4" placeholder="Escribe tu mensaje..."></textarea>
    <button onclick="enviarCorreo()">Enviar por SMTP</button>
  </div>

  <div class="card">
    <h2>Últimos correos (IMAP)</h2>
    <button onclick="consultarImap()">Consultar bandeja INBOX</button>
  </div>

  <div class="card">
    <h2>Resultado</h2>
    <pre id="salida">Listo para probar...</pre>
  </div>

  <script>
    async function enviarCorreo() {
      const salida = document.getElementById("salida");
      salida.textContent = "Enviando...";
      const res = await fetch("/api/correo/enviar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          para: document.getElementById("para").value,
          asunto: document.getElementById("asunto").value,
          cuerpo: document.getElementById("cuerpo").value
        })
      });
      const data = await res.json();
      salida.textContent = JSON.stringify(data, null, 2);
    }

    async function consultarImap() {
      const salida = document.getElementById("salida");
      salida.textContent = "Consultando IMAP...";
      const res = await fetch("/api/correo/imap");
      const data = await res.json();
      salida.textContent = JSON.stringify(data, null, 2);
    }
  </script>
</body>
</html>
"""


def obtener_config_correo() -> dict:
    """Lee las credenciales y servidores de correo desde variables de entorno."""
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
    }


def decodificar_texto_cabecera(valor: str | None) -> str:
    """Convierte cabeceras codificadas (como asuntos con acentos) a texto legible."""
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
    """Conecta al servidor SMTP (STARTTLS en 587 o SSL directo en 465) y envía el mensaje."""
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
    """Inicia sesión por IMAP sobre SSL, abre INBOX y devuelve los últimos mensajes."""
    correos = []
    with imaplib.IMAP4_SSL(cfg["imap_server"]) as buzon:
        buzon.login(cfg["email_user"], cfg["email_password"])
        estado, _ = buzon.select("INBOX")
        if estado != "OK":
            return correos

        _, datos = buzon.search(None, "ALL")
        ids = datos[0].split() if datos and datos[0] else []
        ultimos_ids = ids[-limite:]

        for msg_id in reversed(ultimos_ids):
            _, msg_data = buzon.fetch(msg_id, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
            if not msg_data or not msg_data[0]:
                continue
            raw_header = msg_data[0][1]
            if isinstance(raw_header, bytes):
                texto_cabecera = raw_header.decode("utf-8", errors="replace")
                lineas = [l.strip() for l in texto_cabecera.splitlines() if l.strip()]
                asunto_limpio = next(
                    (decodificar_texto_cabecera(l.split(":", 1)[1].strip()) for l in lineas if l.lower().startswith("subject:")),
                    "(Sin asunto)"
                )
                remitente = next(
                    (decodificar_texto_cabecera(l.split(":", 1)[1].strip()) for l in lineas if l.lower().startswith("from:")),
                    "(Desconocido)"
                )
                correos.append({
                    "id": msg_id.decode("utf-8", errors="replace"),
                    "from": remitente,
                    "subject": asunto_limpio,
                })
    return correos


@app.get("/")
def inicio():
    """Renderiza la página principal HTML de NetSuite."""
    return render_template_string(HTML_PANEL)


@app.post("/api/correo/enviar")
def api_enviar_correo():
    """Recibe los datos del formulario en JSON, valida campos y dispara enviar_smtp."""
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
        enviar_smtp(cfg, para, asunto or "Prueba NetSuite", cuerpo)
        return jsonify({"ok": True, "mensaje": "Correo enviado correctamente."})
    except Exception as exc:
        return jsonify({"ok": False, "error": f"Fallo SMTP: {exc}"}), 500


@app.get("/api/correo/imap")
def api_consultar_imap():
    """Consulta los últimos correos vía IMAP y devuelve el resultado en JSON."""
    cfg = obtener_config_correo()
    if not cfg["email_user"] or not cfg["email_password"]:
        return jsonify({"ok": False, "error": "Faltan EMAIL_USER o EMAIL_APP_PASSWORD en variables de entorno."}), 400

    try:
        mensajes = listar_correos_imap(cfg, limite=5)
        return jsonify({"ok": True, "correos": mensajes})
    except Exception as exc:
        return jsonify({"ok": False, "error": f"Fallo IMAP: {exc}"}), 500


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)