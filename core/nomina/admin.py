

from django.contrib import admin
from .models import *

admin.site.register(Taller)
admin.site.register(Empleado)

admin.site.register(RegistroProduccion)
admin.site.register(Venta)