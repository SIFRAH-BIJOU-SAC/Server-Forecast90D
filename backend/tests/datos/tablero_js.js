// Corre el <script> del HTML descargable (el que empieza con `const D = `) en node, con un DOM mínimo, y guarda lo que el
// tablero muestra por línea × día: pronóstico (sumarPronVista ÷ 10) y real (realDia), en unidades y en soles.
// Uso: node tablero_js.js <html> <salida.json>. Línea -1 = cadena (sin filtro).
'use strict';
const fs = require('fs'), vm = require('vm');
const [html, salidaF] = process.argv.slice(2);
const texto = fs.readFileSync(html, 'utf8');
const ini = texto.indexOf('const D = ');
const fin = texto.indexOf('</script>', ini);
const app = texto.slice(texto.lastIndexOf('>', ini) + 1, fin);

class El {
  constructor(id) { this.id = id; this.style = {}; this.dataset = {}; this.options = []; this.innerHTML = ''; this.textContent = '';
    this.value = ''; this.hidden = false; this.className = '';
    this.classList = { add() {}, remove() {}, toggle() {} }; }
  add(o) { this.options.push(o); }
  appendChild() {} closest() { return null; }
}
const els = {};
const document = {
  getElementById: id => els[id] || (els[id] = new El(id)),
  createElement: t => new El(t), querySelectorAll: () => [], head: new El('head'), body: new El('body'),
};
const red = [];
const ctx = {
  document, console, Option: function (t, v) { this.text = t; this.value = v; },
  location: { hash: '' }, getComputedStyle: () => ({ fontFamily: '' }), setTimeout, URL, Blob: function () {},
  echarts: { init: () => ({ setOption() {}, resize() {} }) },
  addEventListener() {}, alert() {},
  fetch: (...a) => { red.push(a); return Promise.reject(new Error('sin red')); },
  XMLHttpRequest: function () { red.push('xhr'); },
};
ctx.window = ctx;
vm.createContext(ctx);
vm.runInContext(app, ctx, { filename: 'tablero.js' });
const out = vm.runInContext(`(() => {
  const A5 = ['T', 'linea', 'familia', 'subfamilia', 'personalidad'], res = { lineas: D.cat.linea, H, NR, pron: {}, real: {} };
  for (let c = -1; c < D.cat.linea.length; c++) {
    A5.forEach(a => sel[a] = -1); sel.linea = c;
    const idx = filas(null);
    for (const mon of ['u', 's']) {
      moneda = mon;
      const p = new Float64Array(H), r = new Float64Array(NR);
      sumarPronVista(p, idx, sel);
      for (let h = 0; h < H; h++) p[h] /= 10;
      for (const i of idx) for (let k = 0; k < NR; k++) r[k] += realDia(i, k);
      res.pron[c + '|' + mon] = Array.from(p); res.real[c + '|' + mon] = Array.from(r);
    }
  }
  moneda = 'u';
  res.titulo = document.getElementById('titulo').innerHTML;
  return res;
})()`, ctx);
out.red = red.length;
fs.writeFileSync(salidaF, JSON.stringify(out));
