"""Smoke test on disposable CI emulator only."""
import re, time, subprocess, xml.etree.ElementTree as ET
from pathlib import Path

def adb(*args):
    return subprocess.check_output(['adb', *map(str,args)],timeout=20)

def shell(*args):
    return adb('shell',*args)

def start():
    shell('am','start','-W','-n','gt.caza.ofertas/gt.caza.MainActivity')

def shot(name):
    Path(f'shots/{name}.png').write_bytes(adb('exec-out','screencap','-p'))

def wait(text,tap=False,tries=8,index=0):
    for _ in range(tries):
        time.sleep(.7)
        try:
            shell('uiautomator','dump','/sdcard/window.xml')
            nodes=list(ET.fromstring(adb('exec-out','cat','/sdcard/window.xml')).iter('node'))
        except (ET.ParseError,subprocess.SubprocessError):
            continue
        matches=[n for n in nodes if text in n.get('text','')]
        if len(matches)>index:
            n=matches[index]
            if n is not None:
                if tap:
                    x,y,r,b=map(int,re.findall(r'\d+',n.get('bounds')))
                    shell('input','tap',(x+r)//2,(y+b)//2)
                print('ok',text,flush=True)
                return
    raise AssertionError(text)

def tap(text):
    wait(text,True)

def offline(flag):
    shell('cmd','connectivity','airplane-mode','enable' if flag else 'disable')
    shell('svc','wifi','disable' if flag else 'enable')
    time.sleep(4)

try:
    offline(True)
    start()
    wait('Sin datos')
    shot('01-empty')
    offline(False)
    tap('Actualizar')
    wait('Detalles',tries=15)
    time.sleep(5)
    shot('02-catalog')
    tap('Guardar')
    tap('Detalles')
    wait('Volver')
    shot('03-detail')
    tap('Volver')
    tap('Favoritos')
    wait('Quitar favorito')
    tap('Ofertas')
    # First match is the navigation tab. Select the first two visible offers.
    wait('Comparar',True,index=1)
    wait('Quitar de lista')
    shell('input','swipe',500,1880,500,1020,500)
    wait('Comparar',True,index=1)
    tap('Comparar')
    wait('Vaciar comparación')
    shot('08-compare')
    tap('Vaciar comparación')
    tap('Ofertas')
    tap('Filtros')
    wait('Listo')
    shot('04-filter')
    tap('Solo último corte')
    tap('Listo')
    wait('Detalles')
    tap('Ajustes')
    tap('Oscuro')
    tap('Listo')
    time.sleep(1)
    shot('05-dark')
    shell('am','force-stop','gt.caza.ofertas')
    offline(True)
    start()
    wait('copia local')
    wait('Detalles')
    shot('06-cache')
    offline(False)
    tap('Actualizar')
    wait('Corte')
    time.sleep(6)
    shot('07-recovered')
finally:
    shot('last')
    Path('shots/crashes.txt').write_bytes(adb('logcat','-b','crash','-d'))
