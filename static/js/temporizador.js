// Temporizador en vivo de las mesas ocupadas.
// El servidor envía los segundos transcurridos (data-segundos) y aquí se
// siguen contando en el navegador, así no importa si el reloj de la PC está mal.
(function () {
  const cargado = Date.now();
  const bs = n => 'Bs ' + n.toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const dos = n => String(n).padStart(2, '0');

  function actualizar() {
    const extra = Math.floor((Date.now() - cargado) / 1000);
    document.querySelectorAll('[data-segundos]').forEach(el => {
      const seg = Number(el.dataset.segundos) + extra;
      const tarifa = Number(el.dataset.tarifa || 0);
      const consumo = Number(el.dataset.consumo || 0);
      // Igual que la función cerrar_sesion() de PostgreSQL: minutos redondeados hacia arriba
      const minutos = Math.max(1, Math.ceil(seg / 60));
      const montoTiempo = Math.round(minutos / 60 * tarifa * 100) / 100;

      const crono = el.querySelector('.crono');
      if (crono) crono.textContent = `${dos(Math.floor(seg / 3600))}:${dos(Math.floor(seg % 3600 / 60))}:${dos(seg % 60)}`;
      const monto = el.querySelector('.monto');
      if (monto) monto.textContent = bs(montoTiempo + consumo);
      if (el.classList.contains('tiempo-monto')) el.textContent = bs(montoTiempo);
      if (el.id === 'total-vivo') el.textContent = bs(montoTiempo + consumo);
    });
    const reloj = document.getElementById('reloj');
    if (reloj) reloj.textContent = new Date().toLocaleTimeString('es-BO', {hour: '2-digit', minute: '2-digit'});
  }

  actualizar();
  setInterval(actualizar, 1000);
})();
