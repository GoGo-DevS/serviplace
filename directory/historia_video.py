"""Historia de Instagram en video, con música (09-12-2026).

Diego: la historia "subió bien pero no se agregó el botón enlace con el link
del perfil ni se agregó música". Por la API de Meta no se puede ninguna de las
dos cosas como en la app (ni sticker de enlace ni la música de Instagram). Lo
que sí se puede es publicar un VIDEO de historia: la misma imagen de la ficha,
12 segundos, con una canción libre de derechos ya metida en el archivo.

- Las canciones están en directory/musica/ (CC0, ver CREDITOS.md): tramos de
  12 s ya cortados en AAC, así el servidor solo junta imagen y audio (copia el
  audio, codifica una imagen fija) y no gasta la CPU del plan free.
- Cada ficha usa siempre la misma canción (pk módulo cantidad), así dos
  historias seguidas no suenan igual y reintentar no cambia la canción.
- El MP4 queda en el almacenamiento (R2 en producción, media.serviplace.cl):
  Instagram lo baja de ahí aunque el servidor esté ocupado publicando.
- ffmpeg viene en el paquete imageio-ffmpeg (Render no garantiza tenerlo).
  Sin ffmpeg o sin canciones, disponible() es False y sale la imagen.
"""
import shutil
import subprocess
import tempfile
import zlib
from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage

MUSICA = Path(__file__).resolve().parent / 'musica'
DURACION = 12        # segundos; las canciones están cortadas a este largo
CUADROS = 24         # Instagram pide entre 23 y 60 cuadros por segundo
CARPETA = 'historias-video'


class ErrorVideo(Exception):
    pass


def pistas():
    return sorted(MUSICA.glob('*.m4a'))


def ffmpeg():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # sin el paquete (o sin su binario) se busca uno del sistema
        return shutil.which('ffmpeg')


def disponible():
    return bool(getattr(settings, 'IG_HISTORIA_VIDEO', True) and pistas() and ffmpeg())


def pista_para(provider):
    lista = pistas()
    return lista[provider.pk % len(lista)]


def armar_mp4(jpeg, pista):
    """MP4 de DURACION segundos: la imagen fija con la canción. H.264 + AAC,
    1080x1920, moov al principio (lo que pide Instagram para historias)."""
    exe = ffmpeg()
    if not exe:
        raise ErrorVideo('no hay ffmpeg en el servidor')
    with tempfile.TemporaryDirectory() as carpeta:
        imagen = Path(carpeta) / 'historia.jpg'
        imagen.write_bytes(jpeg)
        salida = Path(carpeta) / 'historia.mp4'
        comando = [
            exe, '-v', 'error', '-y',
            '-loop', '1', '-framerate', str(CUADROS), '-i', str(imagen),
            '-i', str(pista),
            '-t', str(DURACION),
            # La imagen es JPEG (rango completo): se pasa al rango de video normal.
            '-vf', 'scale=1080:1920:in_range=pc:out_range=tv,format=yuv420p', '-pix_fmt', 'yuv420p',
            # ultrafast + stillimage + un hilo: poca memoria y poca CPU (plan free de 512 MB).
            '-c:v', 'libx264', '-preset', 'ultrafast', '-tune', 'stillimage', '-threads', '1',
            '-r', str(CUADROS),
            '-c:a', 'copy',
            '-shortest', '-movflags', '+faststart',
            str(salida),
        ]
        try:
            subprocess.run(comando, check=True, capture_output=True, timeout=240)
        except subprocess.CalledProcessError as e:
            detalle = (e.stderr or b'').decode(errors='ignore').strip()[-300:]
            raise ErrorVideo(f'ffmpeg falló: {detalle or e.returncode}') from None
        except subprocess.TimeoutExpired:
            raise ErrorVideo('ffmpeg tardó demasiado') from None
        except OSError as e:
            raise ErrorVideo(f'no se pudo correr ffmpeg ({type(e).__name__})') from None
        datos = salida.read_bytes() if salida.exists() else b''
    if not datos:
        raise ErrorVideo('ffmpeg no dejó el video')
    return datos


def subir(provider, jpeg):
    """Arma el MP4 de la ficha (si no está ya) y devuelve su URL pública absoluta.
    El nombre lleva la versión de la historia y la canción: si la ficha cambia,
    sale un video nuevo; si no, se reutiliza el que ya está."""
    pista = pista_para(provider)
    return _subir(f'{CARPETA}/{provider.slug}-{provider.version_historia}-{pista.stem}.mp4', jpeg, pista)


def subir_imagen(base, jpeg, semilla):
    """Lo mismo para una historia que no es de una ficha (los tips de
    directory/contenido.py, 27-12-2026). `semilla` elige la canción, siempre la
    misma para el mismo tip; `base` ya lleva la versión del dibujo."""
    lista = pistas()
    pista = lista[zlib.crc32(semilla.encode()) % len(lista)]
    return _subir(f'{CARPETA}/{base}-{pista.stem}.mp4', jpeg, pista)


def _subir(nombre, jpeg, pista):
    if not default_storage.exists(nombre):
        nombre = default_storage.save(nombre, ContentFile(armar_mp4(jpeg, pista)))
    url = default_storage.url(nombre)
    if url.startswith('/'):
        url = settings.SITE_URL.rstrip('/') + url
    return url
