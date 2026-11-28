function mostrarVista(vistaId) {
  ["vista-login", "vista-menu", "vista-modulo"].forEach((id) => {
    document.getElementById(id).classList.toggle("hidden", id !== vistaId);
  });
  document.getElementById("btn-logout").classList.toggle("hidden", vistaId === "vista-login");
}

function abrirModulo(modulo) {
  mostrarVista("vista-modulo");
  ["tcp", "ftp", "correo"].forEach((m) => {
    document.getElementById(`seccion-${m}`).classList.toggle("hidden", m !== modulo);
  });
  document.getElementById("salida").textContent = `Módulo '${modulo.toUpperCase()}' listo.`;

  if (modulo === "ftp") {
    listarFtp();
  }
}

async function verificarSesion() {
  const res = await fetch("/api/sesion");
  const data = await res.json();
  if (data.autenticado) {
    mostrarVista("vista-menu");
  } else {
    mostrarVista("vista-login");
  }
}

async function login() {
  const usuario = document.getElementById("login-usuario").value;
  const password = document.getElementById("login-password").value;
  const errEl = document.getElementById("login-error");
  errEl.classList.add("hidden");

  const res = await fetch("/api/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ usuario, password })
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

async function enviarTcp() {
  const salida = document.getElementById("salida");
  const textoInput = document.getElementById("tcp-texto");
  const res = await fetch("/api/tcp/enviar", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      autor: document.getElementById("tcp-autor").value,
      texto: textoInput.value
    })
  });
  const data = await res.json();
  salida.textContent = JSON.stringify(data, null, 2);
  if (data.ok) textoInput.value = "";
}

async function actualizarTcp() {
  const salida = document.getElementById("salida");
  const res = await fetch("/api/tcp/mensajes");
  const data = await res.json();
  salida.textContent = JSON.stringify(data, null, 2);
}

function obtenerBadgeArchivo(nombre) {
  const ext = (nombre.split(".").pop() || "").toLowerCase();
  if (ext === "pdf") return { texto: "PDF", clase: "tipo-pdf" };
  if (ext === "gif") return { texto: "GIF", clase: "tipo-gif" };
  if (["jpg", "jpeg", "png", "webp"].includes(ext)) return { texto: ext.toUpperCase(), clase: "tipo-jpg" };
  if (["svg", "eps", "ai"].includes(ext)) return { texto: "VEC", clase: "tipo-svg" };
  return { texto: ext ? ext.toUpperCase().slice(0, 4) : "FILE", clase: "" };
}

function renderizarListaFtp(ruta, items) {
  document.getElementById("ftp-ruta-actual").textContent = ruta || ".../archivos_ftp/";
  const contenedor = document.getElementById("ftp-lista-archivos");
  contenedor.innerHTML = "";

  if (!items || items.length === 0) {
    contenedor.innerHTML = `<p class="ftp-subtexto">No hay archivos en esta carpeta.</p>`;
    return;
  }

  items.forEach((item) => {
    const badge = obtenerBadgeArchivo(item.nombre);
    const fila = document.createElement("div");
    fila.className = "ftp-fila-archivo";

    const icono = document.createElement("span");
    icono.className = `ftp-icono ${badge.clase}`.trim();
    icono.textContent = badge.texto;

    const nombre = document.createElement("span");
    nombre.className = "ftp-nombre-archivo";
    nombre.textContent = item.nombre;

    fila.appendChild(icono);
    fila.appendChild(nombre);
    contenedor.appendChild(fila);
  });
}

async function listarFtp() {
  const salida = document.getElementById("salida");
  const res = await fetch("/api/ftp/listar");
  const data = await res.json();
  salida.textContent = JSON.stringify(data, null, 2);
  if (data.ok) {
    renderizarListaFtp(data.ruta, data.items);
  }
}

async function subirArchivoFtp() {
  const salida = document.getElementById("salida");
  const input = document.getElementById("ftp-archivo-input");
  const archivo = input.files[0];

  if (!archivo) {
    salida.textContent = JSON.stringify({ ok: false, error: "Selecciona un archivo primero." }, null, 2);
    return;
  }

  const formData = new FormData();
  formData.append("archivo", archivo);

  const res = await fetch("/api/ftp/subir", {
    method: "POST",
    body: formData
  });
  const data = await res.json();
  salida.textContent = JSON.stringify(data, null, 2);

  if (data.ok) {
    input.value = "";
    document.getElementById("ftp-archivo-seleccionado").textContent = "Ningún archivo seleccionado";
    listarFtp();
  }
}

async function enviarCorreo() {
  const salida = document.getElementById("salida");
  salida.textContent = "Enviando por SMTP...";
  const res = await fetch("/api/correo/enviar", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      para: document.getElementById("para").value,
      asunto: document.getElementById("asunto").value,
      cuerpo: document.getElementById("cuerpo").value
    })
  });
  const data = await res.json();
  salida.textContent = JSON.stringify(data, null, 2);
}

async function consultarCorreo(protocolo) {
  const salida = document.getElementById("salida");
  salida.textContent = `Consultando ${protocolo.toUpperCase()}...`;
  const res = await fetch(`/api/correo/${protocolo}`);
  const data = await res.json();
  salida.textContent = JSON.stringify(data, null, 2);
}

document.addEventListener("DOMContentLoaded", () => {
  verificarSesion();

  document.getElementById("btn-login").addEventListener("click", login);
  document.getElementById("btn-logout").addEventListener("click", logout);
  document.getElementById("btn-volver").addEventListener("click", () => mostrarVista("vista-menu"));

  document.querySelectorAll(".btn-seleccionar").forEach((btn) => {
    btn.addEventListener("click", () => abrirModulo(btn.dataset.modulo));
  });

  document.getElementById("btn-tcp-enviar").addEventListener("click", enviarTcp);
  document.getElementById("btn-tcp-actualizar").addEventListener("click", actualizarTcp);

  const inputFtp = document.getElementById("ftp-archivo-input");
  inputFtp.addEventListener("change", () => {
    const file = inputFtp.files[0];
    document.getElementById("ftp-archivo-seleccionado").textContent = file
      ? file.name
      : "Ningún archivo seleccionado";
  });
  document.getElementById("btn-ftp-subir").addEventListener("click", subirArchivoFtp);
  document.getElementById("btn-ftp-actualizar").addEventListener("click", listarFtp);

  document.getElementById("btn-enviar").addEventListener("click", enviarCorreo);
  document.getElementById("btn-imap").addEventListener("click", () => consultarCorreo("imap"));
  document.getElementById("btn-pop3").addEventListener("click", () => consultarCorreo("pop3"));
});