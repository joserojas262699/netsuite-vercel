# NetSuite

Suite de colaboración para la red del laboratorio, al estilo de Google Workspace: **Correo, Drive y Chat** en una sola interfaz, cada app construida directamente sobre su protocolo. Proyecto Final de **Redes (1145C)**, Ingeniería en Software, ITSON.

| App | Protocolo | Puerto | Código |
|---|---|---|---|
| Correo | SMTP + IMAP + POP3 sobre TLS | 587, 993, 995 | `modulos/correo.py` |
| Drive | FTP (control + datos en modo pasivo) | 21, 60000-60010 | `modulos/ftp_repo.py`, `servidor_ftp.py` |
| Chat: mensajes | TCP (sockets propios, multihilo, ACK) | 5050 | `servidor_tcp.py`, `modulos/tcp_chat.py` |
| Chat: presencia y búsqueda de servidores | UDP (datagramas, broadcast) | 5051 | `servidor_udp.py`, `modulos/presencia_udp.py` |
| API REST (bono) | HTTP con JSON y XML | 80 / 443 | `modulos/cliente_http.py`, `/api/notas`, `/api/configuracion` |

Hay dos interfaces sobre la misma lógica de red: la **web** (`app.py`) y un **menú de consola** (`netsuite_cli.py`).

La app tiene dos vistas, con un interruptor arriba:

- **Vista normal**: una suite como cualquier otra. Sin puertos ni códigos; el inicio solo dice si todo funciona.
- **Vista técnica**: cada app muestra su protocolo y puerto; abajo aparece el último comando y su respuesta (por ejemplo `FTP 127.0.0.1:21  STOR informe.pdf → 226 Transfer complete`), y a la derecha el diálogo completo cliente/servidor con IP y puertos de cada socket y el filtro exacto para Wireshark.

Para la demo en el laboratorio, el reporte con Wireshark y las preguntas de la defensa: [docs/GUIA_DEFENSA.md](docs/GUIA_DEFENSA.md).

En línea: https://netsuite-vercel.vercel.app (chat, presencia y Drive con servidores integrados; ver [Vercel](#vercel)).

![Inicio en la vista normal: resumen de Correo, Drive y Chat](docs/panel.png)

![Chat con la vista técnica: tramas TCP y datagramas UDP reales, IP y puertos de cada socket, y filtros para Wireshark](docs/vista-tecnica.png)

---

## Arquitectura

![Arquitectura: dos interfaces, módulos de red, servidores y puertos](docs/arquitectura.png)

- **Interfaces** (`app.py` + `templates/` + `static/` para la web; `netsuite_cli.py` para la consola): solo reciben lo que pide el usuario y llaman a los módulos.
- **Lógica de red** (`modulos/`): un archivo por protocolo, sin nada de interfaz. Cada uno maneja sus excepciones y devuelve un resultado claro.
- **Configuración** (`config.py` + `.env`): IPs, puertos y credenciales fuera del código.

```
├── app.py                  Rutas web (Flask). Ejecuta la interfaz.
├── config.py               Lee el .env: IPs, puertos, credenciales.
├── servidor_tcp.py         Servidor de chat TCP multihilo.
├── servidor_udp.py         Servidor UDP: descubrimiento por broadcast y presencia.
├── netsuite_cli.py         Menú de consola: Chat, Drive, Correo, API y estado de la red.
├── cliente_tcp.py          Cliente de chat por consola (también lo usa netsuite_cli.py).
├── servidor_ftp.py         Servidor FTP de laboratorio (pyftpdlib).
├── modulos/
│   ├── protocolo_chat.py   Formato de las tramas del chat y lector de flujo TCP.
│   ├── tcp_chat.py         Cliente TCP del chat + conexión con la web + modo demo.
│   ├── integrados.py       Arranca los servidores TCP, UDP y FTP dentro de la app si no hay IP configurada.
│   ├── presencia_udp.py    Cliente UDP: estados (en línea, escribiendo, ausente) y descubrimiento.
│   ├── ftp_repo.py         Cliente FTP: listar, subir, descargar, borrar, carpetas.
│   ├── correo.py           SMTP con adjuntos, IMAP con carpetas y filtros, POP3.
│   ├── notificaciones.py   Correos automáticos: reporte de la red, avisos de Drive, historial del chat.
│   ├── cliente_http.py     Cliente REST (GET, POST, DELETE) con http.client.
│   ├── notas.py            API REST local de ejemplo (JSON y XML).
│   ├── estado.py           Revisa si cada servidor responde y mide la latencia.
│   ├── usuarios.py         Registro e inicio de sesión (contraseñas con hash).
│   ├── registro.py         Graba el diálogo de cada protocolo para la vista técnica.
│   └── errores.py          Traduce excepciones de red a mensajes claros.
├── templates/, static/     Interfaz web.
├── docs/                   Diagrama de arquitectura, capturas y guía de defensa.
└── tests/                  Pruebas automáticas (unittest).
```

---

## Instalación

Requiere **Python 3.10 o superior**.

```bash
git clone https://github.com/joserojas262699/netsuite-vercel.git
cd netsuite-vercel
python -m venv .venv
# Windows:            .venv\Scripts\activate
# Linux / macOS:      source .venv/bin/activate
pip install -r requirements.txt
```

Copia la configuración de ejemplo y edítala:

```bash
copy .env.example .env      # Windows
cp .env.example .env        # Linux / macOS
```

| Variable | Para qué sirve | Ejemplo |
|---|---|---|
| `APP_USER`, `APP_PASSWORD` | Cuenta administradora de la interfaz (las demás se crean con "Crear cuenta") | `admin` / `...` |
| `SECRET_KEY` | Firma la cookie de sesión | cadena larga aleatoria |
| `TCP_HOST`, `TCP_PORT` | Dónde está `servidor_tcp.py`. Vacío = servidor integrado en la app | `192.168.1.20`, `5050` |
| `TCP_BIND` | Interfaz donde escucha el servidor de chat | `0.0.0.0` |
| `UDP_HOST`, `UDP_PORT` | Servidor UDP de presencia (por defecto, el mismo equipo del chat) | `192.168.1.20`, `5051` |
| `FTP_HOST`, `FTP_PORT`, `FTP_USER`, `FTP_PASS` | Servidor FTP. Vacío = servidor integrado en la app | `192.168.1.20`, `21` |
| `SERVIDORES_INTEGRADOS` | `0` para no arrancar servidores integrados (los módulos sin IP quedan en modo demo) | `1` |
| `FTP_ROOT`, `FTP_PASSIVE_PORTS` | Carpeta y rango pasivo de `servidor_ftp.py` | `ftp_raiz`, `60000-60010` |
| `EMAIL_USER`, `EMAIL_APP_PASSWORD` | Cuenta de correo (en Gmail, contraseña de aplicación) | |
| `SMTP_SERVER`, `SMTP_PORT`, `SMTP_SECURITY` | `starttls` (587), `ssl` (465) o `ninguna` | `smtp.gmail.com`, `587` |
| `IMAP_SERVER`, `IMAP_PORT`, `IMAP_SSL` | Servidor IMAP | `imap.gmail.com`, `993` |
| `POP3_SERVER`, `POP3_PORT`, `POP3_SSL` | Servidor POP3 | `pop.gmail.com`, `995` |
| `MAIL_VERIFY_TLS` | `false` solo con servidores de prueba con certificado autofirmado | `true` |
| `NOTIFY_TO` | A quién llegan los correos automáticos (vacío = `EMAIL_USER`) | `equipo@...` |
| `SSLKEYLOGFILE` | Opcional: claves TLS para descifrar en Wireshark | `C:\Users\yo\sslkeys.log` |

> El archivo `.env` está en `.gitignore`. Nunca subas contraseñas a GitHub.

**En una sola computadora** basta con `python app.py` y abrir `http://localhost:5000`: si el `.env` no trae IP de servidores, la app arranca sus servidores integrados de chat, presencia y FTP en `127.0.0.1`, igual que en Vercel.

**Qué cuenta de correo usar.** Con Gmail: activa la verificación en dos pasos y crea una contraseña de aplicación. Con la cuenta institucional (potros): pon su servidor SMTP/IMAP/POP3 en el `.env`; si el proveedor bloquea el inicio de sesión con usuario y contraseña desde programas externos (Microsoft 365 suele hacerlo), usen Gmail o un servidor de prueba. La app funciona igual con cualquiera.

---

## Demo en el laboratorio (dos equipos)

**Equipo A (servidor)**, por ejemplo `192.168.1.20`:

```bash
python servidor_tcp.py        # chat en 0.0.0.0:5050/tcp
python servidor_udp.py        # presencia y descubrimiento en 0.0.0.0:5051/udp
python servidor_ftp.py        # FTP en 0.0.0.0:21 (en Linux usa --puerto 2121 o sudo)
```

**Equipo B (cliente)**: en su `.env` pone `TCP_HOST=192.168.1.20` y `FTP_HOST=192.168.1.20`, y luego:

```bash
python app.py                 # abre http://localhost:5000
```

Si no sabes la IP del servidor, en Chat usa **Buscar**: la app manda un broadcast UDP a toda la red y lista los servidores NetSuite que contestan.

Sin navegador, todo lo anterior está en el menú de consola: `python netsuite_cli.py` (opción `v` para ver el diálogo de cada protocolo). Solo el chat: `python cliente_tcp.py --host 192.168.1.20 --usuario jose`.
Para que más compañeros usen la misma interfaz, abren `http://<IP del equipo B>:5000` en su navegador.

### Firewall

Windows (PowerShell o CMD **como administrador**) en el equipo A:

```bat
netsh advfirewall firewall add rule name="NetSuite chat" dir=in action=allow protocol=TCP localport=5050
netsh advfirewall firewall add rule name="NetSuite presencia" dir=in action=allow protocol=UDP localport=5051
netsh advfirewall firewall add rule name="NetSuite FTP control" dir=in action=allow protocol=TCP localport=21
netsh advfirewall firewall add rule name="NetSuite FTP pasivo" dir=in action=allow protocol=TCP localport=60000-60010
netsh advfirewall firewall add rule name="NetSuite web" dir=in action=allow protocol=TCP localport=5000
```

Linux: `sudo ufw allow 5050/tcp && sudo ufw allow 5051/udp && sudo ufw allow 2121/tcp && sudo ufw allow 60000:60010/tcp && sudo ufw allow 5000/tcp`

Comprobar desde el equipo B: `Test-NetConnection 192.168.1.20 -Port 5050` (Windows) o `nc -vz 192.168.1.20 5050` (Linux).
El panel principal de la app hace lo mismo: cada LED se enciende solo si el servidor contesta (saludo de tres pasos en TCP; datagrama de ida y vuelta en UDP) y muestra la latencia.

Al terminar, borra las reglas: `netsh advfirewall firewall delete rule name="NetSuite chat"` (y así con las demás).

---

## Wireshark

Activa **Vista técnica** en la barra superior: cada acción muestra el diálogo cliente (C) / servidor (S), las IP y puertos reales y un botón para copiar el filtro. Si capturas en el mismo equipo, usa el adaptador **Npcap Loopback** (Windows) o `lo` (Linux).

| Qué mostrar en el reporte | Filtro | Qué buscar |
|---|---|---|
| Saludo de tres pasos y cierre | `tcp.port == 5050 && tcp.flags.syn == 1` y luego `tcp.flags.fin == 1` | SYN, SYN-ACK, ACK al conectar; FIN, ACK al desconectar |
| Tramas de datos del chat | `tcp.port == 5050 && tcp.len > 0` | Clic derecho → Seguir → Flujo TCP: se ven las tramas JSON en UTF-8 |
| Presencia por UDP | `udp.port == 5051` | Datagramas sueltos de unos 60 bytes, sin SYN ni ACK; cada uno lleva el estado completo |
| Descubrimiento por broadcast | `udp.port == 5051 && eth.dst == ff:ff:ff:ff:ff:ff` | El datagrama `descubrir` va a 255.255.255.255 y cada servidor contesta solo al que preguntó |
| Comandos y respuestas FTP | `ftp` | `USER`, `PASS`, `PASV` / `227`, `STOR`, `RETR`, `DELE`, `226`, `250` |
| Datos de un archivo FTP | `ftp-data` | La segunda conexión, hacia un puerto del rango pasivo |
| Sesión SMTP | `smtp \|\| tcp.port == 587` | `220`, `EHLO`, `STARTTLS`; después todo va cifrado (TLS) |
| Sesión IMAP / POP3 | `tcp.port == 993` / `tcp.port == 995` | Handshake TLS (Client Hello, Server Hello) y datos cifrados |
| Cliente HTTP | `http` | `GET /api/notas`, `POST` con cuerpo JSON, `HTTP/1.1 201 CREATED` |

### Ver los comandos de SMTP, IMAP y POP3 aunque vayan cifrados

Python escribe las claves de sesión TLS en el archivo que indique `SSLKEYLOGFILE` (la app usa `ssl.create_default_context()`, que lo respeta).

1. En el `.env` agrega `SSLKEYLOGFILE=C:\Users\tu_usuario\sslkeys.log` y reinicia `app.py`.
2. En Wireshark: Editar → Preferencias → Protocols → TLS → **(Pre)-Master-Secret log filename** → elige ese archivo.
3. Envía un correo o consulta la bandeja: Wireshark ahora decodifica `AUTH`, `MAIL FROM`, `SELECT`, `FETCH`, `RETR`…

Borra el archivo de claves al terminar la práctica.

---

## Detalles de cada módulo

### Módulo 1: chat TCP

- `servidor_tcp.py` acepta conexiones en un hilo y atiende a cada cliente en **su propio hilo** (`threading`). Usa `SO_REUSEADDR` para liberar el puerto al reiniciar y `SO_KEEPALIVE` para detectar clientes caídos.
- **Protocolo estructurado**: cada trama es un objeto JSON en UTF-8 terminado en `\n`.

| Cliente → servidor | Servidor → cliente |
|---|---|
| `{"tipo": "hola", "usuario": "yahir"}` | `{"tipo": "bienvenida", "usuarios": [...]}` o `{"tipo": "error", "motivo": ...}` |
| `{"tipo": "mensaje", "texto": "...", "ref": 1}` | `{"tipo": "mensaje", "id": 7, "de": "yahir", "texto": "..."}` a todos |
| `{"tipo": "privado", "para": "jose", "texto": "...", "ref": 2}` | `{"tipo": "privado", ...}` solo al destinatario y al remitente |
| `{"tipo": "usuarios"}` | `{"tipo": "usuarios", "lista": [...]}` |
| `{"tipo": "adios"}` | `{"tipo": "ack", "ref": 1, "id": 7}` confirma cada mensaje |

- TCP es un flujo de bytes: un `recv()` puede traer media trama o varias juntas. `Lector` (en `protocolo_chat.py`) acumula los bytes y entrega solo tramas completas, así nunca se mezclan mensajes.
- Desconexión normal (`recv` devuelve vacío), abrupta (`ConnectionResetError`) o por datos inválidos: el servidor retira al usuario, cierra su socket y avisa a los demás. Ctrl+C apaga el servidor limpiamente.
- En la web, `app.py` mantiene **un socket TCP real por cada sesión del navegador** contra `servidor_tcp.py`.

#### TCP frente a UDP dentro del mismo chat

| | Mensajes (TCP 5050) | Presencia y búsqueda (UDP 5051) |
|---|---|---|
| Conexión | Saludo de tres pasos y cierre con FIN | Ninguna: cada datagrama viaja solo |
| Entrega | Garantizada, en orden, con ACK propio por mensaje | Puede perderse; el siguiente latido corrige el estado |
| Límites del mensaje | Flujo de bytes: hay que separar tramas con `\n` | Cada datagrama es un mensaje completo |
| Para qué se usa | Lo que no se puede perder: los mensajes | Lo que se repite y caduca: "escribiendo…", "ausente", "¿quién es servidor?" |
| A muchos a la vez | Un envío por cada socket conectado | Un solo broadcast a 255.255.255.255 |

`servidor_udp.py` reenvía cada cambio de estado a los demás, manda la lista completa cada 10 s y da por desconectado a quien deja de enviar latidos 12 s. Si la pestaña del navegador se oculta, el estado pasa a "ausente".

### Módulo 2: FTP

- Conexión autenticada (`USER`/`PASS`), listado con `MLSD` (o `NLST` + `SIZE` si el servidor no lo tiene), navegación por carpetas, subida (`STOR`), descarga (`RETR`), borrado de archivos (`DELE`) y carpetas vacías (`RMD`), creación de carpetas (`MKD`).
- Todo en modo binario (`TYPE I`): sirve igual para `.txt` que para `.pdf`, `.png` o `.pcapng`.
- Las rutas se validan (no se permite `..` ni caracteres inválidos) y los errores del servidor se traducen: `530` contraseña incorrecta, `550` no existe o sin permiso.
- **Integración**: el historial del chat se puede subir al FTP con un clic, o adjuntar a un correo.

### Módulo 3: correo

- **SMTP**: mensaje MIME con asunto, cuerpo y adjuntos; `STARTTLS` (587) o SSL (465). Revisa el código de cada paso: `220` conexión, `250` EHLO, `220` STARTTLS, `235` AUTH, `250` MAIL FROM, `250` RCPT TO, `354`/`250` DATA, `221` QUIT. Si un código no es el esperado, se detiene y explica cuál falló.
- **IMAP**: lista carpetas (`LIST`, con nombres en UTF-7 modificado), filtra por estado (`ALL`, `UNSEEN`, `SEEN`) y texto (`SEARCH CHARSET UTF-8`), lee sin marcar como leído (`BODY.PEEK[]`) y cambia la bandera `\Seen` con `STORE`.
- **POP3**: `USER`/`PASS`, `STAT` y `RETR` de los últimos mensajes completos; se analizan cabeceras, cuerpo y adjuntos.
- **Notificaciones automáticas** (`modulos/notificaciones.py`), enviadas por el mismo cliente SMTP a `NOTIFY_TO`:
  - **Reporte de la red** (Inicio → Enviar reporte por correo, o opción 5 de la consola): tabla con el estado y la latencia de cada servidor y `estado_red.csv` adjunto.
  - **Archivo nuevo en Drive** (casilla "Avisar por correo" al subir): nombre, tamaño, carpeta y quién lo subió.
  - **Historial del chat** (Chat → Historial → Enviar por correo): la conversación como `.txt` adjunto.

| | POP3 | IMAP |
|---|---|---|
| Dónde viven los correos | Se descargan al cliente | Se quedan en el servidor |
| Carpetas | Solo la bandeja de entrada | Todas (`LIST`, `SELECT`) |
| Estado leído / no leído | No existe | Banderas como `\Seen` |
| Búsqueda | No; hay que descargar | En el servidor (`SEARCH`) |
| Varios dispositivos | Cada uno tiene su copia | Todos ven el mismo buzón |

### Módulo extra: HTTP / REST

`cliente_http.py` usa `http.client` (la librería de bajo nivel de Python) para hacer `GET`, `POST` y `DELETE`, enviar cuerpos JSON o XML y mostrar la línea de estado, los encabezados y el cuerpo. La propia app expone una API de ejemplo:

```
GET    /api/notas              lista en JSON (o XML con ?formato=xml)
POST   /api/notas              crea una nota (JSON o XML)  → 201 Created
DELETE /api/notas/{id}         la borra                    → 200 o 404
GET    /api/configuracion      puertos y servidores de la suite (JSON o XML), sin contraseñas
```

En **API REST** hay ejemplos listos: leer la configuración, listar, crear en JSON o en XML y borrar.

---

## Cuentas de usuario

Cualquiera puede crear su cuenta desde la pantalla de inicio ("Crear cuenta"). Las contraseñas se guardan como hash con sal (`werkzeug.security`), nunca en texto, en `data/usuarios.json` (en Vercel, en `/tmp`, que se borra cuando la función se recicla). La cuenta de `APP_USER` / `APP_PASSWORD` siempre existe.

## Manejo de errores

`modulos/errores.py` traduce cada excepción a un mensaje que dice qué pasó y cómo arreglarlo. Se atrapan por tipo: `socket.timeout`, `ConnectionRefusedError`, `ConnectionResetError`, `socket.gaierror` (host inexistente), `ssl.SSLError`, `ftplib.error_perm`, `smtplib.SMTPAuthenticationError`, `SMTPRecipientsRefused`, `poplib.error_proto`, `imaplib.IMAP4.error`, entre otras. Ningún error de red tumba la aplicación; la vista técnica muestra además el nombre de la excepción.

---

## Pruebas

```bash
pip install aiosmtpd          # opcional, para probar SMTP
python -m unittest discover -s tests -t . -v
```

41 pruebas: registro e inicio de sesión, descubrimiento y presencia por UDP (incluye datagramas inválidos y expiración), tramas partidas o pegadas, broadcast, privados y ACK, nombres duplicados, desconexión abrupta, liberación del puerto, ciclo FTP completo con un archivo binario contra un servidor real, rutas inválidas, contraseña incorrecta, servidor apagado, armado MIME y envío SMTP, correos automáticos (reporte y aviso), API web y configuración en JSON/XML, chat por la web en modo real y demo, servidores integrados (chat, presencia y FTP por 127.0.0.1), y el cliente HTTP con GET, POST y DELETE en JSON y XML.

---

## Vercel

El repositorio se despliega solo en Vercel. Como ahí no hay servidores del laboratorio, la app arranca los suyos **dentro de la misma función** (`modulos/integrados.py`) y se conecta a ellos por `127.0.0.1`:

| App | Qué corre en Vercel |
|---|---|
| Chat | `servidor_tcp.py` y `servidor_udp.py` integrados: sockets TCP y datagramas UDP reales |
| Drive | Servidor FTP integrado (pyftpdlib) con modo pasivo; los archivos viven en `/tmp` |
| Correo | SMTP, IMAP y POP3 reales contra la cuenta configurada |
| API REST | HTTP real contra la propia app |

Límites: Vercel recicla la función cuando no hay uso, y con ella se borran los archivos de Drive y el historial del chat. Si reparte a los usuarios en varias instancias, cada una tiene su propio chat. No hay broadcast UDP (no hay red local), así que **Buscar** solo encuentra al servidor integrado.

Variables en Vercel (Settings → Environment Variables): `APP_USER`, `APP_PASSWORD`, `SECRET_KEY` y, para el correo, `EMAIL_USER` y `EMAIL_APP_PASSWORD`. Vercel limita cada subida a 4.5 MB.

Las capturas de Wireshark no se pueden tomar en Vercel: se corre la misma app en una computadora (`python app.py`, sin IP de servidores en el `.env`) y se captura en el adaptador de loopback. Los pasos están en [docs/GUIA_DEFENSA.md](docs/GUIA_DEFENSA.md).

---

## Cómo cumple la rúbrica

| Criterio | Dónde se ve |
|---|---|
| Servidor TCP multihilo, varios clientes, desconexiones abruptas, liberación de puertos | `servidor_tcp.py`; pruebas `test_desconexion_abrupta`, `test_apagado_libera_puerto` |
| Broadcast, privados, UTF-8 explícito, protocolo estructurado | `modulos/protocolo_chat.py`; tramas JSON visibles en la vista técnica |
| TCP y UDP con su uso adecuado | Mensajes por TCP; presencia, "escribiendo" y descubrimiento por UDP (`servidor_udp.py`) |
| FTP: autenticación, listar, subir, descargar, borrar; texto y binario; rutas y permisos | `modulos/ftp_repo.py`; prueba `test_ciclo_completo_binario` |
| SMTP con adjuntos MIME, TLS y validación de códigos | `correo.enviar()`; recibo con los códigos de cada paso |
| Envío automatizado de notificaciones o reportes | `modulos/notificaciones.py`: reporte de la red con CSV, avisos de Drive, historial del chat |
| POP3 e IMAP con carpetas, estados, cabeceras y cuerpo | `correo.carpetas()`, `mensajes_imap()`, `leer_imap()`, `marcar_imap()`, `descargar_pop3()` |
| Menú principal (CLI o GUI) que integra los tres módulos | Web (`app.py`) y consola (`netsuite_cli.py`) sobre los mismos `modulos/` |
| Código modular y manejo exhaustivo de excepciones | `app.py` solo rutas; `modulos/` red; `modulos/errores.py` |
| Configuración externa e interoperabilidad entre equipos | `.env` + `config.py`; servidores escuchan en `0.0.0.0` |
| Evidencia en Wireshark | Sección Wireshark de este README, la vista técnica y la lista de capturas de `docs/GUIA_DEFENSA.md` |
| Diagrama de arquitectura y puertos para el reporte | `docs/arquitectura.png` (fuente editable: `docs/arquitectura.svg`) |
| Demostración en vivo | Guion para Vercel en `docs/GUIA_DEFENSA.md`; entre dos equipos con firewall, sección "Demo en el laboratorio" |
| Bono HTTP | `modulos/cliente_http.py` y `/api/notas` |
