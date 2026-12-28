import uuid
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import models
from django.utils import timezone

User = get_user_model()


class UserProfile(models.Model):
    # 25-11-2026: un profesional dijo que lo trajo ChatGPT y GA4 lo confirma solo a
    # medias (la app de ChatGPT a veces no manda referrer y cae en "directo").
    # Se le pregunta a quien publica su perfil; la respuesta es opcional.
    COMO_SUPO_CHOICES = [
        ('google', 'Buscando en Google'),
        ('ia', 'ChatGPT u otra inteligencia artificial'),
        ('instagram', 'Instagram'),
        ('facebook', 'Facebook'),
        ('tiktok', 'TikTok'),
        ('recomendacion', 'Me lo recomendó alguien'),
        ('invitacion', 'ServiPlace me invitó'),
        ('otro', 'Otro'),
    ]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    como_supo = models.CharField(
        '¿Cómo supo de ServiPlace?', max_length=20, choices=COMO_SUPO_CHOICES, blank=True,
        help_text='Lo responde al publicar su perfil (opcional).',
    )
    whatsapp = models.CharField(max_length=30, blank=True)
    referral_code = models.CharField(max_length=12, unique=True, blank=True)
    referred_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name='referrals'
    )
    spam_flag = models.BooleanField(default=False, help_text='El registro disparó el filtro antispam.')
    spam_reasons = models.CharField(max_length=200, blank=True)
    created_ip = models.GenericIPAddressField(null=True, blank=True)
    # 16-12-2026 — Correo "Tu semana en ServiPlace" (accounts/correo_semanal.py).
    # Viene marcado; se baja con un clic desde el propio correo o desde el panel.
    correo_semanal = models.BooleanField('recibe el resumen semanal por correo', default=True)
    # 28-12-2026 — Programa de referidos (accounts/referidos.py): cuando ESTA cuenta,
    # la invitada, tiene su WhatsApp confirmado, quien la invitó gana días de
    # destacado. La fecha marca que ese premio ya se dio: uno por invitado.
    premio_referido_en = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'perfil de usuario'
        verbose_name_plural = 'perfiles de usuarios'

    def __str__(self):
        return f'Perfil de {self.user.username}'

    def save(self, *args, **kwargs):
        if not self.referral_code:
            self.referral_code = uuid.uuid4().hex[:12].upper()
        super().save(*args, **kwargs)

    @property
    def referral_url(self):
        from django.urls import reverse
        return f"{reverse('core:home')}?ref={self.referral_code}"


class LoginAttempt(models.Model):
    """Un intento FALLIDO de login, por IP.

    05-09-2026 — `LoginThrottledView` ya contaba estos intentos para frenar la
    fuerza bruta (N fallos por IP en M minutos → 429), pero el modelo nunca se
    escribió: la sesión autónoma dejó la vista y las settings, no la tabla, y
    la importación tumbaba el arranque entero.

    Solo se guardan los FALLIDOS: un login correcto no deja rastro acá, así que
    la tabla no crece con el uso normal. Y solo IP + usuario intentado: nunca
    la contraseña.
    """
    ip = models.GenericIPAddressField(db_index=True)
    username = models.CharField(max_length=150, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.ip} · {self.username or "?"} · {self.created_at:%d-%m %H:%M}'


class ResumenSemanal(models.Model):
    """Un correo "Tu semana en ServiPlace" (16-12-2026, accounts/correo_semanal.py).

    Una fila por persona y semana (restricción única): aunque el disparador
    corra varias veces el mismo lunes, sale un solo correo (C2). Igual que
    HistoriaDiaria, `enviando_desde` se guarda ANTES de llamar al servicio de
    correo: si gunicorn recicla el proceso a mitad del envío, el intento queda
    contado y nadie lo repite mientras tanto. Pasado ENVIANDO_MAXIMO se da por
    cortado y se puede reintentar, hasta MAX_INTENTOS (C7).
    """
    SEMANAL = 'semanal'
    MENSUAL = 'mensual'
    TIPOS = [
        (SEMANAL, 'Sus números de la semana'),
        (MENSUAL, 'Un mes en cero: una mejora para su ficha'),
    ]
    MAX_INTENTOS = 3
    ENVIANDO_MAXIMO = timedelta(minutes=10)

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='resumenes_semanales')
    semana = models.DateField(help_text='Lunes de la semana que se informa.')
    tipo = models.CharField(max_length=10, choices=TIPOS, default=SEMANAL)
    visitas = models.PositiveIntegerField(default=0)
    clics = models.PositiveIntegerField(default=0)
    intentos = models.PositiveSmallIntegerField(default=0)
    error = models.TextField(blank=True)
    enviando_desde = models.DateTimeField(null=True, blank=True)
    enviado_en = models.DateTimeField(null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-semana', 'user_id')
        constraints = [models.UniqueConstraint(fields=['user', 'semana'], name='un_resumen_por_semana')]
        verbose_name = 'resumen semanal'
        verbose_name_plural = 'resúmenes semanales'

    def __str__(self):
        return f'{self.user} · semana del {self.semana:%d-%m-%Y}'

    def enviandose(self, ahora=None):
        ahora = ahora or timezone.now()
        return (self.enviado_en is None and self.enviando_desde is not None
                and ahora - self.enviando_desde < self.ENVIANDO_MAXIMO)


class TrabajoReportado(models.Model):
    """La respuesta a "Te salió algún trabajo por ServiPlace?" (19-12-2026).

    Los chats de WhatsApp no se ven: el único que sabe si una visita terminó en
    una pega es el profesional. Se le pregunta en el correo del lunes y en "Tu
    semana" del panel, con un toque y sin iniciar sesión (link firmado,
    accounts/correo_semanal.py). Una fila por persona y semana: si vuelve a
    tocar, se cambia la respuesta, no se suma otra.
    """
    UNO = 'uno'
    VARIOS = 'varios'
    NO_SE_CONCRETO = 'no_concreto'
    NADIE = 'nadie'
    RESPUESTAS = [
        (UNO, 'Sí, 1'),
        (VARIOS, 'Sí, 2 o más'),
        (NO_SE_CONCRETO, 'Me escribieron, no se concretó'),
        (NADIE, 'Nadie me escribió'),
    ]
    # "2 o más" se cuenta como 2: es el piso, no un promedio inventado.
    TRABAJOS = {UNO: 1, VARIOS: 2}

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='trabajos_reportados')
    semana = models.DateField(help_text='Lunes de la semana por la que se pregunta.')
    respuesta = models.CharField(max_length=12, choices=RESPUESTAS)
    creada = models.DateTimeField(auto_now_add=True)
    actualizada = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('-semana', 'user_id')
        constraints = [models.UniqueConstraint(fields=['user', 'semana'], name='un_trabajo_reportado_por_semana')]
        verbose_name = 'trabajo reportado'
        verbose_name_plural = 'trabajos reportados'

    def __str__(self):
        return f'{self.user} · semana del {self.semana:%d-%m-%Y}: {self.get_respuesta_display()}'
