from functools import wraps
import os

from flask import Flask, jsonify, render_template, request, send_file, session
from modulos.correo import (
    consultar_correos_imap,
    consultar_correos_pop3,
    enviar_correo_smtp,
)
from modulos.ftp_repo import (
    listar_ftp,
    obtener_ruta_descarga_ftp,
    subir_archivo_ftp,
)
from modulos.tcp_chat import enviar_mensaje_tcp, obtener_mensajes_tcp

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "cambia-esta-clave-en-produccion")


def obtener_config_auth() -> dict:
    return {
        "app_user": os.environ.get("APP_USER", "admin"),
        "app_password": os.environ.get("APP_PASSWORD", "1234"),
    }


def requiere_login(fn):
    @wraps(fn)
    def envoltura(*args, **kwargs):
        if not session.get("usuario"):
            return jsonify({"ok": False, "error": "No autenticado. Inicia sesión primero."}), 401
        return fn(*args, **kwargs)

    return envoltura


def _responder(resultado: dict):
    status = resultado.pop("status", 200 if resultado.get("ok") else 400)
    return jsonify(resultado), status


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
    return jsonify({"ok": True, "mensajes": obtener_mensajes_tcp()})


@app.post("/api/tcp/enviar")
@requiere_login
def api_tcp_enviar():
    payload = request.get_json(silent=True) or {}
    autor = payload.get("autor") or session.get("usuario") or "Usuario"
    texto = payload.get("texto") or ""
    ok, dato = enviar_mensaje_tcp(autor, texto)
    if not ok:
        return jsonify({"ok": False, "error": dato}), 400
    return jsonify({"ok": True, "mensaje": dato, "mensajes": obtener_mensajes_tcp()})


@app.get("/api/ftp/listar")
@requiere_login
def api_ftp_listar():
    return _responder(listar_ftp(request.args.get("ruta") or "/archivos_ftp"))


@app.post("/api/ftp/subir")
@requiere_login
def api_ftp_subir():
    archivo = request.files.get("archivo")
    if not archivo or not archivo.filename:
        return jsonify({"ok": False, "error": "Selecciona un archivo antes de subir."}), 400
    return _responder(subir_archivo_ftp(archivo.filename, archivo.read()))


@app.post("/api/correo/enviar")
@requiere_login
def api_enviar_correo():
    payload = request.get_json(silent=True) or {}
    return _responder(
        enviar_correo_smtp(
            payload.get("para") or "",
            payload.get("asunto") or "",
            payload.get("cuerpo") or "",
        )
    )


@app.get("/api/correo/imap")
@requiere_login
def api_consultar_imap():
    return _responder(consultar_correos_imap(limite=5))


@app.get("/api/correo/pop3")
@requiere_login
def api_consultar_pop3():
    return _responder(consultar_correos_pop3(limite=5))


@app.get("/api/ftp/descargar/<path:nombre>")
@requiere_login
def api_ftp_descargar(nombre):
    ok, resultado = obtener_ruta_descarga_ftp(nombre)
    if not ok:
        return jsonify({"ok": False, "error": resultado}), 404
    return send_file(resultado, as_attachment=True, download_name=os.path.basename(nombre))

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
