"""Pruebas del módulo de correo: armado MIME, utilidades y envío SMTP real contra aiosmtpd."""
import email
import socket
import time
import unittest
from email.policy import default

import config
from modulos import correo, notificaciones

try:
    from aiosmtpd.controller import Controller
except ImportError:  # aiosmtpd es opcional: pip install aiosmtpd
    Controller = None


class PruebasUtilidades(unittest.TestCase):
    def test_utf7_imap(self):
        self.assertEqual(correo._decodificar_utf7("Categor&AO0-as"), "Categorías")
        self.assertEqual(correo._decodificar_utf7("A&-B"), "A&B")

    def test_destinatarios(self):
        self.assertEqual(correo.destinatarios("a@b.com; c@d.mx"), ["a@b.com", "c@d.mx"])
        with self.assertRaises(ValueError):
            correo.destinatarios("sin-arroba")

    def test_html_a_texto(self):
        self.assertEqual(correo._html_a_texto("<p>Hola&nbsp;<b>mundo</b></p><script>x</script>").strip(), "Hola\xa0mundo")

    def test_mensaje_con_adjuntos(self):
        mensaje = correo.construir_mensaje("yo@a.com", ["tu@b.com"], "Acentos ñ", "Cuerpo ✓",
                                           [("r.pdf", b"%PDF-1.4", None), ("h.txt", b"hola", "text/plain")])
        crudo = correo._aplanar(mensaje)
        self.assertIn(b"\r\n", crudo)
        crudo.decode("ascii")  # todo el mensaje viaja en ASCII (cabeceras RFC 2047, cuerpo QP, adjuntos base64)
        leido = email.message_from_bytes(crudo, policy=default)
        self.assertEqual(str(leido["subject"]), "Acentos ñ")
        self.assertEqual([a.get_filename() for a in leido.iter_attachments()], ["r.pdf", "h.txt"])


def esperar_recibido(recibidos, segundos=2.0):
    limite = time.time() + segundos
    while time.time() < limite and not recibidos:
        time.sleep(0.02)
    return bool(recibidos)


@unittest.skipIf(Controller is None, "aiosmtpd no está instalado")
class PruebasSMTP(unittest.TestCase):
    def setUp(self):
        self.recibidos = []

        class Manejador:
            async def handle_DATA(inner, server, session, envelope):
                self.recibidos.append(envelope)
                return "250 Recibido"

        with socket.socket() as libre:  # aiosmtpd necesita un puerto concreto
            libre.bind(("127.0.0.1", 0))
            puerto = libre.getsockname()[1]
        self.controlador = Controller(Manejador(), hostname="127.0.0.1", port=puerto)
        self.controlador.start()
        self.original = dict(config.CORREO)
        config.CORREO.update(usuario="yo@netsuite.local", password="x", smtp_host="127.0.0.1",
                             smtp_puerto=puerto, smtp_seguridad="ninguna", timeout=5, notificar_a="yo@netsuite.local")

    def tearDown(self):
        self.controlador.stop()
        config.CORREO.clear()
        config.CORREO.update(self.original)

    def test_envio_con_codigos(self):
        r = correo.enviar("destino@netsuite.local", "Prueba", "Hola", [("a.txt", b"adjunto", "text/plain")])
        self.assertTrue(r["ok"], r)
        self.assertEqual([p["codigo"] for p in r["pasos"]], [220, 250, 250, 250, 250, 221])
        for _ in range(50):
            if self.recibidos:
                break
            time.sleep(0.02)
        self.assertEqual(self.recibidos[0].rcpt_tos, ["destino@netsuite.local"])

    def test_reporte_automatico_con_csv(self):
        estado = {"servicios": [
            {"clave": "tcp", "protocolo": "TCP", "host": "10.0.0.5", "puerto": 5050, "estado": "activo", "ms": 1.2},
            {"clave": "ftp", "protocolo": "FTP", "host": "10.0.0.5", "puerto": 21, "estado": "caido", "error": "timeout"},
        ], "equipo": {"servidor": "lab-14", "ip_servidor": "10.0.0.9", "entorno": "Local"}}
        r = notificaciones.reporte_estado(estado, "profe@netsuite.local", "yahir")
        self.assertTrue(r["ok"], r)
        self.assertTrue(esperar_recibido(self.recibidos))
        mensaje = email.message_from_bytes(self.recibidos[-1].original_content, policy=default)
        self.assertIn("1 de 2", str(mensaje["subject"]))
        self.assertEqual([a.get_filename() for a in mensaje.iter_attachments()], ["estado_red.csv"])

    def test_aviso_de_archivo(self):
        r = notificaciones.aviso_archivo("reporte.pdf", "/entregas", 2048, "yahir")
        self.assertTrue(r["ok"], r)
        self.assertTrue(esperar_recibido(self.recibidos))
        self.assertEqual(self.recibidos[-1].rcpt_tos, ["yo@netsuite.local"])  # NOTIFY_TO cae en EMAIL_USER

    def test_destinatario_invalido(self):
        r = correo.enviar("no-valido", "x", "y")
        self.assertEqual(r["status"], 400)


if __name__ == "__main__":
    unittest.main()
