// static/js/correo.js
function separarRemitente(rawFrom) {
  const limpio = (rawFrom || "").replace(/\\"/g, '"').trim();
  const match = limpio.match(/^(.*?)\s*<([^>]+)>$/);
  if (match) {
    const nombre = match[1].replace(/^"|"$/g, "").trim();
    const correo = match[2].trim();
    return { nombre: nombre || correo, correo };
  }
  return { nombre: limpio || "(Desconocido)", correo: "" };
}

function formatearPreview200(item) {
  const raw = (item.preview || item.body || item.mensaje || "").trim();
  if (!raw) {
    return "Sin vista previa disponible.";
  }
  const limpio = raw.replace(/\s+/g, " ");
  return limpio.length > 200 ? `${limpio.slice(0, 200).trimEnd()}...` : limpio;
}

function limpiarTarjetasCorreo() {
  const contenedor = document.getElementById("correo-lista-tarjetas");
  if (contenedor) {
    contenedor.innerHTML = "";
  }
}

function mostrarSalidaJson(textoOObjeto) {
  const salida = document.getElementById("salida");
  if (!salida) return;
  salida.classList.remove("hidden");
  salida.textContent =
    typeof textoOObjeto === "string"
      ? textoOObjeto
      : JSON.stringify(textoOObjeto, null, 2);
}

function ocultarSalidaJson() {
  const salida = document.getElementById("salida");
  if (!salida) return;
  salida.textContent = "";
  salida.classList.add("hidden");
}

function renderizarTarjetasCorreo(correos) {
  const contenedor = document.getElementById("correo-lista-tarjetas");
  if (!contenedor) return;

  contenedor.innerHTML = "";

  if (!Array.isArray(correos) || correos.length === 0) {
    contenedor.innerHTML = `<p class="correo-vacio">No se encontraron correos en la bandeja.</p>`;
    return;
  }

  correos.forEach((item) => {
    const idCorreo = item.id ?? item.numero ?? "-";
    const { nombre, correo } = separarRemitente(item.from);

    const card = document.createElement("article");
    card.className = "correo-card";

    const header = document.createElement("div");
    header.className = "correo-card-header";

    const deWrap = document.createElement("div");
    deWrap.className = "correo-de";

    const etiquetaDe = document.createElement("span");
    etiquetaDe.className = "correo-etiqueta";
    etiquetaDe.textContent = "De: ";

    const nombreSpan = document.createElement("strong");
    nombreSpan.textContent = nombre;

    deWrap.appendChild(etiquetaDe);
    deWrap.appendChild(nombreSpan);

    if (correo && correo.toLowerCase() !== nombre.toLowerCase()) {
      const emailSpan = document.createElement("span");
      emailSpan.className = "correo-email";
      emailSpan.textContent = ` <${correo}>`;
      deWrap.appendChild(emailSpan);
    }

    const badgeId = document.createElement("span");
    badgeId.className = "correo-id-badge";
    badgeId.textContent = `ID #${idCorreo}`;

    header.appendChild(deWrap);
    header.appendChild(badgeId);

    const asunto = document.createElement("h4");
    asunto.className = "correo-asunto";
    asunto.textContent = item.subject || "(Sin asunto)";

    const preview = document.createElement("p");
    preview.className = "correo-preview";
    preview.textContent = formatearPreview200(item);

    card.appendChild(header);
    card.appendChild(asunto);
    card.appendChild(preview);
    contenedor.appendChild(card);
  });
}

async function enviarCorreoSmtp() {
  limpiarTarjetasCorreo();
  mostrarSalidaJson("Enviando por SMTP...");

  try {
    const res = await fetch("/api/correo/enviar", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        para: document.getElementById("para")?.value || "",
        asunto: document.getElementById("asunto")?.value || "",
        cuerpo: document.getElementById("cuerpo")?.value || "",
      }),
    });
    const data = await res.json();
    mostrarSalidaJson(data);
  } catch (err) {
    mostrarSalidaJson({ ok: false, error: `Fallo al enviar por SMTP: ${err.message}` });
  }
}

async function consultarBandejaCorreo(protocolo) {
  const protoLimpio = protocolo === "pop3" ? "pop3" : "imap";
  limpiarTarjetasCorreo();
  mostrarSalidaJson(`Consultando ${protoLimpio.toUpperCase()}...`);

  try {
    const res = await fetch(`/api/correo/${protoLimpio}`);
    const data = await res.json();

    if (res.ok && data && data.ok && Array.isArray(data.correos)) {
      renderizarTarjetasCorreo(data.correos);
      ocultarSalidaJson();
      return;
    }

    mostrarSalidaJson(data);
  } catch (err) {
    mostrarSalidaJson({
      ok: false,
      error: `Fallo al consultar ${protoLimpio.toUpperCase()}: ${err.message}`,
    });
  }
}

window.initCorreo = function () {
  const btnEnviar = document.getElementById("btn-enviar");
  const btnImap = document.getElementById("btn-imap");
  const btnPop3 = document.getElementById("btn-pop3");

  if (btnEnviar && !btnEnviar.dataset.bound) {
    btnEnviar.dataset.bound = "true";
    btnEnviar.addEventListener("click", enviarCorreoSmtp);
  }

  if (btnImap && !btnImap.dataset.bound) {
    btnImap.dataset.bound = "true";
    btnImap.addEventListener("click", () => consultarBandejaCorreo("imap"));
  }

  if (btnPop3 && !btnPop3.dataset.bound) {
    btnPop3.dataset.bound = "true";
    btnPop3.addEventListener("click", () => consultarBandejaCorreo("pop3"));
  }
};

window.abrirCorreo = function () {
  limpiarTarjetasCorreo();
};