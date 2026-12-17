"""Valores en décimas. El horizonte incluye ambos días contiguos a diciembre."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.reparto import motor
from app.reparto.base import LLAVE, cargar_base
from jobs import ajustes_manuales as job, cargar_pronostico_linea as carga


@pytest.fixture
def mundo(tmp_path):
    carpeta = tmp_path / 'base'
    carpeta.mkdir()
    fp = pd.date_range('2026-11-30', '2027-01-01')
    cat = dict(T=['007 · PIURA', '026 · PIURA', '008 · OTRA'], linea=['BISUTERIA', 'ROPA'],
               familia=['F'], subfamilia=['S'], personalidad=['P'])
    niv = dict(universo=[0, 1], hasta=31,
               lineas=[dict(c=i, v=[500] * 33) for i in range(2)],
               nodos=[dict(c=[i, 0, 0, 0], v=[450] * 33) for i in range(2)])
    rep = dict(hasta='2026-11-29', corte='2026-11-29', con_modelo=['7', '26', '8'],
               proyectadas_base=[], dim_tienda=[])
    meta = dict(cat=cat, niv=niv, reparto=rep, fp=list(fp.strftime('%Y-%m-%d')),
                meses=[dict(k='2026-12')], ocultas=[])
    (carpeta / 'meta.json').write_text(json.dumps(meta), encoding='utf-8')
    codes = np.array([[t, l, 0, 0, 0] for t in range(3) for l in range(2)])
    p = np.tile([103, 80, 200, 50, 72, 60], (33, 1)).T
    np.savez(carpeta / 'pronostico_base.npz', codes=codes, p=p, ppu=np.full(6, 2.))
    pd.DataFrame(columns=[*LLAVE, 'fecha', 'p10']).to_parquet(carpeta / 'modelo_proyectadas.parquet')
    idx = pd.MultiIndex.from_tuples([('N01', l, 'F', 'S', 'P') for l in cat['linea']], names=LLAVE)
    p10 = pd.DataFrame(np.tile([20, 40], (33, 1)).T, index=idx, columns=fp)
    info = dict(cod='N01', fuente='proyectada', visible=True, meses={'2026-12': {}})
    return cargar_base(carpeta), motor.Resultado(p10 / 10, p10, [info], [])


def regla(tiendas, lineas, factor):
    return dict(tiendas=tiendas, lineas=lineas, factor=factor, desde='2026-12-01', hasta='2026-12-31')


@pytest.fixture
def familias(mundo, tmp_path):
    base, res = mundo
    carpeta = tmp_path / 'base'
    base.meta['cat']['familia'].append('OTRA FAMILIA')
    base.meta['niv']['nodos'].append(dict(c=[0, 1, 0, 0], v=[250] * 33))
    (carpeta / 'meta.json').write_text(json.dumps(base.meta), encoding='utf-8')
    codes = base.a['codes'].copy()
    codes[2, 2] = 1  # Las 200 décimas de BISUTERIA en 026 son de OTRA FAMILIA.
    np.savez(carpeta / 'pronostico_base.npz', codes=codes, p=base.a['p'], ppu=base.a['ppu'])
    return cargar_base(carpeta), res


def test_cero_por_familia_y_regla_antigua(familias):
    base, res = familias
    ajuste = regla(None, ['BISUTERIA'], 0)
    base.meta['reparto']['ajustes_manuales'] = [dict(ajuste, familias=['F'])]
    pr = motor.armar_pronostico(base, res)
    original = [103, 80, 200, 50, 72, 60, 20, 40]
    diciembre = [0, 80, 200, 50, 0, 60, 0, 40]
    assert pr['p'].T.tolist() == [original] + [diciembre] * 31 + [original]
    # Solo 007 aporta F al universo de BISUTERIA. 008 y N01 quedan fuera.
    assert pr['niv']['lineas'][0]['v'] == [500] + [397] * 31 + [500]
    assert pr['niv']['lineas'][1]['v'] == [500] * 33
    assert pr['niv']['nodos'][0]['v'] == [450] + [347] * 31 + [450]
    assert pr['niv']['nodos'][1]['v'] == [450] * 33
    assert pr['niv']['nodos'][2]['v'] == [250] * 33

    base.meta['reparto']['ajustes_manuales'] = [ajuste]
    anterior = motor.armar_pronostico(base, res)
    assert anterior['p'].T.tolist() == [original] + [[0, 80, 0, 50, 0, 60, 0, 40]] * 31 + [original]
    assert anterior['niv']['lineas'][0]['v'] == [500] + [0] * 31 + [500]
    assert anterior['niv']['nodos'][2]['v'] == [250] + [0] * 31 + [250]


def test_job_familias(familias, monkeypatch):
    base, res = familias
    monkeypatch.setattr(job, 'ejecutar', lambda a: reglas.append(job.nueva_regla(a, base, [])))
    reglas = []
    args = ['--agregar', '--tiendas', '007', '--lineas', 'BISUTERIA', '--factor', '0',
            '--desde', '2026-12-01', '--hasta', '2026-12-31', '--motivo', 'Prueba']
    job.main(args)
    job.main(args + ['--familias', 'F'])
    job.main(args + ['--familias', 'f,F'])
    job.main(args + ['--familias', 'OTRA FAMILIA'])
    assert 'familias' not in reglas[0]
    assert reglas[1] == reglas[2]
    assert len({r['id'] for r in reglas}) == 3
    base.meta['reparto']['ajustes_manuales'] = [reglas[1]]
    assert motor.armar_pronostico(base, res)['p'][:, 1].tolist() == [0, 80, 200, 50, 72, 60, 20, 40]


def test_diciembre_y_niv(mundo):
    base, res = mundo
    original = motor.armar_pronostico(base, res)['p']
    base.meta['reparto']['ajustes_manuales'] = [regla(['7'], None, .5), regla(['26'], None, .65)]
    piura = motor.armar_pronostico(base, res)
    esperado = original.copy()
    esperado[:4, 1:32] = np.array([52, 40, 130, 32])[:, None]
    assert piura['p'].tobytes() == esperado.tobytes()
    base.meta['reparto']['ajustes_manuales'].append(regla(None, ['ROPA'], 0))
    final = motor.armar_pronostico(base, res)
    esperado[1::2, 1:32] = 0
    assert final['p'].tobytes() == esperado.tobytes()
    assert final['proy'][0]['meses']['2026-12'] == dict(proyectado_u=62, proyectado_s=124)
    for tipo, inicio in [('lineas', 500), ('nodos', 450)]:
        bisu, ropa = final['niv'][tipo]
        assert bisu['v'] == [inicio] + [inicio - 51 - 70] * 31 + [inicio]
        assert ropa['v'] == [inicio] + [0] * 31 + [inicio]
    assert motor.armar_pronostico(base, res)['p'].tobytes() == esperado.tobytes()


def test_cierre_antes_del_factor(mundo):
    base, res = mundo
    base.meta['reparto']['ajustes_manuales'] = [regla(['7'], None, .5)]
    pr = motor.armar_pronostico(base, res, [dict(codigo='7', ultimo_dia='2026-12-30')])
    assert pr['p'][0, 30:32].tolist() == [52, 0]
    assert pr['niv']['lineas'][0]['v'][31] == 397
    assert pr['cierres_tienda'][0]['meses']['2026-12']['u'] == 18.3


def test_job_duplicado_recarga_ventana_y_quitar(mundo, tmp_path, monkeypatch, capsys):
    base, res = mundo
    # Se aísla la configuración de reparto y el armado del real en este mundo mínimo.
    (tmp_path / 'app.sqlite').touch()
    monkeypatch.setattr(job.config, 'leer_tiendas', lambda con: [dict(codigo='7')])
    monkeypatch.setattr(job.config, 'leer_cierres', lambda con: [])
    monkeypatch.setattr(job.config, 'leer_objetivos', lambda con: {})
    monkeypatch.setattr(motor, 'calcular', lambda *args: res)

    def version(b, *args):
        pr = motor.armar_pronostico(b, res)
        return pr, dict(cat=dict(b.meta['cat'], T=pr['cat_T']), ocultas=[]), res

    monkeypatch.setattr(job, 'armar_version', version)
    opts = ['--datos', str(tmp_path), '--sin-publicar']
    ruta = tmp_path / 'base' / 'meta.json'
    base.meta['cat']['familia'].append('AUSENTE')
    ruta.write_text(json.dumps(base.meta), encoding='utf-8')
    antes = ruta.read_bytes()
    for nombre, error in [('DESCONOCIDA', 'fuera del catálogo'), ('AUSENTE', 'ausentes en las líneas')]:
        with pytest.raises(SystemExit):
            job.main(opts + ['--agregar', '--lineas', 'ROPA', '--familias', 'F', nombre,
                             '--factor', '0', '--desde', '2026-12-01', '--hasta', '2026-12-31', '--motivo', 'Prueba'])
        mensaje = capsys.readouterr().err
        assert error in mensaje and nombre in mensaje
        assert ruta.read_bytes() == antes
    for codigo in ('007', '7'):
        job.main(opts + ['--agregar', '--tiendas', codigo, '--factor', '0.5', '--desde', '2026-12-01',
                         '--hasta', '2026-12-31', '--motivo', 'Piura'])
    capsys.readouterr()
    job.main(opts + ['--listar'])
    unica, = json.loads(capsys.readouterr().out)
    assert not (tmp_path / 'publicado' / 'VERSION').exists()
    archivo = tmp_path / 'modelo.parquet'
    pd.DataFrame(dict(nivel='bottom', serie='007|BISUTERIA|F|S|P', base=40.,
                      fecha=pd.date_range('2026-12-17', '2026-12-25'))).to_parquet(archivo)
    carga.cargar(tmp_path, 'BISUTERIA', archivo, '2026-12-17', 1.075,
                 ['2026-12-18', '2026-12-24'], publicar=False)
    nueva = cargar_base(tmp_path / 'base')
    assert motor.armar_pronostico(nueva, res)['p'][0, 17:26].tolist() == [200] + [215] * 7 + [200]
    job.main(opts + ['--quitar', unica['id']])
    sin = cargar_base(tmp_path / 'base')
    assert motor.armar_pronostico(sin, res)['p'][0, 17:26].tolist() == [400] + [430] * 7 + [400]
