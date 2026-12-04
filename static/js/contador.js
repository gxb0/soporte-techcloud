// Actualiza cada segundo el tiempo y los montos de las actividades con el contador andando.
// El servidor es quien guarda el tiempo: esto solo lo muestra en vivo.
(function () {
  const total = document.querySelector("[data-total]");
  if (!total) return;

  const actividades = Array.from(document.querySelectorAll("[data-actividad]"));
  if (!actividades.some((el) => el.dataset.corriendo === "1")) return;

  const clpHora = total.dataset.clpHora ? parseFloat(total.dataset.clpHora) : null;
  const ufHora = total.dataset.ufHora ? parseFloat(total.dataset.ufHora) : null;
  const retencion = total.dataset.retencion ? parseFloat(total.dataset.retencion) / 100 : null;
  const fmtClp = new Intl.NumberFormat("es-CL", { style: "currency", currency: "CLP", maximumFractionDigits: 0 });
  const fmtUf = new Intl.NumberFormat("es-CL", { minimumFractionDigits: 4, maximumFractionDigits: 4 });
  const cargada = Date.now();

  const dos = (n) => String(n).padStart(2, "0");
  const duracion = (s) => `${dos(Math.floor(s / 3600))}:${dos(Math.floor((s % 3600) / 60))}:${dos(s % 60)}`;

  function pintar(el, segundos) {
    el.querySelector("[data-tiempo]").textContent = duracion(segundos);
    if (clpHora !== null) el.querySelector("[data-clp]").textContent = fmtClp.format(Math.round((clpHora * segundos) / 3600));
    if (ufHora !== null) el.querySelector("[data-uf]").textContent = fmtUf.format((ufHora * segundos) / 3600) + " UF";
    const boleta = el.querySelector("[data-clp-boleta]");
    if (boleta && clpHora !== null && retencion !== null) {
      // Bruto de la boleta: al descontar la retención queda el total en pesos.
      boleta.textContent = fmtClp.format(Math.round(Math.round((clpHora * segundos) / 3600) / (1 - retencion)));
    }
  }

  function actualizar() {
    const extra = Math.floor((Date.now() - cargada) / 1000);
    let suma = 0;
    for (const el of actividades) {
      const s = parseInt(el.dataset.segundos, 10) + (el.dataset.corriendo === "1" ? extra : 0);
      suma += s;
      pintar(el, s);
    }
    pintar(total, suma);
  }

  setInterval(actualizar, 1000);
})();
