// Panel de servicios: LEDs y tabla con el estado real de cada servidor.
(() => {
  const NS = window.NetSuite;
  const ORDEN = ["correo", "ftp", "tcp", "udp", "http"];
  const ETIQUETAS = { activo: "Responde", caido: "Sin respuesta", demo: "Modo demo", sin_configurar: "Sin configurar" };
  const NOMBRES = { tcp: "TCP (chat)", udp: "UDP (presencia)", ftp: "FTP (drive)", smtp: "SMTP", imap: "IMAP", pop3: "POP3" };
  // Cómo se llama cada servicio para quien solo usa la suite
  const ESTADOS_CHAT = { en_linea: "en línea", escribiendo: "escribiendo…", ausente: "ausente" };
  const APPS = { tcp: "Chat", udp: "Chat", ftp: "Drive", smtp: "Correo", imap: "Correo", pop3: "Correo" };

  function saludar() {
    const hora = new Date().getHours();
    const saludo = hora < 12 ? "Buenos días" : hora < 19 ? "Buenas tardes" : "Buenas noches";
    NS.$("#inicio-saludo").textContent = NS.sesion?.usuario ? `${saludo}, ${NS.sesion.usuario}` : saludo;
    const fecha = new Intl.DateTimeFormat("es-MX", { weekday: "long", day: "numeric", month: "long" }).format(new Date());
    NS.$("#inicio-fecha").textContent = fecha.charAt(0).toUpperCase() + fecha.slice(1);
  }

  // Una sola frase para la vista normal; el detalle por puerto está en la vista técnica
  function pintarEstadoGeneral(servicios) {
    const apps = (filtro) => [...new Set(servicios.filter(filtro).map((s) => APPS[s.clave]).filter(Boolean))];
    const caidas = apps((s) => s.estado === "caido");
    const pendientes = apps((s) => s.estado === "sin_configurar");
    const lista = (nombres) => nombres.length > 1 ? `${nombres.slice(0, -1).join(", ")} y ${nombres.at(-1)}` : nombres[0];
    let texto = "Todo funciona";
    let led = "activo";
    if (caidas.length) {
      texto = `${lista(caidas)} no ${caidas.length > 1 ? "responden" : "responde"}`;
      led = "caido";
    } else if (pendientes.length) {
      texto = `Todo funciona, falta configurar ${lista(pendientes).toLowerCase()}`;
      led = "demo";
    }
    NS.$("#inicio-estado-texto").textContent = texto;
    NS.$("#inicio-led").dataset.estado = led;
  }
  let temporizador = null;
  let encendido = false;

  // El LED de correo resume SMTP, IMAP y POP3
  function estadoCorreo(servicios) {
    const correo = servicios.filter((s) => ["smtp", "imap", "pop3"].includes(s.clave));
    if (correo.some((s) => s.estado === "activo")) return "activo";
    if (correo.every((s) => s.estado === "sin_configurar")) return "sin_configurar";
    return "caido";
  }

  function pintarTabla(servicios) {
    const cuerpo = NS.$("#tabla-servicios");
    cuerpo.replaceChildren(...servicios.map((s) => {
      const destino = s.host ? `${s.host}:${s.puerto}` : "—";
      const extra = s.tls && s.tls !== "ninguna" ? ` ${s.tls.toUpperCase()}` : "";
      return NS.el("tr", {},
        NS.el("td", { text: NOMBRES[s.clave] || s.protocolo }),
        NS.el("td", {}, NS.el("span", { class: "mono", text: destino + extra })),
        NS.el("td", {},
          NS.el("span", { class: "estado-celda" },
            NS.el("span", { class: "led", "data-estado": s.estado }), ETIQUETAS[s.estado] || s.estado),
          s.error ? NS.el("span", { class: "error-linea", text: s.error }) : null),
        NS.el("td", { class: "num mono", text: s.ms === undefined ? "—" : s.ms < 0.1 ? "< 0.1 ms" : `${s.ms} ms` }));
    }));
  }

  function pintarEquipo(equipo) {
    const filas = [
      ["Entorno", equipo.entorno],
      ["Servidor web", equipo.servidor],
      ["IP del servidor", equipo.ip_servidor || "—"],
      ["Tu IP", equipo.ip_cliente || "—"],
    ];
    NS.$("#datos-equipo").replaceChildren(...filas.flatMap(([dt, dd]) => [NS.el("dt", { text: dt }), NS.el("dd", { text: dd })]));
  }

  async function revisar(silencioso = false) {
    const boton = NS.$("#btn-revisar");
    if (!silencioso) NS.cargando(boton, true, "Revisando…");
    const { ok, data } = await NS.api("/api/estado");
    if (!silencioso) NS.cargando(boton, false);
    if (!ok) {
      NS.$("#rack-resumen").textContent = data.error || "No se pudo revisar el estado.";
      return;
    }
    NS.ultimoEstado = data;
    // Los números de puerto salen de la configuración real (.env), no del HTML
    const puerto = (clave) => data.servicios.find((s) => s.clave === clave)?.puerto;
    ["tcp", "udp", "ftp", "smtp"].forEach((clave) => {
      if (puerto(clave)) NS.$$(`[data-puerto="${clave}"]`).forEach((n) => { n.textContent = puerto(clave); });
    });
    NS.$$("[data-correo-puertos]").forEach((n) => { n.textContent = `SMTP, IMAP ${puerto("imap")}, POP3 ${puerto("pop3")}`; });
    const estados = {
      tcp: data.servicios.find((s) => s.clave === "tcp")?.estado,
      udp: data.servicios.find((s) => s.clave === "udp")?.estado,
      ftp: data.servicios.find((s) => s.clave === "ftp")?.estado,
      correo: estadoCorreo(data.servicios),
      http: "activo", // si esta respuesta llegó, la API web responde
    };

    // Primera vez: los LEDs se encienden uno por uno, como un equipo al arrancar
    ORDEN.forEach((clave, i) => {
      const pintar = () => NS.pintarLed(clave, estados[clave]);
      if (encendido || silencioso) pintar();
      else setTimeout(pintar, 160 * (i + 1));
    });
    encendido = true;

    const responden = Object.values(estados).filter((e) => e === "activo").length;
    const demo = Object.values(estados).filter((e) => e === "demo").length;
    NS.$("#rack-resumen").textContent =
      `${responden} de ${ORDEN.length} servicios responden` + (demo ? `, ${demo} en modo demo` : "") + `. Revisado a las ${NS.hora()}.`;
    pintarTabla(data.servicios);
    pintarEquipo(data.equipo);
    pintarEstadoGeneral(data.servicios);
    NS.modulos.correo?.actualizarDestino?.();
  }

  // ------------------------------------------------------------ resumen de la suite

  function lista(items) {
    return NS.el("ul", { class: "resumen-lista" }, ...items);
  }

  async function resumenCorreo() {
    const caja = NS.$("#res-correo");
    const { ok, data } = await NS.api("/api/correo/imap/mensajes?carpeta=INBOX&filtro=no_leidos");
    NS.tecnico.registrar("panel", "Correos sin leer (IMAP)", data.registro, ok);
    if (!ok) {
      NS.contador("correo-sin-leer", 0);
      caja.replaceChildren(NS.el("p", { class: "resumen-nota", text: data.error }));
      return;
    }
    NS.contador("correo-sin-leer", data.encontrados);
    caja.replaceChildren(
      NS.el("p", { class: "resumen-cifra" }, NS.el("b", { text: data.encontrados }),
        NS.el("span", { text: data.encontrados === 1 ? "correo sin leer" : "correos sin leer" })),
      data.mensajes.length
        ? lista(data.mensajes.slice(0, 3).map((m) => NS.el("li", {},
            NS.el("span", { class: "principal", text: m.de?.nombre }), NS.el("span", { class: "lateral", text: m.fecha.split(" ")[1] || "" }),
            NS.el("span", { class: "secundario", text: m.asunto }))))
        : NS.el("p", { class: "resumen-nota", text: "Bandeja al día." }),
      NS.el("p", { class: "resumen-pie solo-tecnico", text: `Consultado por IMAP con SEARCH UNSEEN, de ${data.total} mensajes en INBOX.` }));
  }

  async function resumenDrive() {
    const caja = NS.$("#res-drive");
    const { ok, data } = await NS.api("/api/ftp/listar?ruta=/");
    NS.tecnico.registrar("panel", "Archivos recientes (FTP)", data.registro, ok);
    if (!ok) return caja.replaceChildren(NS.el("p", { class: "resumen-nota", text: data.error }));
    // Lo más reciente primero; si hay pocos archivos, también se ven las carpetas
    const recientes = (lista) => lista.sort((a, b) => (b.modificado || "").localeCompare(a.modificado || ""));
    const archivos = [...recientes(data.items.filter((i) => i.tipo !== "dir")),
      ...recientes(data.items.filter((i) => i.tipo === "dir"))].slice(0, 4);
    const total = data.items.filter((i) => i.tipo !== "dir").length;
    const carpetas = data.items.length - total;
    const extension = (n) => (n.includes(".") ? n.split(".").pop().slice(0, 4).toLowerCase() : "—");
    caja.replaceChildren(
      archivos.length
        ? lista(archivos.map((a) => NS.el("li", {},
            NS.el("span", { class: "archivo-linea principal" },
              NS.insignia ? NS.insignia(a) : NS.el("span", { class: "ext", text: extension(a.nombre) }),
              NS.el("span", { text: a.nombre, title: a.nombre })),
            NS.el("span", { class: "lateral", text: a.tipo === "dir" ? "" : NS.bytes(a.tamano) }))))
        : NS.el("p", { class: "resumen-nota", text: "Tu Drive está vacío. Sube el primer archivo desde Drive." }),
      NS.el("p", { class: "resumen-pie" },
        `${carpetas} carpeta${carpetas === 1 ? "" : "s"} y ${total} archivo${total === 1 ? "" : "s"} en tu Drive.`,
        NS.el("span", { class: "solo-tecnico", text: data.modo === "demo" ? " Modo demo." : ` Servidor FTP ${data.servidor}.` })));
  }

  async function resumenChat() {
    const caja = NS.$("#res-chat");
    const { ok, data } = await NS.api("/api/tcp/eventos?desde=0");
    if (!ok) return caja.replaceChildren(NS.el("p", { class: "resumen-nota", text: data.error }));
    if (!data.conectado) {
      caja.replaceChildren(
        NS.el("p", { class: "resumen-nota" }, "Aún no entras al chat.",
          NS.el("span", { class: "solo-tecnico", text: data.modo === "demo"
            ? " En este entorno funciona en modo demo." : ` Servidor TCP ${data.servidor}.` })),
        NS.el("a", { href: "#/chat", class: "btn btn-fantasma btn-chico", text: "Entrar al chat" }));
      return;
    }
    const presencia = data.presencia || {};
    const ultimo = [...data.eventos].reverse().find((e) => e.tipo === "mensaje" || e.tipo === "privado");
    caja.replaceChildren(
      NS.el("p", { class: "resumen-cifra" }, NS.el("b", { text: data.usuarios.length }), NS.el("span", { text: "en línea" })),
      lista(data.usuarios.slice(0, 4).map((u) => NS.el("li", {},
        NS.el("span", { class: "principal" }, u === data.usuario ? `${u} (tú)` : u),
        NS.el("span", { class: "lateral", text: ESTADOS_CHAT[presencia[u] || "en_linea"] || presencia[u] })))),
      NS.el("p", { class: "resumen-pie", text: ultimo ? `Último mensaje de ${ultimo.de} a las ${ultimo.hora}.` : "Sin mensajes todavía." }));
  }

  function cargarResumen() {
    resumenCorreo();
    resumenDrive();
    resumenChat();
  }

  async function enviarReporte(evento) {
    const boton = evento.currentTarget;
    NS.cargando(boton, true, "Enviando reporte…");
    const { ok, data } = await NS.enviarJSON("/api/estado/reporte", {});
    NS.cargando(boton, false);
    NS.tecnico.registrar("panel", "Reporte de la red (SMTP)", data.registro, ok);
    if (ok) {
      const codigos = data.pasos.map((p) => p.codigo).join(" ");
      NS.aviso(`${data.mensaje} Códigos SMTP: ${codigos}.`);
    } else {
      NS.aviso(data.error, "error");
    }
  }

  NS.panel = {
    revisar,
    // Insignia de no leídos en la barra lateral, como en un cliente de correo
    async sinLeer() {
      const { ok, data } = await NS.api("/api/correo/imap/mensajes?carpeta=INBOX&filtro=no_leidos");
      NS.contador("correo-sin-leer", ok ? data.encontrados : 0);
    },
    abrir() {
      saludar();
      revisar();
      cargarResumen();
      clearInterval(temporizador);
      temporizador = setInterval(() => revisar(true), 20000);
    },
    cerrar() {
      clearInterval(temporizador);
      temporizador = null;
    },
  };

  document.addEventListener("DOMContentLoaded", () => {
    NS.$("#btn-revisar").addEventListener("click", () => { revisar(); cargarResumen(); });
    NS.$("#btn-reporte").addEventListener("click", enviarReporte);
    // El estado general abre la vista técnica, donde está el detalle de cada puerto
    NS.$("#inicio-estado").addEventListener("click", () => {
      const interruptor = NS.$("#vista-tecnica");
      if (!interruptor.checked) {
        interruptor.checked = true;
        interruptor.dispatchEvent(new Event("change"));
      }
      NS.$("#vista-panel .rack").scrollIntoView({ behavior: "smooth", block: "start" });
    });
  });
})();
