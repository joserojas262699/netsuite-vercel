function renderizarMensajesTcp(mensajes) {
  let bandeja = document.getElementById("tcp-bandeja");
  const seccion = document.getElementById("seccion-tcp");

  if (!bandeja && seccion) {
    bandeja = document.createElement("div");
    bandeja.id = "tcp-bandeja";
    bandeja.className = "tcp-bandeja";
    seccion.appendChild(bandeja);
  }
  if (!bandeja) return;

  bandeja.innerHTML = "";
  if (!mensajes || mensajes.length === 0) {
    bandeja.innerHTML = `<p class="muted">Sin mensajes en el canal TCP.</p>`;
    return;
  }

  mensajes.forEach((msg) => {
    const item = document.createElement("div");
    item.className = "tcp-mensaje";

    const meta = document.createElement("div");
    meta.className = "tcp-mensaje-meta";
    meta.textContent = `${msg.autor || "Usuario"} · ${msg.hora || ""} · ${msg.estado || "ACK"}`;

    const texto = document.createElement("div");
    texto.className = "tcp-mensaje-texto";
    texto.textContent = msg.texto || "";

    item.appendChild(meta);
    item.appendChild(texto);
    bandeja.appendChild(item);
  });
}

async function enviarTcp() {
  const salida = document.getElementById("salida");
  const autorInput = document.getElementById("tcp-autor");
  const textoInput = document.getElementById("tcp-texto");

  const res = await fetch("/api/tcp/enviar", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      autor: autorInput ? autorInput.value : "",
      texto: textoInput ? textoInput.value : "",
    }),
  });
  const data = await res.json();
  salida.textContent = JSON.stringify(data, null, 2);

  if (data.ok) {
    if (textoInput) textoInput.value = "";
    if (Array.isArray(data.mensajes)) {
      renderizarMensajesTcp(data.mensajes);
    } else {
      actualizarTcp();
    }
  }
}

async function actualizarTcp() {
  const salida = document.getElementById("salida");
  const res = await fetch("/api/tcp/mensajes");
  const data = await res.json();
  salida.textContent = JSON.stringify(data, null, 2);

  if (data.ok && Array.isArray(data.mensajes)) {
    renderizarMensajesTcp(data.mensajes);
  }
}

window.initTcp = function () {
  document.getElementById("btn-tcp-enviar")?.addEventListener("click", enviarTcp);
  document.getElementById("btn-tcp-actualizar")?.addEventListener("click", actualizarTcp);
};

window.abrirTcp = function () {
  actualizarTcp();
};