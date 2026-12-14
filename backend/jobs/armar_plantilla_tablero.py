"""Arma dashboard/backend/app/datos/plantilla_tablero.html desde el tablero del 10-12 (CP-12, MD5 10D0B521).
- La línea `const D = {...};` → `const D = __DATOS_TABLERO__;`; el <title> → `__TITULO__`.
- Parche JS: fin del modelo de línea / nodo por serie (solo suma bottom desde una fecha, D.niv.solo_bottom_desde),
  igual que Almacen.FIN_S del dashboard.
- Parche JS: año anterior con las tiendas fuera del pronóstico (D.aa, D.tiendas_fuera), como Almacen.en_aa del dashboard.
Uso: python -I -X utf8 armar_plantilla.py <html_origen> <salida>
"""
import hashlib
import sys
from pathlib import Path

origen, salida = Path(sys.argv[1]), Path(sys.argv[2])
assert hashlib.md5(origen.read_bytes()).hexdigest() == '10d0b52135496d2771f70cfa4064402a'
lineas = origen.read_text(encoding='utf-8').split('\n')

n = [i for i, l in enumerate(lineas) if l.startswith('const D = {')]
assert len(n) == 1
lineas[n[0]] = 'const D = __DATOS_TABLERO__;'
t = [i for i, l in enumerate(lineas) if l.startswith('<title>')]
assert len(t) == 1
lineas[t[0]] = '<title>__TITULO__</title>'
texto = '\n'.join(lineas)


def una(viejo, nuevo):
    global texto
    assert texto.count(viejo) == 1, viejo
    texto = texto.replace(viejo, nuevo)


BLOQUE = """  NIV_UN[i] = NIV_NODO.get(claveNodo([1, 2, 3, 4].map(a => D.codes[i*5+a]))) ?? -1;
}
// Solo suma bottom desde una fecha (D.niv.solo_bottom_desde: nombre de línea → primer día): desde ese día, la línea y sus
// familias muestran la suma de las series por tienda (en unidades y en soles, con el precio de cada serie); los modelos de
// esa línea quedan en 0. NIV_FIN_S[i] = último día en que el modelo de línea / nodo reemplaza a la serie i.
const NIV_FIN_S = new Int32Array(NB).fill(NIV_FIN);
Object.entries(NIV.solo_bottom_desde || {}).forEach(([nomL, desde]) => {
  const c = D.cat.linea.indexOf(nomL);
  if (c < 0) return;
  const f = Math.min(NIV_FIN, D.fp.filter(x => x < desde).length - 1);
  for (let i = 0; i < NB; i++) if (D.codes[i*5+1] === c) NIV_FIN_S[i] = f;
  NIV.lineas.forEach(u => { if (u.c === c) for (let h = f + 1; h < H; h++) u.v[h] = 0; });
  NIV.nodos.forEach(u => { if (u.c[0] === c) for (let h = f + 1; h < H; h++) u.v[h] = 0; });
});"""
una("""  NIV_UN[i] = NIV_NODO.get(claveNodo([1, 2, 3, 4].map(a => D.codes[i*5+a]))) ?? -1;
}""", BLOQUE)
una("const h0 = cubierta(i, nivel) ? NIV_FIN + 1 : 0;", "const h0 = cubierta(i, nivel) ? NIV_FIN_S[i] + 1 : 0;")
una("else if (x.ip >= 0 && (!cub || x.ip > NIV_FIN)) total", "else if (x.ip >= 0 && (!cub || x.ip > NIV_FIN_S[i])) total")
una("if (conPr || dias[d].ip > NIV_FIN) x.pr[d] += pr[d];", "if (conPr || dias[d].ip > NIV_FIN_S[i]) x.pr[d] += pr[d];")
una("pr = x.ip >= 0 && (NIV_UN[i] < 0 || x.ip > NIV_FIN) ? D.p", "pr = x.ip >= 0 && (NIV_UN[i] < 0 || x.ip > NIV_FIN_S[i]) ? D.p")
# tienda proyectada sin tienda espejo (las versiones del dashboard pueden traer espejo vacío): «–» en vez de fallar
una("`<b>${t.espejo === 'propia' ? 'Su propia venta' : ptEsc(", "`<b>${t.espejo === 'propia' ? 'Su propia venta' : !t.espejo ? '–' : ptEsc(")
assert 'cdnjs' in texto
# 12-12: datos del D escapados al entrar a innerHTML (esc), Excel con la librería incrustada (tablero_html.XLSX, sin
# cdnjs) y un texto visible sin términos internos
una("const fmt = v => (v===null",
    "const esc = s => String(s ?? '').replace(/[&<>\"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '\"': '&quot;', \"'\": '&#39;'}[c]));   // datos del D dentro de HTML\n"
    "const fmt = v => (v===null")
una('style="background:${bg};color:${fg}">${txt}</span>`;', 'style="background:${bg};color:${fg}">${esc(txt)}</span>`;')
una('${NOMB[a]}: ${nombre(a, sel[a])} ✕</span>', '${NOMB[a]}: ${esc(nombre(a, sel[a]))} ✕</span>')
una('${eventos.map(e => `<span class="evtag">${e}</span>`)', '${eventos.map(e => `<span class="evtag">${esc(e)}</span>`)')
assert texto.count('${evt ? `<span class="evtag">${evt}</span>` : \'\'}') == 2
texto = texto.replace('${evt ? `<span class="evtag">${evt}</span>` : \'\'}', '${evt ? `<span class="evtag">${esc(evt)}</span>` : \'\'}')
una('title="${nombre(dimDes, f.k)}">${nombre(dimDes, f.k)}</td>', 'title="${esc(nombre(dimDes, f.k))}">${esc(nombre(dimDes, f.k))}</td>')
una('map(([m, n]) => `${n} ${m.toLowerCase()}`)', 'map(([m, n]) => `${n} ${esc(m.toLowerCase())}`)')
una('html += `<tr><td><span class="cod">${t.cod}</span><b>${t.nombre}</b>${marcaCierreTda(t.cod)}</td>`',
    'html += `<tr><td><span class="cod">${esc(t.cod)}</span><b>${esc(t.nombre)}</b>${marcaCierreTda(t.cod)}</td>`')
una('h2 += `<tr><td><span class="cod">${t.cod}</span><b>${t.nombre}</b></td><td class="motivo">${tag(t.motivo, colorMotivo(t.motivo))}<span style="display:block;margin-top:4px">${t.detalle}</span></td>`',
    'h2 += `<tr><td><span class="cod">${esc(t.cod)}</span><b>${esc(t.nombre)}</b></td><td class="motivo">${tag(t.motivo, colorMotivo(t.motivo))}<span style="display:block;margin-top:4px">${esc(t.detalle)}</span></td>`')
una("El cuaderno no trajo tiendas proyectadas (falta presupuesto_tiendas.csv).", "No hay tiendas proyectadas en este corte.")
una("const XLSX_URL = 'https://cdnjs.cloudflare.com/ajax/libs/xlsx/0.18.5/xlsx.full.min.js';\n", "")
una("""  if (window.XLSX) return Promise.resolve(window.XLSX);
  return new Promise((ok, mal) => {
    const s = document.createElement('script');
    s.src = XLSX_URL;
    s.onload = () => window.XLSX ? ok(window.XLSX) : mal(new Error('sin XLSX'));
    s.onerror = () => mal(new Error('no cargó'));
    document.head.appendChild(s);
  });
""", """  return window.XLSX ? Promise.resolve(window.XLSX) : Promise.reject(new Error('sin XLSX'));
""")
una("alert('No se pudo preparar el Excel: se necesita conexión a internet la primera vez que se descarga.')",
    "alert('No se pudo preparar el Excel.')")
assert 'cdnjs' not in texto
# 12-12 (2): el archivo no trae series de las tiendas fuera del pronóstico (tablero_html._sin_tiendas_ocultas). Su venta
# va sumada por producto, sin tienda (D.aa), y entra solo al año anterior y solo sin tienda elegida, como Almacen.en_aa
# del dashboard (decisión #99 (2)); su fila de la vista Tiendas llega ya calculada (D.tiendas_fuera).
RS = "const realSemana = (i, k) => moneda !== 's' ? D.rw[i*NWR+k] : REAL_SOLES ? D.rws[i*NWR+k] : D.rw[i*NWR+k] * D.ppu[i];\n"
una(RS, RS + """// Año anterior (como el dashboard): las tiendas fuera del pronóstico entran solo al año anterior y solo sin tienda elegida,
// con su venta sumada por producto, sin tienda (D.aa: línea, familia, subfamilia y personalidad de cada fila)
const AA = D.aa || { n: 0, codes: [], r: [], rs: [], rw: [], rws: [], orden: {} };
const aaDia = (j, k) => moneda === 's' ? AA.rs[j*NR+k] : AA.r[j*NR+k];
const aaSemana = (j, k) => moneda === 's' ? AA.rws[j*NWR+k] : AA.rw[j*NWR+k];
function filasAA() {
  const out = [];
  if (sel.T >= 0) return out;
  for (let j = 0; j < AA.n; j++) {
    let ok = true;
    for (let a = 1; a < 5; a++) { const s = sel[A[a]]; if (s >= 0 && AA.codes[j*4+a-1] !== s) { ok = false; break; } }
    if (ok) out.push(j);
  }
  return out;
}
function realAA(r, rw) {                                             // real de la vista + el de las tiendas fuera del pronóstico
  const ra = Float64Array.from(r), rwa = Float64Array.from(rw || []);
  for (const j of filasAA()) {
    for (let k = 0; k < NR; k++) ra[k] += aaDia(j, k);
    if (rw) for (let k = 0; k < NWR; k++) rwa[k] += aaSemana(j, k);
  }
  return { ra, rwa };
}
""")
una("function resumenMes(k, r, p) {", "function resumenMes(k, r, p, ra = r) {")
una(", a = x.ia >= 0 ? r[x.ia] : null;", ", a = x.ia >= 0 ? ra[x.ia] : null;")
SP = "  sumarPronVista(p, idx, sel);                                      // niveles: el modelo de la vista (celda 7n)\n"
una(SP, SP + "  const { ra, rwa } = realAA(r, rw);                                // año anterior: con las tiendas fuera del pronóstico\n")
una("resumenMes(k, r, p)]))", "resumenMes(k, r, p, ra)]))")
una("grafico(r, p, rw, UNI);", "grafico(r, p, rw, UNI, ra, rwa);")
una("function grafico(r, p, rw, UNI) {", "function grafico(r, p, rw, UNI, ra = r, rwa = rw) {")
una("Math.round(rw[j-52])", "Math.round(rwa[j-52])")
una("sa.push(ka in iDR ? Math.round(r[iDR[ka]]) : null);", "sa.push(ka in iDR ? Math.round(ra[iDR[ka]]) : null);")
una("a = x.ia >= 0 && !x.cerr ? r[x.ia] : 0;", "a = x.ia >= 0 && !x.cerr ? ra[x.ia] : 0;")
DP = "  desglosePron(g, idx, ai, dias);\n"
una(DP, DP + """  if (ai > 0) {                                                       // año anterior de las tiendas fuera del pronóstico (no van por tienda)
    const filtrable = new Set();                                      // un grupo solo de ellas se lista si se puede filtrar
    for (let i = 0; i < NB; i++) if (!OCULTAS.has(D.codes[i*5]) && !FAM_OCULTAS.has(D.codes[i*5+2])) filtrable.add(D.codes[i*5+ai]);
    for (const j of filasAA()) {
      const k = AA.codes[j*4+ai-1];
      if (!g.has(k) && !filtrable.has(k)) continue;
      let aa = 0;
      for (const x of dias) if (x.ia >= 0) aa += aaDia(j, x.ia);
      const o = g.get(k) || { es: 0, aa: 0 };
      o.aa += aa; g.set(k, o);
    }
  }
""")
PS = "  if (PT.t < 0) ptSumarUnidades(raiz, nodos, nuevo, dias);"
una(PS, PS + """
  if (PT.t < 0) for (const j of ((AA.orden[moneda] || {})[sel.mes] || [])) {   // año anterior de las tiendas fuera del pronóstico
    let algo = false;
    for (let d = 0; d < nd; d++) { aa[d] = dias[d].ia >= 0 ? aaDia(j, dias[d].ia) : 0; if (aa[d]) algo = true; }
    if (!algo) continue;
    const cad = [raiz];
    let k = '';
    for (let a = 0; a < 4; a++) {
      const c = AA.codes[j*4+a];
      k += '|' + c;
      let x = nodos.get(k);
      if (!x) { x = nuevo(k, a, c); nodos.set(k, x); cad[a].hijos.push(x); }
      cad.push(x);
    }
    cad.forEach(x => { for (let d = 0; d < nd; d++) x.aa[d] += aa[d]; });
  }""")
OF = "  const oficial = Object.fromEntries((D.tiendas || []).map(t => [String(t.tienda), t]));"
una(OF, """  (D.tiendas_fuera || []).forEach(f => {                             // tiendas fuera del pronóstico: su fila ya calculada
    const o = out[f.k];
    Object.assign(o, { series: f.series, prim: f.prim ?? Infinity, ult: f.ult ?? -1, u30: f.u30, s30: f.s30 });
  });
""" + OF)
una("    return { idx, r, p };", "    return { idx, r, p, ra: realAA(r).ra };")
una("a = resumenMes(k, U.r, U.p), b = resumenMes(k, S.r, S.p);", "a = resumenMes(k, U.r, U.p, U.ra), b = resumenMes(k, S.r, S.p, S.ra);")
salida.write_text(texto, encoding='utf-8', newline='\n')
print(salida, len(texto.encode()), hashlib.md5(texto.encode()).hexdigest().upper()[:8])
