"""Pruebas de la API web (Flask) y del cliente HTTP del bono."""
import base64
import io
import json
import threading
import time
import unittest

from werkzeug.serving import make_server

import config
from app import app
from modulos import cliente_http, ftp_repo, tcp_chat
from servidor_tcp import ServidorChat


class Base(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        self.web = app.test_client()

    def entrar(self, cliente=None):
        cliente = cliente or self.web
        r = cliente.post("/api/login", json={"usuario": config.APP["usuario"], "password": config.APP["password"]})
        self.assertEqual(r.status_code, 200)
        return cliente


class PruebasSesion(Base):
    def test_rutas_protegidas(self):
        self.assertEqual(self.web.get("/api/estado").status_code, 401)

    def test_login_incorrecto_no_es_401(self):
        r = self.web.post("/api/login", json={"usuario": "x", "password": "y"})
        self.assertEqual(r.status_code, 403)  # 401 se reserva para "sesión expirada"

    def test_estado(self):
        self.entrar()
        datos = self.web.get("/api/estado").get_json()
        self.assertEqual({s["clave"] for s in datos["servicios"]}, {"tcp", "udp", "ftp", "smtp", "imap", "pop3"})


class PruebasRegistro(Base):
    def setUp(self):
        super().setUp()
        import tempfile
        from pathlib import Path
        from unittest import mock
        self.carpeta = Path(tempfile.mkdtemp())
        self.parche = mock.patch("modulos.usuarios._archivo", lambda: self.carpeta / "usuarios.json")
        self.parche.start()

    def tearDown(self):
        self.parche.stop()

    def test_registro_y_login(self):
        r = self.web.post("/api/registro", json={"usuario": "karla", "password": "secreta1"})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(self.web.get("/api/sesion").get_json()["usuario"], "karla")
        self.assertNotIn("secreta1", (self.carpeta / "usuarios.json").read_text())  # solo el hash
        otro = app.test_client()
        self.assertEqual(otro.post("/api/login", json={"usuario": "KARLA", "password": "secreta1"}).status_code, 200)
        self.assertEqual(otro.post("/api/login", json={"usuario": "karla", "password": "mala"}).status_code, 403)

    def test_registro_invalido(self):
        self.assertEqual(self.web.post("/api/registro", json={"usuario": "ab", "password": "secreta1"}).status_code, 400)
        self.assertEqual(self.web.post("/api/registro", json={"usuario": "todos", "password": "secreta1"}).status_code, 400)
        self.assertEqual(self.web.post("/api/registro", json={"usuario": "beto", "password": "123"}).status_code, 400)
        self.web.post("/api/registro", json={"usuario": "beto", "password": "secreta1"})
        self.assertEqual(app.test_client().post("/api/registro", json={"usuario": "Beto", "password": "otra123"}).status_code, 400)
        admin = config.APP["usuario"]
        self.assertEqual(app.test_client().post("/api/registro", json={"usuario": admin, "password": "otra123"}).status_code, 400)


class PruebasConfiguracion(Base):
    def test_json_y_xml_sin_contrasenas(self):
        datos = self.web.get("/api/configuracion").get_json()
        self.assertEqual(datos["configuracion"]["chat"]["tcp"]["puerto"], config.TCP["puerto"])
        xml = self.web.get("/api/configuracion?formato=xml").data.decode()
        self.assertTrue(xml.startswith("<?xml"))
        for secreto in (config.APP["password"], config.CORREO["password"] or "∅", config.FTP["password"] or "∅"):
            self.assertNotIn(secreto, xml)


class PruebasNotas(Base):
    def test_crud_json_y_xml(self):
        r = self.web.post("/api/notas", json={"autor": "yahir", "texto": "Abrir puerto 5050"})
        self.assertEqual(r.status_code, 201)
        nota_id = r.get_json()["nota"]["id"]
        xml = self.web.get("/api/notas?formato=xml")
        self.assertIn(b"<notas", xml.data)
        r = self.web.post("/api/notas", data="<nota><texto>Desde XML ñ</texto></nota>",
                          content_type="application/xml")
        self.assertEqual(r.status_code, 201)
        self.assertIn("Desde XML ñ".encode(), r.data)
        self.assertEqual(self.web.delete(f"/api/notas/{nota_id}").status_code, 200)
        self.assertEqual(self.web.delete(f"/api/notas/{nota_id}").status_code, 404)
        self.assertEqual(self.web.post("/api/notas", json={}).status_code, 400)


class PruebasClienteHTTP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.servidor = make_server("127.0.0.1", 0, app, threaded=True)
        cls.base = f"http://127.0.0.1:{cls.servidor.server_port}/"
        threading.Thread(target=cls.servidor.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.servidor.shutdown()

    def test_get_post_delete(self):
        r = cliente_http.peticion("GET", "/api/notas", base=self.base)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["estado"], 200)
        self.assertEqual(r["formato"], "json")
        self.assertTrue(r["registro"]["lineas"][0]["t"].startswith("GET /api/notas HTTP/1.1"))
        self.assertIn("http", r["registro"]["filtro"])

        r = cliente_http.peticion("POST", "/api/notas", '{"texto": "hola desde http.client"}', base=self.base)
        self.assertEqual(r["estado"], 201)
        nota_id = json.loads(r["cuerpo"])["nota"]["id"]

        r = cliente_http.peticion("POST", "/api/notas", "<nota><texto>xml</texto></nota>", "xml", base=self.base)
        self.assertEqual(r["estado"], 201)
        self.assertEqual(r["formato"], "xml")

        r = cliente_http.peticion("DELETE", f"/api/notas/{nota_id}", base=self.base)
        self.assertEqual(r["estado"], 200)

    def test_validaciones(self):
        self.assertEqual(cliente_http.peticion("PUT", "/x", base=self.base)["status"], 400)
        self.assertEqual(cliente_http.peticion("GET", "ftp://x")["status"], 400)
        self.assertEqual(cliente_http.peticion("POST", "/api/notas", "{malo", base=self.base)["status"], 400)

    def test_servidor_apagado(self):
        r = cliente_http.peticion("GET", "http://127.0.0.1:1/")
        self.assertEqual(r["excepcion"], "ConnectionRefusedError")


class PruebasChatWeb(Base):
    def test_modo_demo(self):
        original = config.TCP["host"]
        config.TCP["host"] = ""
        try:
            a = self.entrar(app.test_client())
            b = self.entrar(app.test_client())
            self.assertTrue(a.post("/api/tcp/conectar", json={"usuario": "ana"}).get_json()["ok"])
            self.assertTrue(b.post("/api/tcp/conectar", json={"usuario": "beto"}).get_json()["ok"])
            self.assertTrue(a.post("/api/tcp/enviar", json={"texto": "hola", "para": "Todos"}).get_json()["ok"])
            self.assertTrue(a.post("/api/tcp/enviar", json={"texto": "secreto", "para": "beto"}).get_json()["ok"])
            eventos_b = b.get("/api/tcp/eventos?desde=0").get_json()
            self.assertEqual(eventos_b["modo"], "demo")
            textos = [e.get("texto") for e in eventos_b["eventos"]]
            self.assertIn("hola", textos)
            self.assertIn("secreto", textos)
            a.post("/api/tcp/desconectar")
            b.post("/api/tcp/desconectar")
        finally:
            config.TCP["host"] = original

    def test_modo_real_con_servidor(self):
        servidor = ServidorChat("127.0.0.1", 0, verbose=False)
        servidor.iniciar()
        original = dict(config.TCP)
        config.TCP.update(host="127.0.0.1", puerto=servidor.puerto)
        try:
            a = self.entrar(app.test_client())
            r = a.post("/api/tcp/conectar", json={"usuario": "web"}).get_json()
            self.assertTrue(r["ok"], r)
            self.assertEqual(r["modo"], "real")
            self.assertTrue(a.post("/api/tcp/enviar", json={"texto": "por socket real ✓"}).get_json()["ok"])
            for _ in range(50):
                datos = a.get("/api/tcp/eventos?desde=0").get_json()
                if any(e.get("texto") == "por socket real ✓" for e in datos["eventos"]) and datos["confirmados"]:
                    break
                time.sleep(0.05)
            self.assertTrue(any(e.get("texto") == "por socket real ✓" for e in datos["eventos"]))
            self.assertTrue(datos["confirmados"])
            self.assertEqual(datos["registro"]["filtro"], f"tcp.port == {servidor.puerto}")
            self.assertTrue(any('"tipo": "hola"' in l["t"] for l in datos["registro"]["lineas"]))
            a.post("/api/tcp/desconectar")
        finally:
            config.TCP.clear()
            config.TCP.update(original)
            servidor.detener()


class PruebasFTPWeb(Base):
    def setUp(self):
        super().setUp()
        self.original = dict(config.FTP)
        config.FTP["host"] = ""  # modo demo
        ftp_repo.vaciar_demo()

    def tearDown(self):
        ftp_repo.vaciar_demo()
        config.FTP.clear()
        config.FTP.update(self.original)

    def test_flujo_demo(self):
        self.entrar()
        r = self.web.post("/api/ftp/subir", data={"ruta": "/", "archivo": (io.BytesIO(b"\x00\x01binario"), "a.bin")},
                          content_type="multipart/form-data")
        self.assertEqual(r.status_code, 200, r.get_json())
        items = self.web.get("/api/ftp/listar?ruta=/").get_json()["items"]
        self.assertEqual(items[0]["nombre"], "a.bin")
        r = self.web.get("/api/ftp/descargar?ruta=/&nombre=a.bin")
        self.assertEqual(r.data, b"\x00\x01binario")
        registro = json.loads(base64.b64decode(r.headers["X-NetSuite-Registro"]))
        self.assertEqual(registro["protocolo"], "FTP")
        self.assertEqual(self.web.post("/api/ftp/eliminar", json={"ruta": "/", "nombre": "a.bin"}).status_code, 200)
        self.assertEqual(self.web.get("/api/ftp/listar?ruta=/../").status_code, 400)


class PruebasCorreoWeb(Base):
    def test_sin_configurar(self):
        original = dict(config.CORREO)
        config.CORREO.update(usuario="", password="")
        try:
            self.entrar()
            r = self.web.get("/api/correo/pop3")
            self.assertEqual(r.status_code, 400)
            self.assertIn("EMAIL_USER", r.get_json()["error"])
        finally:
            config.CORREO.clear()
            config.CORREO.update(original)


if __name__ == "__main__":
    unittest.main()
