// Módulo 1: chat TCP. El navegador consulta a la app web, que mantiene el socket
// TCP real contra servidor_tcp.py (o el modo demo en Vercel).
(() => {
  const NS = window.NetSuite;
  const estado = {
    conectado: false, usuario: null, ultimo: 0, confirmados: new Set(),
    temporizador: null, visible: false, sinLeer: 0, consultando: false,
    host: null, escribiendoHasta: 0, avisoEscribir: null,
  };

  // Estado de presencia que el navegador reporta; la app lo manda al servidor por UDP
  function presenciaPropia() {
    if (document.visibilityState === "hidden") return "ausente";
    return Date.now() < estado.escribiendoHasta ? "escribiendo" : "en_linea";
  }

  const lista = () => NS.$("#chat-mensajes");

  function vistaConectada(si) {
    NS.$("#chat-entrar").hidden = si;
    NS.$("#chat-sala").hidden = !si;
    NS.$("#chat-acciones").hidden = !si;
  }

  function pintarDestino(data) {
    const destino = NS.$("#chat-destino");
    if (data.modo === "demo") {
      destino.replaceChildren(
        NS.pastilla("Modo demo: sin sockets; en el laboratorio se usan servidor_tcp.py y servidor_udp.py", null, true));
      NS.$("#chat-explica").textContent =
        "En Vercel no se pueden mantener sockets abiertos, así que el servidor se simula en memoria.";
      return;
    }
    const piezas = [NS.pastilla("Servidor TCP", data.servidor)];
    const conexion = data.registro?.conexion;
    if (data.conectado && conexion) piezas.push(NS.pastilla("Tu socket TCP", conexion.origen));
    if (data.conectado && data.registro_udp?.conexion) piezas.push(NS.pastilla("Presencia UDP", data.registro_udp.conexion.destino));
    if (data.conectado && data.aviso_udp) piezas.push(NS.pastilla("Presencia UDP no disponible", null, true));
    destino.replaceChildren(...piezas);
    NS.$("#chat-explica").textContent = estado.host
      ? `Se abrirá un socket TCP hacia ${estado.host} y el primer mensaje te presenta con tu nombre.`
      : `Se abre un socket TCP hacia ${data.servidor} y el primer mensaje te presenta con tu nombre.`;
  }

  function agregarEvento(e) {
    // Horas y minutos, como cualquier chat; los segundos están en la vista técnica
    const hora = NS.el("time", { text: (e.hora || "").slice(0, 5), title: e.hora || "" });
    if (e.tipo === "sistema" || e.tipo === "error") {
      lista().append(NS.el("li", { class: `msg msg-${e.tipo}` }, hora, NS.el("span", { text: e.texto })));
      return;
    }
    const clases = ["msg"];
    if (e.propio) clases.push("msg-propio");
    if (e.tipo === "privado") clases.push("msg-privado");

    const de = NS.el("span", { class: "msg-de", text: e.de });
    if (e.tipo === "privado") {
      de.append(NS.el("span", { class: "msg-para", text: e.propio ? `para ${e.para}` : "privado para ti" }));
    }
    const confirmado = e.ack || estado.confirmados.has(e.id);
    // Vista normal: "Entregado", como cualquier mensajería. Vista técnica: la trama ack del servidor.
    const ack = e.propio
      ? NS.el("span", {
          class: confirmado ? "msg-ack confirmado" : "msg-ack",
          title: "El servidor confirmó la recepción con una trama ack",
        }, NS.el("span", { class: "solo-normal", text: confirmado ? "Entregado" : "Enviando…" }),
          NS.el("span", { class: "solo-tecnico", text: confirmado ? "ACK" : "…" }))
      : NS.el("span");
    lista().append(NS.el("li", { class: clases.join(" "), "data-id": e.id }, hora, de,
      NS.el("span", { class: "msg-texto", text: e.texto }), ack));
  }

  function aplicarConfirmados(ids) {
    for (const id of ids) {
      if (estado.confirmados.has(id)) continue;
      estado.confirmados.add(id);
      const marca = lista().querySelector(`[data-id="${id}"] .msg-ack`);
      if (marca) {
        marca.replaceChildren(NS.el("span", { class: "solo-normal", text: "Entregado" }),
          NS.el("span", { class: "solo-tecnico", text: "ACK" }));
        marca.classList.add("confirmado");
      }
    }
  }

  function elegirDestinatario(nombre) {
    const select = NS.$("#chat-para");
    select.value = [...select.options].some((o) => o.value === nombre) ? nombre : "Todos";
    NS.$("#chat-form").classList.toggle("privado", select.value !== "Todos");
    NS.$$("#chat-usuarios button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.usuario === select.value)));
    NS.$("#chat-texto").focus();
  }

  const TEXTO_PRESENCIA = { escribiendo: "escribiendo…", ausente: "ausente" };

  function pintarUsuarios(usuarios, presencia = {}) {
    NS.$("#chat-total").textContent = usuarios.length;
    const select = NS.$("#chat-para");
    const elegido = select.value;
    const otros = usuarios.filter((u) => u !== estado.usuario);
    select.replaceChildren(NS.el("option", { value: "Todos", text: "Todos" }),
      ...otros.map((u) => NS.el("option", { value: u, text: `Privado: ${u}` })));
    select.value = otros.includes(elegido) ? elegido : "Todos";
    NS.$("#chat-form").classList.toggle("privado", select.value !== "Todos");

    NS.$("#chat-usuarios").replaceChildren(...usuarios.map((u) => {
      const propio = u === estado.usuario;
      const estadoUdp = propio ? presenciaPropia() : (presencia[u] || "en_linea");
      return NS.el("li", {}, NS.el("button", {
        type: "button",
        "data-usuario": u,
        "aria-pressed": String(select.value === u),
        disabled: propio,
        onclick: () => elegirDestinatario(select.value === u ? "Todos" : u),
      },
        NS.el("span", { class: "led", "data-estado": "activo", "data-presencia": estadoUdp }),
        NS.el("span", {}, u, TEXTO_PRESENCIA[estadoUdp] && !propio
          ? NS.el("span", { class: "estado-presencia", text: ` ${TEXTO_PRESENCIA[estadoUdp]}` }) : null),
        propio ? NS.el("span", { class: "tu", text: "tú" }) : null));
    }));

    const escriben = otros.filter((u) => presencia[u] === "escribiendo");
    NS.$("#chat-escribiendo").textContent = !escriben.length ? ""
      : escriben.length === 1 ? `${escriben[0]} está escribiendo…` : `${escriben.join(", ")} están escribiendo…`;
  }

  function pintarSinLeer() {
    const contador = NS.$("#chat-sin-leer");
    contador.hidden = estado.sinLeer === 0;
    contador.textContent = estado.sinLeer > 99 ? "99+" : estado.sinLeer;
  }

  function procesar(data) {
    pintarDestino(data);
    const cuadro = lista();
    const alFinal = cuadro.scrollHeight - cuadro.scrollTop - cuadro.clientHeight < 60;
    for (const e of data.eventos || []) {
      agregarEvento(e);
      estado.ultimo = Math.max(estado.ultimo, e.n);
      if (!estado.visible && !e.propio && (e.tipo === "mensaje" || e.tipo === "privado")) estado.sinLeer += 1;
    }
    aplicarConfirmados(data.confirmados || []);
    if (alFinal) cuadro.scrollTop = cuadro.scrollHeight;

    if (estado.conectado && !data.conectado) {
      NS.alerta("chat-alerta", "Se perdió la conexión con el servidor de chat. Vuelve a conectar.");
    }
    estado.conectado = data.conectado;
    estado.usuario = data.usuario;
    vistaConectada(data.conectado);
    pintarUsuarios(data.usuarios || [], data.presencia || {});
    pintarSinLeer();
    NS.tecnico.fijar("tcp", data.modo === "demo" ? "Modo demo" : "Sesión TCP (tramas JSON)", data.registro, "tcp");
    if (data.registro_udp) NS.tecnico.fijar("tcp", "Presencia UDP (datagramas)", data.registro_udp, "udp");
    programar();
  }

  async function consultar() {
    if (estado.consultando || !NS.sesion) return;
    estado.consultando = true;
    const { ok, data } = await NS.api(`/api/tcp/eventos?desde=${estado.ultimo}&presencia=${presenciaPropia()}`);
    estado.consultando = false;
    if (ok) procesar(data);
    else programar();
  }

  function programar() {
    clearTimeout(estado.temporizador);
    if (!NS.sesion || !estado.conectado) return;
    estado.temporizador = setTimeout(consultar, estado.visible ? 1500 : 8000);
  }

  async function conectar(evento) {
    evento.preventDefault();
    const nombre = NS.$("#chat-nombre").value.trim();
    if (!nombre) {
      NS.alerta("chat-alerta", "Escribe el nombre con el que aparecerás en el chat.");
      NS.$("#chat-nombre").focus();
      return;
    }
    NS.alerta("chat-alerta", "");
    const boton = NS.$("#chat-conectar");
    NS.cargando(boton, true, "Conectando…");
    NS.actividad("tcp", true);
    const { ok, data } = await NS.enviarJSON("/api/tcp/conectar", { usuario: nombre, host: estado.host });
    NS.actividad("tcp", false);
    NS.cargando(boton, false);
    if (!ok) {
      NS.alerta("chat-alerta", data.error);
      return;
    }
    estado.ultimo = 0;
    estado.confirmados.clear();
    lista().replaceChildren();
    procesar(data);
    NS.$("#chat-texto").focus();
  }

  async function enviar(evento) {
    evento.preventDefault();
    const entrada = NS.$("#chat-texto");
    const texto = entrada.value.trim();
    if (!texto) return;
    const para = NS.$("#chat-para").value;
    NS.actividad("tcp", true);
    const { ok, data } = await NS.enviarJSON("/api/tcp/enviar", { texto, para });
    NS.actividad("tcp", false);
    if (!ok) {
      NS.alerta("chat-alerta", data.error);
      return;
    }
    NS.alerta("chat-alerta", "");
    entrada.value = "";
    estado.escribiendoHasta = 0;
    consultar();
  }

  // Al teclear se avisa "escribiendo" (por UDP) y se quita 3 s después de la última tecla
  function alEscribir() {
    const estabaEscribiendo = Date.now() < estado.escribiendoHasta;
    estado.escribiendoHasta = Date.now() + 3000;
    clearTimeout(estado.avisoEscribir);
    estado.avisoEscribir = setTimeout(consultar, 3100);
    if (!estabaEscribiendo) consultar();
  }

  async function buscarServidores(evento) {
    const boton = evento.currentTarget;
    const lista = NS.$("#chat-servidores");
    NS.cargando(boton, true, "Buscando…");
    NS.actividad("udp", true);
    const { ok, data } = await NS.api("/api/udp/descubrir");
    NS.actividad("udp", false);
    NS.cargando(boton, false);
    lista.hidden = false;
    NS.tecnico.registrar("tcp", "Buscar servidores (broadcast UDP)", data.registro, ok);
    if (!ok) return lista.replaceChildren(NS.el("li", { class: "vacio", text: data.error }));
    if (!data.servidores.length) {
      return lista.replaceChildren(NS.el("li", {
        class: "vacio",
        text: data.aviso || "Nadie respondió. Revisa que servidor_udp.py esté corriendo y que el firewall permita UDP 5051.",
      }));
    }
    lista.replaceChildren(...data.servidores.map((s) => NS.el("li", {}, NS.el("button", {
      type: "button",
      "aria-pressed": String(estado.host === s.ip),
      onclick: (e) => {
        estado.host = estado.host === s.ip ? null : s.ip;
        NS.$$("#chat-servidores button").forEach((b) => b.setAttribute("aria-pressed", "false"));
        e.currentTarget.setAttribute("aria-pressed", String(Boolean(estado.host)));
        NS.$("#chat-explica").textContent = estado.host
          ? `Se abrirá un socket TCP hacia ${s.ip}:${s.tcp} y el primer mensaje te presenta con tu nombre.`
          : "Se usará el servidor configurado en el .env.";
      },
    }, NS.el("span", { class: "servidor-ip", text: s.ip }), NS.el("span", { class: "servidor-ms", text: `${s.ms} ms` }),
      NS.el("span", { class: "servidor-detalle", text: `${s.nombre}: chat TCP ${s.tcp}, presencia UDP ${s.udp}, FTP ${s.ftp}` })))));
  }

  async function desconectar() {
    await NS.api("/api/tcp/desconectar", { method: "POST" });
    estado.conectado = false;
    clearTimeout(estado.temporizador);
    vistaConectada(false);
    consultar();
  }

  async function descargarHistorial() {
    try {
      const respuesta = await fetch("/api/tcp/historial", { credentials: "same-origin" });
      if (!respuesta.ok) throw new Error();
      const nombre = /filename="([^"]+)"/.exec(respuesta.headers.get("Content-Disposition") || "")?.[1] || "historial_chat.txt";
      NS.descargarBlob(await respuesta.blob(), nombre);
    } catch {
      NS.aviso("No se pudo descargar el historial.", "error");
    }
  }

  async function guardarEnFtp(evento) {
    const boton = evento.currentTarget;
    NS.cargando(boton, true, "Subiendo…");
    NS.actividad("ftp", true);
    const { ok, data } = await NS.api("/api/tcp/historial/ftp", { method: "POST" });
    NS.actividad("ftp", false);
    NS.cargando(boton, false);
    NS.tecnico.registrar("ftp", `STOR ${data.nombre || "historial"}`, data.registro, ok);
    if (ok) NS.aviso(`Historial guardado en el repositorio FTP como ${data.nombre}.`);
    else NS.aviso(data.error, "error");
  }

  async function enviarHistorialCorreo(evento) {
    const boton = evento.currentTarget;
    NS.cargando(boton, true, "Enviando…");
    NS.actividad("correo", true);
    const { ok, data } = await NS.enviarJSON("/api/tcp/historial/correo", {});
    NS.actividad("correo", false);
    NS.cargando(boton, false);
    NS.tecnico.registrar("tcp", "SMTP: historial por correo", data.registro, ok);
    if (ok) NS.aviso(`Historial enviado. ${data.mensaje}`);
    else NS.aviso(data.error, "error");
  }

  NS.modulos.tcp = {
    abrir() {
      estado.visible = true;
      estado.sinLeer = 0;
      pintarSinLeer();
      const nombre = NS.$("#chat-nombre");
      if (!nombre.value && NS.sesion?.usuario) nombre.value = NS.sesion.usuario;
      consultar();
    },
    cerrar() {
      estado.visible = false;
      programar();
    },
    reiniciar() {
      clearTimeout(estado.temporizador);
      Object.assign(estado, { conectado: false, usuario: null, ultimo: 0, visible: false, sinLeer: 0, host: null, escribiendoHasta: 0 });
      estado.confirmados.clear();
      lista().replaceChildren();
      vistaConectada(false);
      pintarSinLeer();
    },
  };

  document.addEventListener("DOMContentLoaded", () => {
    NS.$("#chat-entrar").addEventListener("submit", conectar);
    NS.$("#chat-form").addEventListener("submit", enviar);
    NS.$("#chat-para").addEventListener("change", (e) => elegirDestinatario(e.target.value));
    NS.$("#chat-salir").addEventListener("click", desconectar);
    NS.$("#chat-descargar").addEventListener("click", descargarHistorial);
    NS.$("#chat-a-ftp").addEventListener("click", guardarEnFtp);
    NS.$("#chat-buscar").addEventListener("click", buscarServidores);
    NS.$("#chat-a-correo").addEventListener("click", enviarHistorialCorreo);
    // El menú de historial se cierra al elegir una opción o al hacer clic fuera
    const menu = NS.$("#chat-menu-historial");
    menu.addEventListener("click", (e) => { if (e.target.closest(".menu-lista button")) menu.open = false; });
    document.addEventListener("click", (e) => { if (!menu.contains(e.target)) menu.open = false; });
    NS.$("#chat-texto").addEventListener("input", alEscribir);
    // Pestaña oculta = "ausente"; al volver se avisa de inmediato
    document.addEventListener("visibilitychange", () => { if (estado.conectado) consultar(); });
  });
})();
