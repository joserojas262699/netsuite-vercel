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

async function listarFtp() {
  const salida = document.getElementById("salida");
  salida.textContent = "Consultando FTP...";
  const ruta = encodeURIComponent(document.getElementById("ftp-ruta").value || "/");
  const res = await fetch(`/api/ftp/listar?ruta=${ruta}`);
  const data = await res.json();
  salida.textContent = JSON.stringify(data, null, 2);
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
  document.getElementById("btn-ftp-listar").addEventListener("click", listarFtp);
  document.getElementById("btn-enviar").addEventListener("click", enviarCorreo);
  document.getElementById("btn-imap").addEventListener("click", () => consultarCorreo("imap"));
  document.getElementById("btn-pop3").addEventListener("click", () => consultarCorreo("pop3"));
});