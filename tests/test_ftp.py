"""Pruebas del cliente FTP contra un servidor pyftpdlib real en 127.0.0.1."""
import os
import tempfile
import threading
import unittest

import config
from modulos import ftp_repo

try:
    from pyftpdlib.authorizers import DummyAuthorizer
    from pyftpdlib.handlers import FTPHandler
    from pyftpdlib.servers import ThreadedFTPServer
except ImportError:  # pragma: no cover
    ThreadedFTPServer = None


@unittest.skipIf(ThreadedFTPServer is None, "pyftpdlib no está instalado")
class PruebasFTP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.carpeta = tempfile.mkdtemp()
        autorizador = DummyAuthorizer()
        autorizador.add_user("prueba", "secreta", cls.carpeta, perm="elradfmwMT")
        manejador = type("Manejador", (FTPHandler,), {"authorizer": autorizador})
        cls.servidor = ThreadedFTPServer(("127.0.0.1", 0), manejador)
        cls.puerto = cls.servidor.address[1]
        cls.hilo = threading.Thread(target=cls.servidor.serve_forever, kwargs={"timeout": 0.2}, daemon=True)
        cls.hilo.start()
        cls.original = dict(config.FTP)
        config.FTP.update(host="127.0.0.1", puerto=cls.puerto, usuario="prueba", password="secreta", timeout=5)

    @classmethod
    def tearDownClass(cls):
        config.FTP.clear()
        config.FTP.update(cls.original)
        cls.servidor.close_all()

    def test_ciclo_completo_binario(self):
        datos = os.urandom(70_000) + "ñandú".encode()
        r = ftp_repo.crear_carpeta("/", "reportes")
        self.assertTrue(r["ok"], r)
        r = ftp_repo.subir("/reportes", "captura.bin", datos)
        self.assertTrue(r["ok"], r)
        self.assertTrue(r["respuesta"].startswith("226"))
        lineas = [l["t"] for l in r["registro"]["lineas"]]
        self.assertIn("PASS ********", lineas, "la contraseña nunca debe quedar en el registro")
        self.assertTrue(any(l.startswith("STOR captura.bin") for l in lineas))
        self.assertIn("ftp", r["registro"]["filtro"])

        r = ftp_repo.listar("/reportes")
        self.assertTrue(r["ok"], r)
        self.assertEqual([(i["nombre"], i["tamano"]) for i in r["items"]], [("captura.bin", len(datos))])

        r = ftp_repo.descargar("/reportes", "captura.bin")
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["datos"], datos)

        r = ftp_repo.eliminar("/reportes", "captura.bin")
        self.assertTrue(r["ok"], r)
        r = ftp_repo.eliminar("/", "reportes", tipo="dir")
        self.assertTrue(r["ok"], r)
        self.assertEqual(ftp_repo.listar("/")["items"], [])

    def test_rutas_invalidas(self):
        self.assertEqual(ftp_repo.listar("/../etc")["status"], 400)
        self.assertEqual(ftp_repo.subir("/", "../x.txt", b"x")["status"], 400)

    def test_archivo_inexistente(self):
        r = ftp_repo.descargar("/", "no_existe.txt")
        self.assertFalse(r["ok"])
        self.assertEqual(r["status"], 404)

    def test_contrasena_incorrecta(self):
        config.FTP["password"] = "mala"
        try:
            r = ftp_repo.listar("/")
        finally:
            config.FTP["password"] = "secreta"
        self.assertFalse(r["ok"])
        self.assertIn("contraseña", r["error"])
        self.assertEqual(r["excepcion"], "error_perm")

    def test_servidor_apagado(self):
        config.FTP["puerto"] = 1  # nadie escucha ahí
        try:
            r = ftp_repo.listar("/")
        finally:
            config.FTP["puerto"] = self.puerto
        self.assertFalse(r["ok"])
        self.assertEqual(r["excepcion"], "ConnectionRefusedError")


if __name__ == "__main__":
    unittest.main()
