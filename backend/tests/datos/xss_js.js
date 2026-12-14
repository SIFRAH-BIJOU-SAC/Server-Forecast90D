// Corre el JS del HTML descargable con un DOM mínimo, recorre las vistas (filtros, desglose por cada dimensión, Tiendas,
// detalle por tienda, resumen semanal, proyectadas, cierres) y lista los innerHTML que traen HTML activo de los datos.
// Uso: node xss_js.js <html> <marca> → imprime {"activos": [[id, trozo], ...], "vistas": n, "errores": [...]}
// <marca> = texto que solo aparece si un dato entró sin escapar (p. ej. «<img src=x»).
'use strict';
const fs = require('fs'), vm = require('vm');
const [html, marca] = process.argv.slice(2);
const texto = fs.readFileSync(html, 'utf8');
const ini = texto.indexOf('const D = ');
const app = texto.slice(texto.lastIndexOf('>', ini) + 1, texto.indexOf('</script>', ini));
const todos = [];
class El {
  constructor(id) { this.id = id; this.style = {}; this.dataset = {}; this.options = []; this._h = ''; this.textContent = '';
    this.value = ''; this.hidden = false; this.className = ''; this.children = [];
    this.classList = { add() {}, remove() {}, toggle() {}, contains() { return false; } }; todos.push(this); }
  get innerHTML() { return this._h; }
  set innerHTML(v) { this._h = String(v); if (this._h.includes(marca)) activos.push([this.id, this._h.slice(Math.max(0, this._h.indexOf(marca) - 60), this._h.indexOf(marca) + 60)]); }
  insertAdjacentHTML(_, v) { this.innerHTML = this._h + v; }
  add(o) { this.options.push(o); } appendChild(c) { this.children.push(c); return c; } closest() { return null; }
  querySelectorAll() { return []; } querySelector() { return null; } setAttribute() {} removeAttribute() {}
  addEventListener() {} focus() {} scrollIntoView() {}
}
const activos = [], errores = [];
const els = {};
const document = {
  getElementById: id => els[id] || (els[id] = new El(id)), createElement: t => new El(t), querySelectorAll: () => [],
  querySelector: () => null, head: new El('head'), body: new El('body'), addEventListener() {},
};
const ctx = {
  document, console, Option: function (t, v) { this.text = t; this.value = v; }, location: { hash: '' },
  getComputedStyle: () => ({ fontFamily: '' }), setTimeout, clearTimeout, URL, Blob: function () {},
  echarts: { init: () => ({ setOption() {}, resize() {} }) }, addEventListener() {}, alert() {},
  fetch: () => Promise.reject(new Error('sin red')), localStorage: { getItem() { return null; }, setItem() {} },
};
ctx.window = ctx;
vm.createContext(ctx);
vm.runInContext(app, ctx, { filename: 'tablero.js' });
const out = vm.runInContext(`(() => {
  const errores = [], A5 = ['T', 'linea', 'familia', 'subfamilia', 'personalidad'];
  const probar = (n, f) => { try { f(); } catch (e) { errores.push(n + ': ' + e.message); } };
  let vistas = 0;
  for (const a of A5) for (let k = 0; k < D.cat[a].length; k++) {
    A5.forEach(x => sel[x] = -1); sel[a] = k;
    for (const d of A5) { dimDes = d; verTodo = true; probar('render ' + a + ' ' + d, () => { armarFiltros(); render(); }); vistas++; }
  }
  A5.forEach(x => sel[x] = -1);
  for (const f of ['renderTiendas', 'renderSemana', 'renderResumen', 'renderPresupuestoNavegador', 'renderCierresTienda'])
    if (typeof globalThis[f] === 'function' || typeof eval(f) === 'function') probar(f, () => { eval(f)(); vistas++; });
  if (typeof PT === 'object') for (let t = -1; t < D.cat.T.length; t++) probar('pt ' + t, () => { PT.t = t; ptRender(); vistas++; });
  return { vistas, errores };
})()`, ctx);
process.stdout.write(JSON.stringify({ activos, vistas: out.vistas, errores: out.errores }));
