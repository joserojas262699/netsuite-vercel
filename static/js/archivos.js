// Módulo 2: repositorio FTP (listar, navegar, subir con progreso, descargar, borrar, crear carpeta).
(() => {
  const NS = window.NetSuite;
  let vistaGuardada = null;
  try { vistaGuardada = localStorage.getItem("netsuite.vistaDrive"); } catch { /* sin almacenamiento */ }
  const estado = { ruta: "/", items: [], cargado: false, vista: vistaGuardada === "cuadricula" ? "cuadricula" : "lista" };

  const unir = (ruta, nombre) => (ruta === "/" ? `/${nombre}` : `${ruta}/${nombre}`);
  const padre = (ruta) => ruta.split("/").slice(0, -1).join("/") || "/";

  function extension(nombre) {
    const partes = nombre.split(".");
    return partes.length > 1 ? partes.pop().slice(0, 4).toLowerCase() : "";
  }

  function pintarDestino(data) {
    const destino = NS.$("#ftp-destino");
    if (data.modo === "demo") {
      destino.replaceChildren(NS.pastilla("Modo demo: los archivos se guardan en el servidor web, sin FTP", null, true));
      return;
    }
    const piezas = [NS.pastilla("Servidor", data.servidor), NS.pastilla("Usuario", data.usuario_ftp)];
    if (data.registro?.conexion) piezas.push(NS.pastilla("Tu conexión de control", data.registro.conexion.origen));
    destino.replaceChildren(...piezas);
  }

  function pintarMigas() {
    const migas = NS.$("#ftp-migas");
    const partes = estado.ruta.split("/").filter(Boolean);
    const nodos = [NS.el("button", {
      type: "button", text: "/", "aria-current": partes.length ? null : "location", onclick: () => listar("/"),
    })];
    partes.forEach((parte, i) => {
      const ruta = "/" + partes.slice(0, i + 1).join("/");
      if (i > 0) nodos.push(NS.el("span", { class: "sep", text: "/" }));
      nodos.push(NS.el("button", {
        type: "button", text: parte, "aria-current": i === partes.length - 1 ? "location" : null, onclick: () => listar(ruta),
      }));
    });
    migas.replaceChildren(...nodos);
    NS.$("#ftp-soltar-ruta").textContent = estado.ruta;
  }

  // Insignia del tipo: la extensión para archivos y un folder para carpetas
  function insignia(item) {
    if (item.tipo !== "dir") return NS.el("span", { class: "ext", text: extension(item.nombre) || "—" });
    const caja = NS.el("span", { class: "ext ext-carpeta", title: "Carpeta" });
    caja.innerHTML = '<svg viewBox="0 0 16 12" aria-hidden="true"><path d="M1 2.2C1 1.5 1.5 1 2.2 1h3.6l1.4 1.6h6.6c.7 0 1.2.5 1.2 1.2v5.9c0 .7-.5 1.3-1.2 1.3H2.2C1.5 11 1 10.5 1 9.8z"/></svg>';
    return caja;
  }
  NS.insignia = insignia;

  function filaArchivo(item) {
    const esCarpeta = item.tipo === "dir";
    const icono = insignia(item);
    const nombre = esCarpeta
      ? NS.el("button", { type: "button", class: "archivo", onclick: () => listar(unir(estado.ruta, item.nombre)) },
          icono, NS.el("span", { class: "archivo-nombre", text: item.nombre, title: item.nombre }))
      : NS.el("span", { class: "archivo" }, icono, NS.el("span", { class: "archivo-nombre", text: item.nombre, title: item.nombre }));

    const fila = NS.el("tr", {},
      NS.el("td", {}, nombre),
      NS.el("td", { class: "num", text: esCarpeta ? "—" : NS.bytes(item.tamano) }),
      NS.el("td", { class: "fecha col-fecha", text: item.modificado || "—" }),
      NS.el("td", {}, NS.el("span", { class: "acciones-fila" },
        esCarpeta ? null : NS.el("button", {
          type: "button", class: "btn btn-fantasma btn-chico", text: "Descargar",
          onclick: (e) => descargar(item, e.currentTarget),
        }),
        NS.el("button", {
          type: "button", class: "btn btn-fantasma btn-chico btn-borrar", text: "Eliminar",
          onclick: () => confirmarBorrado(fila, item),
        }))));
    return fila;
  }

  function pintarResumen() {
    const carpetas = estado.items.filter((i) => i.tipo === "dir").length;
    const archivos = estado.items.length - carpetas;
    const peso = estado.items.reduce((total, i) => total + (i.tamano || 0), 0);
    const partes = [];
    if (carpetas) partes.push(`${carpetas} carpeta${carpetas > 1 ? "s" : ""}`);
    if (archivos) partes.push(`${archivos} archivo${archivos > 1 ? "s" : ""}, ${NS.bytes(peso)}`);
    NS.$("#ftp-resumen").textContent = partes.join(", ");
  }

  function pintarTabla() {
    const cuerpo = NS.$("#ftp-lista");
    const filas = [];
    if (estado.ruta !== "/") {
      filas.push(NS.el("tr", {}, NS.el("td", { colspan: 4 },
        NS.el("button", { type: "button", class: "archivo", onclick: () => listar(padre(estado.ruta)) },
          NS.el("span", { class: "ext ext-subir", text: ".." }), NS.el("span", { class: "archivo-nombre", text: "Carpeta anterior" })))));
    }
    filas.push(...estado.items.map(filaArchivo));
    if (!estado.items.length) {
      filas.push(NS.el("tr", {}, NS.el("td", { colspan: 4, class: "vacio", text: "Carpeta vacía. Sube un archivo o arrástralo aquí." })));
    }
    cuerpo.replaceChildren(...filas);
  }

  function tarjeta(item) {
    const esCarpeta = item.tipo === "dir";
    const vista = NS.el("span", { class: "tarjeta-vista" },
      insignia(item));
    const info = NS.el("span", { class: "tarjeta-info" },
      NS.el("span", { class: "tarjeta-nombre", text: item.nombre, title: item.nombre }),
      NS.el("span", { class: "tarjeta-meta", text: esCarpeta ? "Carpeta" : `${NS.bytes(item.tamano)}${item.modificado ? `, ${item.modificado.split(" ")[0]}` : ""}` }));
    const caja = NS.el("div", { class: "tarjeta" });
    const acciones = NS.el("div", { class: "tarjeta-acciones" },
      esCarpeta ? null : NS.el("button", {
        type: "button", class: "btn btn-fantasma btn-chico", text: "Descargar", onclick: (e) => descargar(item, e.currentTarget),
      }),
      NS.el("button", {
        type: "button", class: "btn btn-fantasma btn-chico btn-borrar", text: "Eliminar",
        onclick: () => {
          const confirmar = NS.el("div", { class: "tarjeta-confirmar" },
            esCarpeta ? "¿Eliminar la carpeta? Debe estar vacía." : "¿Eliminar? No se puede deshacer.",
            NS.el("div", { class: "tarjeta-acciones" },
              NS.el("button", { type: "button", class: "btn btn-peligro btn-chico", text: "Eliminar", onclick: (e) => eliminar(item, e.currentTarget) }),
              NS.el("button", { type: "button", class: "btn btn-fantasma btn-chico", text: "Cancelar", onclick: () => confirmar.replaceWith(acciones) })));
          acciones.replaceWith(confirmar);
        },
      }));
    if (esCarpeta) {
      caja.append(NS.el("button", { type: "button", class: "tarjeta-abrir", onclick: () => listar(unir(estado.ruta, item.nombre)) }, vista, info), acciones);
    } else {
      caja.append(vista, info, acciones);
    }
    return caja;
  }

  function pintarCuadricula() {
    const tarjetas = estado.items.map(tarjeta);
    if (estado.ruta !== "/") {
      tarjetas.unshift(NS.el("div", { class: "tarjeta" }, NS.el("button", { type: "button", class: "tarjeta-abrir", onclick: () => listar(padre(estado.ruta)) },
        NS.el("span", { class: "tarjeta-vista" }, NS.el("span", { class: "ext ext-subir", text: ".." })),
        NS.el("span", { class: "tarjeta-info" }, NS.el("span", { class: "tarjeta-nombre", text: "Carpeta anterior" })))));
    }
    if (!estado.items.length) tarjetas.push(NS.el("p", { class: "vacio", text: "Carpeta vacía. Sube un archivo o arrástralo aquí." }));
    NS.$("#ftp-cuadricula").replaceChildren(...tarjetas);
  }

  function pintarLista() {
    const cuadricula = estado.vista === "cuadricula";
    NS.$(".tabla-archivos").hidden = cuadricula;
    NS.$("#ftp-cuadricula").hidden = !cuadricula;
    pintarResumen();
    if (cuadricula) pintarCuadricula();
    else pintarTabla();
  }

  async function listar(ruta = estado.ruta) {
    const boton = NS.$("#ftp-actualizar");
    NS.cargando(boton, true, "Leyendo…");
    NS.actividad("ftp", true);
    const { ok, data } = await NS.api(`/api/ftp/listar?ruta=${encodeURIComponent(ruta)}`);
    NS.actividad("ftp", false);
    NS.cargando(boton, false);
    NS.tecnico.registrar("ftp", `Listar ${ruta}`, data.registro, ok);
    if (!ok) {
      NS.alerta("ftp-alerta", data.error);
      return;
    }
    NS.alerta("ftp-alerta", "");
    estado.ruta = data.ruta;
    estado.items = data.items;
    estado.cargado = true;
    pintarDestino(data);
    pintarMigas();
    pintarLista();
  }

  function confirmarBorrado(fila, item) {
    const esCarpeta = item.tipo === "dir";
    const original = fila;
    const confirmar = NS.el("tr", { class: "fila-confirmar" }, NS.el("td", { colspan: 4 },
      NS.el("div", { class: "confirmar" },
        NS.el("span", {
          text: esCarpeta
            ? `¿Eliminar la carpeta ${item.nombre}? Debe estar vacía.`
            : `¿Eliminar ${item.nombre}? No se puede deshacer.`,
        }),
        NS.el("span", { class: "acciones-fila" },
          NS.el("button", {
            type: "button", class: "btn btn-peligro btn-chico", text: "Eliminar",
            onclick: (e) => eliminar(item, e.currentTarget),
          }),
          NS.el("button", {
            type: "button", class: "btn btn-fantasma btn-chico", text: "Cancelar",
            onclick: () => confirmar.replaceWith(original),
          })))));
    fila.replaceWith(confirmar);
    confirmar.querySelector(".btn-fantasma").focus();
  }

  async function eliminar(item, boton) {
    NS.cargando(boton, true, "Eliminando…");
    NS.actividad("ftp", true);
    const { ok, data } = await NS.enviarJSON("/api/ftp/eliminar", { ruta: estado.ruta, nombre: item.nombre, tipo: item.tipo });
    NS.actividad("ftp", false);
    NS.tecnico.registrar("ftp", `${item.tipo === "dir" ? "RMD" : "DELE"} ${item.nombre}`, data.registro, ok);
    if (!ok) {
      NS.cargando(boton, false);
      NS.alerta("ftp-alerta", data.error);
      return;
    }
    NS.aviso(data.mensaje);
    listar();
  }

  function nuevaCarpeta() {
    if (estado.vista === "cuadricula") cambiarVista("lista");
    if (NS.$(".fila-nueva")) return NS.$(".fila-nueva input").focus();
    const entrada = NS.el("input", { type: "text", maxlength: 150, "aria-label": "Nombre de la carpeta", placeholder: "Nombre de la carpeta" });
    const fila = NS.el("tr", { class: "fila-nueva" }, NS.el("td", { colspan: 4 },
      NS.el("form", {
        onsubmit: async (e) => {
          e.preventDefault();
          const nombre = entrada.value.trim();
          if (!nombre) return entrada.focus();
          NS.actividad("ftp", true);
          const { ok, data } = await NS.enviarJSON("/api/ftp/carpeta", { ruta: estado.ruta, nombre });
          NS.actividad("ftp", false);
          NS.tecnico.registrar("ftp", `MKD ${nombre}`, data.registro, ok);
          if (!ok) return NS.alerta("ftp-alerta", data.error);
          NS.alerta("ftp-alerta", "");
          NS.aviso(data.mensaje);
          listar();
        },
      }, entrada,
        NS.el("button", { type: "submit", class: "btn btn-primario btn-chico", text: "Crear" }),
        NS.el("button", { type: "button", class: "btn btn-fantasma btn-chico", text: "Cancelar", onclick: () => fila.remove() }))));
    entrada.addEventListener("keydown", (e) => { if (e.key === "Escape") fila.remove(); });
    NS.$("#ftp-lista").prepend(fila);
    entrada.focus();
  }

  // Subida con XMLHttpRequest para poder mostrar el progreso
  function subirUno(archivo) {
    return new Promise((resolve) => {
      const datos = new FormData();
      datos.append("ruta", estado.ruta);
      datos.append("archivo", archivo);
      datos.append("avisar", NS.$("#ftp-avisar").checked ? "1" : "0");
      const xhr = new XMLHttpRequest();
      xhr.open("POST", "/api/ftp/subir");
      xhr.upload.addEventListener("progress", (e) => {
        if (e.lengthComputable) NS.$("#ftp-progreso-barra").style.width = `${(e.loaded / e.total) * 100}%`;
      });
      xhr.addEventListener("load", () => {
        let data;
        try { data = JSON.parse(xhr.responseText); } catch { data = { ok: false, error: `El servidor respondió ${xhr.status} sin JSON.` }; }
        resolve({ ok: xhr.status < 400 && data.ok !== false, status: xhr.status, data });
      });
      xhr.addEventListener("error", () => resolve({ ok: false, status: 0, data: { ok: false, error: "Se perdió la conexión durante la subida." } }));
      xhr.send(datos);
    });
  }

  async function subir(archivos) {
    const limite = (NS.sesion?.limite_mb || 4) * 1024 * 1024;
    const progreso = NS.$("#ftp-progreso");
    let subidos = 0;
    NS.actividad("ftp", true);
    for (const archivo of archivos) {
      if (archivo.size > limite) {
        NS.aviso(`${archivo.name} pesa ${NS.bytes(archivo.size)}; el límite es ${NS.sesion?.limite_mb || 4} MB.`, "error");
        continue;
      }
      progreso.hidden = false;
      NS.$("#ftp-progreso-texto").textContent = `Subiendo ${archivo.name} (${NS.bytes(archivo.size)}) a ${estado.ruta}`;
      NS.$("#ftp-progreso-barra").style.width = "0";
      const { ok, status, data } = await subirUno(archivo);
      NS.tecnico.registrar("ftp", `STOR ${archivo.name}`, data.registro, ok);
      if (data.aviso) {
        NS.tecnico.registrar("ftp", `SMTP: aviso de ${archivo.name}`, data.aviso.registro, data.aviso.ok);
        NS.aviso(data.aviso.ok ? `Aviso enviado: ${data.aviso.mensaje}` : `El archivo subió, pero el aviso falló: ${data.aviso.error}`,
          data.aviso.ok ? "ok" : "error");
      }
      if (ok) subidos += 1;
      else if (status === 401) break;
      else NS.aviso(data.error, "error");
    }
    NS.actividad("ftp", false);
    progreso.hidden = true;
    if (subidos) {
      NS.aviso(subidos === 1 ? "Archivo subido." : `${subidos} archivos subidos.`);
      listar();
    }
  }

  async function descargar(item, boton) {
    NS.cargando(boton, true, "Bajando…");
    NS.actividad("ftp", true);
    try {
      const url = `/api/ftp/descargar?ruta=${encodeURIComponent(estado.ruta)}&nombre=${encodeURIComponent(item.nombre)}`;
      const respuesta = await fetch(url, { credentials: "same-origin" });
      if (!respuesta.ok) {
        const data = await respuesta.json().catch(() => ({ error: "No se pudo descargar el archivo." }));
        NS.tecnico.registrar("ftp", `RETR ${item.nombre}`, data.registro, false);
        NS.alerta("ftp-alerta", data.error);
        return;
      }
      const registro = respuesta.headers.get("X-NetSuite-Registro");
      if (registro) NS.tecnico.registrar("ftp", `RETR ${item.nombre}`, JSON.parse(NS.decodificarBase64(registro)));
      NS.descargarBlob(await respuesta.blob(), item.nombre);
    } catch {
      NS.alerta("ftp-alerta", "Se perdió la conexión durante la descarga.");
    } finally {
      NS.actividad("ftp", false);
      NS.cargando(boton, false);
    }
  }

  function prepararArrastre() {
    const caja = NS.$("#ftp-caja");
    const capa = NS.$("#ftp-soltar");
    let profundidad = 0;
    const conArchivos = (e) => [...(e.dataTransfer?.types || [])].includes("Files");
    caja.addEventListener("dragenter", (e) => {
      if (!conArchivos(e)) return;
      e.preventDefault();
      profundidad += 1;
      capa.hidden = false;
    });
    caja.addEventListener("dragover", (e) => { if (conArchivos(e)) e.preventDefault(); });
    caja.addEventListener("dragleave", () => {
      profundidad = Math.max(0, profundidad - 1);
      if (!profundidad) capa.hidden = true;
    });
    caja.addEventListener("drop", (e) => {
      e.preventDefault();
      profundidad = 0;
      capa.hidden = true;
      if (e.dataTransfer?.files?.length) subir([...e.dataTransfer.files]);
    });
  }

  function cambiarVista(vista) {
    estado.vista = vista;
    NS.$(`input[name='ftp-vista'][value='${vista}']`).checked = true;
    try { localStorage.setItem("netsuite.vistaDrive", vista); } catch { /* sin almacenamiento */ }
    pintarLista();
  }

  NS.modulos.ftp = {
    abrir() {
      NS.$("#ftp-limite").textContent = NS.sesion?.limite_mb ?? 4;
      listar(estado.cargado ? estado.ruta : "/");
    },
    reiniciar() {
      Object.assign(estado, { ruta: "/", items: [], cargado: false });
      NS.$("#ftp-lista").replaceChildren();
    },
  };

  document.addEventListener("DOMContentLoaded", () => {
    const avisar = NS.$("#ftp-avisar");
    try { avisar.checked = localStorage.getItem("netsuite.avisarSubidas") === "1"; } catch { /* sin almacenamiento */ }
    avisar.addEventListener("change", () => {
      try { localStorage.setItem("netsuite.avisarSubidas", avisar.checked ? "1" : "0"); } catch { /* sin almacenamiento */ }
    });
    const entrada = NS.$("#ftp-archivo");
    NS.$("#ftp-subir").addEventListener("click", () => entrada.click());
    entrada.addEventListener("change", () => {
      if (entrada.files.length) subir([...entrada.files]);
      entrada.value = "";
    });
    NS.$("#ftp-actualizar").addEventListener("click", () => listar());
    NS.$("#ftp-nueva").addEventListener("click", nuevaCarpeta);
    NS.$(`input[name='ftp-vista'][value='${estado.vista}']`).checked = true;
    NS.$$("input[name='ftp-vista']").forEach((r) => r.addEventListener("change", () => cambiarVista(r.value)));
    prepararArrastre();
  });
})();
