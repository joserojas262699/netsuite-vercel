"""Pruebas del servidor UDP: descubrimiento, presencia, reenvío y expiración."""
import json
import socket
import time
import unittest
from unittest import mock

import config
import servidor_udp
from modulos import presencia_udp
from servidor_udp import ServidorUDP


def esperar(condicion, segundos=3.0):
    limite = time.time() + segundos
    while time.time() < limite:
        if condicion():
            return True
        time.sleep(0.02)
    return False


class PruebasUDP(unittest.TestCase):
    def setUp(self):
        self.servidor = ServidorUDP("127.0.0.1", 0, verbose=False)
        self.servidor.iniciar()
        self.original = dict(config.UDP)
        config.UDP.update(host="127.0.0.1", puerto=self.servidor.puerto)
        self.clientes = []

    def tearDown(self):
        for c in self.clientes:
            c.cerrar()
        self.servidor.detener()
        config.UDP.clear()
        config.UDP.update(self.original)

    def nuevo(self, usuario):
        c = presencia_udp.ClientePresencia("127.0.0.1", self.servidor.puerto, usuario)
        self.clientes.append(c)
        return c

    def test_descubrir(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(2)
        sock.sendto(b'{"tipo": "descubrir"}', ("127.0.0.1", self.servidor.puerto))
        respuesta = json.loads(sock.recv(2048))
        sock.close()
        self.assertEqual(respuesta["tipo"], "servidor")
        self.assertEqual(respuesta["udp"], self.servidor.puerto)

    def test_descubrir_desde_modulo(self):
        r = presencia_udp.descubrir(espera=0.6)
        self.assertTrue(any(s["ip"] == "127.0.0.1" for s in r["servidores"]), r)
        self.assertEqual(r["registro"]["filtro"], f"udp.port == {self.servidor.puerto}")

    def test_presencia_y_escribiendo(self):
        ana, beto = self.nuevo("ana"), self.nuevo("beto")
        ana.latido("en_linea")
        beto.latido("en_linea")
        self.assertTrue(esperar(lambda: ana.estados.get("beto") == "en_linea"))
        beto.latido("escribiendo")
        self.assertTrue(esperar(lambda: ana.estados.get("beto") == "escribiendo"))
        beto.cerrar()
        self.clientes.remove(beto)
        self.assertTrue(esperar(lambda: "beto" not in ana.estados))

    def test_datagrama_invalido_no_tumba_servidor(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.sendto(b"\xff\xfe basura", ("127.0.0.1", self.servidor.puerto))
        sock.sendto(b'{"tipo": "descubrir"}', ("127.0.0.1", self.servidor.puerto))
        sock.settimeout(2)
        self.assertEqual(json.loads(sock.recv(2048))["tipo"], "servidor")
        sock.close()

    def test_expira_sin_latidos(self):
        ana = self.nuevo("ana")
        ana.latido("en_linea")
        self.assertTrue(esperar(lambda: "ana" in self.servidor.usuarios))
        with mock.patch.object(servidor_udp, "EXPIRA", 0.3):
            self.assertTrue(esperar(lambda: "ana" not in self.servidor.usuarios, 3))


if __name__ == "__main__":
    unittest.main()
