// Paridad: ejecuta el JS REAL del HTML del tablero (el <script> que empieza con `const D = `) en node, con un DOM mínimo,
// y guarda lo que calcula para cada caso. Uso: node paridad_js.js <html> <casos.json> <salida.json>
// Las funciones del tablero se llaman tal cual; solo se envuelven grafico/desglosePron para leer sus entradas.
'use strict';
const fs = require('fs'), vm = require('vm');
const [html, casosF, salidaF] = process.argv.slice(2);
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
const capt = {};
const ctx = {
  document, console, Option: function (t, v) { this.text = t; this.value = v; },
  location: { hash: '' }, getComputedStyle: () => ({ fontFamily: '' }), setTimeout, URL, Blob: function () {},
  echarts: { init: () => ({ setOption: o => { capt.chart = o; }, resize() {} }) },
  addEventListener() {}, alert() {},
};
ctx.window = ctx;
vm.createContext(ctx);
vm.runInContext(app, ctx, { filename: 'tablero.js' });

// envoltorios (las declaraciones de función del script son propiedades del objeto global)
vm.runInContext(`
  const __g = grafico; grafico = function (r, p, rw, UNI) { __cap.r = Array.from(r); __cap.p = Array.from(p); __cap.rw = Array.from(rw);
                                                          return __g(r, p, rw, UNI); };
  const __dp = desglosePron; desglosePron = function (g, idx, ai, dias) { __dp(g, idx, ai, dias);
                                                          __cap.g = [...g.entries()].map(([k, o]) => [k, o.es, o.aa]); };
`, Object.assign(ctx, { __cap: capt }));

const num = s => { const t = String(s).replace(/<[^>]*>/g, '').replace(/[^\d-]/g, ''); return t === '' ? null : +t; };
function celdas(htmlTabla, clase) {           // valores de <td class="clase"> por fila (sin la fila Total)
  const cuerpo = htmlTabla.split('</tbody>')[0];
  return [...cuerpo.matchAll(new RegExp(`<td class="${clase}">(.*?)</td>`, 'g'))].map(m => num(m[1]));
}
const casos = JSON.parse(fs.readFileSync(casosF, 'utf8'));
const out = { pronostico: [], detalle: [], tiendas: [], resumen: [] };
const run = s => vm.runInContext(s, ctx);
const A = ['T', 'linea', 'familia', 'subfamilia', 'personalidad'];

for (const c of casos.pronostico) {
  run(`A.forEach(a => sel[a] = -1); sel.mes = ${JSON.stringify(c.mes)}; moneda = ${JSON.stringify(c.moneda)}; verTodo = true;`);
  for (const a of A) if (c.F[a] !== undefined) run(`sel['${a}'] = ${c.F[a]};`);
  const o = { id: c.id, desglose: {} };
  for (const dim of c.dims) {
    run(`dimDes = '${dim}'; vista = 'semana';`);
    run('render()');
    o.desglose[dim] = { g: capt.g, orden: [...ctx.document.getElementById('desglose').innerHTML.matchAll(/data-k="(\d+)"/g)].map(m => +m[1]) };
  }
  o.r = capt.r; o.p = capt.p; o.rw = capt.rw;
  o.res = run(`Object.fromEntries(D.meses.map(({k}) => { const s = resumenMes(k, Float64Array.from(__cap.r), Float64Array.from(__cap.p));
                 return [k, { real: s.real, pron: s.pron, pronMes: s.pronMes, total: s.total, aa: s.aa, var: s.var, wape: s.wape,
                 wapeSem: s.wapeSem, avance: s.avance, diasReal: s.diasReal, mx: s.mx, mxd: s.mxd ? s.mxd.key : null }]; }))`);
  o.chart_semana = capt.chart.series.map(s => s.data);
  const tab = ctx.document.getElementById('tabla').innerHTML;
  o.tabla_semana = { real: celdas(tab, 'real'), pron: celdas(tab, 'pron'), stk: celdas(tab, 'stk') };
  run(`vista = 'dia'; render();`);
  o.chart_dia = capt.chart.series.map(s => s.data);
  const tab2 = ctx.document.getElementById('tabla').innerHTML;
  o.tabla_dia = { real: celdas(tab2, 'real'), pron: celdas(tab2, 'pron') };
  run(`vista = 'acum'; render();`);
  o.chart_acum = capt.chart.series.map(s => s.data);
  o.stock = run('STOCK_VISTA');
  o.una_tienda = run('vistaUnaTienda()');
  out.pronostico.push(o);
}
const arbol = x => ({ k: x.k, s: x.s, hijos: x.hijos.map(arbol) });
for (const c of casos.detalle) {
  run(`sel.mes = ${JSON.stringify(c.mes)}; moneda = ${JSON.stringify(c.moneda)}; PT.t = ${c.t};`);
  const R = run('ptCalcular()');
  out.detalle.push({ id: c.id, hayReal: R.hayReal, raiz: arbol(R.raiz) });
}
for (const c of casos.tiendas) {
  run(`sel.mes = ${JSON.stringify(c.mes)}; moneda = ${JSON.stringify(c.moneda)}; renderTiendas();`);
  const T = run(`TIENDAS.map(t => ({ cod: t.cod, entra: t.entra, prim: t.primF, ult: t.ultF, u30: t.u30, s30: t.s30, pron: t.pron[sel.mes],
                   ppuMedio: t.ppuMedio, nueva: t.nueva, motivo: t.motivo || null, detalle: t.detalle || null, desdeInicio: t.desdeInicio,
                   proy: PROY_COD.has(normCod(t.cod)) }))`);
  const kp = [...ctx.document.getElementById('resumenT').innerHTML.matchAll(/class="v[^"]*"[^>]*>([^<]*)</g)].map(m => num(m[1]));
  out.tiendas.push({ id: c.id, T, kpis: kp });
}
for (const c of casos.resumen) {
  run(`sel.mes = ${JSON.stringify(c.mes)}; moneda = ${JSON.stringify(c.moneda)}; semVista = ${JSON.stringify(c.vista)};`);
  const S = run(`(() => { const S = semCalcular(); return { filas: S.filas.map(f => ({ k: f.nom.join('|'), v: Array.from(f.v), tot: f.tot })),
                   total: Array.from(S.total) }; })()`);
  run('renderResumen()');
  const kp = [...ctx.document.getElementById('resumenP').innerHTML.matchAll(/class="v[^"]*"[^>]*>([^<]*)</g)].map(m => num(m[1]));
  out.resumen.push({ id: c.id, ...S, kpis: kp });
}
fs.writeFileSync(salidaF, JSON.stringify(out));
