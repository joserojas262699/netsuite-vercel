# Guía de defensa y reporte técnico

Esta guía cubre los dos entregables que no son código: la **presentación** (desde Vercel) y el **reporte con capturas de Wireshark**. La rúbrica 4 (25%) se califica aquí, y una de sus condiciones es que *todos* los integrantes respondan con dominio técnico. Léanla todos, no solo quien presente.

---

## 1. Cómo funciona en Vercel

Vercel no tiene servidores del laboratorio, así que la app arranca los suyos **dentro del mismo proceso** (`modulos/integrados.py`): el servidor de chat TCP, el de presencia UDP y un servidor FTP, todos en `127.0.0.1`. La interfaz se conecta a ellos con sockets reales: hay saludo de tres pasos, tramas JSON con ACK, datagramas UDP y comandos FTP de verdad. El correo usa la cuenta de Gmail configurada en Vercel.

| App | En Vercel |
|---|---|
| Chat | TCP real contra `servidor_tcp.py` integrado; presencia por UDP contra `servidor_udp.py` integrado |
| Drive | FTP real contra un servidor pyftpdlib integrado (archivos en `/tmp` de Vercel) |
| Correo | SMTP, IMAP y POP3 reales contra Gmail |
| API REST | HTTP real contra la propia app |

Límites que conviene decir antes de que pregunten: los archivos de Drive se borran cuando Vercel recicla la función, y si Vercel reparte a los usuarios en dos instancias, cada una tiene su propio chat. Para una presentación en clase no pasa.

---

## 2. Guion de la presentación

| Rol | Quién | Qué hace |
|---|---|---|
| Presenta | Integrante 1 | Maneja la app en el proyector |
| Chat | Integrante 2 | Entra al chat desde su celular o laptop |
| Técnico | Integrante 3 | Explica la vista técnica y los filtros de Wireshark |
| Reporte | Integrante 4 | Muestra las capturas del PDF y responde sobre el código |

| Paso | Qué se muestra | Qué se dice |
|---|---|---|
| 1 | Entrar a la app y **Inicio** | Es una suite como Google Workspace: correo, archivos y chat. "Todo funciona" resume el estado de los servidores. |
| 2 | Activar **Vista técnica** | Aparecen los puertos de cada servicio. Cada LED en ámbar significa que el saludo TCP con ese puerto funcionó; para UDP, que llegó la respuesta a un datagrama. |
| 3 | **Chat**: entrar con un nombre; el integrante 2 entra desde su celular | Cada sesión abre su propio socket TCP; el servidor atiende a cada cliente en un hilo. |
| 4 | Mandar un mensaje con acentos y eñes, luego uno privado | Trama JSON en UTF-8; el servidor la reenvía y contesta `ack`. El privado solo llega a su destinatario. |
| 5 | El integrante 2 escribe sin enviar: aparece "escribiendo…" | Ese estado viaja por UDP: datagramas sueltos, sin conexión. |
| 6 | En la vista técnica, mostrar el flujo TCP y el UDP lado a lado | Diferencia entre TCP y UDP con tráfico real. |
| 7 | **Historial → Guardar en Drive** y abrir **Drive** | Integración: el historial del chat se sube por FTP (`STOR`). |
| 8 | Subir un PDF con "Avisar por correo", descargarlo y borrarlo | Archivo binario (`TYPE I`), `RETR`, `DELE`, y un aviso automático por SMTP. |
| 9 | **Correo → Redactar** con adjunto | En la vista técnica, el recibo muestra cada código SMTP: 220, 250, 220, 235, 250, 250, 250, 221. |
| 10 | **Bandeja**: "No leídos", abrir un correo, marcar como leído | IMAP: `SEARCH UNSEEN`, `FETCH BODY.PEEK[]`, `STORE +FLAGS (\Seen)`. |
| 11 | **Descargar** | POP3: `RETR` baja el mensaje completo; no hay carpetas ni estados. |
| 12 | **Inicio → Enviar reporte por correo** | Notificación automática: el programa arma el reporte y lo manda por SMTP con un CSV. |
| 13 | **API REST**: Leer configuración, Crear nota (XML), Borrar una nota que no existe | GET, POST y DELETE con JSON y XML; el 404 se maneja sin romper nada. |
| 14 | Mostrar el PDF con las capturas | Lo que muestra la vista técnica es lo mismo que capturó Wireshark. |

Si algo falla en vivo, el diagnóstico es parte de la calificación: en la vista técnica, **Inicio** dice qué servidor no responde y por qué (timeout, rechazo, puerto UDP cerrado).

---

## 3. Capturas para el reporte

Desde Vercel no se puede capturar: el tráfico de chat, FTP y correo ocurre dentro de los servidores de Vercel, y Wireshark solo vería el HTTPS entre el navegador y el sitio. Las capturas se hacen **en una sola computadora**, con la misma app corriendo local:

1. Instalar Python 3.10+ y [Wireshark](https://www.wireshark.org/) (en Windows, con Npcap y la opción de *loopback*).
2. En la carpeta del proyecto: `pip install -r requirements.txt` y crear el `.env` solo con `APP_USER`, `APP_PASSWORD`, `SECRET_KEY` y la cuenta de Gmail. Sin `TCP_HOST` ni `FTP_HOST`, la app arranca sus servidores integrados igual que en Vercel.
3. `python app.py` y abrir `http://localhost:5000`.
4. En Wireshark, capturar en **Adapter for loopback traffic capture** (Windows) o `lo` (Linux) para chat, presencia y FTP; y en la tarjeta Wi-Fi para el correo, que sale a Gmail.

Para cada captura: filtro visible en la barra, el paquete seleccionado y el panel de detalles abierto en la capa que se comenta. Los puertos exactos de cada servicio están en Inicio, con la vista técnica activada. Si el FTP quedó en un puerto distinto del 21 (en Linux se usa el 2121), Wireshark no lo reconoce solo: clic derecho en un paquete → Decodificar como → FTP.

| # | Captura | Filtro | Qué señalar |
|---|---|---|---|
| 1 | Saludo de tres pasos del chat | `tcp.port == 5050 && tcp.flags.syn == 1` | SYN y SYN-ACK; el ACK que sigue; puerto efímero del cliente → 5050; números de secuencia relativos |
| 2 | Trama de datos del chat | `tcp.port == 5050 && tcp.len > 0` | Banderas PSH, ACK; la carga útil es JSON; "á" viaja como los bytes `c3 a1` (UTF-8) |
| 3 | Flujo completo del chat | Clic derecho → Seguir → Flujo TCP | Las tramas `hola`, `bienvenida`, `mensaje`, `ack` |
| 4 | Cierre de la conexión | `tcp.port == 5050 && (tcp.flags.fin == 1 \|\| tcp.flags.reset == 1)` | FIN, ACK en el cierre normal; RST en la desconexión abrupta |
| 5 | Presencia por UDP | `udp.port == 5051` | Sin saludo ni ACK; longitud del datagrama; cada uno lleva el estado completo |
| 6 | Descubrimiento | `udp.port == 5051 && eth.dst == ff:ff:ff:ff:ff:ff` | Destino 255.255.255.255; la respuesta llega solo al que preguntó |
| 7 | Comandos FTP | `ftp` | 220, `USER`, 331, `PASS` (viaja en claro: riesgo de seguridad de FTP), 230, `PASV` → 227, `STOR`/`RETR` → 150 → 226, `DELE` → 250 |
| 8 | Datos FTP | `ftp-data` | La segunda conexión va al puerto pasivo anunciado; en el 227 `(…,234,100)` el puerto es 234 × 256 + 100 = 60004 |
| 9 | Sesión SMTP | `tcp.port == 587` | 220, `EHLO`, `250-STARTTLS`, `STARTTLS` → 220, luego el *Client Hello* de TLS |
| 10 | SMTP descifrado | `smtp` (con `SSLKEYLOGFILE`) | `AUTH` → 235, `MAIL FROM` → 250, `RCPT TO` → 250, `DATA` → 354, el MIME con el adjunto en base64, 250, `QUIT` → 221 |
| 11 | IMAP | `tcp.port == 993`; descifrado: `imap` | Handshake TLS; `LOGIN`, `SELECT`, `UID SEARCH UNSEEN`, `UID FETCH … BODY.PEEK[]`, `STORE +FLAGS (\Seen)` |
| 12 | POP3 | `tcp.port == 995`; descifrado: `pop` | `USER`, `PASS`, `STAT`, `RETR`, `QUIT` y las respuestas `+OK` |
| 13 | HTTP (bono) | `http && tcp.port == 5000` | `GET /api/configuracion` → 200, `POST /api/notas` → 201 con cuerpo JSON, `DELETE` → 200 |

Para descifrar el correo: `SSLKEYLOGFILE` en el `.env`, reiniciar `app.py` y en Wireshark: Editar → Preferencias → Protocols → TLS → *(Pre)-Master-Secret log filename*.

### Estructura sugerida del PDF

1. Portada e integrantes.
2. Descripción del sistema (la primera sección del README).
3. Arquitectura: `docs/arquitectura.png` y un párrafo por módulo.
4. Puertos de cada servicio y, como referencia, las reglas de firewall para la versión entre dos equipos (README).
5. Protocolo del chat: formato de trama y tipos de mensaje.
6. Capturas comentadas (las 13 de la tabla, al menos de la 1 a la 12).
7. Diferencia entre POP3 e IMAP (tabla del README).
8. Manejo de errores y pruebas automáticas.
9. Conclusiones de cada integrante.

---

## 4. Preguntas probables

**Chat (TCP)**

- **¿Cómo atiende el servidor a varios clientes a la vez?** Un hilo acepta conexiones y cada cliente se atiende en su propio `threading.Thread` (`servidor_tcp.py`, `_aceptar` → `_atender`).
- **¿Qué pasa si dos hilos escriben en el mismo socket?** Cada cliente tiene un `Lock`; `_enviar` lo toma antes de `sendall`, así los bytes de dos mensajes no se intercalan.
- **¿Cómo evitan que se mezclen o corten los mensajes?** TCP es un flujo de bytes, no de mensajes. Cada trama termina en `\n` y la clase `Lector` (`protocolo_chat.py`) acumula bytes hasta tener tramas completas. Hay una prueba que corta un carácter UTF-8 a la mitad.
- **¿Cómo detectan una desconexión?** Si `recv()` devuelve vacío, el cliente cerró bien (FIN). Si lanza `ConnectionResetError`, se cayó (RST). En ambos casos `_retirar` cierra el socket y avisa a los demás.
- **¿Para qué sirve `SO_REUSEADDR`?** Para reiniciar el servidor de inmediato sin esperar a que el puerto salga de TIME_WAIT.
- **¿Dónde está el UTF-8 explícito?** `codificar()` hace `.encode("utf-8")` y `Lector` hace `.decode("utf-8")`. Nunca se usa la codificación por defecto del sistema.
- **¿Su `ack` es el ACK de TCP?** No. El ACK de TCP lo manda el sistema operativo y confirma bytes. El `ack` de NetSuite lo manda el servidor de chat y confirma que procesó y reenvió el mensaje.

**Presencia (UDP)**

- **¿Por qué UDP para la presencia?** Es información que se repite cada pocos segundos y caduca: si un datagrama se pierde, el siguiente corrige el estado. No vale la pena el costo de conexión ni de retransmisión, y UDP permite broadcast.
- **¿Qué hace `connect()` en un socket UDP?** No manda nada a la red. Solo fija el destino por defecto y descarta datagramas de otras direcciones.
- **¿Qué pasa si el puerto UDP está cerrado?** El equipo responde con ICMP "puerto inalcanzable" y Python lo reporta como `ConnectionRefusedError` (o `ConnectionResetError` en Windows). Si un firewall descarta el datagrama, solo hay silencio: por eso el panel distingue ambos casos.

**Drive (FTP)**

- **¿Qué es el modo pasivo?** El cliente pide `PASV`, el servidor anuncia un puerto en la respuesta 227 y el cliente abre ahí la conexión de datos. Por eso el firewall necesita el rango 60000-60010 además del 21.
- **¿Por qué `TYPE I`?** Modo binario: los bytes viajan sin convertir finales de línea, así un PDF o un `.pcapng` llega idéntico.
- **¿Cómo validan rutas y permisos?** `normalizar_ruta` rechaza `..` y caracteres de control; `validar_nombre` rechaza `/`, `\` y caracteres inválidos; los errores 530 y 550 del servidor se traducen a mensajes claros.

**Correo**

- **¿Qué códigos SMTP validan?** 220 al conectar, 250 en EHLO, 220 en STARTTLS, 235 en AUTH, 250 en MAIL FROM y RCPT TO, 354 y 250 en DATA, 221 en QUIT. `_exigir()` detiene el envío si alguno no es el esperado.
- **¿STARTTLS o SSL?** En 587 la sesión empieza en claro y se cifra con STARTTLS; en 465 es TLS desde el primer byte. Se elige con `SMTP_SECURITY`.
- **¿Cómo viaja un adjunto?** El mensaje es MIME `multipart/mixed`; cada adjunto es una parte codificada en base64 (`add_attachment`).
- **¿Qué envía el sistema de forma automática?** El reporte de estado de la red (con un CSV adjunto), el aviso de archivo nuevo en Drive y el historial del chat (`modulos/notificaciones.py`).
- **¿Diferencia entre POP3 e IMAP?** POP3 descarga los mensajes al cliente y no conoce carpetas ni estados. IMAP trabaja sobre el buzón del servidor: carpetas, búsquedas y banderas como `\Seen`.
- **¿Qué es `BODY.PEEK[]`?** Pedir el mensaje sin que el servidor lo marque como leído.

**Calidad y arquitectura**

- **¿Dónde se separa la red de la interfaz?** Toda la lógica de red está en `modulos/`. `app.py` (web) y `netsuite_cli.py` (consola) solo llaman a esas funciones.
- **¿Qué pasa si un servidor está apagado?** La excepción (`ConnectionRefusedError`, `socket.timeout`, etc.) se atrapa por tipo y `errores.py` la traduce a un mensaje con la causa probable. La app no se detiene.
- **¿Dónde están las IP y contraseñas?** En `.env`, leído por `config.py`. El `.env` está en `.gitignore`.
- **¿Cómo funciona el chat en Vercel si es "sin servidor"?** La app arranca `servidor_tcp.py`, `servidor_udp.py` y un servidor FTP dentro de la misma función (`modulos/integrados.py`) y se conecta a ellos por `127.0.0.1`. Los sockets, tramas y comandos son reales; lo único es que cliente y servidor están en la misma máquina.
- **¿Funciona entre dos computadoras?** Sí: con `TCP_HOST` y `FTP_HOST` en el `.env`, la app usa servidores en otro equipo y no arranca los integrados. Los pasos y el firewall están en el README, sección "Demo en el laboratorio".
- **¿Cómo lo probaron?** `python -m unittest discover -s tests -t .`: 41 pruebas con servidor TCP y clientes reales, UDP, ciclo FTP binario contra un servidor real, SMTP contra un servidor de prueba, servidores integrados, la API y el cliente HTTP.
