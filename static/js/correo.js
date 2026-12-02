// Módulo 3: correo. SMTP para enviar, IMAP para consultar en el servidor, POP3 para descargar.
(() => {
  const NS = window.NetSuite;
  const estado = { pestana: "redactar", adjuntos: [], carpetasCargadas: false, imap: [], pop3: [], imapActual: null };

  // ------------------------------------------------------------ cabecera y pestañas

  function actualizarDestino() {
    const servicios = NS.ultimoEstado?.servicios || [];
    const correo = servicios.filter((s) => ["smtp", "imap", "pop3"].includes(s.clave));
    const destino = NS.$("#correo-destino");
    if (!correo.length) return destino.replaceChildren();
    if (correo.every((s) => s.estado === "sin_configurar")) {
      destino.replaceChildren(NS.pastilla("Sin cuenta configurada: define EMAIL_USER y EMAIL_APP_PASSWORD", null, true));
      return;
    }
    destino.replaceChildren(...correo.map((s) =>
      NS.pastilla(s.protocolo, `${s.host}:${s.puerto}${s.tls && s.tls !== "ninguna" ? " " + s.tls.toUpperCase() : ""}`)));
  }

  function cambiarPestana(nombre, enfocar = false) {
    estado.pestana = nombre;
    NS.$$("#modulo-correo .pestanas .pestana").forEach((tab) => {
      const activa = tab.dataset.tab === nombre;
      tab.setAttribute("aria-selected", String(activa));
      tab.tabIndex = activa ? 0 : -1;
      NS.$(`#tab-${tab.dataset.tab}`).hidden = !activa;
      if (activa && enfocar) tab.focus();
    });
    NS.alerta("correo-alerta", "");
    if (nombre === "imap" && !estado.carpetasCargadas) cargarCarpetas();
  }

  function teclasPestanas(evento) {
    if (!["ArrowLeft", "ArrowRight"].includes(evento.key)) return;
    const tabs = NS.$$("#modulo-correo .pestanas .pestana");
    const i = tabs.indexOf(evento.currentTarget);
    const siguiente = tabs[(i + (evento.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length];
    cambiarPestana(siguiente.dataset.tab, true);
  }

  // ------------------------------------------------------------ SMTP

  function pintarAdjuntos() {
    NS.$("#correo-adjuntos").replaceChildren(...estado.adjuntos.map((archivo, i) =>
      NS.el("li", { class: "chip" }, archivo.name, NS.el("small", { text: NS.bytes(archivo.size) }),
        NS.el("button", {
          type: "button", "aria-label": `Quitar ${archivo.name}`, text: "×",
          onclick: () => { estado.adjuntos.splice(i, 1); pintarAdjuntos(); },
        }))));
  }

  function agregarAdjuntos(archivos) {
    const limite = (NS.sesion?.limite_mb || 4) * 1024 * 1024;
    for (const archivo of archivos) {
      const total = estado.adjuntos.reduce((s, a) => s + a.size, 0) + archivo.size;
      if (total > limite) {
        NS.aviso(`Los adjuntos no pueden pasar de ${NS.sesion?.limite_mb || 4} MB en total.`, "error");
        break;
      }
      estado.adjuntos.push(archivo);
    }
    pintarAdjuntos();
  }

  function pintarRecibo(data) {
    const recibo = NS.$("#correo-recibo");
    const adjuntos = data.adjuntos?.length ? ` con ${data.adjuntos.length} adjunto${data.adjuntos.length > 1 ? "s" : ""}` : "";
    recibo.replaceChildren(
      NS.el("h2", {}, NS.el("span", { class: "solo-normal", text: "Correo enviado" }),
        NS.el("span", { class: "solo-tecnico", text: "Entregado al servidor SMTP" })),
      NS.el("p", {}, `${data.mensaje} Mensaje de ${NS.bytes(data.bytes)}${adjuntos}.`,
        NS.el("span", { class: "solo-tecnico", text: " Cada paso respondió con el código esperado:" })),
      NS.el("ol", { class: "pasos solo-tecnico" }, ...data.pasos.map((p) =>
        NS.el("li", { class: "paso" }, NS.el("span", { text: p.paso }), NS.el("b", { text: p.codigo })))));
    recibo.hidden = false;
  }

  async function enviar(evento) {
    evento.preventDefault();
    const para = NS.$("#correo-para").value.trim();
    const cuerpo = NS.$("#correo-cuerpo").value;
    if (!para) {
      NS.alerta("correo-alerta", "Escribe al menos un destinatario.");
      return NS.$("#correo-para").focus();
    }
    if (!cuerpo.trim() && !estado.adjuntos.length && !NS.$("#correo-historial").checked) {
      NS.alerta("correo-alerta", "Escribe el mensaje o agrega un adjunto.");
      return NS.$("#correo-cuerpo").focus();
    }
    const datos = new FormData();
    datos.append("para", para);
    datos.append("asunto", NS.$("#correo-asunto").value);
    datos.append("cuerpo", cuerpo);
    datos.append("incluir_historial", NS.$("#correo-historial").checked ? "1" : "0");
    estado.adjuntos.forEach((a) => datos.append("adjuntos", a, a.name));

    const boton = NS.$("#correo-enviar");
    NS.alerta("correo-alerta", "");
    NS.$("#correo-recibo").hidden = true;
    NS.cargando(boton, true, "Enviando…");
    NS.actividad("correo", true);
    const { ok, data } = await NS.api("/api/correo/enviar", { method: "POST", body: datos });
    NS.actividad("correo", false);
    NS.cargando(boton, false);
    NS.tecnico.registrar("correo", `SMTP a ${para}`, data.registro, ok);
    if (!ok) return NS.alerta("correo-alerta", data.error);

    pintarRecibo(data);
    NS.$("#correo-asunto").value = "";
    NS.$("#correo-cuerpo").value = "";
    NS.$("#correo-historial").checked = false;
    estado.adjuntos = [];
    pintarAdjuntos();
  }

  // ------------------------------------------------------------ lector compartido (IMAP y POP3)

  function pintarLector(destino, mensaje, acciones = []) {
    const lector = NS.$(destino);
    const de = mensaje.de?.direccion && mensaje.de.direccion !== mensaje.de.nombre
      ? `${mensaje.de.nombre} <${mensaje.de.direccion}>` : mensaje.de?.nombre;
    const meta = [["De", de], ["Para", mensaje.para], ["Fecha", mensaje.fecha], ["Tamaño", NS.bytes(mensaje.tamano)]]
      .filter(([, v]) => v);
    lector.replaceChildren(...[
      NS.el("h2", { text: mensaje.asunto }),
      NS.el("dl", { class: "lector-meta" }, ...meta.flatMap(([dt, dd]) => [NS.el("dt", { text: dt }), NS.el("dd", { text: dd })])),
      NS.el("div", { class: "lector-cuerpo", text: mensaje.cuerpo || "(Mensaje sin texto)" }),
      mensaje.adjuntos?.length
        ? NS.el("ul", { class: "chips lector-adjuntos", "aria-label": "Adjuntos" }, ...mensaje.adjuntos.map((a) =>
            NS.el("li", { class: "chip" }, a.nombre, NS.el("small", { text: NS.bytes(a.tamano) }))))
        : null,
      acciones.length ? NS.el("div", { class: "lector-acciones" }, ...acciones) : null,
    ].filter(Boolean));
    lector.hidden = false;
    lector.scrollTop = 0;
  }

  function pintarListaCorreos(destino, mensajes, resumen, alElegir, actual) {
    NS.$(destino).replaceChildren(
      NS.el("li", { class: "resumen-lista", text: resumen }),
      ...(mensajes.length ? mensajes.map((m, i) => {
        const clave = m.uid ?? m.numero;
        return NS.el("li", {
          class: m.leido === false ? "correo-item no-leido" : "correo-item",
          "aria-current": String(clave) === String(actual) ? "true" : null,
        }, NS.el("button", { type: "button", onclick: () => alElegir(m, i) },
          NS.el("span", { class: "punto", title: m.leido === false ? "No leído" : null }),
          NS.el("span", { class: "correo-de", text: m.de?.nombre || "(desconocido)" }),
          NS.el("span", { class: "correo-fecha", text: m.fecha }),
          NS.el("span", { class: "correo-asunto", text: m.asunto }),
          m.vista_previa ? NS.el("span", { class: "correo-previa", text: m.vista_previa }) : null));
      }) : [NS.el("li", { class: "vacio", text: "No hay mensajes con ese criterio." })]));
  }

  // ------------------------------------------------------------ IMAP

  async function cargarCarpetas() {
    NS.actividad("correo", true);
    const { ok, data } = await NS.api("/api/correo/imap/carpetas");
    NS.actividad("correo", false);
    NS.tecnico.registrar("correo", "IMAP LIST carpetas", data.registro, ok);
    if (!ok) return NS.alerta("correo-alerta", data.error);
    estado.carpetasCargadas = true;
    const select = NS.$("#imap-carpeta");
    select.replaceChildren(...data.carpetas.map((c) =>
      // INBOX es el nombre que usa IMAP; para la persona es "Recibidos"
      NS.el("option", { value: c.id, text: c.id.toUpperCase() === "INBOX" ? "Recibidos"
        : c.especial ? `${c.nombre} (${c.especial})` : c.nombre })));
    consultarImap();
  }

  async function consultarImap(evento) {
    evento?.preventDefault();
    const carpeta = NS.$("#imap-carpeta").value || "INBOX";
    const filtro = NS.$("input[name='imap-filtro']:checked").value;
    const texto = NS.$("#imap-texto").value.trim();
    const boton = NS.$("#imap-consultar");
    NS.alerta("correo-alerta", "");
    NS.cargando(boton, true, "Consultando…");
    NS.actividad("correo", true);
    const parametros = new URLSearchParams({ carpeta, filtro, texto });
    const { ok, data } = await NS.api(`/api/correo/imap/mensajes?${parametros}`);
    NS.actividad("correo", false);
    NS.cargando(boton, false);
    NS.tecnico.registrar("correo", `IMAP SEARCH ${filtro === "todos" ? "ALL" : filtro === "leidos" ? "SEEN" : "UNSEEN"}`, data.registro, ok);
    if (!ok) return NS.alerta("correo-alerta", data.error);

    estado.imap = data.mensajes;
    const nombreFiltro = { todos: "", no_leidos: " no leídos", leidos: " leídos" }[filtro];
    const resumen = `${data.encontrados} mensajes${nombreFiltro} de ${data.total} en ${NS.$("#imap-carpeta").selectedOptions[0]?.textContent || carpeta}` +
      (data.encontrados > data.mensajes.length ? `. Se muestran los ${data.mensajes.length} más recientes.` : ".");
    pintarListaCorreos("#imap-lista", data.mensajes, resumen, leerImap, estado.imapActual);
    if (!data.mensajes.some((m) => m.uid === estado.imapActual)) NS.$("#imap-lector").hidden = true;
  }

  async function leerImap(mensaje) {
    estado.imapActual = mensaje.uid;
    const carpeta = NS.$("#imap-carpeta").value || "INBOX";
    NS.actividad("correo", true);
    const { ok, data } = await NS.api(`/api/correo/imap/mensaje?${new URLSearchParams({ carpeta, uid: mensaje.uid })}`);
    NS.actividad("correo", false);
    NS.tecnico.registrar("correo", `IMAP FETCH ${mensaje.uid} BODY.PEEK[]`, data.registro, ok);
    if (!ok) return NS.alerta("correo-alerta", data.error);
    const completo = { ...data.mensaje, tamano: mensaje.tamano };
    NS.$$("#imap-lista .correo-item").forEach((li) => li.removeAttribute("aria-current"));
    const indice = estado.imap.findIndex((m) => m.uid === mensaje.uid);
    NS.$$("#imap-lista .correo-item")[indice]?.setAttribute("aria-current", "true");

    const marcar = NS.el("button", {
      type: "button", class: "btn btn-fantasma btn-chico",
      text: completo.leido ? "Marcar como no leído" : "Marcar como leído",
      onclick: async (e) => {
        const boton = e.currentTarget;
        const nuevo = !completo.leido;
        NS.cargando(boton, true, "Guardando…");
        const r = await NS.enviarJSON("/api/correo/imap/marcar", { carpeta, uid: mensaje.uid, leido: nuevo });
        NS.cargando(boton, false);
        NS.tecnico.registrar("correo", `IMAP STORE ${mensaje.uid} ${nuevo ? "+" : "-"}FLAGS \\Seen`, r.data.registro, r.ok);
        if (!r.ok) return NS.alerta("correo-alerta", r.data.error);
        completo.leido = nuevo;
        estado.imap[indice].leido = nuevo;
        boton.textContent = nuevo ? "Marcar como no leído" : "Marcar como leído";
        NS.$$("#imap-lista .correo-item")[indice]?.classList.toggle("no-leido", !nuevo);
      },
    });
    pintarLector("#imap-lector", completo, [marcar]);
  }

  // ------------------------------------------------------------ POP3

  async function descargarPop3(evento) {
    evento.preventDefault();
    const limite = NS.$("#pop3-limite").value;
    const boton = NS.$("#pop3-descargar");
    NS.alerta("correo-alerta", "");
    NS.cargando(boton, true, "Descargando…");
    NS.actividad("correo", true);
    const { ok, data } = await NS.api(`/api/correo/pop3?limite=${limite}`);
    NS.actividad("correo", false);
    NS.cargando(boton, false);
    NS.tecnico.registrar("correo", `POP3 RETR últimos ${limite}`, data.registro, ok);
    if (!ok) return NS.alerta("correo-alerta", data.error);

    estado.pop3 = data.mensajes;
    const resumen = `${data.mensajes.length} de ${data.total} mensajes descargados (${NS.bytes(data.tamano_total)} en el buzón).`;
    const elegir = (m) => {
      pintarListaCorreos("#pop3-lista", estado.pop3, resumen, elegir, m.numero);
      pintarLector("#pop3-lector", m);
    };
    pintarListaCorreos("#pop3-lista", data.mensajes, resumen, elegir, null);
    NS.$("#pop3-lector").hidden = true;
  }

  NS.modulos.correo = {
    actualizarDestino,
    abrir() {
      actualizarDestino();
      if (!NS.ultimoEstado) NS.panel?.revisar(true);
    },
    reiniciar() {
      Object.assign(estado, { adjuntos: [], carpetasCargadas: false, imap: [], pop3: [], imapActual: null });
      pintarAdjuntos();
      NS.$("#correo-recibo").hidden = true;
    },
  };

  document.addEventListener("DOMContentLoaded", () => {
    // "Redactar" de la barra lateral siempre abre un correo nuevo
    NS.$("#riel-redactar")?.addEventListener("click", () => setTimeout(() => cambiarPestana("redactar", true), 0));
    NS.$$("#modulo-correo .pestanas .pestana").forEach((tab) => {
      tab.addEventListener("click", () => cambiarPestana(tab.dataset.tab));
      tab.addEventListener("keydown", teclasPestanas);
    });
    NS.$("#correo-form").addEventListener("submit", enviar);
    NS.$("#correo-adjuntar").addEventListener("click", () => NS.$("#correo-archivos").click());
    NS.$("#correo-archivos").addEventListener("change", (e) => {
      agregarAdjuntos([...e.target.files]);
      e.target.value = "";
    });
    NS.$("#imap-form").addEventListener("submit", consultarImap);
    NS.$("#imap-carpeta").addEventListener("change", () => consultarImap());
    NS.$$("input[name='imap-filtro']").forEach((r) => r.addEventListener("change", () => consultarImap()));
    NS.$("#pop3-form").addEventListener("submit", descargarPop3);
  });
})();
