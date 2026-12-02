"""Servidores integrados: la app arranca TCP, UDP y FTP en 127.0.0.1 cuando no hay IP configurada."""
import copy
import tempfile
import time
import unittest

import config
from modulos import ftp_repo, integrados, presencia_udp, tcp_chat


class PruebaIntegrados(unittest.TestCase):
    def setUp(self):
        self.respaldo = {n: copy.deepcopy(getattr(config, n)) for n in ("TCP", "UDP", "FTP")}
        self.carpeta = tempfile.TemporaryDirectory()
        config.INTEGRADOS = True
        config.TCP.update(host="", puerto=0)
        config.UDP.update(host="", puerto=0)
        config.FTP.update(host="", puerto=0, usuario="", password="", carpeta_servidor=self.carpeta.name,
                          puertos_pasivos="0")
        integrados._arrancado = False
        integrados.ESTADO.clear()

    def tearDown(self):
        for sid in ("s1", "s2"):
            tcp_chat.desconectar(sid)
        for servicio in ("tcp", "udp"):
            servidor = integrados.ESTADO.get(servicio, {}).get("servidor")
            if servidor:
                servidor.detener()
        ftp = integrados.ESTADO.get("ftp", {}).get("servidor")
        if ftp:
            ftp.close_all()
        integrados.ESTADO.clear()
        integrados._arrancado = False
        config.INTEGRADOS = False
        for nombre, valor in self.respaldo.items():
            getattr(config, nombre).clear()
            getattr(config, nombre).update(valor)
        self.carpeta.cleanup()

    def test_arranca_y_se_usa_por_loopback(self):
        estado = integrados.arrancar()
        self.assertEqual(set(estado), {"tcp", "udp", "ftp"})
        self.assertTrue(all("puerto" in v for v in estado.values()), estado)
        self.assertEqual(config.TCP["host"], "127.0.0.1")
        self.assertEqual(tcp_chat.modo(), "real")
        self.assertEqual(ftp_repo.modo(), "real")

        # Chat: dos sesiones web con sockets TCP reales hacia el servidor integrado
        self.assertTrue(tcp_chat.conectar("s1", "ana")["conectado"])
        self.assertTrue(tcp_chat.conectar("s2", "luis")["conectado"])
        tcp_chat.enviar("s1", "Hola, ¿me lees?", None)
        textos = []
        for _ in range(30):
            textos = [e.get("texto") for e in tcp_chat.estado("s2", 0)["eventos"]]
            if "Hola, ¿me lees?" in textos:
                break
            time.sleep(0.05)
        self.assertIn("Hola, ¿me lees?", textos)
        self.assertTrue(tcp_chat.estado("s1", 0)["registro"]["lineas"])

        # Presencia: el servidor UDP integrado contesta al descubrimiento
        hallados = presencia_udp.descubrir(espera=0.5)["servidores"]
        self.assertIn("127.0.0.1", [s["ip"] for s in hallados])

        # Drive: el FTP integrado trae carpetas de inicio y acepta archivos binarios
        listado = ftp_repo.listar("/")
        self.assertTrue(listado["ok"], listado.get("error"))
        nombres = [i["nombre"] for i in listado["items"]]
        self.assertIn("Entregas", nombres)
        datos = bytes(range(256)) * 4
        self.assertTrue(ftp_repo.subir("/Entregas", "prueba.bin", datos)["ok"])
        self.assertEqual(ftp_repo.descargar("/Entregas", "prueba.bin")["datos"], datos)

    def test_no_arranca_si_hay_servidor_configurado(self):
        config.TCP["host"] = "192.0.2.10"
        config.UDP["host"] = "192.0.2.10"
        config.FTP["host"] = "192.0.2.10"
        self.assertEqual(integrados.arrancar(), {})


if __name__ == "__main__":
    unittest.main()
