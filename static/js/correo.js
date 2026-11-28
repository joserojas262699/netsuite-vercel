// static/js/correo.js
async function enviarCorreoSmtp() {
  const salida = document.getElementById("salida");
  salida.textContent = "Enviando por SMTP...";

  const res = await fetch("/api/correo/enviar", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      para: document.getElementById("para").value,
      asunto: document.getElementById("asunto").value,
      cuerpo: document.getElementById("cuerpo").value,
    }),
  });
  const data = await res.json();
  salida.textContent = JSON.stringify(data, null, 2);
}

async function consultarBandejaCorreo(protocolo) {
  const salida = document.getElementById("salida");
  const protoLimpio = protocolo === "pop3" ? "pop3" : "imap";
  salida.textContent = `Consultando ${protoLimpio.toUpperCase()}...`;

  const res = await fetch(`/api/correo/${protoLimpio}`);
  const data = await res.json();
  salida.textContent = JSON.stringify(data, null, 2);
}

window.initCorreo = function () {
  document.getElementById("btn-enviar")?.addEventListener("click", enviarCorreoSmtp);
  document.getElementById("btn-imap")?.addEventListener("click", () => consultarBandejaCorreo("imap"));
  document.getElementById("btn-pop3")?.addEventListener("click", () => consultarBandejaCorreo("pop3"));
};

window.abrirCorreo = function () {
  // Opcional: aquí puedes disparar algo al abrir el módulo de correo si lo necesitas
};