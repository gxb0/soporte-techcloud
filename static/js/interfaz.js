// Detalles de interfaz: copiar al portapapeles y estado "enviando" en formularios.
(function () {
  const anuncio = document.getElementById("anuncio");
  const anunciar = (texto) => { if (anuncio) anuncio.textContent = texto; };

  // <button type="button" data-copiar="texto">: copia el texto y confirma.
  document.addEventListener("click", async (evento) => {
    const boton = evento.target.closest("[data-copiar]");
    if (!boton) return;
    const original = boton.textContent;
    try {
      await navigator.clipboard.writeText(boton.dataset.copiar);
      boton.textContent = "Copiado ✓";
      anunciar("Copiado al portapapeles.");
    } catch {
      boton.textContent = "No se pudo copiar";
      anunciar("No se pudo copiar. Selecciona el texto y cópialo a mano.");
    }
    setTimeout(() => { boton.textContent = original; }, 2000);
  });

  // <input data-buscar="selector">: oculta los elementos que no contienen el texto.
  document.addEventListener("input", (evento) => {
    const campo = evento.target.closest("[data-buscar]");
    if (!campo) return;
    const texto = campo.value.trim().toLocaleLowerCase("es");
    for (const el of document.querySelectorAll(campo.dataset.buscar)) {
      el.hidden = !el.textContent.toLocaleLowerCase("es").includes(texto);
    }
  });

  // Un enlace a un <details> plegado (p. ej. "Nueva actividad") también lo abre.
  document.addEventListener("click", (evento) => {
    const enlace = evento.target.closest('a[href^="#"]');
    const destino = enlace && document.getElementById(enlace.hash.slice(1));
    if (destino && destino.tagName === "DETAILS") destino.open = true;
  });

  // <form data-enviando="Subiendo…">: evita el doble envío y muestra el progreso.
  document.addEventListener("submit", (evento) => {
    const form = evento.target;
    if (!form.dataset.enviando || evento.defaultPrevented) return;
    const boton = evento.submitter || form.querySelector("button:not([type=button])");
    if (!boton) return;
    // Se desactiva después de enviar, para no excluir el botón de los datos.
    setTimeout(() => {
      boton.disabled = true;
      boton.textContent = form.dataset.enviando;
      anunciar(form.dataset.enviando);
    }, 0);
  });
})();
