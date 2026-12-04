'use strict';
function watermarkSeason(date) {
  if (date.getFullYear() === 2026 && date.getMonth() === 11) return 1;
  if (date.getFullYear() === 2027 && date.getMonth() === 0 && date.getDate() <= 15) return 2;
  return 0;
}
function updateSeasonalWatermark() {
  const logo = document.getElementById('seasonalLogo');
  const greeting = document.getElementById('seasonalGreeting');
  if (!logo || !greeting) return;
  const season = watermarkSeason(new Date());
  const src = season === 1 ? 'centrotv_navidad.png' : 'centrotv_logo.png';
  if (logo.getAttribute('src') !== src) logo.setAttribute('src', src);
  greeting.hidden = season !== 2;
}
if (typeof document !== 'undefined') {
  updateSeasonalWatermark();
  setInterval(updateSeasonalWatermark, 30000);
  document.addEventListener('visibilitychange', updateSeasonalWatermark);
}
if (typeof module !== 'undefined') module.exports = {watermarkSeason};
