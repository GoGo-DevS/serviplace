from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth.decorators import login_required
from django.contrib.auth import views as auth_views
from django.contrib.auth.views import LoginView
from django.core.cache import cache
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from core.antispam import excede_limite_ip, ip_cliente
from directory import destacar, instagram, reclamos, resenas
from directory.forms import ProviderReportForm
from directory import contenido
from directory.models import (CarruselPublicado, CompraDestacado, HistoriaDiaria, HistoriaInstagram, Provider,
                              ProviderReport, Resena)
from leads.models import LeadEvent
from leads.registro import registrar

from .cv import ACEPTA, CVIlegible, extraer_texto, proponer_perfil
from .forms import LoginForm, ProviderForm, RegisterForm, formatear_telefono, MAX_FOTOS
from . import correo_semanal, invitar, referidos
from .models import LoginAttempt, ResumenSemanal, TrabajoReportado, UserProfile


class LoginThrottledView(LoginView):
    """Login con freno de fuerza bruta: N fallos por IP en M minutos → se bloquea la ventana."""

    template_name = 'accounts/login.html'
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def _bloqueado(self):
        ip = ip_cliente(self.request)
        if not ip:
            return False
        desde = timezone.now() - timezone.timedelta(minutes=settings.LOGIN_VENTANA_MINUTOS)
        return LoginAttempt.objects.filter(ip=ip, created_at__gte=desde).count() >= settings.LOGIN_MAX_INTENTOS

    def post(self, request, *args, **kwargs):
        if self._bloqueado():
            form = self.get_form_class()(request)
            respuesta = self.render_to_response(self.get_context_data(form=form, bloqueado=True))
            respuesta.status_code = 429
            return respuesta
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form):
        ip = ip_cliente(self.request)
        if ip:
            LoginAttempt.objects.create(ip=ip, username=(form.data.get('username') or '')[:150])
            # Una IP solo sirve mientras dura la ventana del freno: a los 30
            # días se borra (lo dice la política de privacidad).
            LoginAttempt.objects.filter(created_at__lt=timezone.now() - timezone.timedelta(days=30)).delete()
        return super().form_invalid(form)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.setdefault('bloqueado', False)
        ctx['page_title'] = 'Iniciar sesión | ServiPlace'
        ctx['robots'] = 'noindex'
        ctx['ventana_minutos'] = settings.LOGIN_VENTANA_MINUTOS
        return ctx


@never_cache  # una copia vieja de esta página trae un token CSRF vencido: 403 al enviar
def register(request):
    ref_code = request.GET.get('ref', '') or request.POST.get('ref', '')
    if request.user.is_authenticated:
        # 28-12-2026: la invitación a reclamar lleva al registro con ?next= a
        # "Reclamar"; si quien la abre ya tiene cuenta, va directo ahí.
        siguiente = request.GET.get('next', '')
        if siguiente and url_has_allowed_host_and_scheme(
                siguiente, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
            return redirect(siguiente)
        # Quien ya creó la cuenta pero no alcanzó a publicar sigue en el paso 2.
        if not Provider.objects.filter(owner=request.user).exists():
            return redirect('accounts:provider_create')
        return redirect('accounts:dashboard')

    if request.method == 'POST':
        form = RegisterForm(request.POST, request.FILES)
        ip = ip_cliente(request)
        limite, minutos = settings.LIMITE_REGISTROS_POR_IP
        if excede_limite_ip(UserProfile, ip, limite, minutos):
            form.add_error(None, 'Demasiados registros desde esta conexión. Intenta más tarde.')
        elif form.is_valid():
            spam, motivos = form.evaluar_spam()
            user = form.save()
            profile, _ = UserProfile.objects.get_or_create(user=user)
            profile.whatsapp = form.cleaned_data.get('whatsapp', '')
            profile.created_ip = ip
            profile.spam_flag = spam
            profile.spam_reasons = motivos
            if ref_code:
                referrer_profile = UserProfile.objects.filter(referral_code=ref_code.upper()).first()
                if referrer_profile and referrer_profile.user != user:
                    profile.referred_by = referrer_profile.user
            profile.save()
            login(request, user)
            registrar(request, LeadEvent.SIGNUP_DONE, origen='register')
            request.session['ga4_eventos'] = request.session.get('ga4_eventos', []) + ['sign_up']
            if form.cv_texto:
                _guardar_borrador_cv(request, form.cv_texto)
            elif form.cv_error:
                request.session['cv_error'] = f'Tu cuenta quedó creada, pero no pudimos leer tu CV. {form.cv_error}'
            messages.success(request, 'Tu cuenta quedó creada. Ahora arma tu ficha: es el paso 2 de 2.')
            next_url = request.GET.get('next') or request.POST.get('next')
            # `startswith('/')` dejaba pasar `//sitio-ajeno.com`, que el
            # navegador lee como otro dominio: una redirección abierta justo
            # después de crear la cuenta, el momento en que más se confía.
            if next_url and url_has_allowed_host_and_scheme(
                next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
            ):
                return redirect(next_url)
            return redirect('accounts:provider_create')
    else:
        form = RegisterForm()
        registrar(request, LeadEvent.SIGNUP_STARTED, origen=request.GET.get('desde', 'register')[:40])

    return render(request, 'accounts/register.html', {
        'form': form,
        'ref_code': ref_code,
        'next': request.GET.get('next', ''),
        'page_title': 'Crear cuenta gratis | ServiPlace',
        'meta_description': 'Crea tu cuenta en ServiPlace y publica tu servicio gratis en tu comuna.',
        'robots': 'noindex',
    })


@login_required
def dashboard(request):
    my_providers = Provider.objects.filter(owner=request.user).select_related('category', 'commune').prefetch_related(
        'otras_categorias', 'images', 'comunas_atendidas')  # images: la versión de la historia de Instagram las cuenta
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    claims = ProviderReport.objects.filter(claimant=request.user, kind=ProviderReport.CLAIM).select_related('provider')
    total_views = sum(p.views_count for p in my_providers)
    total_clicks = sum(p.whatsapp_clicks_count for p in my_providers)
    tiene_verificado = any(p.is_verified for p in my_providers)
    # 16-12-2026 — Los mismos números que su correo del lunes (accounts/correo_semanal.py).
    tu_semana = correo_semanal.numeros_de(list(my_providers)) if my_providers else None

    return render(request, 'accounts/dashboard.html', {
        'my_providers': my_providers,
        'profile': profile,
        'tu_semana': tu_semana,
        # 28-12-2026: el programa de referidos con premio (accounts/referidos.py).
        'referidos': referidos.resumen(request.user),
        'url_referido': referidos.url_referido(profile),
        'destacadas': [p for p in my_providers if p.destacado_vigente and p.destacado_hasta],
        'claims': claims,
        'total_views': total_views,
        'total_clicks': total_clicks,
        'tiene_verificado': tiene_verificado,
        'page_title': 'Mi cuenta | ServiPlace',
        'robots': 'noindex',
    })


# ---- Correo semanal (16-12-2026; ver accounts/correo_semanal.py) ---------

@login_required
@require_POST
def correo_preferencia(request):
    """Desde su panel: recibir o no el resumen de los lunes."""
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    profile.correo_semanal = request.POST.get('recibir') == '1'
    profile.save(update_fields=['correo_semanal'])
    messages.success(request, 'Listo: cada lunes te llega el resumen de tu semana.' if profile.correo_semanal
                     else 'Listo: ya no te llega el resumen por correo.')
    return redirect(reverse('accounts:dashboard') + '#tu-semana')


@csrf_exempt  # Gmail y Yahoo dan de baja con un POST sin cookie (RFC 8058): la llave es el link firmado
@never_cache
def correo_baja(request, token):
    """Baja con un clic, sin iniciar sesión (C3). Abrir el link no da de baja:
    lo hace el botón, para que un antivirus que revisa los links no la dispare."""
    pk = correo_semanal.usuario_de_token(token)
    if pk is None:
        raise Http404
    user = get_object_or_404(get_user_model(), pk=pk)
    hecho = request.method == 'POST'
    if hecho:
        UserProfile.objects.update_or_create(user=user, defaults={'correo_semanal': False})
    return render(request, 'accounts/correo_baja.html', {
        'hecho': hecho, 'page_title': 'Resumen semanal | ServiPlace', 'robots': 'noindex',
    })


@csrf_exempt  # viene de un correo, sin cookie: la llave es el link firmado
@never_cache
def trabajo_respuesta(request, token, respuesta):
    """ "Te salió algún trabajo por ServiPlace?" con un toque (19-12-2026).

    Abrir el link no guarda nada: la página se envía sola con JS. Así un
    antivirus o el visor de Outlook, que abren todos los links del correo sin
    ejecutar JS, no marcan las cuatro respuestas. Sin JS, queda el botón."""
    datos = correo_semanal.de_token_trabajo(token)
    textos = dict(TrabajoReportado.RESPUESTAS)
    if datos is None or respuesta not in textos:
        raise Http404
    pk, lunes = datos
    user = get_object_or_404(get_user_model(), pk=pk)
    guardada = request.method == 'POST'
    if guardada:
        TrabajoReportado.objects.update_or_create(user=user, semana=lunes, defaults={'respuesta': respuesta})
    return render(request, 'accounts/trabajo_respuesta.html', {
        'guardada': guardada, 'respuesta': respuesta, 'texto': textos[respuesta],
        'semana': correo_semanal.texto_semana(lunes),
        'otras': [o for o in correo_semanal.opciones_trabajo(pk, lunes) if o['respuesta'] != respuesta],
        'page_title': 'Tu semana | ServiPlace', 'robots': 'noindex',
    })


class ClaveOlvidada(auth_views.PasswordResetView):
    """Recuperar la contraseña por correo (19-12-2026).

    Hasta hoy se pedía por WhatsApp y Diego la cambiaba a mano en el admin
    (login.html, 11-11-2026): el sitio no mandaba correos. Desde el 16-12 sí
    (Brevo). Responde lo mismo exista o no el correo, para no revelar quién
    tiene cuenta, y corta a LIMITE pedidos por IP y hora: cada correo gasta
    del cupo diario de Brevo que comparte el resumen semanal."""
    LIMITE = 5
    template_name = 'accounts/clave_olvide.html'
    email_template_name = 'accounts/correo/clave.txt'
    subject_template_name = 'accounts/correo/clave_asunto.txt'
    success_url = reverse_lazy('accounts:clave_enviada')
    extra_context = {'page_title': 'Recuperar tu contraseña | ServiPlace', 'robots': 'noindex'}

    @property
    def extra_email_context(self):
        # El link del correo sale de SITE_URL, no del Host que llega en la peticion.
        return {'sitio': settings.SITE_URL}

    def form_valid(self, form):
        llave = f'clave-olvidada:{ip_cliente(self.request)}'
        pedidos = cache.get(llave, 0)
        if pedidos >= self.LIMITE:
            return redirect(self.success_url)
        cache.set(llave, pedidos + 1, 60 * 60)
        return super().form_valid(form)


@login_required
def correo_semanal_ensayo(request):
    """El ensayo del correo del lunes: a quién le llegaría, con qué números y
    por qué no a los demás, sin mandar nada. Con ?usuario=<id>, el correo tal
    cual lo recibiría esa persona. Solo el equipo."""
    if not request.user.is_staff:
        raise Http404
    lunes, planes = correo_semanal.armar()
    usuario = request.GET.get('usuario')
    if usuario:
        plan = next((p for p in planes if str(p.user.pk) == usuario), None)
        if plan is None:
            raise Http404
        plan.tipo = plan.tipo or ResumenSemanal.SEMANAL  # la vista previa, aunque esta semana no le toque
        respuesta = render(request, 'accounts/correo/semanal.html', correo_semanal.contexto(plan, lunes))
        respuesta['X-Robots-Tag'] = 'noindex'
        return respuesta
    planes.sort(key=lambda p: (not p.por_enviar, not p.tipo, -(p.visitas + p.clics), p.user.pk))
    return render(request, 'accounts/correo_semanal.html', {
        'planes': [{'plan': p, 'asunto': correo_semanal.asunto(p) if p.tipo else ''} for p in planes],
        'semana': correo_semanal.texto_semana(lunes),
        'por_enviar': sum(1 for p in planes if p.por_enviar),
        'listo': correo_semanal.correo_listo(), 'prendido': settings.CORREO_SEMANAL,
        'con_servidor': bool(settings.EMAIL_HOST), 'remitente': settings.DEFAULT_FROM_EMAIL,
        'page_title': 'Correo semanal | ServiPlace', 'robots': 'noindex',
    })


# ---- CV que llena el perfil (18-10-2026; ver accounts/cv.py) -------------

def _guardar_borrador_cv(request, texto):
    """Lo que se leyó del CV queda en la sesión hasta que publica. El texto
    completo del CV no se guarda: solo los campos que se le proponen."""
    request.session['cv_borrador'] = proponer_perfil(texto)
    request.session.pop('cv_error', None)
    request.session['ga4_eventos'] = request.session.get('ga4_eventos', []) + ['cv_leido']


def _marcar_desde_cv(form, borrador):
    """Los campos que llenó el CV se ven distintos, para revisarlos."""
    for nombre in borrador:
        if nombre in form.fields:
            widget = form.fields[nombre].widget
            widget.attrs['class'] = f"{widget.attrs.get('class', '')} desde-cv".strip()


@login_required
@require_POST
def leer_cv(request):
    archivo = request.FILES.get('cv')
    try:
        if not archivo:
            raise CVIlegible('Elige el archivo de tu CV (PDF o Word).')
        _guardar_borrador_cv(request, extraer_texto(archivo))
    except CVIlegible as error:
        request.session['cv_error'] = str(error)
    return redirect('accounts:provider_create')


@login_required
def provider_create(request):
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    borrador = request.session.get('cv_borrador') or {}
    # Se pregunta una vez por cuenta: quien ya respondió no la ve en un segundo perfil.
    preguntar = not profile.como_supo
    if request.method == 'POST':
        form = ProviderForm(request.POST, request.FILES, preguntar_como_supo=preguntar)
        ip = ip_cliente(request)
        limite, minutos = settings.LIMITE_PERFILES_POR_IP
        if excede_limite_ip(Provider, ip, limite, minutos):
            form.add_error(None, 'Demasiadas publicaciones desde esta conexión. Intenta más tarde.')
        elif form.is_valid():
            spam, motivos = form.evaluar_spam()
            provider = form.save(commit=False)
            provider.owner = request.user
            provider.data_status = Provider.AUTHORIZED
            provider.claimed_at = timezone.now()
            provider.created_ip = ip
            provider.source_name = 'autoservicio'
            # Se GUARDA aunque parezca spam: queda oculto con la marca hasta que alguien lo mire.
            provider.spam_flag = spam or profile.spam_flag
            provider.spam_reasons = motivos or ('cuenta_marcada' if profile.spam_flag else '')
            provider.is_active = not provider.spam_flag
            if provider.spam_flag:
                provider.hidden_at = timezone.now()
                provider.moderation_note = 'Retenido por el filtro antispam al publicar.'
            provider.save()
            form.save_m2m()  # los otros rubros: con commit=False no se guardan solos
            form.guardar_fotos(provider)
            if preguntar and form.cleaned_data.get('como_supo'):
                profile.como_supo = form.cleaned_data['como_supo']
                profile.save(update_fields=['como_supo'])
            request.session.pop('cv_borrador', None)
            if provider.is_active:
                request.session['ga4_eventos'] = request.session.get('ga4_eventos', []) + ['publicar_perfil']
                registrar(request, LeadEvent.PROFILE_PUBLISHED, origen='provider_create', provider=provider,
                          category_slug=provider.category.slug, commune_slug=provider.commune.slug,
                          group=provider.category.group)
            if provider.spam_flag:
                messages.info(request, 'Recibimos tu perfil. Quedó en revisión y lo publicaremos apenas lo mire una persona.')
            else:
                messages.success(request, f'Listo: "{provider.business_name}" ya está publicado. '
                                          'Compártelo en tu historia de Instagram y confirma tu WhatsApp con el botón de tu perfil.')
                if provider.is_active:
                    # 09-12-2026 (Diego): "hay que guiar al usuario que cuando se
                    # inscriba comparta la tarjeta en IG". La ficha le abre una
                    # sola vez el cuadro de la historia, al llegar recién publicada.
                    request.session['recien_publicada'] = provider.slug
            return redirect(provider.get_absolute_url() if provider.is_active else 'accounts:dashboard')
    else:
        inicial = dict(borrador)
        # El WhatsApp que dio al registrarse, si el CV no traía uno.
        if profile.whatsapp and 'whatsapp_number' not in inicial:
            inicial['whatsapp_number'] = formatear_telefono(profile.whatsapp)
            inicial.setdefault('phone', inicial['whatsapp_number'])
        form = ProviderForm(initial=inicial, preguntar_como_supo=preguntar)
    _marcar_desde_cv(form, borrador)

    return render(request, 'accounts/provider_form.html', {
        'form': form,
        'is_create': True,
        'max_fotos': MAX_FOTOS,
        'cv_campos': [form.fields[n].label for n in form.fields if n in borrador],
        'cv_error': request.session.pop('cv_error', ''),
        'cv_acepta': ACEPTA,
        'page_title': 'Publicar mi servicio gratis | ServiPlace',
        'robots': 'noindex',
    })


@login_required
def provider_edit(request, slug):
    # 19-12-2026: el staff tambien entra, para arreglar fichas mal escritas
    # (un nombre que es una frase entera, comas pegadas) sin pasar por el admin.
    duenio = {} if request.user.is_staff else {'owner': request.user}
    provider = get_object_or_404(Provider, slug=slug, **duenio)
    if request.method == 'POST':
        form = ProviderForm(request.POST, request.FILES, instance=provider)
        if form.is_valid():
            form.save()
            form.guardar_fotos(provider)
            messages.success(request, 'Perfil actualizado.')
            return redirect(provider.get_absolute_url() if provider.is_active else 'accounts:dashboard')
    else:
        form = ProviderForm(instance=provider)

    return render(request, 'accounts/provider_form.html', {
        'form': form,
        'provider': provider,
        'is_create': False,
        'max_fotos': MAX_FOTOS,
        'page_title': f'Editar {provider.business_name} | ServiPlace',
        'robots': 'noindex',
    })


@login_required
def comprobaciones(request):
    """Donde Diego da los sellos (30-10-2026). WhatsApp: el dueño manda desde
    su número un mensaje con su código al WhatsApp de ServiPlace; aquí se
    confirma después de ver en el chat que llegó desde ESE número. Salud y SEC:
    se revisan en el registro público, con el enlace a mano."""
    if not request.user.is_staff:
        raise Http404  # no se anuncia que existe
    campos = {'whatsapp': 'whatsapp_confirmado_en', 'salud': 'registro_salud_comprobado_en',
              'sec': 'licencia_sec_comprobada_en'}
    if request.method == 'POST':
        # 21-12-2026: reseñas por aprobar y pagos de destacado por confirmar.
        if request.POST.get('accion', '').startswith('resena_'):
            resenas.moderar(request)
            return redirect(f'{reverse("accounts:comprobaciones")}#resenas')
        if request.POST.get('accion', '').startswith('destacado_'):
            destacar.confirmar_desde_comprobaciones(request)
            return redirect(f'{reverse("accounts:comprobaciones")}#destacados')
        campo = campos.get(request.POST.get('sello', ''))
        provider = Provider.objects.filter(pk=request.POST.get('perfil', '0') or 0).first() \
            if (request.POST.get('perfil') or '').isdigit() else None
        if request.POST.get('accion') == 'publicar' and provider and provider.owner_id:
            # Una ficha retenida por el antispam (o apagada) que Diego revisó y
            # es de una persona real. Se publica y se le quita la marca a la cuenta.
            nota = f'{provider.moderation_note}\nPublicada a mano por {request.user.username} el {timezone.localdate():%d-%m-%Y}.'.strip()
            Provider.objects.filter(pk=provider.pk).update(is_active=True, spam_flag=False, hidden_at=None,
                                                           moderation_note=nota)
            UserProfile.objects.filter(user_id=provider.owner_id).update(spam_flag=False)
            messages.success(request, f'Publicada: {provider.business_name}.')
            return redirect('accounts:comprobaciones')
        if request.POST.get('sello') == 'verificado' and provider and provider.owner_id:
            # 11-11-2026: la página "Hazte verificado" promete "tus datos fueron
            # revisados y confirmados por el equipo". Se verifica a mano, ficha
            # por ficha, y solo con el WhatsApp ya confirmado.
            dar = request.POST.get('accion') != 'quitar'
            if dar and not provider.whatsapp_confirmado:
                messages.error(request, f'{provider.business_name}: primero confirma su WhatsApp.')
            else:
                Provider.objects.filter(pk=provider.pk).update(is_verified=dar)
                messages.success(request, f'{"Verificado" if dar else "Quitado el verificado"}: {provider.business_name}.')
            return redirect('accounts:comprobaciones')
        if request.POST.get('accion') == 'historia_del_dia':
            # 11-12-2026: el botón de "Historia del día", por si el reloj no llamó.
            _avisar_historia_del_dia(request)
            return redirect(reverse('accounts:comprobaciones') + '#historia-del-dia')
        if request.POST.get('accion') == 'carrusel':
            # 27-12-2026: publica ya el siguiente carrusel del feed.
            _avisar_carrusel(request)
            return redirect(reverse('accounts:comprobaciones') + '#carruseles')
        if request.POST.get('accion') == 'historia' and provider:
            # El botón de "Historias de Instagram por publicar": reintenta aunque
            # ya se hayan gastado los intentos automáticos.
            _avisar_historia(request, provider, forzar=True)
            return redirect('accounts:comprobaciones')
        if campo and provider:
            dar = request.POST.get('accion') != 'quitar'
            Provider.objects.filter(pk=provider.pk).update(**{campo: timezone.now() if dar else None})
            messages.success(request, f'{"Listo" if dar else "Quitado"}: {provider.business_name}.')
            if campo == 'whatsapp_confirmado_en' and dar:
                # 28-12-2026: si esta persona llegó con el enlace de un colega,
                # el colega gana sus días de destacado (accounts/referidos.py).
                premio = referidos.premiar(Provider.objects.get(pk=provider.pk))
                if premio:
                    quien, fichas = premio
                    messages.success(request, f'Referido: {quien.username} gana {referidos.DIAS_POR_REFERIDO} días '
                                              f'de destacado ({", ".join(f.business_name for f in fichas)}).')
                # 09-12-2026: confirmar el WhatsApp es cuando Diego ya miró la
                # ficha; si el profesional lo autorizó, su historia sale ahora.
                _avisar_historia(request, Provider.objects.get(pk=provider.pk))
                # 16-12-2026: y queda a un clic el mensaje para avisarle (abajo).
                return redirect(f'{reverse("accounts:comprobaciones")}?avisar={provider.pk}#avisar')
        return redirect('accounts:comprobaciones')

    publicos = Provider.objects.publicos().select_related('commune').order_by('-created_at')
    # 11-11-2026: Manitos Curiosas se registró, el 502 le cortó el guardado y no
    # aparecía en ninguna parte: esta página solo listaba fichas públicas. Aquí
    # sale quien se registró en los últimos 30 días y no tiene ficha pública:
    # sin ficha, con una a medias o retenida por el antispam.
    sin_ficha = (get_user_model().objects
                 .filter(date_joined__gte=timezone.now() - timezone.timedelta(days=30), is_staff=False)
                 .exclude(pk__in=Provider.objects.publicos().values('owner_id'))
                 .select_related('profile')
                 .prefetch_related('providers')
                 .order_by('-date_joined'))
    avisar = None
    if (request.GET.get('avisar') or '').isdigit():
        confirmado = (Provider.objects.publicos().filter(pk=request.GET['avisar'], whatsapp_confirmado_en__isnull=False)
                      .select_related('category', 'commune').first())
        numero = _wa_digitos(confirmado.whatsapp_number) if confirmado else ''
        if numero:
            texto = mensaje_whatsapp_confirmado(confirmado)
            avisar = {'p': confirmado, 'texto': texto,
                      'url': f'https://wa.me/{numero}?{urlencode({"text": texto})}'}
    return render(request, 'accounts/comprobaciones.html', {
        'avisar': avisar,
        'sin_ficha': [
            {'u': u, 'fichas': list(u.providers.all()),
             'wa': _wa_digitos(getattr(getattr(u, 'profile', None), 'whatsapp', ''))}
            for u in sin_ficha
        ],
        # 28-12-2026: el CV ya llena el formulario solo (accounts/cv.py); pedirlo
        # es lo que menos le cuesta a quien se quedó a medias. Sin "¿" (regla de Diego).
        'texto_ayuda': ('Hola, cómo estás? Soy Diego, de ServiPlace. Vi que te registraste pero tu ficha '
                        'no quedó publicada. Si quieres, mándame por acá tu CV o un par de fotos de tus '
                        'trabajos, me cuentas en qué comuna atiendes y te la dejo lista yo, gratis.'),
        'whatsapp': [
            {'p': p, 'numero': formatear_telefono(p.whatsapp_number)}
            for p in publicos.filter(whatsapp_confirmado_en__isnull=True)
        ],
        'salud': publicos.exclude(health_registry='').filter(registro_salud_comprobado_en__isnull=True),
        'sec': publicos.exclude(licencia_sec='').filter(licencia_sec_comprobada_en__isnull=True),
        'por_verificar': publicos.filter(is_verified=False).select_related('category')
                                 .annotate(n_fotos=Count('images')).order_by('-created_at'),
        'recientes': publicos.filter(
            Q(whatsapp_confirmado_en__isnull=False) | Q(registro_salud_comprobado_en__isnull=False)
            | Q(licencia_sec_comprobada_en__isnull=False) | Q(is_verified=True)).order_by('-updated_at')[:30],
        'ig_conectado': instagram.configurado(),
        'historias_pendientes': (publicos.filter(historia_ig_autorizada=True, whatsapp_confirmado_en__isnull=False)
                                 .exclude(historia_ig__media_id__gt='').select_related('historia_ig')),
        'historias_publicadas': (HistoriaInstagram.objects.exclude(media_id='').select_related('provider')
                                 .order_by('-publicada_en')[:10]),
        'turnos_de_hoy': _turnos_de_hoy(),
        'historias_del_dia': HistoriaDiaria.objects.exclude(fecha=timezone.localdate())
                                                   .select_related('provider')[:10],
        'carrusel_siguiente': _carrusel_siguiente(),
        'carruseles_publicados': CarruselPublicado.objects.exclude(media_id='')[:10],
        'carruseles_que_quedan': sum(1 for c in contenido.CARRUSELES if c['slug'] not in set(
            CarruselPublicado.objects.exclude(media_id='').values_list('slug', flat=True))),
        'carruseles_activos': settings.IG_CARRUSELES,
        'resenas_por_revisar': Resena.objects.filter(estado=Resena.PENDIENTE).select_related('provider'),
        'compras_pendientes': CompraDestacado.objects.filter(estado=CompraDestacado.PENDIENTE)
                                                     .select_related('provider'),
        'destacados_pagados': CompraDestacado.objects.filter(estado=CompraDestacado.PAGADA)
                                                     .select_related('provider')[:10],
        'hoy': timezone.localdate(),
        'siguiente_del_dia': (instagram.candidatas_del_dia() or [None])[0],
        'dias_entre_historias': instagram.DIAS_ENTRE_HISTORIAS,
        'horario_del_dia': instagram.HORARIO_DEL_DIA,
        'turnos': instagram.TURNOS,
        'url_reloj': request.build_absolute_uri(
            reverse('directory:historia_del_dia_reloj', args=[instagram.clave_del_reloj()])),
        'url_rnpi': 'https://rnpi.superdesalud.gob.cl/',
        'url_sec': 'https://www.chileatiende.gob.cl/fichas/67276-buscador-de-instaladores-electricos-y-de-gas-autorizados-por-la-sec',
        'page_title': 'Comprobaciones | ServiPlace',
        'robots': 'noindex',
    })


def _avisar_historia(request, provider, forzar=False):
    """Publica la historia de Instagram si corresponde y dice en pantalla cómo salió.
    En producción va en segundo plano (el video tarda más que una petición): el
    aviso dice que partió y el resultado aparece en esta misma página."""
    if settings.IG_PUBLICAR_EN_HILO:
        motivo = instagram.motivo_para_no_publicar(provider)
        if motivo:
            if forzar:
                messages.error(request, f'{provider.business_name}: {motivo}.')
            return
        instagram.publicar_en_segundo_plano(provider.pk, forzar=forzar)
        messages.info(request, f'Publicando la historia de {provider.business_name} en Instagram. '
                               'En uno o dos minutos recarga esta página: queda en "Últimas publicadas" '
                               'o, si falla, con el error en su fila.')
        return
    historia, ahora = instagram.publicar_historia(provider, forzar=forzar)
    if historia is None:
        if forzar:
            messages.error(request, f'{provider.business_name}: {instagram.motivo_para_no_publicar(provider)}.')
        return
    if ahora:
        mencion = f'con @{historia.con_mencion}' if historia.con_mencion else 'sin mención'
        messages.success(request, f'Historia publicada en Instagram, {mencion}: {provider.business_name}.')
        if historia.error:
            messages.warning(request, historia.error)
    elif not historia.publicada:
        messages.error(request, f'No se pudo publicar la historia de {provider.business_name}: {historia.error}')


def mensaje_whatsapp_confirmado(provider):
    """Lo que Diego le manda al profesional al confirmarle el WhatsApp (16-12-2026).

    Diego: "un mensaje que induzca a que comparta en IG y nos etiquete". Lleva
    su imagen de historia lista para subir y el link de su ficha para el
    sticker de enlace. Solo dice lo que el sistema hace: el sello existe, el
    WhatsApp confirmado sube en los listados (ProviderQuerySet.por_confianza) y
    la historia en @serviplace.cl sale sola si marcó la casilla.
    """
    # 16-12-2026, primer envío real: "Hola Casa!" (su nombre de contacto era el
    # del negocio) y WhatsApp Web se comió el emoji del link. Si el primer nombre
    # también está en el nombre del negocio, no se sabe si es una persona: "Hola!".
    # Y sin emojis: el link wa.me no los lleva bien.
    nombre = (provider.contact_name or '').split()[:1]
    negocio = provider.business_name.lower().split()
    saludo = f'Hola {nombre[0]}!' if nombre and nombre[0].lower() not in negocio else 'Hola!'
    lineas = [f'{saludo} Gracias por escribirnos. Tu WhatsApp ya quedó confirmado en ServiPlace: '
              f'tu ficha lleva el sello y sale antes en los listados.']
    if provider.historia_ig_autorizada:
        usuario = provider.usuario_instagram
        lineas.append('Además, tu ficha va a salir en las historias de @serviplace.cl'
                      + (f' con tu @{usuario} etiquetado.' if usuario else '.'))
    else:
        editar = reverse('accounts:provider_edit', args=[provider.slug])
        lineas.append('Si quieres que también la publiquemos en las historias de @serviplace.cl, '
                      f'marca la casilla de Instagram al editar tu ficha: {settings.SITE_URL}{editar}')
    lineas.append('Te dejo tu imagen para que la subas a tu historia. Etiquétanos @serviplace.cl y la '
                  f'compartimos en la nuestra:\n{settings.SITE_URL}{provider.url_historia}')
    lineas.append(f'Para el sticker de enlace, usa este link a tu ficha:\n{provider.enlace_historia}')
    return '\n\n'.join(lineas)


def _wa_digitos(numero):
    """'+56 9 1234 5678' o '912345678' -> '56912345678' (para wa.me). Vacío si no sirve."""
    digitos = ''.join(c for c in (numero or '') if c.isdigit())
    if len(digitos) == 9 and digitos.startswith('9'):
        digitos = '56' + digitos
    return digitos if len(digitos) == 11 and digitos.startswith('569') else ''


def _turnos_de_hoy():
    """Los cinco turnos de hoy para comprobaciones: hora, fila (o None) y el tip."""
    filas = {d.turno: d for d in HistoriaDiaria.objects.filter(fecha=timezone.localdate()).select_related('provider')}
    return [{'hora': hora, 'dia': filas.get(i), 'tip': contenido.tip(filas[i].tip) if i in filas and filas[i].tip
             else None} for i, hora in enumerate(instagram.TURNOS)]


def _carrusel_siguiente():
    c = instagram.carrusel_pendiente(forzar=True)
    return {**c, 'laminas': range(1, contenido.total_laminas(c) + 1)} if c else None


def _avisar_carrusel(request):
    if not instagram.configurado():
        messages.error(request, 'Instagram no está conectado.')
        return
    c = instagram.carrusel_pendiente(forzar=True)
    if c is None:
        messages.info(request, 'No hay carrusel para publicar: o se está publicando uno, o ya salieron todos.')
        return
    if settings.IG_PUBLICAR_EN_HILO:
        instagram.publicar_carrusel_en_segundo_plano(forzar=True)
        messages.info(request, f'Publicando el carrusel "{c["titulo"]}". En uno o dos minutos recarga esta página.')
        return
    fila, ahora = instagram.publicar_carrusel(forzar=True)
    if ahora:
        messages.success(request, f'Carrusel publicado: {c["titulo"]}.')
    else:
        messages.error(request, f'El carrusel no salió: {fila.error if fila else "nada que publicar"}.')


def _avisar_historia_del_dia(request):
    if not instagram.configurado():
        messages.error(request, 'Instagram no está conectado.')
        return
    hoy = list(HistoriaDiaria.objects.filter(fecha=timezone.localdate()))
    en_curso = next((d for d in hoy if d.publicandose()), None)
    if en_curso:
        messages.info(request, f'Se está publicando una historia desde las '
                               f'{timezone.localtime(en_curso.publicando_desde):%H:%M}. Recarga en uno o dos minutos.')
        return
    if instagram.turno_pendiente(forzar=True) is None:
        messages.info(request, f'Ya salieron las {len(instagram.TURNOS)} historias de hoy.')
        return
    if settings.IG_PUBLICAR_EN_HILO:
        instagram.publicar_del_dia_en_segundo_plano(forzar=True)
        messages.info(request, 'Publicando la historia del día. En uno o dos minutos recarga esta página.')
        return
    dia, ahora = instagram.publicar_historia_del_dia(forzar=True)
    if ahora:
        messages.success(request, f'Historia del día publicada: {dia.provider or contenido.tip(dia.tip)["titulo"]}.')
    else:
        messages.error(request, f'La historia del día no salió: {dia.error if dia else "Instagram no está conectado"}.')


@login_required
def historias(request):
    """La historia de Instagram de cada ficha pública, en una sola página
    (03-11-2026). Diego las sube a @serviplace.cl una por cliente; cada una
    tiene su cuadro para compartir, descargar y copiar el link del sticker."""
    if not request.user.is_staff:
        raise Http404  # no se anuncia que existe
    fichas = (Provider.objects.publicos()
              .select_related('category', 'commune')
              .prefetch_related('otras_categorias', 'images')
              .order_by('-created_at'))
    return render(request, 'accounts/historias.html', {
        'fichas': fichas,
        'page_title': 'Historias | ServiPlace',
        'robots': 'noindex',
    })


@login_required
def claim_profile(request, slug):
    """
    Reclamar NO asigna el perfil al instante: cualquiera con cuenta podría quedarse con el
    teléfono de un negocio real. Se crea una solicitud que un moderador aprueba en un clic.
    """
    provider = get_object_or_404(Provider, slug=slug, is_active=True)

    if provider.owner is not None:
        messages.error(request, 'Este perfil ya tiene dueño.')
        return redirect(provider.get_absolute_url())

    pendiente = ProviderReport.objects.filter(
        provider=provider, claimant=request.user, kind=ProviderReport.CLAIM, resolved_at__isnull=True
    ).first()

    if request.method == 'POST' and not pendiente:
        form = ProviderReportForm(request.POST)
        ip = ip_cliente(request)
        limite, minutos = settings.LIMITE_REPORTES_POR_IP
        if excede_limite_ip(ProviderReport, ip, limite, minutos):
            form.add_error(None, 'Demasiadas solicitudes desde esta conexión. Intenta más tarde.')
        elif form.is_valid():
            spam, motivos = form.evaluar_spam()
            report = form.save(commit=False)
            report.provider = provider
            report.kind = ProviderReport.CLAIM
            report.claimant = request.user
            report.created_ip = ip
            report.spam_flag = spam
            report.spam_reasons = motivos
            report.save()
            messages.success(request, 'Recibimos tu solicitud. Te confirmamos por WhatsApp o correo apenas la revisemos.')
            return redirect('accounts:dashboard')
    else:
        form = ProviderReportForm(initial={
            'kind': ProviderReport.CLAIM,
            'reporter_name': request.user.get_full_name() or request.user.username,
            'reporter_contact': request.user.email,
            'message': f'Soy el dueño o representante de {provider.business_name}. Pueden confirmarlo escribiéndome al WhatsApp del perfil.',
        })

    return render(request, 'accounts/claim_profile.html', {
        'provider': provider,
        'form': form,
        'pendiente': pendiente,
        'page_title': f'Reclamar perfil de {provider.business_name} | ServiPlace',
        'robots': 'noindex',
    })


def hazte_verificado(request):
    wa_number = settings.DEFAULT_CONTACT_WHATSAPP
    # 02-11-2026: el mensaje decía solo "quiero verificar mi perfil" y Diego no
    # sabía de qué perfil se trataba (le pasó con el primero que se inscribió
    # solo). Si quien lo pide ya tiene perfil, el mensaje dice cuál es y lleva
    # su código: como llega desde su número, con ese mismo mensaje también se
    # le puede confirmar el WhatsApp en /cuenta/comprobaciones/.
    perfil = None
    if request.user.is_authenticated:
        perfil = Provider.objects.publicos().filter(owner=request.user).order_by('is_verified', '-created_at').first()
    if perfil:
        wa_message = f'Hola, quiero verificar mi perfil en ServiPlace: {perfil.business_name}, {settings.SITE_URL}{perfil.get_absolute_url()}'
        if perfil.whatsapp_codigo:
            wa_message += f' Código: {perfil.whatsapp_codigo}'
    else:
        wa_message = 'Hola, quiero verificar mi perfil en ServiPlace.'
    wa_url = f'https://wa.me/{wa_number}?{urlencode({"text": wa_message})}' if wa_number else ''
    return render(request, 'accounts/hazte_verificado.html', {
        'wa_url': wa_url,
        'perfil': perfil,
        'page_title': 'Perfil Verificado | ServiPlace',
        'meta_description': 'Qué es el perfil verificado de ServiPlace, qué incluye y cómo se obtiene.',
    })


# ---- Invitar a reclamar (28-12-2026; ver accounts/invitar.py) -------------

@login_required
def invitar_reclamar(request):
    """Los perfiles importados de Google Maps, para invitar a sus dueños por
    WhatsApp de a pocos por día, y los reclamos por aprobar. Solo el equipo."""
    if not request.user.is_staff:
        raise Http404
    categoria = request.GET.get('rubro', '') or request.POST.get('rubro', '')
    comuna = request.GET.get('comuna', '') or request.POST.get('comuna', '')
    filtros = {k: v for k, v in (('rubro', categoria), ('comuna', comuna)) if v}
    volver = reverse('accounts:invitar') + (f'?{urlencode(filtros)}' if filtros else '')
    if request.method == 'POST':
        accion = request.POST.get('accion', '')
        pk = request.POST.get('perfil', '')
        provider = (Provider.objects.filter(pk=pk, owner__isnull=True).select_related('commune').first()
                    if pk.isdigit() else None)
        if accion == 'whatsapp' and provider and not provider.no_contactar:
            url = invitar.url_whatsapp(provider)
            # Se marca al abrir su WhatsApp: así no se le escribe dos veces.
            Provider.objects.filter(pk=provider.pk, invitado_a_reclamar_en__isnull=True).update(
                invitado_a_reclamar_en=timezone.now())
            if url:
                return redirect(url)
            messages.error(request, f'{provider.business_name}: no tiene un celular al que escribirle.')
        elif accion == 'no_contactar' and provider:
            Provider.objects.filter(pk=provider.pk).update(no_contactar=True)
            messages.success(request, f'{provider.business_name}: no se le vuelve a escribir.')
        elif accion == 'aprobar':
            rid = request.POST.get('reclamo', '')
            reporte = (ProviderReport.objects.filter(pk=rid, kind=ProviderReport.CLAIM).select_related(
                'provider', 'claimant').first() if rid.isdigit() else None)
            if reporte and reclamos.aprobar(reporte, request.user):
                messages.success(request, f'Aprobado: {reporte.provider.business_name} ya es de '
                                          f'{reporte.claimant.username} y se ve en el sitio.')
            else:
                messages.error(request, 'Ese reclamo ya estaba resuelto o el perfil ya tiene dueño.')
        return redirect(volver)

    lista, sin_movil = invitar.candidatos(categoria, comuna)
    pendientes = invitar.por_invitar()
    rubros = (pendientes.exclude(category__isnull=True).values('category__slug', 'category__name')
              .annotate(n=Count('id')).order_by('category__name'))
    comunas = (pendientes.values('commune__slug', 'commune__name').annotate(n=Count('id'))
               .order_by('commune__name'))
    invitados = (Provider.objects.filter(invitado_a_reclamar_en__isnull=False)
                 .select_related('category', 'commune', 'owner').order_by('-invitado_a_reclamar_en')[:40])
    reclamos_pendientes = (ProviderReport.objects.filter(kind=ProviderReport.CLAIM, resolved_at__isnull=True,
                                                         provider__owner__isnull=True)
                           .select_related('provider', 'claimant').order_by('created_at'))
    return render(request, 'accounts/invitar.html', {
        'lista': lista[:60], 'total': len(lista), 'sin_movil': sin_movil,
        'rubros': rubros, 'comunas': comunas, 'rubro': categoria, 'comuna': comuna,
        'hoy': invitar.invitados_hoy(), 'tope': invitar.TOPE_DIARIO,
        'invitados': invitados, 'reclamos': reclamos_pendientes,
        'page_title': 'Invitar a reclamar | ServiPlace', 'robots': 'noindex',
    })


@login_required
def invitar_rafaga(request):
    """Modo ráfaga (29-12-2026). Diego: "esto que sea automatizado". Mandarlo
    solo por WhatsApp arriesga el número (Meta bloquea a quien escribe a muchos
    desconocidos), así que el envío lo sigue apretando él, pero sin buscar nada:
    un perfil a la vez, Enter abre su chat con el mensaje escrito, Enter lo manda
    en WhatsApp, Enter acá pasa al siguiente.

    - Queda marcado al confirmar "Ya lo mandé", no al abrir el chat (D-07).
    - El tope del día lo hace cumplir el servidor: pasado el tope no muestra a nadie.
    - "Saltar" lo deja para otro día sin marcarlo.
    """
    if not request.user.is_staff:
        raise Http404
    categoria = request.GET.get('rubro', '') or request.POST.get('rubro', '')
    comuna = request.GET.get('comuna', '') or request.POST.get('comuna', '')
    filtros = {k: v for k, v in (('rubro', categoria), ('comuna', comuna)) if v}
    volver = reverse('accounts:invitar_rafaga') + (f'?{urlencode(filtros)}' if filtros else '')
    dia = timezone.localdate().isoformat()
    saltados = request.session.get('rafaga_saltados', {})
    if saltados.get('dia') != dia:
        saltados = {'dia': dia, 'pks': []}
    if request.method == 'POST':
        accion = request.POST.get('accion', '')
        pk = request.POST.get('perfil', '')
        provider = Provider.objects.filter(pk=pk, owner__isnull=True).first() if pk.isdigit() else None
        if accion == 'enviado' and provider and not provider.no_contactar:
            Provider.objects.filter(pk=provider.pk, invitado_a_reclamar_en__isnull=True).update(
                invitado_a_reclamar_en=timezone.now())
        elif accion == 'saltar' and provider:
            saltados['pks'] = saltados['pks'] + [provider.pk]
            request.session['rafaga_saltados'] = saltados
        elif accion == 'no_contactar' and provider:
            Provider.objects.filter(pk=provider.pk).update(no_contactar=True)
            messages.success(request, f'{provider.business_name}: no se le vuelve a escribir.')
        return redirect(volver)

    lista, _ = invitar.candidatos(categoria, comuna)
    lista = [p for p in lista if p.pk not in saltados['pks']]
    hoy = invitar.invitados_hoy()
    actual = lista[0] if lista and hoy < invitar.TOPE_DIARIO else None
    return render(request, 'accounts/invitar_rafaga.html', {
        'actual': actual, 'quedan': len(lista), 'hoy': hoy, 'tope': invitar.TOPE_DIARIO,
        'numero': invitar.movil_de(actual) if actual else '',
        'texto': invitar.mensaje(actual) if actual else '',
        'url_app': invitar.url_app(actual) if actual else '',
        'url_web': invitar.url_web(actual) if actual else '',
        'rubro': categoria, 'comuna': comuna, 'filtros': urlencode(filtros),
        'page_title': 'Invitar en ráfaga | ServiPlace', 'robots': 'noindex',
    })
