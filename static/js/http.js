// Módulo extra: cliente REST. El navegador le pide a la app que haga la petición
// con http.client (Python); así el tráfico HTTP sale del servidor y se puede capturar.
(() => {
  const NS = window.NetSuite;

  const plantillas = {
    json: () => JSON.stringify({ autor: NS.sesion?.usuario || "equipo", texto: "Probando POST desde NetSuite" }, null, 2),
    xml: () => `<?xml version="1.0" encoding="UTF-8"?>\n<nota>\n  <autor>${NS.sesion?.usuario || "equipo"}</autor>\n  <texto>Probando POST con XML</texto>\n</nota>`,
  };

  const escapar = (t) => t.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

  // Resaltado mínimo: el texto se escapa primero, así que es seguro usar innerHTML
  function resaltar(texto, formato) {
    const seguro = escapar(texto);
    if (formato === "json") {
      return seguro.replace(/("(?:\\.|[^"\\])*")(\s*:)?|\b(true|false|null)\b|-?\b\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\b/g,
        (m, cadena, dosPuntos, literal) => {
          if (cadena) return dosPuntos ? `<span class="k">${cadena}</span>${dosPuntos}` : cadena;
          if (literal) return `<span class="b">${m}</span>`;
          return `<span class="n">${m}</span>`;
        });
    }
    if (formato === "xml") return seguro.replace(/(&lt;\/?)([\w:.-]+)/g, '$1<span class="tag">$2</span>');
    return seguro;
  }

  function formato() {
    return NS.$("input[name='http-formato']:checked").value;
  }

  function ajustarMetodo() {
    const metodo = NS.$("#http-metodo").value;
    NS.$("#http-metodo").dataset.metodo = metodo;
    NS.$("#http-cuerpo-caja").hidden = metodo !== "POST";
    const cuerpo = NS.$("#http-cuerpo");
    if (metodo === "POST" && !cuerpo.value.trim()) cuerpo.value = plantillas[formato()]();
  }

  function cambiarVista(vista) {
    NS.$$("#http-respuesta .pestana").forEach((t) => {
      const activa = t.dataset.vista === vista;
      t.setAttribute("aria-selected", String(activa));
      t.tabIndex = activa ? 0 : -1;
    });
    NS.$("#http-cuerpo-resp").hidden = vista !== "cuerpo";
    NS.$("#http-encabezados").hidden = vista !== "encabezados";
  }

  function recordarNotaCreada(data) {
    let id = null;
    if (data.formato === "json") {
      try { id = JSON.parse(data.cuerpo)?.nota?.id; } catch { /* no era JSON */ }
    } else if (data.formato === "xml") {
      id = /<nota id="(\d+)"/.exec(data.cuerpo)?.[1];
    }
    if (!id) return;
    const ejemplo = NS.$("#http-ejemplo-borrar");
    ejemplo.dataset.url = `/api/notas/${id}`;
    ejemplo.textContent = `Borrar nota ${id}`;
  }

  function pintarRespuesta(data) {
    const codigo = NS.$("#http-codigo");
    codigo.textContent = data.estado;
    codigo.className = `codigo-estado ${data.estado < 400 ? "exito" : "falla"}`;
    NS.$("#http-razon").textContent = data.razon;
    NS.$("#http-metricas").textContent = `${data.ms} ms  ${NS.bytes(data.bytes)}  ${data.tipo || "sin Content-Type"}`;
    NS.$("#http-formato-resp").textContent = data.formato === "texto" ? "" : data.formato.toUpperCase();
    NS.$("#http-cuerpo-resp").innerHTML = data.cuerpo ? resaltar(data.cuerpo, data.formato) : "(respuesta sin cuerpo)";
    NS.$("#http-encabezados tbody").replaceChildren(...data.encabezados.map(([n, v]) =>
      NS.el("tr", {}, NS.el("td", { text: n }), NS.el("td", { text: v }))));
    cambiarVista("cuerpo");
    NS.$("#http-respuesta").hidden = false;
  }

  async function enviar(evento) {
    evento?.preventDefault();
    const metodo = NS.$("#http-metodo").value;
    const url = NS.$("#http-url").value.trim();
    if (!url) return NS.$("#http-url").focus();
    const boton = NS.$("#http-enviar");
    NS.alerta("http-alerta", "");
    NS.cargando(boton, true, "Enviando…");
    NS.actividad("http", true);
    const { ok, data } = await NS.enviarJSON("/api/http/peticion", {
      metodo, url, cuerpo: NS.$("#http-cuerpo").value, formato: formato(),
    });
    NS.actividad("http", false);
    NS.cargando(boton, false);
    NS.tecnico.registrar("http", `${metodo} ${url}`, data.registro, ok && data.estado < 400);
    if (!ok) {
      NS.$("#http-respuesta").hidden = true;
      return NS.alerta("http-alerta", data.error);
    }
    pintarRespuesta(data);
    if (metodo === "POST" && data.estado === 201) recordarNotaCreada(data);
  }

  function usarEjemplo(boton) {
    NS.$("#http-metodo").value = boton.dataset.metodo;
    NS.$("#http-url").value = boton.dataset.url;
    if (boton.dataset.formato) {
      NS.$(`input[name='http-formato'][value='${boton.dataset.formato}']`).checked = true;
      NS.$("#http-cuerpo").value = plantillas[boton.dataset.formato]();
    }
    ajustarMetodo();
    enviar();
  }

  NS.modulos.http = { abrir() { ajustarMetodo(); } };

  document.addEventListener("DOMContentLoaded", () => {
    NS.$("#http-form").addEventListener("submit", enviar);
    NS.$("#http-metodo").addEventListener("change", ajustarMetodo);
    NS.$$(".ejemplo").forEach((b) => b.addEventListener("click", () => usarEjemplo(b)));
    NS.$$("input[name='http-formato']").forEach((r) => r.addEventListener("change", () => {
      NS.$("#http-cuerpo").value = plantillas[formato()]();
    }));
    NS.$$("#http-respuesta .pestana").forEach((t) => t.addEventListener("click", () => cambiarVista(t.dataset.vista)));
  });
})();
