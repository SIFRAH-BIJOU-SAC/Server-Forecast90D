"""Tarea diaria (08:30): trae la venta real diaria, TK-FACTURA aparte (u y S/) y el stock del DWH, recalcula el real de las tiendas
proyectadas y publica una versión nueva SIN tocar el pronóstico (p, codes, ppu, niv: idénticos bit a bit).

Definiciones del cuaderno tablero/new/actualizar_tablero_niveles.ipynb: venta = celda 3 (SQL_VENTA) y 4 (D.r, D.rw);
soles = Vta_Igv_Prod (celda 4r); stock = celda 4c (FACT_INVENTARIO, Tipo_Mov = 1). Tiendas nuevas: DIM_TIENDA (celda 3d L66-68).
Control E-17 (c): si FACT_VENTAS trae filas idénticas (copias) en los días nuevos (dwh.SQL_DUPLICADOS), o la consulta trae la
clave fecha × tienda × producto repetida, se detiene sin publicar.
Venta de tiendas o series que la versión no tiene: tienda proyectada con código del DWH asignado (N06 ← 1234) → se carga como
venta de la N-xx; serie nueva de una tienda del pronóstico → se agrega con pronóstico 0; lo demás (tienda sin configurar,
producto con una categoría que el tablero no tiene) → tabla venta_fuera (se informa al admin) y, si es de una tienda que
después se configura, se incorpora en la siguiente corrida.
#100: consulta solo los días que faltan (del día siguiente a venta_hasta hasta ayer) y los agrega; lo ya cargado no se vuelve a
consultar ni se compara. Si no falta ningún día, no consulta nada y no publica (sale la versión vigente); tampoco publica si el
DWH no trae ningún día nuevo. Real del mes de las tiendas proyectadas (meta.real_mes): lo cargado + los días nuevos.
Uso: python -I -X utf8 actualizar_venta.py   (variables del .env: SIFRAH_SQL_*, APP_DATOS opcional)
"""
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.datos import formato                                      # noqa: E402
from app.reparto import config as cfgdb                            # noqa: E402
from app.reparto.base import cod_tienda                            # noqa: E402
from app.reparto.candado import candado                            # noqa: E402
from app.reparto.publicar import completar_proy, publicar_version, ruta_candado    # noqa: E402
from app.reparto.rutas import carpeta_publicado, ruta_sqlite       # noqa: E402

NODO = ['linea', 'familia', 'subfamilia', 'personalidad']
INICIO_PRON = pd.Timestamp('2026-10-01')
DIA = pd.Timedelta(days=1)
MES_TXT = {'ene': 1, 'feb': 2, 'mar': 3, 'abr': 4, 'may': 5, 'jun': 6, 'jul': 7, 'ago': 8, 'set': 9, 'oct': 10, 'nov': 11, 'dic': 12}


class VentaDuplicada(RuntimeError):
    pass


def fecha_ano_anterior(f):                       # celda 4c L14-19
    return pd.Timestamp(f.year - 1, f.month, f.day) if f.month in (12, 1) else f - pd.Timedelta(days=364)


def _llaves(meta, codes):
    T, cat = meta['cat']['T'], meta['cat']
    return pd.MultiIndex.from_arrays([[cod_tienda(T[c]) for c in codes[:, 0]],
                                      *[np.array(cat[a], dtype=object)[codes[:, k]] for k, a in enumerate(NODO, 1)]],
                                     names=['tienda', *NODO])


def actualizar(fuente, hoy=None, raiz=None, ruta_db=None):
    """fuente: objeto con venta(desde, hasta) [crudo + mapeado], stock(desde, hasta), primera_venta(tiendas, desde, hasta),
    tiendas_dim(). Sale: nombre de la versión publicada."""
    raiz = Path(raiz or carpeta_publicado())
    hoy = pd.Timestamp(hoy or pd.Timestamp.today()).normalize()
    hasta = hoy - pd.Timedelta(days=1)
    with candado(raiz.parent / 'venta.lock', espera_seg=5), candado(ruta_candado(raiz)):
        arr, meta = formato.leer_version(raiz / formato.leer_vigente(raiz))
        series = _llaves(meta, arr['codes'])
        semanas = pd.DatetimeIndex([pd.Timestamp(2000 + int(w[-2:]), MES_TXT[w[3:6]], int(w[:2])) for w in meta['wk']])
        # #100: solo los días que faltan (del día siguiente al último cargado hasta ayer); lo cargado no se vuelve a consultar
        dr_viejo = pd.DatetimeIndex(meta['dr'])
        cargado = pd.Timestamp(meta.get('venta_hasta') or meta['corte'])
        assert dr_viejo[-1] <= cargado, f'dr termina el {dr_viejo[-1]:%Y-%m-%d}, después de venta_hasta {cargado:%Y-%m-%d}'
        desde = cargado + DIA
        # tiendas proyectadas con código del DWH asignado (N06 ← 1234): su venta se carga a nombre de la N-xx; venta que antes
        # quedó fuera (venta_fuera) y cuya tienda ya está en el pronóstico: se incorpora ahora
        con = cfgdb.conectar(ruta_db or ruta_sqlite())
        try:
            mapa = cfgdb.mapa_dwh(con)
            pendientes = cfgdb.leer_venta_fuera(con)
        finally:
            con.close()
        T_conocidas = {cod_tienda(e) for e in meta['cat']['T']}
        dr_txt = set(meta['dr'])
        pend_ok = [f for f in pendientes if f['motivo'] == 'tienda' and mapa.get(f['tienda_dwh'], f['tienda_dwh']) in T_conocidas
                   and f['fecha'] in dr_txt]
        if desde > hasta and not pend_ok:                                          # no falta ningún día: no consulta
            return formato.leer_vigente(raiz)
        columnas_v = ['fecha', 'tienda', *NODO, 'unidades', 'soles']
        v = pd.DataFrame(columns=columnas_v)
        if desde <= hasta:
            # E-17 (c): copias idénticas en FACT_VENTAS de los días nuevos (la consulta de venta ya llega agrupada)
            n_dup = fuente.duplicados(desde, hasta) if hasattr(fuente, 'duplicados') else 0
            if n_dup:
                raise VentaDuplicada(f'venta duplicada en FACT_VENTAS: {n_dup} filas repetidas entre {desde:%d-%m-%Y} y {hasta:%d-%m-%Y}')
            crudo, v = fuente.venta(desde, hasta)
            clave = ['fecha', 'tienda', 'Lr', 'Fr', 'Sr', 'Pr']
            if crudo.duplicated(clave).any():
                raise VentaDuplicada(f'venta duplicada en la clave fecha × tienda × producto: {int(crudo.duplicated(clave).sum())} filas')
            v = v.assign(tienda=v.tienda.astype(int).astype(str))
            v = v[(v.fecha >= desde) & (v.fecha <= hasta)]
        if v.empty and not pend_ok:                                                # el DWH aún no trae días nuevos: no publica
            return formato.leer_vigente(raiz)
        corte = min(v.fecha.max(), hasta) if not v.empty else cargado
        v = v.assign(tienda_dwh=v.tienda, tienda=v.tienda.map(lambda t: mapa.get(t, t)))
        # clasificación: tienda que el pronóstico no tiene → fuera (se registra); producto con una categoría que el tablero no
        # tiene → fuera; serie nueva de una tienda conocida → se agrega con pronóstico 0
        cat = meta['cat']
        en_cat = np.ones(len(v), dtype=bool)
        for a in NODO:
            en_cat &= v[a].isin(set(cat[a])).to_numpy()
        conocida = v.tienda.isin(T_conocidas).to_numpy()
        fuera = pd.concat([v[~conocida].assign(motivo='tienda'), v[conocida & ~en_cat].assign(motivo='producto')])
        v_real_mes = v[conocida]                                                   # real del mes: todos los productos del mapa
        v = v[conocida & en_cat]
        pv = pd.DataFrame([{'fecha': pd.Timestamp(f['fecha']), 'tienda': mapa.get(f['tienda_dwh'], f['tienda_dwh']),
                            **{a: f[a] for a in NODO}, 'unidades': f['unidades'], 'soles': f['soles'], 'tienda_dwh': f['tienda_dwh']}
                           for f in pend_ok], columns=['fecha', 'tienda', *NODO, 'unidades', 'soles', 'tienda_dwh'])
        pv_cat = np.ones(len(pv), dtype=bool)
        for a in NODO:
            pv_cat &= pv[a].isin(set(cat[a])).to_numpy()
        pend_sin_cat = pv[~pv_cat]
        pv = pv[pv_cat]
        # La primera carga de facturas incluye los meses visibles ya vendidos. Solo la real fija el corte.
        dias_q = pd.date_range(desde, corte)
        dr = dr_viejo.append(dias_q)
        dias_f = dias_q if 'rf' in arr else dr[dr >= pd.Timestamp(min(m['k'] for m in meta['meses']) + '-01')]
        vf = pd.DataFrame(columns=columnas_v)
        if len(dias_f) and hasattr(fuente, 'factura'):
            vf = fuente.factura(dias_f[0], dias_f[-1])
            vf = vf.assign(tienda=vf.tienda.astype(int).astype(str).replace(mapa))
            incluir = vf.fecha.isin(dias_f) & vf.tienda.isin(T_conocidas)
            for a in NODO:
                incluir &= vf[a].isin(cat[a])
            vf = vf[incluir]
        # series nuevas (pronóstico 0)
        llaves_v = pd.MultiIndex.from_frame(pd.concat([v, pv, vf])[['tienda', *NODO]]).unique()
        nuevas = llaves_v[series.get_indexer(llaves_v) < 0]
        if len(nuevas):
            idx_T = {cod_tienda(e): k for k, e in enumerate(cat['T'])}
            idx = {a: {x: k for k, x in enumerate(cat[a])} for a in NODO}
            filas = np.array([[idx_T[s[0]], *[idx[a][x] for a, x in zip(NODO, s[1:])]] for s in nuevas], dtype=arr['codes'].dtype)
            ppu_nodo = pd.Series(np.asarray(arr['ppu']), index=series.droplevel('tienda')).groupby(level=list(range(4))).first()
            n_n = len(nuevas)
            cero = lambda a: np.zeros((n_n,) + np.asarray(a).shape[1:], dtype=np.asarray(a).dtype)
            arr = dict(arr, codes=np.vstack([arr['codes'], filas]), p=np.vstack([arr['p'], cero(arr['p'])]),
                       ppu=np.concatenate([arr['ppu'], ppu_nodo.reindex(nuevas.droplevel(0)).fillna(0).to_numpy()]),
                       r=np.vstack([arr['r'], cero(arr['r'])]), rs=np.vstack([arr['rs'], cero(arr['rs'])]),
                       rw=np.vstack([arr['rw'], cero(arr['rw'])]), rws=np.vstack([arr['rws'], cero(arr['rws'])]))
            series = _llaves(meta, arr['codes'])
        arr['r'] = np.asarray(arr['r'], dtype=np.int64).copy()
        arr['rs'] = np.asarray(arr['rs'], dtype=np.float64).copy()
        arr['rw'] = np.asarray(arr['rw'], dtype=np.int64).copy()
        arr['rws'] = np.asarray(arr['rws'], dtype=np.float64).copy()
        # venta pendiente incorporada en sus días (ya cargados): r, rs (rint, celda 4r) y la semana completa que la contiene
        if len(pv):
            g = pv.groupby(['tienda', *NODO, 'fecha'])[['unidades', 'soles']].sum()
            fila = series.get_indexer(g.index.droplevel('fecha'))
            col = dr_viejo.get_indexer(g.index.get_level_values('fecha'))
            np.add.at(arr['r'], (fila, col), np.rint(g.unidades.to_numpy()).astype(np.int64))
            np.add.at(arr['rs'], (fila, col), np.rint(g.soles.to_numpy()))
            sem = np.searchsorted(semanas, g.index.get_level_values('fecha'), side='right') - 1
            k = (sem >= 0) & (sem < int(meta['nwr']))
            np.add.at(arr['rw'], (fila[k], sem[k]), np.rint(g.unidades.to_numpy()[k]).astype(np.int64))
            np.add.at(arr['rws'], (fila[k], sem[k]), np.rint(g.soles.to_numpy()[k]))
        # días reales: los ya cargados quedan tal cual; los nuevos (desde .. corte), de la consulta (celda 4 L26)
        if hasattr(fuente, 'factura'):
            g = vf.groupby(['tienda', *NODO, 'fecha'])[['unidades', 'soles']].sum()
            filas_f = series.get_indexer(g.index.droplevel('fecha'))
            cols_f = dr.get_indexer(g.index.get_level_values('fecha'))
            for nombre, campo in [('rf', 'unidades'), ('rfs', 'soles')]:
                matriz = np.zeros((len(series), len(dr)), dtype=formato.FACTURA[nombre][0])
                if nombre in arr:
                    anterior = arr[nombre]
                    matriz[:len(anterior), :len(dr_viejo)] = anterior
                matriz[filas_f, cols_f] = np.rint(g[campo].to_numpy(dtype=float))
                arr[nombre] = matriz
        if len(v):
            dia_u = v.pivot_table(index='fecha', columns=['tienda', *NODO], values='unidades', aggfunc='sum')
            dia_s = v.pivot_table(index='fecha', columns=['tienda', *NODO], values='soles', aggfunc='sum')
            u_q = dia_u.reindex(index=dias_q, columns=series).fillna(0).to_numpy().T
            s_q = dia_s.reindex(index=dias_q, columns=series).fillna(0).to_numpy().T
        else:
            u_q = s_q = np.zeros((len(series), len(dias_q)))
        r = np.concatenate([arr['r'], np.rint(u_q).astype(np.int64)], axis=1)
        rs = np.concatenate([arr['rs'], np.rint(s_q)], axis=1)          # celda 4r L20
        # semanas reales: las anteriores a la semana del corte (celda 4 L27, L32-37). Las ya cargadas quedan tal cual; una semana
        # que se completa ahora = sus días ya cargados (r, rs) + sus días nuevos (sin redondear), redondeado
        n_old = int(meta['nwr'])
        nwr = max(int(np.searchsorted(semanas, corte, side='right') - 1), n_old)
        r_sem = np.concatenate([np.asarray(arr['r'], dtype=np.float64), u_q], axis=1)
        s_sem = np.concatenate([np.asarray(arr['rs'], dtype=np.float64), s_q], axis=1)
        rw = np.zeros((len(series), nwr), dtype=np.int64)
        rws = np.zeros((len(series), nwr), dtype=np.float64)
        rw[:, :n_old] = arr['rw']
        rws[:, :n_old] = arr['rws']
        for j in range(n_old, nwr):
            k = np.asarray((dr >= semanas[j]) & (dr < semanas[j] + 7 * DIA))
            rw[:, j] = np.rint(r_sem[:, k].sum(axis=1))
            rws[:, j] = np.rint(s_sem[:, k].sum(axis=1))
        # real del mes por tienda (celda 3d L78-91, L224: venta de la tienda, productos del mapa): lo cargado + los días nuevos
        real_mes = meta.get('real_mes')
        if real_mes is None:                                                       # versión anterior a real_mes
            from app.reparto.base import cargar_base
            from app.reparto.publicar import real_mes_inicial
            from app.reparto.rutas import carpeta_base
            real_mes = real_mes_inicial(cargar_base(carpeta_base()), arr, meta)
        real_mes = {t: {m: dict(x) for m, x in ms.items()} for t, ms in real_mes.items()}
        meses = {m['k'] for m in meta['meses']}
        # días nuevos de las tiendas del pronóstico (todos los productos del mapa) + venta pendiente que ahora se incorpora
        base_mes = pd.concat([v_real_mes[['fecha', 'tienda', 'unidades', 'soles']], pv[['fecha', 'tienda', 'unidades', 'soles']],
                              pend_sin_cat[['fecha', 'tienda', 'unidades', 'soles']]])
        base_mes = base_mes.assign(unidades=base_mes.unidades.astype(float), soles=base_mes.soles.astype(float),
                                   fecha=pd.to_datetime(base_mes.fecha))
        por_mes = base_mes.assign(mes=base_mes.fecha.dt.strftime('%Y-%m')).groupby(['tienda', 'mes'])[['unidades', 'soles']].sum()
        for (t, m), x in por_mes.iterrows():
            if m in meses:
                c = real_mes.setdefault(t, {}).setdefault(m, {'u': 0.0, 's': 0.0})
                c['u'] += float(x.unidades)
                c['s'] += float(x.soles)
        # stock (celda 4c): días nuevos del año en curso hasta `hasta`, en las columnas de stk.d
        stk = dict(meta['stk'])
        d_stk = pd.DatetimeIndex(stk['d'])
        nuevos = pd.DatetimeIndex([])
        for m in meta['meses']:
            ini = pd.Timestamp(m['k'] + '-01')
            mes = pd.date_range(ini, ini + pd.offsets.MonthEnd(0))
            nuevos = nuevos.union(mes[mes <= hasta]).union(pd.DatetimeIndex([fecha_ano_anterior(x) for x in mes]))
        faltan = nuevos.difference(d_stk)
        d_nuevo = d_stk.union(nuevos)
        stk_v = np.zeros((len(stk['i']), len(d_nuevo)), dtype=np.int64)
        stk_v[:, d_nuevo.get_indexer(d_stk)] = arr['stk_v']
        stk_i = list(stk['i'])
        t = {g: ''.join(s[d_stk.get_loc(x)] if x in d_stk else '0' for x in d_nuevo) for g, s in stk['t'].items()}
        if len(faltan):
            st = fuente.stock(faltan.min(), faltan.max())
            st = st[st.fecha.isin(faltan)].assign(tienda=lambda x: x.tienda.astype(int).astype(str).map(lambda c: mapa.get(c, c)))
            if len(st):
                m = st.pivot_table(index='fecha', columns=['tienda', *NODO], values='stock', aggfunc='sum')
                m = np.rint(m.reindex(index=faltan, columns=series).fillna(0).to_numpy().T).astype(np.int64)
                cols = d_nuevo.get_indexer(faltan)
                pos = {s: n for n, s in enumerate(stk_i)}
                nuevas = [s for s in np.flatnonzero((m != 0).any(axis=1)) if s not in pos]
                if nuevas:
                    stk_v = np.vstack([stk_v, np.zeros((len(nuevas), stk_v.shape[1]), dtype=np.int64)])
                    for s in nuevas:
                        pos[s] = len(stk_i)
                        stk_i.append(int(s))
                filas = [pos[s] for s in range(len(series)) if s in pos]
                stk_v[np.ix_(filas, cols)] = m[[s for s in range(len(series)) if s in pos]]
                idx_T = {cod_tienda(e): str(k) for k, e in enumerate(meta['cat']['T'])}
                foto = st.groupby(st.tienda.map(idx_T)).fecha.agg(set)
                for g, fechas in foto.items():
                    if g is None or (isinstance(g, float) and np.isnan(g)):
                        continue
                    s = list(t.get(g, '0' * len(d_nuevo)))
                    for x in fechas:
                        s[d_nuevo.get_loc(x)] = '1'
                    t[g] = ''.join(s)
        stk.update(d=[f'{x:%Y-%m-%d}' for x in d_nuevo], i=stk_i, t=t)
        # tiendas proyectadas: real del mes (u y S/) y primera venta real (informativa; el pronóstico no cambia)
        proy = [dict(i) for i in meta.get('proy', [])]
        objetivo = (meta.get('proy_info') or {}).get('objetivo', {})
        completar_proy(proy, real_mes, objetivo)
        con = cfgdb.conectar(ruta_db or ruta_sqlite())
        try:
            # primera venta: solo de las tiendas que aún no la tienen (la ya conocida no se vuelve a consultar)
            conocida = {x['codigo'] for x in cfgdb.leer_tiendas(con) if x.get('primera_venta')}
            conocida |= {i['cod'] for i in proy if i.get('primera_venta_real') or i.get('apertura_fuente') == 'primera venta real'}
            # N-xx con código del DWH: se consulta con ese código y se guarda a nombre de la N-xx
            inverso = {n: d for d, n in mapa.items()}
            consulta = {i['cod'] if i['cod'].isdigit() else inverso.get(i['cod']): i['cod'] for i in proy
                        if (i['cod'].isdigit() or i['cod'] in inverso) and i['cod'] not in conocida}
            consulta.pop(None, None)
            pvta = fuente.primera_venta(list(consulta), INICIO_PRON - pd.Timedelta(days=400), hasta) if consulta else {}
            pvta = {consulta[d]: f for d, f in pvta.items() if d in consulta}
            for i in proy:
                if i['cod'] in pvta:
                    i['primera_venta_real'] = pvta[i['cod']]
            with cfgdb.transaccion(con):
                for cod, f in pvta.items():
                    con.execute('UPDATE tiendas_config SET primera_venta = ? WHERE codigo = ?', (f, cod))
                # venta que queda fuera: se registra (no se pierde) para informarla al admin y cargarla cuando su tienda se
                # configure. Se guarda antes de publicar: si la publicación falla, la próxima corrida la vuelve a registrar igual
                filas_fuera = pd.concat([fuera.assign(tienda_dwh=np.where(fuera.motivo == 'tienda', fuera.tienda_dwh, fuera.tienda)),
                                         pend_sin_cat.assign(motivo='producto')])
                if len(filas_fuera):
                    g = filas_fuera.assign(fecha=pd.to_datetime(filas_fuera.fecha).dt.strftime('%Y-%m-%d')).groupby(
                        ['fecha', 'tienda_dwh', *NODO, 'motivo'], as_index=False)[['unidades', 'soles']].sum()
                    cfgdb.guardar_venta_fuera(con, [(r.fecha, r.tienda_dwh, r.linea, r.familia, r.subfamilia, r.personalidad,
                                                     float(r.unidades), float(r.soles), r.motivo) for r in g.itertuples()])
                # tiendas nuevas detectadas en DIM_TIENDA: «nueva, sin configurar»
                from app.reparto.dwh import tiendas_nuevas
                conocidas = [x['codigo'] for x in cfgdb.leer_tiendas(con)] + list(mapa)
                en_modelo = {cod_tienda(e) for e in meta['cat']['T']}
                for n in tiendas_nuevas(fuente.tiendas_dim(), conocidas, en_modelo):
                    cfgdb.guardar_tienda(con, {'codigo': n['codigo'], 'nombre': n['nombre'], 'apertura': n['apertura_dwh'],
                                               'montos': {}, 'estado': 'nueva', 'departamento': n['departamento'] or '',
                                               'provincia': n['provincia'] or '', 'formato': n['formato'] or ''})
                    cfgdb.registrar_cambio(con, 'tarea diaria', 'tienda nueva detectada', n['codigo'], None, n)
        finally:
            con.close()
        nuevo = dict(arr, r=r, rs=rs, rw=rw, rws=rws, stk_v=stk_v)
        meta_n = dict(meta, dr=[f'{x:%Y-%m-%d}' for x in dr], nwr=nwr, corte=f'{corte:%Y-%m-%d}', venta_hasta=f'{corte:%Y-%m-%d}',
                      stk=stk, proy=proy, real_mes=real_mes,
                      ultimo_pronostico=os.environ.get('APP_ULTIMO_PRONOSTICO') or meta.get('ultimo_pronostico'))
        for k in ('formato', 'version', 'actualizado_en'):
            meta_n.pop(k, None)
        version = publicar_version(nuevo, meta_n, raiz)
        if pend_ok:                                                                # venta pendiente ya incorporada
            con = cfgdb.conectar(ruta_db or ruta_sqlite())
            try:
                with cfgdb.transaccion(con):
                    cfgdb.marcar_incorporada(con, [(f['fecha'], f['tienda_dwh'], *[f[a] for a in NODO]) for f in pend_ok], version)
                    resumen = pd.DataFrame(pend_ok).assign(destino=lambda x: x.tienda_dwh.map(lambda c: mapa.get(c, c)))
                    for (dest, dwh_c), x in resumen.groupby(['destino', 'tienda_dwh']):
                        cfgdb.registrar_cambio(con, 'tarea diaria', 'venta incorporada', dest, None,
                                               {'tienda_dwh': dwh_c, 'unidades': float(x.unidades.sum()), 'soles': float(x.soles.sum()),
                                                'desde': x.fecha.min(), 'hasta': x.fecha.max()}, version)
            finally:
                con.close()
        return version


class FuenteDWH:
    def __init__(self):
        from app.reparto import dwh
        self.dwh = dwh
        self.engine = dwh.get_engine()

    def venta(self, desde, hasta):
        return self._venta(desde, hasta, self.dwh.TIPDOC_VENTA)

    def factura(self, desde, hasta):
        return self._venta(desde, hasta, self.dwh.TIPDOC_FACTURA_APARTE)[1]

    def _venta(self, desde, hasta, tipdoc):
        params = self.dwh._params(tipdoc=tipdoc, desde=f'{desde:%Y%m%d}', hasta=f'{hasta:%Y%m%d}')
        with self.engine.connect() as con:
            crudo = self.dwh.leer(con, self.dwh.SQL_VENTA, params)
        m = self.dwh.mapear_producto(crudo)
        m['fecha'] = pd.to_datetime(m.fecha.astype(str), format='%Y%m%d')
        crudo['fecha'] = pd.to_datetime(crudo.fecha.astype(str), format='%Y%m%d')
        return crudo, m.groupby(['fecha', 'tienda', *NODO], as_index=False)[['unidades', 'soles']].sum()

    def duplicados(self, desde, hasta):
        with self.engine.connect() as con:
            return self.dwh.duplicados(con, desde, hasta)

    def stock(self, desde, hasta):
        with self.engine.connect() as con:
            return self.dwh.stock(con, desde, hasta)

    def primera_venta(self, tiendas, desde, hasta):
        with self.engine.connect() as con:
            return self.dwh.primera_venta(con, tiendas, desde, hasta)

    def tiendas_dim(self):
        with self.engine.connect() as con:
            return self.dwh.tiendas_dim(con)


if __name__ == '__main__':
    print('Versión publicada:', actualizar(FuenteDWH()))
