// Tema claro/oscuro. Se carga sin "defer" para aplicar el tema antes del primer pintado.
(function () {
  const raiz = document.documentElement;

  const aplicar = (tema) => {
    raiz.dataset.tema = tema;
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.content = tema === "claro" ? "#f4f6fb" : "#030816";
    const boton = document.getElementById("cambiar-tema");
    if (boton) boton.setAttribute("aria-checked", String(tema === "claro"));
  };

  // Sin acceso a localStorage, el tema funciona igual pero no se recuerda.
  let guardado = null;
  try { guardado = localStorage.getItem("tema"); } catch {}
  // El tema claro (estilo TimeBill) es el predeterminado.
  aplicar(guardado === "oscuro" ? "oscuro" : "claro");

  document.addEventListener("DOMContentLoaded", () => {
    const boton = document.getElementById("cambiar-tema");
    if (!boton) return;
    boton.hidden = false;
    aplicar(raiz.dataset.tema);
    boton.addEventListener("click", () => {
      const tema = raiz.dataset.tema === "claro" ? "oscuro" : "claro";
      aplicar(tema);
      try { localStorage.setItem("tema", tema); } catch {}
    });
  });
})();
