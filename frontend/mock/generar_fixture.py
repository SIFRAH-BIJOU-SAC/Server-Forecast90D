"""Genera mock/fixture.json (datos de ejemplo del servidor simulado de desarrollo).

Lee el HTML vigente del tablero (solo lectura) y agrega a tienda x linea unas pocas tiendas.
Uso: python mock/generar_fixture.py <ruta del HTML> mock/fixture.json
"""
import json
import sys

TIENDAS = ['002', '004', '009', '011', '066', '116']   # pocas tiendas, cifras reales


def cargar(ruta):
    with open(ruta, encoding='utf-8') as f:
        for linea in f:
            if linea.startswith('const D = '):
                return json.loads(linea.strip()[len('const D = '):].rstrip(';'))
    raise SystemExit('No se encontro el objeto de datos')


def main(ruta, salida):
    D = cargar(ruta)
    H, NR, NWR = len(D['fp']), len(D['dr']), D['nwr']
    codT = {t.split(' · ')[0]: k for k, t in enumerate(D['cat']['T'])}
    sel = {codT[c]: c for c in TIENDAS}
    fam_ocultas = set(D['fam_ocultas'])
    agg = {}
    for i in range(D['nb']):
        c = D['codes'][i*5:i*5+5]
        if c[0] not in sel or c[2] in fam_ocultas:
            continue
        k = (sel[c[0]], D['cat']['linea'][c[1]])
        a = agg.setdefault(k, {'p': [0.0]*H, 'ps': [0.0]*H, 'r': [0.0]*NR, 'rs': [0.0]*NR,
                               'rw': [0.0]*NWR, 'rws': [0.0]*NWR})
        ppu = D['ppu'][i]
        for h in range(H):
            v = D['p'][i*H+h] / 10                      # el HTML guarda el pronostico x10
            a['p'][h] += v
            a['ps'][h] += v * ppu
        for j in range(NR):
            a['r'][j] += D['r'][i*NR+j]
            a['rs'][j] += D['rs'][i*NR+j]
        for j in range(NWR):
            a['rw'][j] += D['rw'][i*NWR+j]
            a['rws'][j] += D['rws'][i*NWR+j]
    series = [{'t': t, 'l': l, **{n: [round(x, 1) for x in v] for n, v in a.items()}}
              for (t, l), a in agg.items()]
    nom = lambda c: D['cat']['T'][codT[c]].split(' · ', 1)[1]
    of = {str(t['tienda']).zfill(3): t for t in D['tiendas']}
    no_entran = [{'codigo': c, 'nombre': nom(c), 'motivo': (of.get(c) or {}).get('motivo', '')}
                 for c in ['001', '005', '021'] if c in codT]
    out = {
        'corte': D['corte'], 'fp': D['fp'], 'fpw': D['fpw'], 'dr': D['dr'], 'wk': D['wk'], 'nwr': NWR,
        'ev': D['ev'], 'meses': [m['k'] for m in D['meses']],
        'lineas': D['cat']['linea'],
        'tiendas': [{'codigo': c, 'nombre': nom(c)} for c in TIENDAS],
        'no_entran': no_entran,
        'primera_venta': {c: (of.get(c) or {}).get('primera_venta') for c in TIENDAS},
        'series': series,
        'proy': [{k: v for k, v in p.items() if k != 'modelo'}
                 for p in D['proy'] if p.get('fuente') == 'proyectada'][:3],
        'cierres': D['cierres_tienda'],
    }
    with open(salida, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, separators=(',', ':'))
    print('series', len(series), 'proy', len(out['proy']), 'cierres', len(out['cierres']))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
