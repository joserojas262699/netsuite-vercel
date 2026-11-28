

const MODULOS = {
  tcp: { ruta: "/static/js/tcp.js", init: "initTcp", abrir: "abrirTcp" },
  ftp: { ruta: "/static/js/ftp.js", init: "initFtp", abrir: "abrirFtp" },
  correo: { ruta: "/static/js/correo.js", init: "initCorreo", abrir: "abrirCorreo" },
};
tag.src = `${cfg.ruta}?v=${Date.now()}`;

const cargados = new Set();


function cargarModuloJs(nombre) {
  return new Promise((resolve, reject) => {
    const cfg = MODULOS[nombre];
    if (!cfg) return resolve(null);
    if (cargados.has(cfg.ruta)) return resolve(cfg);

    const tag = document.createElement("script");
    tag.src = cfg.ruta;
    tag.defer = true;
    tag.onload = () => {
      cargados.add(cfg.ruta);
      if (typeof window[cfg.init] === "function") window[cfg.init]();
      resolve(cfg);
    };
    tag.onerror = () => reject(new Error(`Error al cargar ${cfg.ruta}`));
    document.body.appendChild(tag);
  });
}

function mostrarVista(vistaId) {
  ["vista-login", "vista-menu", "vista-modulo"].forEach((id) => {
    document.getElementById(id).classList.toggle("hidden", id !== vistaId);
  });
  document.getElementById("btn-logout").classList.toggle("hidden", vistaId === "vista-login");
}

async function abrirModulo(nombre) {
  mostrarVista("vista-modulo");
  Object.keys(MODULOS).forEach((m) => {
    const sec = document.getElementById(`seccion-${m}`);
    if (sec) sec.classList.toggle("hidden", m !== nombre);
  });

  const salida = document.getElementById("salida");
  salida.textContent = `Cargando ${nombre.toUpperCase()}...`;

  try {
    const cfg = await cargarModuloJs(nombre);
    salida.textContent = `Módulo '${nombre.toUpperCase()}' listo.`;
    if (cfg && typeof window[cfg.abrir] === "function") {
      window[cfg.abrir]();
    }
  } catch (err) {
    salida.textContent = JSON.stringify({ ok: false, error: err.message }, null, 2);
  }
}

async function verificarSesion() {
  const res = await fetch("/api/sesion");
  const data = await res.json();
  mostrarVista(data.autenticado ? "vista-menu" : "vista-login");
}

async function login() {
  const usuario = document.getElementById("login-usuario").value;
  const password = document.getElementById("login-password").value;
  const errEl = document.getElementById("login-error");
  errEl.classList.add("hidden");

  const res = await fetch("/api/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ usuario, password }),
  });
  const data = await res.json();

  if (data.ok) {
    document.getElementById("login-password").value = "";
    mostrarVista("vista-menu");
  } else {
    errEl.textContent = data.error || "Error al iniciar sesión.";
    errEl.classList.remove("hidden");
  }
}

async function logout() {
  await fetch("/api/logout", { method: "POST" });
  mostrarVista("vista-login");
}

document.addEventListener("DOMContentLoaded", () => {
  verificarSesion();
  document.getElementById("btn-login").addEventListener("click", login);
  document.getElementById("btn-logout").addEventListener("click", logout);
  document.getElementById("btn-volver").addEventListener("click", () => mostrarVista("vista-menu"));
  document.querySelectorAll(".btn-seleccionar").forEach((btn) => {
    btn.addEventListener("click", () => abrirModulo(btn.dataset.modulo));
  });
});
