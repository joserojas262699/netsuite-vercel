function crearSvgIconoFtp(ext) {
  const svgNS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(svgNS, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("class", "ftp-icono-svg");

  let color = "#475569";
  if (ext === "pdf") color = "#dc2626";
  else if (["svg", "eps", "ai"].includes(ext)) color = "#059669";
  else if (["doc", "docx", "txt", "csv"].includes(ext)) color = "#2563eb";
  else if (["zip", "rar", "7z"].includes(ext)) color = "#d97706";

  const hoja = document.createElementNS(svgNS, "path");
  hoja.setAttribute("fill", color);
  hoja.setAttribute("d", "M6 2h8l6 6v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2zm7 1.5V9h5.5L13 3.5z");

  svg.appendChild(hoja);
  return svg;
}

function crearElementoIconoFtp(nombre) {
  const ext = (nombre.split(".").pop() || "").toLowerCase();
  const wrap = document.createElement("span");
  wrap.className = "ftp-icono-wrap";

  if (["jpg", "jpeg", "png", "gif", "webp"].includes(ext)) {
    const img = document.createElement("img");
    img.className = "ftp-miniatura";
    img.src = `/api/ftp/descargar/${encodeURIComponent(nombre)}`;
    img.alt = ext.toUpperCase();
    img.onerror = () => img.replaceWith(crearSvgIconoFtp(ext));
    wrap.appendChild(img);
    return wrap;
  }

  wrap.appendChild(crearSvgIconoFtp(ext));
  return wrap;
}

function renderizarListaFtp(ruta, items) {
  document.getElementById("ftp-ruta-actual").textContent = ruta || ".../archivos_ftp/";
  const contenedor = document.getElementById("ftp-lista-archivos");
  contenedor.innerHTML = "";

  if (!items || items.length === 0) {
    contenedor.innerHTML = `<p class="ftp-subtexto">No hay archivos subidos todavía en .../archivos_ftp/.</p>`;
    return;
  }

  items.forEach((item) => {
    const fila = document.createElement("div");
    fila.className = "ftp-fila-archivo";

    const info = document.createElement("div");
    info.className = "ftp-info-archivo";

    const icono = crearElementoIconoFtp(item.nombre);
    const nombre = document.createElement("span");
    nombre.className = "ftp-nombre-archivo";
    nombre.textContent = item.nombre;

    info.appendChild(icono);
    info.appendChild(nombre);

    const btnDescargar = document.createElement("a");
    btnDescargar.className = "ftp-btn-descargar";
    btnDescargar.href = `/api/ftp/descargar/${encodeURIComponent(item.nombre)}`;
    btnDescargar.textContent = "Descargar";

    fila.appendChild(info);
    fila.appendChild(btnDescargar);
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
    body: formData,
  });
  const data = await res.json();
  salida.textContent = JSON.stringify(data, null, 2);

  if (data.ok) {
    input.value = "";
    document.getElementById("ftp-archivo-seleccionado").textContent = "Ningún archivo seleccionado";
    listarFtp();
  }
}

window.initFtp = function () {
  const inputFtp = document.getElementById("ftp-archivo-input");
  if (inputFtp) {
    inputFtp.addEventListener("change", () => {
      const file = inputFtp.files[0];
      document.getElementById("ftp-archivo-seleccionado").textContent = file
        ? file.name
        : "Ningún archivo seleccionado";
    });
  }
  document.getElementById("btn-ftp-subir")?.addEventListener("click", subirArchivoFtp);
  document.getElementById("btn-ftp-actualizar")?.addEventListener("click", listarFtp);
};

window.abrirFtp = function () {
  listarFtp();
};