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
