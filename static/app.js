// NetSuite: núcleo de la interfaz.
// Sesión, rutas (#/panel, #/tcp, #/ftp, #/correo, #/http), peticiones seguras,
// avisos, LEDs y el panel de vista técnica. Cada módulo vive en static/js/.
"use strict";

const NS = (window.NetSuite = { modulos: {}, sesion: null, actual: null, ultimoEstado: null });

// ---------------------------------------------------------------- utilidades DOM

NS.$ = (selector, raiz = document) => raiz.querySelector(selector);
NS.$$ = (selector, raiz = document) => [...raiz.querySelectorAll(selector)];

// Crea elementos sin usar innerHTML con datos del servidor (evita inyectar HTML)
NS.el = function (etiqueta, atributos = {}, ...hijos) {
  const nodo = document.createElement(etiqueta);
  for (const [clave, valor] of Object.entries(atributos)) {
    if (valor === null || valor === undefined || valor === false) continue;
    if (clave === "class") nodo.className = valor;
    else if (clave === "text") nodo.textContent = valor;
    else if (clave.startsWith("on")) nodo.addEventListener(clave.slice(2), valor);
    else nodo.setAttribute(clave, valor === true ? "" : valor);
  }
  for (const hijo of hijos.flat()) {
    if (hijo === null || hijo === undefined || hijo === false) continue;
    nodo.append(hijo instanceof Node ? hijo : String(hijo));
  }
  return nodo;
};

NS.pastilla = function (etiqueta, valor, demo = false) {
  return NS.el("span", { class: demo ? "pastilla pastilla-demo" : "pastilla" },
    etiqueta, valor ? NS.el("code", { text: valor }) : null);
};

NS.bytes = function (n) {
  if (n === null || n === undefined) return "—";
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
};

NS.hora = () => new Date().toLocaleTimeString("es-MX", { hour12: false });

NS.contador = function (id, numero) {
  const nodo = document.getElementById(id);
  if (!nodo) return;
  nodo.hidden = !numero;
  nodo.textContent = numero > 99 ? "99+" : String(numero || "");
};

NS.descargarBlob = function (blob, nombre) {
  const url = URL.createObjectURL(blob);
  const enlace = NS.el("a", { href: url, download: nombre });
  document.body.append(enlace);
  enlace.click();
  enlace.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
};

NS.decodificarBase64 = function (texto) {
  const bytes = Uint8Array.from(atob(texto), (c) => c.charCodeAt(0));
  return new TextDecoder().decode(bytes);
};

// ---------------------------------------------------------------- peticiones

// Siempre devuelve { ok, status, data }, aunque falle la red o la respuesta no sea JSON
NS.api = async function (url, opciones = {}) {
  let respuesta;
  try {
    respuesta = await fetch(url, { cache: "no-store", credentials: "same-origin", ...opciones });
  } catch {
    return { ok: false, status: 0, data: { ok: false, error: "No hay conexión con el servidor web. Revisa la red." } };
  }
  const texto = await respuesta.text();
  let data;
  try {
    data = JSON.parse(texto);
  } catch {
    data = { ok: false, error: `El servidor respondió ${respuesta.status} sin JSON.` };
  }
  if (respuesta.status === 401 && !url.startsWith("/api/login")) sesionTerminada();
  return { ok: respuesta.ok && data.ok !== false, status: respuesta.status, data };
};

NS.enviarJSON = (url, datos) =>
  NS.api(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(datos) });

// ---------------------------------------------------------------- avisos y estados de carga

NS.aviso = function (texto, tipo = "ok") {
  const nodo = NS.el("div", { class: tipo === "error" ? "aviso aviso-error" : "aviso", text: texto });
  NS.$("#avisos").append(nodo);
  setTimeout(() => nodo.remove(), tipo === "error" ? 7000 : 4000);
};

NS.alerta = function (id, texto) {
  const nodo = document.getElementById(id);
  if (!nodo) return;
  nodo.textContent = texto || "";
  nodo.hidden = !texto;
};

NS.cargando = function (boton, activo, texto) {
  if (!boton) return;
  if (activo) {
    boton.dataset.texto = boton.textContent;
    boton.textContent = texto;
    boton.disabled = true;
    boton.setAttribute("aria-busy", "true");
  } else {
    if (boton.dataset.texto) boton.textContent = boton.dataset.texto;
    boton.disabled = false;
    boton.removeAttribute("aria-busy");
  }
};

// ---------------------------------------------------------------- LEDs

const enCurso = {};

// LED de actividad: parpadea mientras hay peticiones de ese módulo en vuelo
NS.actividad = function (modulo, activo) {
  enCurso[modulo] = Math.max(0, (enCurso[modulo] || 0) + (activo ? 1 : -1));
  NS.$$(`[data-act="${modulo}"]`).forEach((led) => led.classList.toggle("parpadea", enCurso[modulo] > 0));
};

NS.pintarLed = function (clave, estado) {
  NS.$$(`[data-led="${clave}"]`).forEach((led) => {
    led.dataset.estado = estado;
    led.title = { activo: "Servidor responde", demo: "Modo demo", caido: "Sin respuesta", sin_configurar: "Sin configurar" }[estado] || "";
  });
};

// ---------------------------------------------------------------- vista técnica

const VACIO_BARRA = {
  correo: "Aquí aparece el último comando SMTP, IMAP o POP3 y la respuesta del servidor.",
  ftp: "Aquí aparece el último comando FTP (LIST, STOR, RETR, DELE) y su código de respuesta.",
  tcp: "Al entrar al chat aparecen aquí la última trama TCP y el último datagrama UDP.",
  http: "Aquí aparece la línea de la petición y el código de estado HTTP.",
  panel: "Aquí aparecen las consultas del inicio: IMAP para el correo, FTP para Drive y SMTP al enviar el reporte.",
};

// Convierte una línea del registro en algo corto: tramas JSON → su tipo; datagramas sin el prefijo de tamaño
function resumirLinea(texto) {
  const limpio = (texto || "").replace(/^[→←] \S+ /, "").replace(/^\[\d+ B\] /, "")
    .replace(/^[A-Z]{4}\d+ (?=[A-Z])/, ""); // etiqueta de imaplib (ABCD12) antes del comando IMAP
  if (limpio.startsWith("{")) {
    try {
      const o = JSON.parse(limpio);
      const extra = o.estado ? ` ${o.estado.replace("_", " ")}` : o.id ? ` #${o.id}` : o.usuario ? ` ${o.usuario}` : "";
      return `${o.tipo}${extra}`;
    } catch { /* no era JSON completo */ }
  }
  return limpio.length > 90 ? `${limpio.slice(0, 90)}…` : limpio;
}

// Último par comando → respuesta, sin contar el cierre de sesión (QUIT / LOGOUT)
function ultimoIntercambio(registro) {
  const http = registro.protocolo === "HTTP";
  let comando = null;
  let par = null;
  for (const linea of registro.lineas || []) {
    if (linea.d === "C") {
      if (linea.t.startsWith("[contenido")) continue;
      if (http && !/^(GET|POST|DELETE|PUT) /.test(linea.t)) continue;
      comando = linea.t;
    } else if (linea.d === "S" && comando) {
      if (http && !/^HTTP\/\d/.test(linea.t)) continue;
      if (/^(QUIT|\S+ LOGOUT)$/i.test(comando.trim())) continue;
      par = [comando, linea.t];
    }
  }
  return par;
}

NS.tecnico = {
  historial: {},
  vivo: {},
  actual: null,

  registrar(modulo, titulo, registro, ok = true) {
    if (!registro) return;
    const lista = (this.historial[modulo] ||= []);
    lista.push({ titulo, registro, ok, hora: NS.hora() });
    if (lista.length > 12) lista.shift();
    if (this.actual === modulo) this.pintar();
  },

  // Bloques que se reemplazan en cada consulta (las sesiones TCP y UDP del chat)
  fijar(modulo, titulo, registro, clave = "principal") {
    if (!registro) return;
    const bloques = (this.vivo[modulo] ||= {});
    const firma = JSON.stringify(registro.lineas?.slice(-3)) + registro.lineas?.length;
    if (bloques[clave]?.firma === firma) return;
    bloques[clave] = { titulo, registro, ok: true, hora: NS.hora(), firma };
    if (this.actual === modulo) this.pintar();
  },

  limpiar() {
    this.historial[this.actual] = [];
    delete this.vivo[this.actual];
    this.pintar();
  },

  mostrar(modulo) {
    this.actual = modulo;
    this.pintar();
  },

  // Barra de protocolo: lo último que se dijeron cliente y servidor, siempre a la vista
  pintarBarra(vivos, historial) {
    const segmentos = NS.$("#bp-segmentos");
    if (!segmentos) return;
    const fuentes = [...vivos];
    const ultima = historial[historial.length - 1];
    if (ultima && !fuentes.some((f) => f.registro.protocolo === ultima.registro.protocolo)) fuentes.unshift(ultima);
    if (!fuentes.length) {
      segmentos.replaceChildren(NS.el("span", { class: "bp-vacio", text: VACIO_BARRA[this.actual] || "" }));
      return;
    }
    segmentos.replaceChildren(...fuentes.map((f) => {
      const c = f.registro.conexion;
      const par = ultimoIntercambio(f.registro);
      return NS.el("span", { class: "bp-seg" },
        NS.el("span", { class: "led", "data-estado": f.ok ? "activo" : "caido" }),
        NS.el("b", { class: "bp-proto", text: f.registro.protocolo }),
        c ? NS.el("span", { class: "bp-dato", text: c.destino }) : null,
        c?.tls ? NS.el("span", { class: "bp-tls", text: c.tls }) : null,
        NS.el("span", { class: "bp-intercambio", title: par ? `${par[0]}  →  ${par[1]}` : f.titulo },
          ...(par ? [NS.el("span", { class: "c", text: resumirLinea(par[0]) }), `  →  ${resumirLinea(par[1])}`] : [f.titulo])),
        NS.el("time", { class: "bp-hora", text: f.hora }));
    }));
  },

  pintar() {
    const vivos = Object.values(this.vivo[this.actual] || {});
    const historial = this.historial[this.actual] || [];
    const entradas = [...historial, ...vivos];
    this.pintarBarra(vivos, historial);

    // Conexiones y filtros: las sesiones vivas y la última operación con datos de red
    const fuentes = vivos.filter((e) => e.registro.conexion || e.registro.filtro);
    const ultima = [...historial].reverse().find((e) => e.registro.conexion || e.registro.filtro);
    if (ultima && !fuentes.some((f) => f.registro.protocolo === ultima.registro.protocolo)) fuentes.push(ultima);

    const protocolos = [...new Set(fuentes.map((f) => f.registro.protocolo))];
    NS.$("#tec-proto").textContent = protocolos.join(" + ") || (entradas.at(-1)?.registro.protocolo ?? "");

    const dl = NS.$("#tec-conexion");
    dl.replaceChildren();
    for (const fuente of fuentes) {
      const c = fuente.registro.conexion;
      if (!c) continue;
      const destino = c.host && c.host !== c.ip ? `${c.destino} (${c.host})` : c.destino;
      dl.append(NS.el("dt", { text: fuente.registro.protocolo }), NS.el("dd", { text: `${c.origen} → ${destino}` }));
      dl.append(NS.el("dt", { text: "Transporte" }),
        NS.el("dd", { text: c.tls ? `${c.transporte}, ${c.tls} ${c.cifrado || ""}` : `${c.transporte}, sin cifrar` }));
    }

    const filtros = [...new Set(fuentes.map((f) => f.registro.filtro).filter(Boolean))];
    NS.$("#tec-filtro-caja").hidden = !filtros.length;
    NS.$("#tec-filtros").replaceChildren(...filtros.map((filtro) =>
      NS.el("div", { class: "tec-filtro-fila" }, NS.el("code", { text: filtro }),
        NS.el("button", {
          type: "button", class: "btn btn-fantasma btn-chico", text: "Copiar",
          onclick: async () => {
            try {
              await navigator.clipboard.writeText(filtro);
              NS.aviso("Filtro copiado. Pégalo en la barra de filtros de Wireshark.");
            } catch {
              NS.aviso("No se pudo copiar. Selecciona el filtro y cópialo a mano.", "error");
            }
          },
        }))));

    const flujo = NS.$("#tec-flujo");
    const alFinal = flujo.scrollHeight - flujo.scrollTop - flujo.clientHeight < 40;
    flujo.replaceChildren();
    if (!entradas.length) {
      flujo.append(NS.el("p", { class: "vacio", text: "Aquí aparece lo que el cliente (C) y el servidor (S) se dicen en cada acción." }));
      return;
    }
    for (const entrada of entradas) {
      const bloque = NS.el("section", { class: entrada.ok ? "op" : "op op-error" },
        NS.el("h3", { class: "op-titulo" }, NS.el("span", { text: entrada.titulo }), NS.el("time", { text: entrada.hora })));
      for (const linea of entrada.registro.lineas || []) {
        const tipo = { C: "linea-c", S: "linea-s", N: "linea-n" }[linea.d] || "linea-n";
        bloque.append(NS.el("div", { class: `linea ${tipo}` },
          NS.el("span", { class: "s", text: typeof linea.s === "number" ? linea.s.toFixed(3) : "" }),
          NS.el("span", { class: "d", text: linea.d === "N" ? "" : linea.d }),
          NS.el("span", { class: "x", text: linea.t === "" ? " " : linea.t })));
      }
      flujo.append(bloque);
    }
    if (alFinal) flujo.scrollTop = flujo.scrollHeight;
  },
};

function iniciarTema() {
  const boton = NS.$("#btn-tema");
  const pintar = () => boton.setAttribute("aria-pressed", String(document.documentElement.dataset.tema === "oscuro"));
  pintar();
  boton.addEventListener("click", () => {
    const tema = document.documentElement.dataset.tema === "oscuro" ? "claro" : "oscuro";
    document.documentElement.dataset.tema = tema;
    try { localStorage.setItem("netsuite.tema", tema); } catch { /* sin almacenamiento */ }
    pintar();
  });
}

function iniciarVistaTecnica() {
  const interruptor = NS.$("#vista-tecnica");
  let guardado = null;
  try { guardado = localStorage.getItem("netsuite.vistaTecnica"); } catch { /* almacenamiento no disponible */ }
  interruptor.checked = guardado === "1";
  document.body.classList.toggle("con-tecnico", interruptor.checked);
  interruptor.addEventListener("change", () => {
    document.body.classList.toggle("con-tecnico", interruptor.checked);
    if (interruptor.checked) {
      // Al abrir el inspector se ve lo más reciente, que está al final
      requestAnimationFrame(() => { const f = NS.$("#tec-flujo"); f.scrollTop = f.scrollHeight; });
    }
    try { localStorage.setItem("netsuite.vistaTecnica", interruptor.checked ? "1" : "0"); } catch { /* sin almacenamiento */ }
  });
  NS.$("#tec-limpiar").addEventListener("click", () => NS.tecnico.limpiar());
  NS.$("#bp-dialogo").addEventListener("click", () => {
    interruptor.checked = true;
    interruptor.dispatchEvent(new Event("change"));
  });
}

// ---------------------------------------------------------------- vistas y rutas

const TITULOS = { correo: "Correo", ftp: "Drive", tcp: "Chat", http: "API REST" };
// Ruta en la barra de direcciones → módulo interno (#/drive abre el módulo FTP)
const RUTAS = { correo: "correo", drive: "ftp", chat: "tcp", api: "http", ftp: "ftp", tcp: "tcp", http: "http" };

// El inicio vive dentro de la misma vista que las apps: la barra lateral nunca desaparece
function mostrarVista(nombre) {
  NS.$("#vista-login").hidden = nombre !== "login";
  NS.$("#vista-modulo").hidden = nombre === "login";
  NS.$("#vista-panel").hidden = nombre !== "panel";
  NS.$("#barra-sesion").hidden = nombre === "login";
  if (nombre === "panel") Object.keys(TITULOS).forEach((m) => { NS.$(`#modulo-${m}`).hidden = true; });
}

function marcarRiel(nombre) {
  NS.$$(".riel-app").forEach((a) => {
    const actual = nombre === "panel" ? a.classList.contains("riel-inicio") : a.dataset.ir === nombre;
    if (actual) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
}

function cerrarModuloActual() {
  if (NS.actual) NS.modulos[NS.actual]?.cerrar?.();
  NS.actual = null;
}

function abrirModulo(nombre) {
  if (NS.actual !== nombre) cerrarModuloActual();
  NS.actual = nombre;
  mostrarVista("modulo");
  Object.keys(TITULOS).forEach((m) => { NS.$(`#modulo-${m}`).hidden = m !== nombre; });
  marcarRiel(nombre);
  NS.tecnico.mostrar(nombre);
  document.title = `${TITULOS[nombre]} — NetSuite`;
  NS.modulos[nombre]?.abrir?.();
}

function aplicarRuta() {
  if (!NS.sesion) {
    cerrarModuloActual();
    NS.panel?.cerrar();
    mostrarVista("login");
    document.title = "NetSuite";
    return;
  }
  const destino = RUTAS[location.hash.replace(/^#\/?/, "")];
  if (destino) {
    NS.panel?.cerrar();
    abrirModulo(destino);
  } else {
    cerrarModuloActual();
    mostrarVista("panel");
    marcarRiel("panel");
    NS.tecnico.mostrar("panel");
    document.title = "Inicio — NetSuite";
    NS.panel?.abrir();
  }
  window.scrollTo(0, 0);
}

// ---------------------------------------------------------------- sesión

let temporizadorCorreo = null;

function iniciarSesion(datos) {
  NS.sesion = datos;
  NS.$("#usuario-actual").textContent = datos.usuario || "";
  aplicarRuta();
  // Revisa el correo sin leer cada 2 minutos mientras la sesión está abierta
  clearInterval(temporizadorCorreo);
  if (RUTAS[location.hash.replace(/^#\/?/, "")]) NS.panel?.sinLeer();
  temporizadorCorreo = setInterval(() => { if (NS.sesion) NS.panel?.sinLeer(); }, 120000);
  if (RUTAS[location.hash.replace(/^#\/?/, "")]) NS.panel?.revisar(true);
}

function sesionTerminada(mensaje = "Tu sesión terminó. Vuelve a iniciar sesión.") {
  if (!NS.sesion) return;
  NS.sesion = null;
  Object.values(NS.modulos).forEach((m) => m.reiniciar?.());
  aplicarRuta();
  NS.alerta("login-error", mensaje);
}

async function verificarSesion() {
  const { ok, data } = await NS.api("/api/sesion");
  if (ok && data.autenticado) {
    iniciarSesion(data);
  } else {
    mostrarVista("login");
    if (!ok) NS.alerta("login-error", data.error);
    NS.$("#login-usuario").focus();
  }
}

function cambiarModoLogin() {
  const formulario = NS.$("#form-login");
  const registro = formulario.dataset.modo !== "registro";
  formulario.dataset.modo = registro ? "registro" : "entrar";
  NS.$("#login-titulo").textContent = registro ? "Crear cuenta" : "Iniciar sesión";
  NS.$("#btn-login").textContent = registro ? "Crear cuenta y entrar" : "Entrar";
  NS.$("#login-pregunta").textContent = registro ? "¿Ya tienes cuenta?" : "¿Aún no tienes cuenta?";
  NS.$("#btn-cambiar-modo").textContent = registro ? "Inicia sesión" : "Crear una";
  NS.$("#campo-repetir").hidden = !registro;
  NS.$("#login-password").autocomplete = registro ? "new-password" : "current-password";
  NS.alerta("login-error", "");
  NS.$("#login-usuario").focus();
}

async function entrar(evento) {
  evento.preventDefault();
  const registro = NS.$("#form-login").dataset.modo === "registro";
  const usuario = NS.$("#login-usuario").value.trim();
  const password = NS.$("#login-password").value;
  const boton = NS.$("#btn-login");
  NS.alerta("login-error", "");
  if (!usuario || !password) {
    NS.alerta("login-error", "Escribe tu usuario y tu contraseña.");
    return;
  }
  if (registro && password !== NS.$("#login-repetir").value) {
    NS.alerta("login-error", "Las contraseñas no coinciden.");
    return;
  }
  NS.cargando(boton, true, registro ? "Creando cuenta…" : "Entrando…");
  const { ok, data } = await NS.enviarJSON(registro ? "/api/registro" : "/api/login", { usuario, password });
  NS.cargando(boton, false);
  if (!ok) {
    NS.alerta("login-error", data.error || "No se pudo iniciar sesión.");
    return;
  }
  NS.$("#login-password").value = "";
  NS.$("#login-repetir").value = "";
  if (registro) {
    cambiarModoLogin();
    NS.aviso(data.mensaje);
  }
  const sesion = (await NS.api("/api/sesion")).data;
  if (!location.hash || location.hash === "#/") history.replaceState(null, "", "#/panel");
  iniciarSesion(sesion);
}

async function salir() {
  Object.values(NS.modulos).forEach((m) => m.reiniciar?.());
  await NS.api("/api/logout", { method: "POST" });
  NS.sesion = null;
  NS.tecnico.historial = {};
  NS.tecnico.vivo = {};
  history.replaceState(null, "", "#/");
  aplicarRuta();
  NS.$("#login-usuario").focus();
}

// ---------------------------------------------------------------- arranque

document.addEventListener("DOMContentLoaded", () => {
  const puertoWeb = location.port || (location.protocol === "https:" ? "443" : "80");
  NS.$$("[data-puerto-web]").forEach((n) => { n.textContent = puertoWeb; });

  iniciarVistaTecnica();
  iniciarTema();
  NS.$("#form-login").addEventListener("submit", entrar);
  NS.$("#btn-cambiar-modo").addEventListener("click", cambiarModoLogin);
  NS.$("#btn-salir").addEventListener("click", salir);
  window.addEventListener("hashchange", aplicarRuta);
  verificarSesion();
});
