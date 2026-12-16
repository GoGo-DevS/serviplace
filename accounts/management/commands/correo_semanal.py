"""El correo semanal desde la consola (16-12-2026; ver accounts/correo_semanal.py).

    python manage.py correo_semanal                 ensayo: a quién y con qué números, sin mandar
    python manage.py correo_semanal --hoy 2026-12-21   ensayo como si fuera ese día
    python manage.py correo_semanal --enviar        una pasada de envío real

El envío real exige CORREO_SEMANAL=1 y un servicio de correo (EMAIL_HOST):
el primero, con el OK de Diego para esa corrida. En Render lo hace solo el
sitio cada lunes; este comando es para revisar o para forzar una pasada.
"""
from datetime import date

from django.core.management.base import BaseCommand, CommandError

from accounts import correo_semanal


class Command(BaseCommand):
    help = 'Ensayo (por defecto) o envío del resumen semanal a los profesionales.'

    def add_arguments(self, parser):
        parser.add_argument('--enviar', action='store_true', help='Manda de verdad (una pasada).')
        parser.add_argument('--hoy', type=date.fromisoformat, help='Fecha a simular (AAAA-MM-DD).')

    def handle(self, *args, enviar=False, hoy=None, **opciones):
        if enviar:
            if not correo_semanal.correo_listo():
                raise CommandError('Apagado: falta CORREO_SEMANAL=1 o el servicio de correo (EMAIL_HOST).')
            r = correo_semanal.enviar_pendientes(hoy)
            self.stdout.write(f"Semana del {r['semana']:%d-%m-%Y}: {r['enviados']} enviados, "
                              f"{r['fallidos']} fallidos, {r['quedan']} quedan para la próxima pasada.")
            return
        lunes, planes = correo_semanal.armar(hoy)
        self.stdout.write(f'ENSAYO, no se manda nada. Semana {correo_semanal.texto_semana(lunes)}.')
        for p in planes:
            numeros = f'{p.visitas} visitas ({p.visitas_antes}), {p.clics} clics ({p.clics_antes})'
            if p.tipo:
                destino = f'{correo_semanal.asunto(p)} | {p.estado}'
            else:
                destino = f'NO: {p.motivo}'
            self.stdout.write(f'- {p.user.username} <{p.user.email}>: {numeros} -> {destino}')
        self.stdout.write(f'{sum(1 for p in planes if p.por_enviar)} por enviar.')
