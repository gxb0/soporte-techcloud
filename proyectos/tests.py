import os
import re
import shutil
import tempfile
from pathlib import Path
from datetime import date, timedelta
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import cobro, views_cliente
from .forms import ProyectoForm, normalizar_codigo, normalizar_rut
from .models import (
    Actividad, Comentario, DatosBancarios, Evidencia, Firma, Proyecto, Tramo, ValorUF,
)

# Versión real, antes de que las pruebas la reemplacen por una simulada.
CONSULTAR_MINDICADOR = cobro.consultar_mindicador


class BaseTest(TestCase):
    def setUp(self):
        cache.clear()
        hoy = timezone.localdate()
        simulador = mock.patch(
            "proyectos.cobro.consultar_mindicador",
            return_value={hoy: Decimal("40000"), hoy - timedelta(days=1): Decimal("39990")},
        )
        self.mindicador = simulador.start()
        self.addCleanup(simulador.stop)
        # En las pruebas la descarga "en segundo plano" se hace de inmediato.
        sin_hilo = mock.patch(
            "proyectos.cobro.lanzar_descarga", side_effect=cobro.descargar_uf
        )
        sin_hilo.start()
        self.addCleanup(sin_hilo.stop)
        self.admin = get_user_model().objects.create_user(
            "admin", password="clave-de-prueba", is_staff=True
        )
        self.proyecto = Proyecto.objects.create(
            nombre="Sitio web", cliente="Cliente", valor_hora=25000
        )
        self.actividad = Actividad.objects.create(
            proyecto=self.proyecto, titulo="Diseño"
        )


class ModeloTest(BaseTest):
    def test_codigo_unico_y_con_formato(self):
        otro = Proyecto.objects.create(nombre="B", cliente="C", valor_hora=1)
        self.assertRegex(
            otro.codigo, re.compile(r"^[A-HJKMNP-Z2-9]{4}(-[A-HJKMNP-Z2-9]{4}){2}$")
        )
        self.assertNotEqual(otro.codigo, self.proyecto.codigo)

    def test_fecha_de_termino_sigue_al_estado(self):
        self.actividad.cambiar_estado("terminado")
        self.assertIsNotNone(self.actividad.terminada)
        self.actividad.cambiar_estado("en_proceso")
        self.actividad.refresh_from_db()
        self.assertIsNone(self.actividad.terminada)

    def test_valor_hora_segun_moneda(self):
        datos = {"nombre": "A", "cliente": "B", "valor_hora": "1.5"}
        self.assertFalse(ProyectoForm({**datos, "moneda": "CLP"}).is_valid())
        self.assertTrue(ProyectoForm({**datos, "moneda": "UF"}).is_valid())


class ContadorTest(BaseTest):
    def test_suma_tramos_incluido_el_que_esta_andando(self):
        ahora = timezone.now()
        Tramo.objects.create(
            actividad=self.actividad,
            inicio=ahora - timedelta(minutes=30), fin=ahora - timedelta(minutes=20),
        )
        Tramo.objects.create(actividad=self.actividad, inicio=ahora - timedelta(minutes=5))
        self.assertTrue(self.actividad.corriendo)
        self.assertEqual(self.actividad.segundos(ahora), 15 * 60)
        self.actividad.pausar()
        self.assertFalse(self.actividad.corriendo)

    def test_solo_un_contador_a_la_vez(self):
        otra = Actividad.objects.create(proyecto=self.proyecto, titulo="Otra")
        self.assertEqual(self.actividad.iniciar(), [])
        self.actividad.refresh_from_db()
        self.assertEqual(self.actividad.estado, "en_proceso")

        self.assertEqual(otra.iniciar(), [self.actividad])
        self.assertEqual(Tramo.objects.get(fin__isnull=True).actividad, otra)
        self.assertFalse(self.actividad.corriendo)

        self.assertEqual(otra.iniciar(), [])  # iniciar dos veces no duplica
        self.assertEqual(otra.tramos.count(), 1)

    def test_salir_de_en_proceso_pausa(self):
        for estado in ("terminado", "pendiente"):
            self.actividad.iniciar()
            self.actividad.cambiar_estado(estado)
            self.assertFalse(self.actividad.corriendo, estado)


class CobroTest(BaseTest):
    def setUp(self):
        super().setUp()
        self.uf = ValorUF(fecha=timezone.localdate(), valor=Decimal("40000"))

    def test_proyecto_en_pesos(self):
        monto = cobro.calcular(self.proyecto, 90 * 60, self.uf)  # 1,5 h a $25.000
        self.assertEqual(monto.clp, Decimal("37500"))
        self.assertEqual(monto.uf, Decimal("0.9375"))

    def test_proyecto_en_uf(self):
        self.proyecto.moneda = Proyecto.Moneda.UF
        self.proyecto.valor_hora = Decimal("0.8")
        monto = cobro.calcular(self.proyecto, 30 * 60, self.uf)
        self.assertEqual(monto.uf, Decimal("0.4"))
        self.assertEqual(monto.clp, Decimal("16000"))
        self.assertIsNone(cobro.calcular(self.proyecto, 60, None).clp)

    def test_redondeo_por_segundo(self):
        monto = cobro.calcular(self.proyecto, 1, self.uf)  # 25000/3600 = 6,94
        self.assertEqual(monto.clp, Decimal("7"))

    def test_uf_se_obtiene_una_vez_por_dia(self):
        uf = cobro.valor_uf()
        self.assertEqual(uf.valor, Decimal("40000"))
        self.assertEqual(uf.origen, ValorUF.Origen.API)
        cobro.valor_uf()
        self.assertEqual(self.mindicador.call_count, 1)
        self.assertEqual(ValorUF.objects.count(), 2)  # guarda todo lo recibido

    def test_lee_el_formato_de_mindicador(self):
        respuesta = mock.MagicMock()
        respuesta.__enter__.return_value.read.return_value = (
            b'{"serie":[{"fecha":"2026-11-30T03:00:00.000Z","valor":41439.89}]}'
        )
        with mock.patch("urllib.request.urlopen", return_value=respuesta):
            valores = CONSULTAR_MINDICADOR()
        self.assertEqual(valores, {date(2026, 11, 30): Decimal("41439.89")})

    def test_si_falla_la_api_usa_el_ultimo_valor(self):
        self.mindicador.side_effect = OSError("sin conexión")
        with self.assertLogs("proyectos.cobro", "WARNING"):
            self.assertIsNone(cobro.valor_uf())
        ayer = ValorUF.objects.create(
            fecha=timezone.localdate() - timedelta(days=1), valor=Decimal("39990")
        )
        self.assertEqual(cobro.valor_uf(), ayer)
        self.assertEqual(self.mindicador.call_count, 1)  # no reintenta enseguida

    def test_api_no_pisa_ingreso_manual(self):
        hoy = timezone.localdate()
        ValorUF.objects.create(fecha=hoy, valor=Decimal("41000"))
        self.assertEqual(cobro.descargar_uf(hoy).valor, Decimal("41000"))

    def test_comando_actualizar_uf(self):
        from io import StringIO

        from django.core.management import CommandError, call_command

        salida = StringIO()
        call_command("actualizar_uf", stdout=salida)
        self.assertIn("40000", salida.getvalue())
        ValorUF.objects.all().delete()
        self.mindicador.return_value = {}
        self.mindicador.reset_mock()
        with mock.patch("time.sleep"), self.assertRaises(CommandError):
            call_command("actualizar_uf", stdout=StringIO())
        self.assertEqual(self.mindicador.call_count, 3)


MEDIA_PRUEBAS = tempfile.mkdtemp(prefix="techcloud-pruebas-")


@override_settings(MEDIA_ROOT=MEDIA_PRUEBAS)
class ClienteTest(BaseTest):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_PRUEBAS, ignore_errors=True)

    def entrar(self, codigo=None):
        return self.client.post(
            reverse("cliente:ingresar"), {"codigo": codigo or self.proyecto.codigo}
        )

    def subir(self, nombre="informe.pdf", contenido=b"%PDF-1.4 prueba", actividad=None):
        self.client.force_login(self.admin)
        actividad = actividad or self.actividad
        return self.client.post(
            reverse("proyectos:evidencia_subir", args=[actividad.pk]),
            {"archivo": SimpleUploadedFile(nombre, contenido)},
        )

    def test_normaliza_el_codigo(self):
        self.assertEqual(normalizar_codigo(" abcd efgh-jkmn "), "ABCD-EFGH-JKMN")

    def test_entra_con_codigo_escrito_de_cualquier_forma(self):
        codigo = self.proyecto.codigo.replace("-", " ").lower()
        self.assertRedirects(self.entrar(codigo), reverse("cliente:proyecto"))
        pagina = self.client.get(reverse("cliente:proyecto"))
        self.assertContains(pagina, "Diseño")
        self.assertNotContains(pagina, "Corregir tiempos")
        self.assertNotContains(pagina, "Pausar")

    def test_montos_segun_el_proyecto(self):
        self.entrar()
        self.assertContains(self.client.get(reverse("cliente:proyecto")), "Total en pesos")
        self.proyecto.mostrar_montos = False
        self.proyecto.save()
        pagina = self.client.get(reverse("cliente:proyecto"))
        self.assertContains(pagina, "Tiempo total")
        self.assertNotContains(pagina, "Total en pesos")
        self.assertNotContains(pagina, "data-clp")

    def test_sin_codigo_no_hay_acceso(self):
        for ruta in (reverse("cliente:proyecto"), reverse("cliente:archivo", args=[1])):
            self.assertRedirects(self.client.get(ruta), reverse("cliente:ingresar"))

    def test_codigo_incorrecto_y_bloqueo(self):
        for _ in range(views_cliente.INTENTOS_CODIGO - 1):
            self.assertContains(self.entrar("AAAA-AAAA-AAAA"), "no es válido")
        self.assertContains(self.entrar("AAAA-AAAA-AAAA"), "Demasiados intentos")
        # Bloqueado: ni siquiera el código correcto funciona.
        respuesta = self.entrar()
        self.assertContains(respuesta, "Demasiados intentos")
        self.assertNotIn(views_cliente.CLAVE_SESION, self.client.session)

    def test_desactivar_o_regenerar_corta_el_acceso(self):
        self.entrar()
        self.proyecto.regenerar_codigo()
        self.assertRedirects(
            self.client.get(reverse("cliente:proyecto")), reverse("cliente:ingresar")
        )
        self.proyecto.acceso_cliente = False
        self.proyecto.save()
        self.assertContains(self.entrar(), "no es válido")

    def test_cliente_comenta_y_tu_lo_ves_como_nuevo(self):
        self.entrar()
        self.client.post(reverse("cliente:proyecto"), {
            "nombre": "Ana", "texto": "<b>¿Cuándo terminan?</b>",
            "actividad": self.actividad.pk,
        })
        comentario = Comentario.objects.get()
        self.assertEqual(comentario.autor, Comentario.Autor.CLIENTE)
        self.assertFalse(comentario.leido)
        pagina = self.client.get(reverse("cliente:proyecto"))
        self.assertContains(pagina, "&lt;b&gt;¿Cuándo terminan?")  # texto escapado

        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("proyectos:lista")), "1 comentario nuevo")
        self.assertContains(
            self.client.get(reverse("proyectos:detalle", args=[self.proyecto.pk])), "Nuevo"
        )
        comentario.refresh_from_db()
        self.assertTrue(comentario.leido)

    def test_cliente_no_puede_comentar_actividad_ajena(self):
        otro = Proyecto.objects.create(nombre="Otro", cliente="X", valor_hora=1)
        ajena = Actividad.objects.create(proyecto=otro, titulo="Ajena")
        self.entrar()
        self.client.post(reverse("cliente:proyecto"), {"texto": "hola", "actividad": ajena.pk})
        self.assertFalse(Comentario.objects.exists())

    def test_tu_respondes(self):
        self.client.force_login(self.admin)
        self.client.post(
            reverse("proyectos:comentar", args=[self.proyecto.pk]), {"texto": "Mañana"}
        )
        respuesta = Comentario.objects.get()
        self.assertEqual(respuesta.autor, Comentario.Autor.ADMIN)
        self.assertTrue(respuesta.leido)

    def test_evidencias(self):
        self.subir()
        evidencia = Evidencia.objects.get()
        self.assertEqual(evidencia.nombre, "informe.pdf")
        ruta = evidencia.archivo.path
        self.assertTrue(os.path.exists(ruta))
        self.assertNotIn("informe", os.path.basename(ruta))

        # Tú y el cliente pueden descargarla.
        descarga = self.client.get(reverse("proyectos:evidencia", args=[evidencia.pk]))
        self.assertEqual(b"".join(descarga.streaming_content), b"%PDF-1.4 prueba")
        self.assertIn("attachment", descarga["Content-Disposition"])
        descarga.close()
        self.client.logout()
        self.entrar()
        descarga = self.client.get(reverse("cliente:archivo", args=[evidencia.pk]))
        self.assertEqual(descarga.status_code, 200)
        descarga.close()

        # Al eliminarla se borra también el archivo.
        self.client.force_login(self.admin)
        self.client.post(reverse("proyectos:evidencia_eliminar", args=[evidencia.pk]))
        self.assertFalse(os.path.exists(ruta))

    def test_cliente_no_ve_archivos_de_otro_proyecto(self):
        otro = Proyecto.objects.create(nombre="Otro", cliente="X", valor_hora=1)
        ajena = Actividad.objects.create(proyecto=otro, titulo="Ajena")
        self.subir(actividad=ajena)
        self.client.logout()
        self.entrar()
        evidencia = Evidencia.objects.get()
        self.assertEqual(
            self.client.get(reverse("cliente:archivo", args=[evidencia.pk])).status_code, 404
        )

    def test_rechaza_tipos_no_permitidos(self):
        respuesta = self.subir(nombre="virus.exe", contenido=b"MZ")
        self.assertFalse(Evidencia.objects.exists())
        self.assertContains(self.client.get(respuesta.url), "no permitido")

    def test_imagenes_se_abren_en_el_navegador(self):
        self.subir(nombre="foto.PNG", contenido=b"\x89PNG")
        evidencia = Evidencia.objects.get()
        descarga = self.client.get(reverse("proyectos:evidencia", args=[evidencia.pk]))
        self.assertIn("inline", descarga["Content-Disposition"])
        descarga.close()


class IPClienteTest(TestCase):
    def test_usa_x_real_ip_solo_si_se_configura(self):
        from django.test import RequestFactory

        from .limites import ip_cliente

        pedido = RequestFactory().get("/", REMOTE_ADDR="127.0.0.1", HTTP_X_REAL_IP="200.1.2.3")
        with override_settings(CONFIAR_X_REAL_IP=True):
            self.assertEqual(ip_cliente(pedido), "200.1.2.3")
        with override_settings(CONFIAR_X_REAL_IP=False):
            self.assertEqual(ip_cliente(pedido), "127.0.0.1")


class FormatoTest(TestCase):
    def test_formato_chileno(self):
        from .templatetags.formato import clp, duracion, uf

        self.assertEqual(clp(Decimal("1234567")), "$1.234.567")
        self.assertEqual(clp(Decimal("41439.89"), 2), "$41.439,89")
        self.assertEqual(uf(Decimal("0.9375")), "0,9375 UF")
        self.assertEqual(clp(None), "—")
        self.assertEqual(duracion(3725), "01:02:05")


class VistaTest(BaseTest):
    def rutas(self):
        p, a = self.proyecto.pk, self.actividad.pk
        return [
            reverse("proyectos:lista"),
            reverse("proyectos:nuevo"),
            reverse("proyectos:valor_uf"),
            reverse("proyectos:datos_bancarios"),
            *(reverse(f"proyectos:{n}", args=[p]) for n in ("detalle", "editar", "eliminar", "pdf")),
            *(reverse(f"proyectos:{n}", args=[a]) for n in ("actividad_editar", "actividad_eliminar")),
        ]

    def test_sin_sesion_o_sin_permiso_redirige_al_login(self):
        for usuario in (None, get_user_model().objects.create_user("otro")):
            if usuario:
                self.client.force_login(usuario)
            for ruta in self.rutas():
                respuesta = self.client.get(ruta)
                self.assertEqual(respuesta.status_code, 302, ruta)
                self.assertIn(reverse("login"), respuesta.url)

    def test_paginas_cargan_para_el_admin(self):
        self.client.force_login(self.admin)
        for ruta in self.rutas():
            self.assertEqual(self.client.get(ruta).status_code, 200, ruta)

    def test_crear_proyecto_y_actividad(self):
        self.client.force_login(self.admin)
        self.client.post(reverse("proyectos:nuevo"), {
            "nombre": "Nuevo", "cliente": "C", "moneda": "UF",
            "valor_hora": "0.8", "acceso_cliente": "on",
        })
        nuevo = Proyecto.objects.get(nombre="Nuevo")
        self.client.post(
            reverse("proyectos:detalle", args=[nuevo.pk]), {"titulo": "Tarea"}
        )
        self.assertEqual(nuevo.actividades.get().estado, "pendiente")

    def test_panel_muestra_avance(self):
        Actividad.objects.create(proyecto=self.proyecto, titulo="Otra")
        self.actividad.cambiar_estado("terminado")
        self.client.force_login(self.admin)

        detalle = self.client.get(reverse("proyectos:detalle", args=[self.proyecto.pk]))
        self.assertEqual(detalle.context["avance"], 50)
        self.assertEqual(detalle.context["recientes"][0]["texto"], "Terminada: Diseño")

        lista = self.client.get(reverse("proyectos:lista"))
        self.assertEqual(lista.context["totales"]["terminado"], 1)
        self.assertEqual(lista.context["totales"]["total"], 2)
        self.assertEqual(lista.context["avance"], 50)

    def test_cambio_de_estado(self):
        self.client.force_login(self.admin)
        ruta = reverse("proyectos:actividad_estado", args=[self.actividad.pk])
        self.assertEqual(self.client.get(ruta).status_code, 405)
        self.assertEqual(self.client.post(ruta, {"estado": "x"}).status_code, 400)
        self.client.post(ruta, {"estado": "en_proceso"})
        self.actividad.refresh_from_db()
        self.assertEqual(self.actividad.estado, "en_proceso")

    def test_iniciar_y_pausar(self):
        self.client.force_login(self.admin)
        self.client.post(reverse("proyectos:actividad_iniciar", args=[self.actividad.pk]))
        self.assertTrue(self.actividad.corriendo)
        detalle = self.client.get(reverse("proyectos:detalle", args=[self.proyecto.pk]))
        self.assertContains(detalle, "Pausar")
        self.assertContains(self.client.get(reverse("proyectos:lista")), "Contador andando")
        self.client.post(reverse("proyectos:actividad_pausar", args=[self.actividad.pk]))
        self.assertFalse(self.actividad.corriendo)

    def test_ingreso_manual_de_uf(self):
        self.client.force_login(self.admin)
        hoy = timezone.localdate()
        self.client.post(reverse("proyectos:valor_uf"), {
            "fecha": hoy.isoformat(), "valor": "39999.99",
        })
        uf = ValorUF.objects.get(fecha=hoy)
        self.assertEqual(uf.valor, Decimal("39999.99"))
        self.assertEqual(uf.origen, ValorUF.Origen.MANUAL)

    def test_regenerar_y_eliminar(self):
        self.client.force_login(self.admin)
        anterior = self.proyecto.codigo
        self.client.post(reverse("proyectos:regenerar_codigo", args=[self.proyecto.pk]))
        self.proyecto.refresh_from_db()
        self.assertNotEqual(self.proyecto.codigo, anterior)
        self.client.post(reverse("proyectos:eliminar", args=[self.proyecto.pk]))
        self.assertFalse(Proyecto.objects.exists())
        self.assertFalse(Actividad.objects.exists())


@mock.patch("reportlab.rl_config.pageCompression", 0)
class BoletaFirmaPdfTest(BaseTest):
    def setUp(self):
        super().setUp()
        ahora = timezone.now()
        # 4 horas a $25.000 = $100.000 líquidos.
        Tramo.objects.create(
            actividad=self.actividad, inicio=ahora - timedelta(hours=4), fin=ahora
        )

    def entrar(self):
        self.client.post(reverse("cliente:ingresar"), {"codigo": self.proyecto.codigo})

    def firmar(self, rut="11.111.111-1", decision="acepto"):
        return self.client.post(reverse("cliente:firmar"), {"rut": rut, "decision": decision})

    def test_total_con_boleta_es_el_bruto(self):
        monto = cobro.Monto(clp=Decimal("100000"), uf=Decimal("2.5"))
        bruto = cobro.con_boleta(monto, Decimal("15.25"))
        self.assertEqual(bruto.clp, Decimal("117994"))
        self.assertEqual(bruto.uf, Decimal("2.9499"))
        self.assertEqual(cobro.con_boleta(monto, 0).clp, Decimal("100000"))
        self.assertIsNone(cobro.con_boleta(cobro.Monto(None, None), 15).clp)

    def test_cliente_ve_total_con_boleta_segun_el_proyecto(self):
        self.entrar()
        pagina = self.client.get(reverse("cliente:proyecto"))
        self.assertContains(pagina, "Total con boleta")
        self.assertContains(pagina, "$117.994")
        self.assertContains(pagina, "boleta electrónica de honorarios")
        self.proyecto.mostrar_montos = False
        self.proyecto.save()
        self.assertNotContains(self.client.get(reverse("cliente:proyecto")), "Total con boleta")

    def test_valida_rut(self):
        self.assertEqual(normalizar_rut("111111111"), "11.111.111-1")
        self.assertEqual(normalizar_rut("12.345.678-5"), "12.345.678-5")
        self.assertEqual(normalizar_rut("10000013k"), "10.000.013-K")
        self.assertIsNone(normalizar_rut("12.345.678-9"))
        self.assertIsNone(normalizar_rut("abc"))
        self.assertIsNone(normalizar_rut("0-0"))

    def test_cliente_firma_con_rut(self):
        self.entrar()
        self.firmar(rut="11111111-1")
        firma = Firma.objects.get()
        self.assertTrue(firma.acepta)
        self.assertEqual(firma.rut, "11.111.111-1")
        self.assertEqual(firma.total_clp, Decimal("100000"))
        self.assertEqual(firma.total_con_boleta_clp, Decimal("117994"))
        self.assertEqual(firma.segundos, 4 * 3600)
        self.firmar(decision="no_acepto")
        self.assertFalse(self.proyecto.ultima_firma.acepta)
        self.assertContains(self.client.get(reverse("cliente:proyecto")), "No aceptado")

    def test_firma_rechaza_rut_invalido_o_sin_decision(self):
        self.entrar()
        self.firmar(rut="12.345.678-9")
        self.firmar(decision="tal_vez")
        self.assertFalse(Firma.objects.exists())

    def test_firma_y_pdf_requieren_codigo(self):
        self.assertEqual(self.firmar().status_code, 302)
        self.assertFalse(Firma.objects.exists())
        respuesta = self.client.get(reverse("cliente:pdf"))
        self.assertRedirects(respuesta, reverse("cliente:ingresar"))

    def test_pdf_del_cliente(self):
        self.entrar()
        self.firmar()
        respuesta = self.client.get(reverse("cliente:pdf"))
        self.assertEqual(respuesta["Content-Type"], "application/pdf")
        self.assertIn("attachment", respuesta["Content-Disposition"])
        contenido = respuesta.content
        self.assertTrue(contenido.startswith(b"%PDF"))
        for texto in (b"Dise", b"04:00:00", b"$100.000", b"$117.994", b"Total con boleta", b"ACEPTADO", b"11.111.111-1"):
            self.assertIn(texto, contenido)

    def test_pdf_sin_montos_si_el_proyecto_los_oculta(self):
        self.proyecto.mostrar_montos = False
        self.proyecto.save()
        self.entrar()
        contenido = self.client.get(reverse("cliente:pdf")).content
        self.assertIn(b"04:00:00", contenido)
        self.assertNotIn(b"$100.000", contenido)
        self.assertNotIn(b"Total con boleta", contenido)

    def test_admin_ve_firmas_y_descarga_pdf(self):
        self.entrar()
        self.firmar()
        self.client.force_login(self.admin)
        self.assertContains(
            self.client.get(reverse("proyectos:detalle", args=[self.proyecto.pk])), "11.111.111-1"
        )
        respuesta = self.client.get(reverse("proyectos:pdf", args=[self.proyecto.pk]))
        self.assertIn(b"$117.994", respuesta.content)


@mock.patch("reportlab.rl_config.pageCompression", 0)
class DatosBancariosTest(BaseTest):
    DATOS = {
        "nombre": "Gustavo Prueba", "rut": "11111111-1", "banco": "Banco Ejemplo",
        "numero_cuenta": "00-123-45678-9", "tipo_cuenta": "corriente",
        "email": "pagos@example.com",
    }

    def setUp(self):
        super().setUp()
        ahora = timezone.now()
        Tramo.objects.create(
            actividad=self.actividad, inicio=ahora - timedelta(hours=4), fin=ahora
        )

    def guardar(self, **cambios):
        self.client.force_login(self.admin)
        return self.client.post(reverse("proyectos:datos_bancarios"), {**self.DATOS, **cambios})

    def entrar_y_firmar(self, decision="acepto"):
        self.client.logout()
        self.client.post(reverse("cliente:ingresar"), {"codigo": self.proyecto.codigo})
        return self.client.post(
            reverse("cliente:firmar"), {"rut": "11.111.111-1", "decision": decision}
        )

    def test_mantenedor_guarda_un_solo_registro(self):
        self.guardar()
        self.guardar(banco="Otro Banco")
        datos = DatosBancarios.objects.get()
        self.assertEqual(datos.banco, "Otro Banco")
        self.assertEqual(datos.rut, "11.111.111-1")
        self.guardar(rut="12.345.678-9")
        self.assertEqual(DatosBancarios.objects.get().rut, "11.111.111-1")

    def test_al_aceptar_ve_los_datos_para_transferir(self):
        self.guardar()
        respuesta = self.entrar_y_firmar()
        self.assertRedirects(respuesta, reverse("cliente:pago"))
        pagina = self.client.get(reverse("cliente:pago"))
        for texto in ("Banco Ejemplo", "00-123-45678-9", "Cuenta Corriente", "pagos@example.com", "$117.994"):
            self.assertContains(pagina, texto)

    def test_sin_aceptar_no_hay_pantalla_de_pago(self):
        self.guardar()
        respuesta = self.entrar_y_firmar("no_acepto")
        self.assertRedirects(respuesta, reverse("cliente:proyecto") + "#firma", fetch_redirect_response=False)
        self.assertRedirects(
            self.client.get(reverse("cliente:pago")),
            reverse("cliente:proyecto") + "#firma", fetch_redirect_response=False,
        )

    def test_pago_sin_datos_configurados(self):
        self.entrar_y_firmar()
        self.assertContains(self.client.get(reverse("cliente:pago")), "Pronto te enviaremos")

    def test_pdf_incluye_datos_bancarios(self):
        self.guardar()
        self.entrar_y_firmar()
        contenido = self.client.get(reverse("cliente:pdf")).content
        self.assertIn(b"Datos para la transferencia", contenido)
        self.assertIn(b"00-123-45678-9", contenido)


class SinCacheTest(BaseTest):
    """Cloudflare no debe guardar páginas ni PDF privados (ver middleware.sin_cache)."""

    def test_pdf_y_paginas_no_se_guardan_en_cache(self):
        self.client.post(reverse("cliente:ingresar"), {"codigo": self.proyecto.codigo})
        for ruta in (reverse("cliente:pdf"), reverse("cliente:proyecto")):
            respuesta = self.client.get(ruta)
            self.assertEqual(respuesta.status_code, 200, ruta)
            self.assertIn("no-store", respuesta["Cache-Control"], ruta)
            self.assertIn("private", respuesta["Cache-Control"], ruta)
        self.client.force_login(self.admin)
        respuesta = self.client.get(reverse("proyectos:pdf", args=[self.proyecto.pk]))
        self.assertIn("no-store", respuesta["Cache-Control"])

    def test_direcciones_del_pdf_sin_extension(self):
        # Cloudflare guarda en caché por extensión (.pdf), sin mirar la sesión.
        self.assertFalse(reverse("cliente:pdf").endswith(".pdf"))
        self.assertFalse(reverse("proyectos:pdf", args=[1]).endswith(".pdf"))


class FuenteInterTest(TestCase):
    """Inter viene incluida en el sistema (sin depender de servicios externos)."""

    def test_fuente_incluida_y_precargada(self):
        from django.contrib.staticfiles import finders

        self.assertIsNotNone(finders.find("fonts/InterVariable.woff2"))
        self.assertIsNotNone(finders.find("fonts/Inter-LICENSE.txt"))
        css = Path(finders.find("css/estilos.css")).read_text(encoding="utf-8")
        self.assertIn('url("../fonts/InterVariable.woff2")', css)
        pagina = self.client.get(reverse("cliente:ingresar"))
        self.assertContains(pagina, 'fonts/InterVariable.woff2" as="font"')
