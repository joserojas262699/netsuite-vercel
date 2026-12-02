"""Las pruebas levantan sus propios servidores; los integrados se prueban en test_integrados.py."""
import os

os.environ.setdefault("SERVIDORES_INTEGRADOS", "0")
