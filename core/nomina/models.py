import random
from django.db import models

class Taller(models.Model):
    nombre = models.CharField(max_length=100)
    ubicacion = models.CharField(max_length=100)
    codigo_empresa = models.CharField(max_length=3, unique=True, blank=True)

    def save(self, *args, **kwargs):
        if not self.codigo_empresa:
            self.codigo_empresa = str(random.randint(100, 999))
        super().save(*args, **kwargs)

    def __str__(self):
        return self.nombre

class Empleado(models.Model):
    ROLES = [
        ('ADMINISTRADOR', 'Administrador'),
        ('CORTADOR', 'Cortador'),
        ('COSTURERO', 'Costurero'),
        ('TERMINACION', 'Terminacion'),
        ('BORDADOR', 'Bordador'),
        ('ESTAMPADOR', 'Estampador'),
        ('EMPACADOR', 'Empacador'),
        ('SUPERVISOR', 'Supervisor'),
        # Agregar más roles según necesidad: FILETEADOR, PRESILLADOR, etc.
    ]
    nombre = models.CharField(max_length=100)
    whatsapp_id = models.CharField(max_length=20, unique=True)
    rol = models.CharField(max_length=30, choices=ROLES)
    taller = models.ForeignKey(Taller, on_delete=models.CASCADE)
    pago_por_prenda = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    def __str__(self):
        return f"{self.nombre} ({self.rol})"

class Inventario(models.Model):
    UBICACIONES = [('BODEGA', 'Bodega'), ('LOCAL', 'Local')]
    referencia = models.CharField(max_length=50)
    talla = models.CharField(max_length=10)
    cantidad = models.IntegerField(default=0)
    ubicacion = models.CharField(max_length=10, choices=UBICACIONES)

    class Meta:
        unique_together = ('referencia', 'talla', 'ubicacion')

    def __str__(self):
        return f"{self.referencia} T{self.talla} {self.ubicacion}: {self.cantidad}"

class RegistroProduccion(models.Model):
    empleado = models.ForeignKey(Empleado, on_delete=models.CASCADE)
    referencia = models.CharField(max_length=50)
    fecha = models.DateTimeField(auto_now_add=True)
    pagado = models.BooleanField(default=False)  # Indica si el administrador ya pagó este registro

    def __str__(self):
        return f"{self.empleado.nombre} - {self.referencia} - {self.fecha.date()}"

class DetalleProduccion(models.Model):
    registro = models.ForeignKey(RegistroProduccion, on_delete=models.CASCADE, related_name='detalles')
    talla = models.CharField(max_length=10)  # Ej: "8", "10", "Única", "S", "M", etc.
    cantidad = models.IntegerField()
    precio_unitario = models.DecimalField(max_digits=10, decimal_places=2)
    subtotal = models.DecimalField(max_digits=10, decimal_places=2)

    def save(self, *args, **kwargs):
        self.subtotal = self.cantidad * self.precio_unitario
        super().save(*args, **kwargs)

class Venta(models.Model):
    cliente = models.CharField(max_length=100, default="Contado")
    referencia = models.CharField(max_length=50)
    talla = models.CharField(max_length=10, blank=True, null=True)
    cantidad = models.IntegerField()
    total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    es_fiado = models.BooleanField(default=False)
    saldo = models.DecimalField(max_digits=12, decimal_places=2, default=0)  # Para créditos, saldo pendiente
    liquidada = models.BooleanField(default=False)  # True si ya se pagó completamente
    fecha = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if not self.total:
            # Calcular total si no se proporciona (debería venir del precio del producto)
            # Por ahora, lo dejamos a 0, se puede calcular después
            pass
        if self.es_fiado and self.saldo == 0:
            self.saldo = self.total
        super().save(*args, **kwargs)

class Proveedor(models.Model):
    nombre = models.CharField(max_length=100)
    telefono = models.CharField(max_length=20, blank=True)
    direccion = models.TextField(blank=True)

    def __str__(self):
        return self.nombre

class FacturaInsumo(models.Model):
    TIPOS = [('TELA', 'Tela'), ('INSUMO', 'Insumo')]
    tipo = models.CharField(max_length=50, choices=TIPOS)
    nombre_tela = models.CharField(max_length=100, blank=True, null=True)  # Solo para telas
    metraje = models.FloatField(default=0)  # Solo para telas
    proveedor = models.ForeignKey(Proveedor, on_delete=models.SET_NULL, null=True, blank=True)
    vendedor = models.CharField(max_length=100, blank=True, null=True)  # Por si no hay proveedor en DB
    detalle = models.TextField(blank=True, null=True)  # Para insumos varios
    total = models.DecimalField(max_digits=12, decimal_places=2)
    es_credito = models.BooleanField(default=False)
    pagada = models.BooleanField(default=False)
    saldo = models.DecimalField(max_digits=12, decimal_places=2, default=0)  # Para créditos
    fecha = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if self.es_credito and not self.pagada and self.saldo == 0:
            self.saldo = self.total
        super().save(*args, **kwargs)

class EstadoConversacion(models.Model):
    whatsapp_id = models.CharField(max_length=20, unique=True)
    paso = models.CharField(max_length=50)
    dato_temp = models.TextField(blank=True)  # Almacena JSON con datos parciales

    def __str__(self):
        return f"{self.whatsapp_id} - {self.paso}"