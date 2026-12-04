import secrets
import uuid
from decimal import Decimal
from pathlib import Path

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models, transaction
from django.db.models import F, Q
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils import timezone

# Retención de la boleta de honorarios en 2026 (sube a 16% en 2027 y 17% en 2028).
RETENCION_BOLETA = Decimal("15.25")

# Sin 0/O ni 1/I/L para que el cliente no se confunda al escribirlo.
ALFABETO_CODIGO = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def generar_codigo():
    """Código aleatorio con formato XXXX-XXXX-XXXX."""
    return "-".join(
        "".join(secrets.choice(ALFABETO_CODIGO) for _ in range(4)) for _ in range(3)
    )


class Proyecto(models.Model):
    class Moneda(models.TextChoices):
        CLP = "CLP", "Pesos chilenos (CLP)"
        UF = "UF", "Unidad de Fomento (UF)"

    nombre = models.CharField(max_length=150)
    cliente = models.CharField(max_length=150)
    descripcion = models.TextField("descripción", blank=True)
    codigo = models.CharField(
        "código de acceso", max_length=14, unique=True,
        default=generar_codigo, editable=False,
    )
    acceso_cliente = models.BooleanField(
        "permitir acceso del cliente", default=True
    )
    mostrar_montos = models.BooleanField(
        "mostrar montos al cliente", default=True,
        help_text="Si se desmarca, el cliente solo ve tiempos y estados.",
    )
    moneda = models.CharField(max_length=3, choices=Moneda.choices, default=Moneda.CLP)
    valor_hora = models.DecimalField(
        "valor hora", max_digits=12, decimal_places=4,
        validators=[MinValueValidator(Decimal("0"))],
    )
    retencion_boleta = models.DecimalField(
        "retención boleta de honorarios (%)", max_digits=5, decimal_places=2,
        default=RETENCION_BOLETA,
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("50"))],
        help_text="Se usa para calcular el total con boleta (15,25% en 2026).",
    )
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-creado"]

    def __str__(self):
        return self.nombre

    @property
    def ultima_firma(self):
        return self.firmas.order_by("-creada", "-pk").first()

    def regenerar_codigo(self):
        self.codigo = generar_codigo()
        self.save(update_fields=["codigo"])


class Actividad(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente"
        EN_PROCESO = "en_proceso", "En proceso"
        TERMINADO = "terminado", "Terminado"

    proyecto = models.ForeignKey(
        Proyecto, on_delete=models.CASCADE, related_name="actividades"
    )
    titulo = models.CharField("título", max_length=200)
    descripcion = models.TextField("descripción", blank=True)
    estado = models.CharField(
        max_length=20, choices=Estado.choices, default=Estado.PENDIENTE
    )
    creada = models.DateTimeField(auto_now_add=True)
    terminada = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["creada", "pk"]
        verbose_name_plural = "actividades"

    def __str__(self):
        return self.titulo

    def cambiar_estado(self, nuevo):
        if nuevo not in self.Estado.values:
            raise ValueError(f"Estado no válido: {nuevo}")
        if nuevo != self.Estado.EN_PROCESO:
            self.pausar()
        if nuevo == self.estado:
            return
        self.estado = nuevo
        self.terminada = timezone.now() if nuevo == self.Estado.TERMINADO else None
        self.save(update_fields=["estado", "terminada"])

    # --- Contador ---------------------------------------------------------

    @property
    def corriendo(self):
        return any(t.fin is None for t in self.tramos.all())

    def segundos(self, ahora=None):
        """Tiempo total registrado, incluido el tramo en curso."""
        ahora = ahora or timezone.now()
        total = sum(
            ((t.fin or ahora) - t.inicio).total_seconds() for t in self.tramos.all()
        )
        return max(int(total), 0)

    def iniciar(self):
        """Inicia o retoma el contador. Pausa cualquier otro que esté andando.

        Devuelve la lista de actividades que quedaron pausadas.
        """
        with transaction.atomic():
            ahora = timezone.now()
            abiertos = list(Tramo.objects.select_for_update().filter(fin__isnull=True))
            if any(t.actividad_id == self.pk for t in abiertos):
                return []
            pausadas = list(
                Actividad.objects.filter(tramos__in=abiertos)
                .select_related("proyecto").distinct()
            )
            Tramo.objects.filter(pk__in=[t.pk for t in abiertos]).update(fin=ahora)
            Tramo.objects.create(actividad=self, inicio=ahora)
            if self.estado != self.Estado.EN_PROCESO:
                self.estado = self.Estado.EN_PROCESO
                self.terminada = None
                self.save(update_fields=["estado", "terminada"])
        return pausadas

    def pausar(self):
        self.tramos.filter(fin__isnull=True).update(fin=timezone.now())


class Tramo(models.Model):
    """Un periodo continuo de trabajo entre un inicio y una pausa."""

    actividad = models.ForeignKey(
        Actividad, on_delete=models.CASCADE, related_name="tramos"
    )
    inicio = models.DateTimeField(default=timezone.now)
    fin = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["inicio"]
        constraints = [
            models.CheckConstraint(
                condition=Q(fin__isnull=True) | Q(fin__gte=F("inicio")),
                name="tramo_fin_despues_de_inicio",
                violation_error_message="El fin debe ser posterior al inicio.",
            ),
            models.UniqueConstraint(
                fields=["actividad"], condition=Q(fin__isnull=True),
                name="un_tramo_abierto_por_actividad",
            ),
        ]

    def __str__(self):
        return f"{self.actividad} · {self.inicio:%d/%m/%Y %H:%M}"


IMAGENES = {".png", ".jpg", ".jpeg", ".gif", ".webp"}


def ruta_evidencia(instancia, nombre):
    # Nombre aleatorio: el original se guarda aparte y no se usa en el disco.
    extension = Path(nombre).suffix.lower()
    return f"evidencias/{instancia.actividad.proyecto_id}/{uuid.uuid4().hex}{extension}"


class Evidencia(models.Model):
    actividad = models.ForeignKey(
        Actividad, on_delete=models.CASCADE, related_name="evidencias"
    )
    archivo = models.FileField(upload_to=ruta_evidencia)
    nombre = models.CharField(max_length=255)
    tamano = models.PositiveBigIntegerField("tamaño", default=0)
    subida = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["subida", "pk"]
        verbose_name_plural = "evidencias"

    def __str__(self):
        return self.nombre

    @property
    def es_imagen(self):
        return Path(self.nombre).suffix.lower() in IMAGENES


@receiver(post_delete, sender=Evidencia)
def borrar_archivo(sender, instance, **kwargs):
    instance.archivo.delete(save=False)


class Comentario(models.Model):
    class Autor(models.TextChoices):
        CLIENTE = "cliente", "Cliente"
        ADMIN = "admin", "Administrador"

    proyecto = models.ForeignKey(
        Proyecto, on_delete=models.CASCADE, related_name="comentarios"
    )
    actividad = models.ForeignKey(
        Actividad, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="comentarios", verbose_name="sobre la actividad",
    )
    autor = models.CharField(max_length=10, choices=Autor.choices)
    nombre = models.CharField("tu nombre (opcional)", max_length=80, blank=True)
    texto = models.TextField("comentario", max_length=2000)
    creado = models.DateTimeField(auto_now_add=True)
    leido = models.BooleanField("leído", default=False)

    class Meta:
        ordering = ["creado", "pk"]

    def __str__(self):
        return f"{self.get_autor_display()}: {self.texto[:40]}"


class Firma(models.Model):
    """Aceptación o rechazo del resumen por parte del cliente, con su RUT.

    Guarda los totales del momento, porque el proyecto puede seguir cambiando.
    """

    proyecto = models.ForeignKey(
        Proyecto, on_delete=models.CASCADE, related_name="firmas"
    )
    rut = models.CharField("RUT", max_length=12)
    acepta = models.BooleanField()
    creada = models.DateTimeField(auto_now_add=True)
    ip = models.CharField(max_length=45, blank=True)
    navegador = models.CharField(max_length=255, blank=True)
    segundos = models.PositiveBigIntegerField(default=0)
    total_clp = models.DecimalField(max_digits=14, decimal_places=0, null=True, blank=True)
    total_uf = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    retencion = models.DecimalField(max_digits=5, decimal_places=2)
    total_con_boleta_clp = models.DecimalField(
        max_digits=14, decimal_places=0, null=True, blank=True
    )

    class Meta:
        ordering = ["-creada", "-pk"]

    def __str__(self):
        return f"{self.rut} {'acepta' if self.acepta else 'no acepta'} · {self.proyecto}"

    @property
    def decision(self):
        return "Aceptado" if self.acepta else "No aceptado"


class DatosBancarios(models.Model):
    """Tu cuenta para recibir transferencias. Hay un solo registro (pk=1)."""

    class Tipo(models.TextChoices):
        CORRIENTE = "corriente", "Cuenta Corriente"
        VISTA = "vista", "Cuenta Vista"
        RUT = "rut", "Cuenta RUT"
        AHORRO = "ahorro", "Cuenta de Ahorro"

    nombre = models.CharField("nombre del titular", max_length=150)
    rut = models.CharField(
        "RUT del titular", max_length=12, blank=True,
        help_text="Opcional, pero la mayoría de los bancos lo pide para transferir.",
    )
    banco = models.CharField(max_length=100)
    numero_cuenta = models.CharField("nro. cuenta", max_length=30)
    tipo_cuenta = models.CharField("tipo de cuenta", max_length=20, choices=Tipo.choices)
    email = models.EmailField("email")
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "datos bancarios"
        verbose_name_plural = "datos bancarios"

    def __str__(self):
        return f"{self.banco} · {self.numero_cuenta}"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def actuales(cls):
        return cls.objects.filter(pk=1).first()

    def lineas(self):
        """Pares (etiqueta, valor) para mostrar y copiar."""
        filas = [("Nombre", self.nombre)]
        if self.rut:
            filas.append(("RUT", self.rut))
        filas += [
            ("Banco", self.banco),
            ("Nro. Cuenta", self.numero_cuenta),
            ("Tipo de Cuenta", self.get_tipo_cuenta_display()),
            ("Email", self.email),
        ]
        return filas

    def texto(self):
        return "\n".join(f"{etiqueta}: {valor}" for etiqueta, valor in self.lineas())


class ValorUF(models.Model):
    class Origen(models.TextChoices):
        API = "mindicador", "mindicador.cl"
        MANUAL = "manual", "Ingreso manual"

    fecha = models.DateField(unique=True)
    valor = models.DecimalField(
        max_digits=10, decimal_places=2,
        validators=[MinValueValidator(Decimal("1"))],
    )
    origen = models.CharField(max_length=20, choices=Origen.choices, default=Origen.MANUAL)

    class Meta:
        ordering = ["-fecha"]
        verbose_name = "valor UF"
        verbose_name_plural = "valores UF"

    def __str__(self):
        return f"UF {self.fecha:%d/%m/%Y}: {self.valor}"
