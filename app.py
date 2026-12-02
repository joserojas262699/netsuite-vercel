"""NetSuite — interfaz web (Flask).

Esta capa solo recibe peticiones del navegador y llama a los módulos de red de
la carpeta modulos/. La lógica de cada protocolo vive allá, separada de la
interfaz.

Local / laboratorio:  python app.py   →  http://<ip-de-este-equipo>:5000
Vercel:               se despliega solo desde GitHub (modo demo para TCP y FTP).
"""
from __future__ import annotations

import base64
import json
import secrets
import xml.etree.ElementTree as ET
from functools import wraps

from flask import Flask, Response, jsonify, render_template, request, session

import config
from modulos import (cliente_http, correo, estado, ftp_repo, integrados, notas, notificaciones, presencia_udp,
                     tcp_chat, usuarios)

# Sin IP de laboratorio en el .env (por ejemplo en Vercel), los servidores TCP, UDP y FTP
# arrancan dentro de esta misma app y se usan por 127.0.0.1.
integrados.arrancar()

app = Flask(__name__)
app.secret_key = config.APP["secret_key"]
app.config.update(
    MAX_CONTENT_LENGTH=config.APP["max_subida_mb"] * 1024 * 1024,
    SESSION_COOKIE_SAMESITE="Lax",
)
app.json.ensure_ascii = False
app.json.sort_keys = False


# ================================================================ utilidades

def requiere_login(fn):
    @wraps(fn)
    def envoltura(*args, **kwargs):
        if not session.get("usuario"):
            return jsonify({"ok": False, "error": "Tu sesión terminó. Vuelve a iniciar sesión."}), 401
        return fn(*args, **kwargs)
    return envoltura


def responder(resultado: dict):
    resultado = dict(resultado)
    status = resultado.pop("status", 200 if resultado.get("ok") else 400)
    return jsonify(resultado), status


def sid() -> str:
    if "sid" not in session:
        session["sid"] = secrets.token_hex(8)
    return session["sid"]


def json_entrada() -> dict:
    datos = request.get_json(silent=True)
    return datos if isinstance(datos, dict) else {}


# ================================================================ páginas y sesión

@app.get("/")
def inicio():
    return render_template("index.html")


@app.get("/api/sesion")
def api_sesion():
    return jsonify({
        "ok": True,
        "autenticado": bool(session.get("usuario")),
        "usuario": session.get("usuario"),
        "entorno": "vercel" if config.EN_VERCEL else "local",
        "limite_mb": config.APP["max_subida_mb"],
    })


def _iniciar_sesion(usuario: str) -> None:
    session.clear()
    session["usuario"] = usuario
    sid()


@app.post("/api/login")
def api_login():
    datos = json_entrada()
    usuario = usuarios.verificar(str(datos.get("usuario") or ""), str(datos.get("password") or ""))
    if not usuario:
        # 403 y no 401: el 401 la interfaz lo interpreta como "sesión expirada"
        return jsonify({"ok": False, "error": "Usuario o contraseña incorrectos."}), 403
    _iniciar_sesion(usuario)
    return jsonify({"ok": True, "usuario": usuario})


@app.post("/api/registro")
def api_registro():
    datos = json_entrada()
    try:
        usuario = usuarios.registrar(str(datos.get("usuario") or ""), str(datos.get("password") or ""))
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    _iniciar_sesion(usuario)
    return jsonify({"ok": True, "usuario": usuario, "mensaje": f"Cuenta '{usuario}' creada."})


@app.post("/api/logout")
def api_logout():
    if "sid" in session:
        tcp_chat.desconectar(session["sid"])
    session.clear()
    return jsonify({"ok": True})


@app.get("/api/estado")
@requiere_login
def api_estado():
    return jsonify(estado.revisar(request.headers.get("X-Forwarded-For", request.remote_addr)))


@app.post("/api/estado/reporte")
@requiere_login
def api_estado_reporte():
    """Reporte automático: revisa los servidores y manda el resultado por correo (SMTP)."""
    datos = estado.revisar(request.headers.get("X-Forwarded-For", request.remote_addr))
    return responder(notificaciones.reporte_estado(datos, json_entrada().get("para"), session["usuario"]))


# ================================================================ Módulo 1: chat TCP

@app.post("/api/tcp/conectar")
@requiere_login
def api_tcp_conectar():
    datos = json_entrada()
    return responder(tcp_chat.conectar(sid(), str(datos.get("usuario") or ""), datos.get("host") or None))


@app.get("/api/tcp/eventos")
@requiere_login
def api_tcp_eventos():
    desde = request.args.get("desde", "0")
    # El navegador informa su estado (en_linea, escribiendo, ausente) y la app lo manda por UDP
    presencia = request.args.get("presencia", "en_linea")
    return responder(tcp_chat.estado(sid(), int(desde) if desde.isdigit() else 0, presencia))


@app.get("/api/udp/descubrir")
@requiere_login
def api_udp_descubrir():
    """Busca servidores NetSuite en la red con un broadcast UDP."""
    return responder(presencia_udp.descubrir())


@app.post("/api/tcp/enviar")
@requiere_login
def api_tcp_enviar():
    datos = json_entrada()
    return responder(tcp_chat.enviar(sid(), str(datos.get("texto") or ""), datos.get("para")))


@app.post("/api/tcp/desconectar")
@requiere_login
def api_tcp_desconectar():
    return responder(tcp_chat.desconectar(sid()))


def _nombre_historial() -> str:
    return f"historial_chat_{config.ahora():%Y%m%d_%H%M%S}.txt"


@app.get("/api/tcp/historial")
@requiere_login
def api_tcp_historial():
    return Response(
        tcp_chat.historial_texto(sid()),
        mimetype="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{_nombre_historial()}"'},
    )


@app.post("/api/tcp/historial/ftp")
@requiere_login
def api_tcp_historial_ftp():
    """Integración entre módulos: sube el historial del chat al repositorio FTP."""
    texto = tcp_chat.historial_texto(sid())
    return responder(ftp_repo.subir("/", _nombre_historial(), texto.encode("utf-8")))


@app.post("/api/tcp/historial/correo")
@requiere_login
def api_tcp_historial_correo():
    return responder(notificaciones.historial_chat(tcp_chat.historial_texto(sid()), session["usuario"],
                                                   json_entrada().get("para")))


# ================================================================ Módulo 2: FTP

@app.get("/api/ftp/listar")
@requiere_login
def api_ftp_listar():
    return responder(ftp_repo.listar(request.args.get("ruta", "/")))


@app.post("/api/ftp/subir")
@requiere_login
def api_ftp_subir():
    archivo = request.files.get("archivo")
    if not archivo or not archivo.filename:
        return jsonify({"ok": False, "error": "Elige un archivo antes de subirlo."}), 400
    datos = archivo.read()
    resultado = ftp_repo.subir(request.form.get("ruta", "/"), archivo.filename, datos)
    if resultado.get("ok") and request.form.get("avisar") == "1":
        # Notificación automática por SMTP; si falla, la subida igual quedó hecha
        resultado["aviso"] = notificaciones.aviso_archivo(
            resultado.get("nombre", archivo.filename), request.form.get("ruta", "/"), len(datos), session["usuario"])
    return responder(resultado)


@app.get("/api/ftp/descargar")
@requiere_login
def api_ftp_descargar():
    resultado = ftp_repo.descargar(request.args.get("ruta", "/"), request.args.get("nombre"))
    if not resultado.get("ok"):
        return responder(resultado)
    # El registro del diálogo FTP viaja en un encabezado para mostrarlo en la vista técnica
    registro = json.dumps(resultado["registro"], ensure_ascii=False).encode("utf-8")
    encabezados = {"Content-Disposition": "attachment"}
    if len(registro) < 6000:
        encabezados["X-NetSuite-Registro"] = base64.b64encode(registro).decode("ascii")
    return Response(resultado["datos"], mimetype="application/octet-stream", headers=encabezados)


@app.post("/api/ftp/eliminar")
@requiere_login
def api_ftp_eliminar():
    datos = json_entrada()
    return responder(ftp_repo.eliminar(datos.get("ruta"), datos.get("nombre"), datos.get("tipo", "archivo")))


@app.post("/api/ftp/carpeta")
@requiere_login
def api_ftp_carpeta():
    datos = json_entrada()
    return responder(ftp_repo.crear_carpeta(datos.get("ruta"), datos.get("nombre")))


# ================================================================ Módulo 3: correo

@app.post("/api/correo/enviar")
@requiere_login
def api_correo_enviar():
    adjuntos = [(a.filename, a.read(), a.mimetype) for a in request.files.getlist("adjuntos") if a and a.filename]
    if request.form.get("incluir_historial") == "1":
        adjuntos.append((_nombre_historial(), tcp_chat.historial_texto(sid()).encode("utf-8"), "text/plain"))
    return responder(correo.enviar(
        request.form.get("para", ""), request.form.get("asunto", ""), request.form.get("cuerpo", ""), adjuntos,
    ))


@app.get("/api/correo/imap/carpetas")
@requiere_login
def api_imap_carpetas():
    return responder(correo.carpetas())


@app.get("/api/correo/imap/mensajes")
@requiere_login
def api_imap_mensajes():
    a = request.args
    return responder(correo.mensajes_imap(a.get("carpeta", "INBOX"), a.get("filtro", "todos"), a.get("texto", "")))


@app.get("/api/correo/imap/mensaje")
@requiere_login
def api_imap_mensaje():
    return responder(correo.leer_imap(request.args.get("carpeta", "INBOX"), request.args.get("uid", "")))


@app.post("/api/correo/imap/marcar")
@requiere_login
def api_imap_marcar():
    datos = json_entrada()
    return responder(correo.marcar_imap(datos.get("carpeta", "INBOX"), str(datos.get("uid", "")),
                                        bool(datos.get("leido"))))


@app.get("/api/correo/pop3")
@requiere_login
def api_pop3():
    limite = request.args.get("limite", "5")
    return responder(correo.descargar_pop3(min(int(limite), 20) if limite.isdigit() else 5))


# ================================================================ Bono: cliente HTTP y API local

@app.post("/api/http/peticion")
@requiere_login
def api_http_peticion():
    datos = json_entrada()
    return responder(cliente_http.peticion(
        datos.get("metodo", "GET"), datos.get("url", ""), datos.get("cuerpo", ""),
        datos.get("formato", "json"), base=request.host_url,
    ))


def configuracion_publica() -> dict:
    """Puertos y servidores en uso, sin contraseñas."""
    return {
        "entorno": "vercel" if config.EN_VERCEL else "local",
        "chat": {"tcp": {"host": config.TCP["host"] or None, "puerto": config.TCP["puerto"],
                         "integrado": integrados.activo("tcp")},
                 "udp": {"host": config.UDP["host"] or None, "puerto": config.UDP["puerto"],
                         "integrado": integrados.activo("udp")}},
        "drive": {"protocolo": "FTP", "host": config.FTP["host"] or None, "puerto": config.FTP["puerto"],
                  "integrado": integrados.activo("ftp"),
                  "pasivo": config.FTP["pasivo"], "puertos_pasivos": config.FTP["puertos_pasivos"]},
        "correo": {"smtp": {"host": config.CORREO["smtp_host"], "puerto": config.CORREO["smtp_puerto"],
                            "seguridad": config.CORREO["smtp_seguridad"]},
                   "imap": {"host": config.CORREO["imap_host"], "puerto": config.CORREO["imap_puerto"],
                            "ssl": config.CORREO["imap_ssl"]},
                   "pop3": {"host": config.CORREO["pop3_host"], "puerto": config.CORREO["pop3_puerto"],
                            "ssl": config.CORREO["pop3_ssl"]}},
        "limite_subida_mb": config.APP["max_subida_mb"],
    }


def _a_xml(nombre: str, valor) -> "ET.Element":
    elemento = ET.Element(nombre)
    if isinstance(valor, dict):
        for clave, sub in valor.items():
            elemento.append(_a_xml(clave, sub))
    else:
        elemento.text = "" if valor is None else str(valor).lower() if isinstance(valor, bool) else str(valor)
    return elemento


@app.get("/api/configuracion")
def api_configuracion():
    datos = configuracion_publica()
    if request.args.get("formato") == "xml":
        xml = '<?xml version="1.0" encoding="UTF-8"?>' + ET.tostring(_a_xml("configuracion", datos), encoding="unicode")
        return Response(xml, mimetype="application/xml")
    return jsonify({"ok": True, "configuracion": datos})


def _respuesta_notas(contenido, status: int = 200):
    if request.args.get("formato") == "xml" or "xml" in request.headers.get("Content-Type", ""):
        return Response(notas.a_xml(contenido), status=status, mimetype="application/xml")
    clave = "notas" if isinstance(contenido, list) else "nota"
    return jsonify({"ok": True, clave: contenido}), status


@app.get("/api/notas")
def api_notas_listar():
    return _respuesta_notas(notas.listar())


@app.get("/api/notas/<int:nota_id>")
def api_notas_obtener(nota_id):
    nota = notas.obtener(nota_id)
    if nota is None:
        return jsonify({"ok": False, "error": f"No existe la nota {nota_id}."}), 404
    return _respuesta_notas(nota)


@app.post("/api/notas")
def api_notas_crear():
    try:
        if "xml" in request.headers.get("Content-Type", ""):
            datos = notas.desde_xml(request.get_data(as_text=True))
        else:
            datos = request.get_json(silent=True)
            if not isinstance(datos, dict):
                raise ValueError("Envía un objeto JSON con el campo 'texto'.")
        return _respuesta_notas(notas.crear(datos), 201)
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.delete("/api/notas/<int:nota_id>")
def api_notas_eliminar(nota_id):
    if not notas.eliminar(nota_id):
        return jsonify({"ok": False, "error": f"No existe la nota {nota_id}."}), 404
    return jsonify({"ok": True, "eliminada": nota_id})


# ================================================================ errores HTTP

@app.errorhandler(413)
def error_413(_):
    return jsonify({"ok": False, "error": f"El archivo supera el límite de {config.APP['max_subida_mb']} MB."}), 413


@app.errorhandler(404)
def error_404(_):
    return jsonify({"ok": False, "error": "Ruta no encontrada."}), 404


@app.errorhandler(405)
def error_405(_):
    return jsonify({"ok": False, "error": "Método HTTP no permitido en esta ruta."}), 405


@app.errorhandler(500)
def error_500(_):
    return jsonify({"ok": False, "error": "Error interno del servidor web."}), 500


if __name__ == "__main__":
    print(f"NetSuite en http://{estado.ip_local()}:{config.APP['puerto']}  (Ctrl+C para detener)")
    app.run(host=config.APP["host"], port=config.APP["puerto"], debug=False, threaded=True)
