// Compara el árbol sintáctico de dos JS (sin posiciones ni comentarios) con el parser de rolldown (oxc) del frontend.
// Uso: node comparar_ast.js <frontend> <original.js> <minificado.js> → imprime {"igual": bool, "comentarios": n}
// (n = comentarios que quedan en el minificado). Sale con 2 si rolldown no está instalado.
'use strict';
const fs = require('fs');
const [front, a, b] = process.argv.slice(2);
let parseSync;
try {
  ({ parseSync } = require(require.resolve('rolldown/utils', { paths: [front] })));
} catch (e) {
  process.stdout.write(JSON.stringify({ sin_parser: String(e.message).slice(0, 200) }));
  process.exit(2);
}
const limpio = (k, v) => (k === 'start' || k === 'end' || k === 'range' || k === 'loc' || k === 'comments' ? undefined : v);
const arbol = f => {
  const r = parseSync(f, fs.readFileSync(f, 'utf8'), { lang: 'js', sourceType: 'script' });
  if (r.errors && r.errors.length) throw new Error(f + ': ' + r.errors[0].message);
  return r;
};
const A = arbol(a), B = arbol(b);
const ja = JSON.stringify(A.program, limpio), jb = JSON.stringify(B.program, limpio);
process.stdout.write(JSON.stringify({ igual: ja === jb, comentarios: (B.comments || []).length, largo: [ja.length, jb.length] }));
