"""Pruebas del servidor y cliente de chat TCP (se ejecutan en 127.0.0.1 con un puerto libre)."""
import socket
import struct
import sys
import time
import unittest

from modulos import protocolo_chat as proto
from modulos.tcp_chat import ClienteChat
from servidor_tcp import ServidorChat


def esperar(condicion, segundos=3.0):
    limite = time.time() + segundos
    while time.time() < limite:
        if condicion():
            return True
        time.sleep(0.02)
    return False


class PruebasLector(unittest.TestCase):
    def test_tramas_partidas_y_pegadas(self):
        lector = proto.Lector()
        datos = proto.codificar("mensaje", texto="Hola, ¿qué tal? ñandú") + proto.codificar("usuarios")
        # Llega en pedazos arbitrarios, cortando incluso un carácter UTF-8 a la mitad
        tramas = []
        for i in range(0, len(datos), 7):
            tramas += lector.alimentar(datos[i:i + 7])
        self.assertEqual([t["tipo"] for t in tramas], ["mensaje", "usuarios"])
        self.assertEqual(tramas[0]["texto"], "Hola, ¿qué tal? ñandú")

    def test_trama_invalida(self):
        tramas = proto.Lector().alimentar(b"esto no es json\n")
        self.assertEqual(tramas[0]["tipo"], "invalida")


class PruebasServidor(unittest.TestCase):
    def setUp(self):
        self.servidor = ServidorChat("127.0.0.1", 0, verbose=False)
        self.servidor.iniciar()
        self.puerto = self.servidor.puerto
        self.clientes = []

    def tearDown(self):
        for c in self.clientes:
            c.cerrar()
        self.servidor.detener()

    def nuevo(self, usuario):
        c = ClienteChat("127.0.0.1", self.puerto, usuario, timeout=3)
        c.conectar()
        self.clientes.append(c)
        return c

    def test_broadcast_privado_y_ack(self):
        ana, beto, caro = self.nuevo("ana"), self.nuevo("beto"), self.nuevo("caro")
        self.assertTrue(esperar(lambda: len(ana.usuarios) == 3))

        ana.enviar("Hola a todos, acentos: áéíóú ñ")
        for c in (ana, beto, caro):
            self.assertTrue(esperar(lambda c=c: any(e["tipo"] == "mensaje" for e in c.eventos)))
        recibido = next(e for e in beto.eventos if e["tipo"] == "mensaje")
        self.assertEqual(recibido["texto"], "Hola a todos, acentos: áéíóú ñ")
        self.assertTrue(esperar(lambda: any(e.get("ack") for e in ana.eventos if e["tipo"] == "mensaje")))

        beto.enviar("solo para ana", para="ana")
        self.assertTrue(esperar(lambda: any(e["tipo"] == "privado" for e in ana.eventos)))
        time.sleep(0.2)
        self.assertFalse(any(e["tipo"] == "privado" for e in caro.eventos), "caro no debe ver el privado")

    def test_nombre_duplicado_rechazado(self):
        self.nuevo("ana")
        with self.assertRaises(ValueError):
            self.nuevo("ANA")

    def test_desconexion_abrupta(self):
        ana = self.nuevo("ana")
        # Cliente "crudo" que se va sin decir adiós (RST en vez de FIN)
        crudo = socket.create_connection(("127.0.0.1", self.puerto))
        crudo.sendall(proto.codificar("hola", usuario="intruso"))
        self.assertTrue(esperar(lambda: "intruso" in ana.usuarios))
        linger = struct.pack("hh" if sys.platform == "win32" else "ii", 1, 0)
        crudo.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, linger)
        crudo.close()
        self.assertTrue(esperar(lambda: "intruso" not in ana.usuarios))
        self.assertTrue(esperar(lambda: "intruso" not in self.servidor.usuarios))
        # El servidor sigue atendiendo
        ana.enviar("sigo aquí")
        self.assertTrue(esperar(lambda: any(e.get("texto") == "sigo aquí" for e in ana.eventos)))

    def test_privado_a_usuario_inexistente(self):
        ana = self.nuevo("ana")
        ana.enviar("hola", para="fantasma")
        self.assertTrue(esperar(lambda: any(e["tipo"] == "error" for e in ana.eventos)))

    def test_apagado_libera_puerto(self):
        self.nuevo("ana")
        self.servidor.detener()
        # Se puede volver a abrir el mismo puerto de inmediato
        otro = ServidorChat("127.0.0.1", self.puerto, verbose=False)
        otro.iniciar()
        otro.detener()


if __name__ == "__main__":
    unittest.main()
