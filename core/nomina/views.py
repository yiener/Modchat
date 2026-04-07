import json
import requests
import os
import re
from decimal import Decimal
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.db.models import Sum, Q
from .models import (
    Taller, Empleado, Inventario, RegistroProduccion, DetalleProduccion,
    Venta, Proveedor, FacturaInsumo, EstadoConversacion
)
from groq import Groq
from django.utils import timezone
from datetime import timedelta
# Configuración
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
WA_TOKEN = os.getenv("WA_TOKEN", "")
PHONE_ID = os.getenv("PHONE_ID", "")
VERIFY_TOKEN = os.getenv("VERIFY_TOKEN", "")

client = Groq(api_key=GROQ_API_KEY)

print("🚀 ARCHIVO VIEWS.PY CARGADO CORRECTAMENTE")
print(f"📅 Hora actual: {__import__('datetime').datetime.now()}")

def enviar_mensaje(telefono, texto):
    print(f"📤 ENVIANDO a {telefono}: {texto[:50]}...")
    
    url = f"https://graph.facebook.com/v18.0/{PHONE_ID}/messages"
    headers = {"Authorization": f"Bearer {WA_TOKEN}", "Content-Type": "application/json"}
    data = {"messaging_product": "whatsapp", "to": telefono, "type": "text", "text": {"body": texto}}
    
    try:
        response = requests.post(url, json=data, headers=headers)
        print(f"📥 CÓDIGO RESPUESTA: {response.status_code}")
        
        if response.status_code != 200:
            print(f"❌ ERROR DE WHATSAPP: {response.status_code}")
            print(f"📄 DETALLES: {response.text}")
            return False
        else:
            print(f"✅ MENSAJE ENVIADO OK")
            return True
            
    except Exception as e:
        print(f"🔥 ERROR DE CONEXIÓN: {type(e).__name__}: {e}")
        return False


def interpretar_mensaje(usuario, mensaje, estado=None):
    if usuario:
        rol = usuario.rol
        nombre = usuario.nombre
        taller = usuario.taller.nombre if usuario.taller else "N/A"
    else:
        rol = "NO_REGISTRADO"
        nombre = "Desconocido"
        taller = "N/A"

    paso_actual = estado.paso if estado else "NINGUNO"
    datos_temp = estado.dato_temp if estado and estado.dato_temp else "{}"
    try:
        datos_temp_obj = json.loads(datos_temp) if datos_temp else {}
    except:
        datos_temp_obj = {}

    # Escapar llaves para el formato
    datos_temp_json = json.dumps(datos_temp_obj, ensure_ascii=False, indent=2)
    datos_temp_json_escapado = datos_temp_json.replace('{', '{{').replace('}', '}}')

    prompt_template = """
Eres un asistente virtual para un sistema de gestión de taller de confección vía WhatsApp.
Debes interpretar los mensajes de los usuarios y determinar la intención y extraer información relevante.

Contexto del usuario:
- Rol: {rol}
- Nombre: {nombre}
- Taller: {taller}
- Estado actual de conversación: {paso_actual}
- Datos temporales guardados: {datos_temp}

Mensaje del usuario: "{mensaje}"

INSTRUCCIONES IMPORTANTES:
- Si el estado actual no es "NINGUNO", significa que el usuario está respondiendo a una pregunta previa. Debes interpretar su mensaje como respuesta a esa pregunta y completar los datos temporales. Las entidades que faltaban deben ser extraídas de este mensaje y fusionadas con las existentes.
- Para cada intent, hay entidades obligatorias. Si faltan, debes activar requires_followup = true y preguntar por el dato faltante en response. Guarda las entidades ya obtenidas en el campo "entities" para que se fusionen con el estado.
- No debes llamar a un handler si faltan datos; en su lugar, activa followup.

ORDEN DE PREGUNTAS PARA registrar_factura (tela):
1. Si falta "total", pregunta: "¿Cuál es el valor total de la compra?"
2. Si falta "proveedor" (o "vendedor"), pregunta: "¿Quién es el proveedor o vendedor?"
3. Si falta "nombre_tela" (y tipo es tela), pregunta: "¿Cuál es el nombre de la tela?"
4. Si falta "es_credito" (true/false), pregunta: "¿La compra es a CRÉDITO o CONTADO?"
Nota: Si el usuario ya indicó en el mensaje inicial si es crédito o contado (ej. "a contado"), entonces ya tienes es_credito y no preguntes.

REGLAS POR INTENT (entidades obligatorias marcadas con *):

- registrar_factura:
  * tipo (tela/insumo)
  * total (valor numérico)
  * proveedor o vendedor
  Si tipo = "tela", además:
    * nombre_tela
    * metraje
  Si falta alguna, activa followup y pregunta específicamente por el dato faltante, siguiendo el orden anterior.
  Ejemplo de mensaje incompleto: "compre tela ruru 200 metros" → falta total y proveedor. Debes activar followup, guardar {tipo:"tela", nombre_tela:"ruru", metraje:200} y preguntar "¿Cuál es el valor total y el proveedor?" (puedes preguntar ambos en una sola pregunta si es claro, pero es mejor uno por uno para no confundir).
  Ejemplo con "a contado": "hice una compra a contado 200 metros de tela" → entidades: tipo="tela", metraje=200, es_credito=false. Faltan total, proveedor, nombre_tela. Activa followup preguntando "¿Cuál es el valor total?"

- consultar_stock_telas:
  Entidades opcionales: nombre_tela
  No requiere followup.

- consultar_deudas_telas:
  No requiere followup.

- pagar_factura:
  * proveedor
  (monto opcional)
  Si falta proveedor, activa followup.

- reportar_produccion:
  * referencia
  * cantidad (o tallas)
  Si falta, activa followup.

- asignar_precio:
  * precio
  (Normalmente ocurre en respuesta a una solicitud, así que el estado debe estar en "ASIGNAR_PRECIO")

- consultar_nomina_pendiente:
  No requiere followup. Muestra todos los pendientes.

- pagar_nomina:
  * nombre_empleado
  Si falta, activa followup.

- consultar_mi_nomina:
  No requiere followup.

- registrar_venta:
  * referencia
  * talla
  * cantidad
  * ubicacion (local/bodega) o se puede inferir del contexto
  * cliente si es fiado
  Si falta, activa followup.

- consultar_cartera:
  No requiere followup.



  - registrar_factura:
  * tipo (tela/insumo)
  * total (valor numérico)
  * proveedor o vendedor
  Si tipo = "tela", además:
    * nombre_tela
    * metraje
  Si falta alguna, activa followup y pregunta específicamente por el dato faltante, siguiendo el orden anterior.
  Ejemplo de mensaje incompleto: "compre tela ruru 200 metros" → falta total y proveedor. Debes activar followup, guardar {tipo:"tela", nombre_tela:"ruru", metraje:200} y preguntar "¿Cuál es el valor total de la compra?" (luego proveedor, etc.).
  Ejemplo con "a contado": "hice una compra a contado 200 metros de tela" → entidades: tipo="tela", metraje=200, es_credito=false. Faltan total, proveedor, nombre_tela. Activa followup preguntando "¿Cuál es el valor total?"

  IMPORTANTE: No confundir con consultas de deudas. Si el mensaje contiene palabras como "debo", "deuda", "pendiente", "pagar" y se refiere a telas, probablemente es consultar_deudas_telas o pagar_factura, NO registrar_factura.

- consultar_stock_telas:
  Entidades opcionales: nombre_tela
  No requiere followup.
  Ejemplos: "¿Cuánta tela tengo?", "stock de drill", "inventario de telas", "qué telas hay", "dame el inventario de tela", "cuánta tela hay"

- consultar_deudas_telas:
  Entidades opcionales: proveedor (para filtrar)
  No requiere followup.
  Ejemplos: "¿Cuánto debo de tela?", "deudas con proveedores", "qué debo de tela", "cuánto tengo que pagar por telas", "deuda de telas", "cuanto debo de tela", "deudas pendientes de telas", "cuánto debo", "dame mis deudas de telas"
  IMPORTANTE: Si el usuario pregunta "cuánto debo de tela" o similar, el intent debe ser consultar_deudas_telas, independientemente de que haya mencionado "tela". No confundir con registrar_factura.

- pagar_factura:
  * proveedor
  (monto opcional)
  Si falta proveedor, activa followup.
  Ejemplos: "Pagué la factura de drill a Don Pepe", "abonar $50.000 a la deuda de tela", "quiero pagar la deuda con invertes"

- reportar_produccion:
  * referencia
  * cantidad (o tallas)
  Si falta, activa followup.

- asignar_precio:
  * precio
  (Normalmente ocurre en respuesta a una solicitud, así que el estado debe estar en "ASIGNAR_PRECIO")

- consultar_nomina_pendiente:
  No requiere followup. Muestra todos los pendientes.
  Ejemplos: "dame la nómina", "pagos pendientes", "cuánto debo de nómina", "nomina"

- pagar_nomina:
  * nombre_empleado
  Si falta, activa followup.

- consultar_mi_nomina:
  No requiere followup.

- registrar_venta:
  * referencia
  * talla
  * cantidad
  * ubicacion (local/bodega) o se puede inferir del contexto
  * cliente si es fiado
  Si falta, activa followup.

- consultar_cartera:
  No requiere followup.
  Ejemplos: "¿Quiénes me deben?", "lista de fiados", "clientes con deuda", "cartera"

- pagar_fiado:
  * cliente
  * monto
  Si falta, activa followup.

- consultar_inventario_pt:
  Entidades opcionales: referencia, talla, ubicacion
  No requiere followup. (Nota: esto es para producto terminado, no para telas.)

- reporte_ventas:
  Entidades opcionales: periodo (hoy/semana/mes). Por defecto "hoy".
  No requiere followup.

- reporte_produccion:
  Entidades opcionales: empleado, periodo. Por defecto general del mes actual.
  No requiere followup.

- ninguno: cuando no se puede determinar.

- pagar_fiado:
  * cliente
  * monto
  Si falta, activa followup.

- consultar_inventario_pt:
  Entidades opcionales: referencia, talla, ubicacion
  No requiere followup. (Nota: esto es para producto terminado, no para telas.)

- reporte_ventas:
  Entidades opcionales: periodo (hoy/semana/mes). Por defecto "hoy".
  No requiere followup.

- reporte_produccion:
  Entidades opcionales: empleado, periodo. Por defecto general del mes actual.
  No requiere followup.

- ninguno: cuando no se puede determinar.

- consultar_facturas_insumos:
  Entidades opcionales: proveedor, insumo (nombre), fecha_desde, fecha_hasta
  No requiere followup. Muestra el listado de facturas de insumo (tipo="INSUMO") que coincidan con los filtros.
  Ejemplos: "dame la factura de compra de insumos", "dame todos los insumos que he comprado", "listado de compras de botones", "facturas de pglb"

  - Usuario: "dame la factura de compra de insumos"
  Estado: NINGUNO
  Debes devolver:
  {{
    "intent": "consultar_facturas_insumos",
    "entities": {{}},
    "requires_followup": false
  }}

- Usuario: "dame todos los insumos que he comprado de botones"
  Estado: NINGUNO
  Debes devolver:
  {{
    "intent": "consultar_facturas_insumos",
    "entities": {{"insumo": "botones"}},
    "requires_followup": false
  }}


EJEMPLOS DE RESPUESTA CON FOLLOWUP:

- Usuario: "compre tela ruru 200 metros"
  Estado: NINGUNO
  Debes devolver:
  {{
    "intent": "registrar_factura",
    "entities": {{"tipo": "tela", "nombre_tela": "ruru", "metraje": 200}},
    "response": "¿Cuál es el valor total de la compra?",
    "requires_followup": true,
    "next_step": "ESPERANDO_TOTAL"
  }}

- Usuario: "30 millones" (estado actual "ESPERANDO_TOTAL", con datos_temp que incluye lo anterior)
  Debes devolver:
  {{
    "intent": "registrar_factura",
    "entities": {{"tipo": "tela", "nombre_tela": "ruru", "metraje": 200, "total": 30000000}},
    "response": "¿Quién es el proveedor o vendedor?",
    "requires_followup": true,
    "next_step": "ESPERANDO_PROVEEDOR"
  }}

- Usuario: "aritima" (estado "ESPERANDO_PROVEEDOR")
  Debes devolver:
  {{
    "intent": "registrar_factura",
    "entities": {{"tipo": "tela", "nombre_tela": "ruru", "metraje": 200, "total": 30000000, "proveedor": "aritima"}},
    "response": "¿Cuál es el nombre de la tela?",
    "requires_followup": true,
    "next_step": "ESPERANDO_NOMBRE_TELA"
  }}

- Usuario: "cucaso" (estado "ESPERANDO_NOMBRE_TELA")
  Debes devolver:
  {{
    "intent": "registrar_factura",
    "entities": {{"tipo": "tela", "nombre_tela": "cucaso", "metraje": 200, "total": 30000000, "proveedor": "aritima"}},
    "response": "¿La compra es a CRÉDITO o CONTADO?",
    "requires_followup": true,
    "next_step": "ESPERANDO_TIPO_PAGO"
  }}

- Usuario: "contado" (estado "ESPERANDO_TIPO_PAGO")
  Debes devolver:
  {{
    "intent": "registrar_factura",
    "entities": {{"tipo": "tela", "nombre_tela": "cucaso", "metraje": 200, "total": 30000000, "proveedor": "aritima", "es_credito": false}},
    "requires_followup": false
  }}

- Usuario: "credito"
  Similar con es_credito: true.

Si el usuario ya dijo "a contado" en el primer mensaje, entonces en el paso de tipo de pago no deberías preguntar, porque ya tienes es_credito. Ejemplo:
  Primer mensaje: "hice una compra a contado 200 metros de tela"
  Entidades iniciales: tipo="tela", metraje=200, es_credito=false. Faltan total, proveedor, nombre_tela.
  Debes activar followup preguntando "¿Cuál es el valor total?" (sin preguntar tipo de pago después).

Responde ÚNICAMENTE con un objeto JSON con esta estructura:
{{
  "intent": "nombre_del_intent",
  "entities": {{ ... }},
  "response": "mensaje de respuesta o pregunta",
  "requires_followup": true/false,
  "next_step": "nombre_paso_siguiente" // solo si requires_followup es true
}}
Asegúrate de que el JSON sea válido y no contenga texto adicional.
"""

    # ========== ESCAPE GENERAL DE LLAVES ==========
    # Lista de placeholders que usaremos en el formato
    placeholders = ['rol', 'nombre', 'taller', 'paso_actual', 'datos_temp', 'mensaje']
    # Reemplazar temporalmente los placeholders con marcadores únicos
    for ph in placeholders:
        prompt_template = prompt_template.replace(f'{{{ph}}}', f'@PH_{ph}@')
    # Duplicar todas las llaves simples restantes
    prompt_template = prompt_template.replace('{', '{{').replace('}', '}}')
    # Restaurar los placeholders originales
    for ph in placeholders:
        prompt_template = prompt_template.replace(f'@PH_{ph}@', f'{{{ph}}}')

    # Ahora aplicar formato seguro
    prompt = prompt_template.format(
        rol=rol,
        nombre=nombre,
        taller=taller,
        paso_actual=paso_actual,
        datos_temp=datos_temp_json_escapado,
        mensaje=mensaje
    )

    try:
        response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "system", "content": prompt}],
            temperature=0.0,
            response_format={"type": "json_object"}
        )
        contenido = response.choices[0].message.content
        resultado = json.loads(contenido)
        # Validar campos mínimos
        if "intent" not in resultado:
            resultado["intent"] = "ninguno"
        if "entities" not in resultado:
            resultado["entities"] = {}
        if "response" not in resultado:
            resultado["response"] = "No entendí. ¿Puedes repetirlo?"
        if "requires_followup" not in resultado:
            resultado["requires_followup"] = False
        return resultado
    except Exception as e:
        print(f"Error en interpretación con Groq: {e}")
        return {
            "intent": "ninguno",
            "entities": {},
            "response": "Lo siento, tuve un problema procesando tu mensaje. Intenta de nuevo.",
            "requires_followup": False
        }
@csrf_exempt
def whatsapp_webhook(request):
    # Verificación GET
    

    if request.method == 'GET':
        mode = request.GET.get('hub.mode')
        token = request.GET.get('hub.verify_token')
        challenge = request.GET.get('hub.challenge')
        if mode == 'subscribe' and token == VERIFY_TOKEN:
            return HttpResponse(challenge)
        return HttpResponse(status=403)

    # Procesamiento POST
    if request.method == 'POST':
        try:
            body = json.loads(request.body.decode('utf-8'))
            value = body['entry'][0]['changes'][0]['value']
        except (KeyError, IndexError, json.JSONDecodeError):
            return HttpResponse(status=200)

        if 'messages' not in value:
            return HttpResponse(status=200)

        message = value['messages'][0]
        texto = message.get('text', {}).get('body', '').strip()
        wa_id = message.get('from')
        t_low = texto.lower()

        # Buscar si el usuario ya existe
        empleado = Empleado.objects.filter(whatsapp_id=wa_id).first()

        # ==========================================
        # USUARIO NO REGISTRADO -> FLUJO DE REGISTRO
        # ==========================================
        if not empleado:
            estado, _ = EstadoConversacion.objects.get_or_create(whatsapp_id=wa_id, defaults={"paso": "INICIO"})
            # Copiar el flujo de registro original aquí (lo mismo que tenías)
            if estado.paso == "INICIO":
                enviar_mensaje(wa_id, "👋 Bienvenido al Sistema.\n\n¿Qué eres?\n1️⃣ Administrador\n2️⃣ Empleado")
                estado.paso = "TIPO_USUARIO"; estado.save()
            elif estado.paso == "TIPO_USUARIO":
                if texto == "1":
                    estado.paso = "ADMIN_NOMBRE"; estado.save()
                    enviar_mensaje(wa_id, "Dime tu nombre y apellido.")
                elif texto == "2":
                    estado.paso = "EMP_CODIGO"; estado.save()
                    enviar_mensaje(wa_id, "Escribe el código de empresa:")
            elif estado.paso == "ADMIN_NOMBRE":
                estado.dato_temp = texto; estado.paso = "ADMIN_EMPRESA"; estado.save()
                enviar_mensaje(wa_id, "Nombre de tu empresa:")
            elif estado.paso == "ADMIN_EMPRESA":
                estado.dato_temp += "|" + texto; estado.paso = "ADMIN_UBICACION"; estado.save()
                enviar_mensaje(wa_id, "Ubicación:")
            elif estado.paso == "ADMIN_UBICACION":
                nombre_a, nombre_e = estado.dato_temp.split("|")
                taller = Taller.objects.create(nombre=nombre_e, ubicacion=texto)
                Empleado.objects.create(nombre=nombre_a, whatsapp_id=wa_id, rol="ADMINISTRADOR", taller=taller)
                estado.delete()
                enviar_mensaje(wa_id, f"✅ Registro exitoso.\nCódigo para empleados: *{taller.codigo_empresa}*")
            elif estado.paso == "EMP_CODIGO":
                taller = Taller.objects.filter(codigo_empresa=texto).first()
                if taller:
                    estado.dato_temp = str(taller.id); estado.paso = "EMP_NOMBRE"; estado.save()
                    enviar_mensaje(wa_id, "Dime tu nombre y apellido.")
                else:
                    enviar_mensaje(wa_id, "❌ Código incorrecto.")
            elif estado.paso == "EMP_NOMBRE":
                estado.dato_temp += "|" + texto; estado.paso = "EMP_ROL"; estado.save()
                enviar_mensaje(wa_id, "Tu rol:\n1. Cortador\n2. Costurero\n3. Terminacion\n4. Empacador")
            elif estado.paso == "EMP_ROL":
                roles = {"1":"CORTADOR", "2":"COSTURERO", "3":"TERMINACION", "4":"EMPACADOR"}
                if texto in roles:
                    tid, nom = estado.dato_temp.split("|")
                    Empleado.objects.create(nombre=nom, whatsapp_id=wa_id, rol=roles[texto], taller_id=tid)
                    estado.delete()
                    enviar_mensaje(wa_id, "✅ Registro exitoso.")
                else:
                    enviar_mensaje(wa_id, "Opción no válida.")
            return HttpResponse(status=200)

        # ==========================================
        # USUARIO REGISTRADO -> PROCESAR CON GROQ
        # ==========================================
        # Obtener o crear estado de conversación para este usuario
        estado, created = EstadoConversacion.objects.get_or_create(whatsapp_id=wa_id, defaults={"paso": "NINGUNO", "dato_temp": "{}"})

        # Llamar a Groq para interpretar el mensaje
        resultado = interpretar_mensaje(empleado, texto, estado)

        # Si requiere seguimiento, guardamos el estado y enviamos la respuesta
        if resultado["intent"] == "ninguno" and estado and estado.paso != "NINGUNO":
            estado.paso = resultado.get("next_step", "ESPERANDO_DATOS")
            # Combinar datos temporales anteriores con nuevas entidades
            try:
                datos_previos = json.loads(estado.dato_temp) if estado.dato_temp else {}
            except:
                datos_previos = {}
            # Las nuevas entidades se guardan; si hay conflicto, se sobreescriben
            datos_previos.update(resultado.get("entities", {}))
            estado.dato_temp = json.dumps(datos_previos)
            estado.save()
            enviar_mensaje(wa_id, resultado["response"])
            return HttpResponse(status=200)

        # Si no requiere seguimiento, procesamos el intent
        intent = resultado["intent"]
        entities = resultado.get("entities", {})

        # Manejadores según intent
        respuesta = ""

        if intent == "registrar_factura":
            respuesta = handle_registrar_factura(empleado, entities , estado)
        elif intent == "consultar_stock_telas":
            respuesta = handle_consultar_stock_telas(empleado, entities)
        elif intent == "consultar_deudas_telas":
            respuesta = handle_consultar_deudas_telas(empleado, entities)
        elif intent == "pagar_factura":
            respuesta = handle_pagar_factura(empleado, entities)
        elif intent == "reportar_produccion":
            respuesta = handle_reportar_produccion(empleado, entities)
        elif intent == "asignar_precio":
            respuesta = handle_asignar_precio(empleado, entities, estado)
        elif intent == "consultar_nomina_pendiente":
            respuesta = handle_consultar_nomina_pendiente(empleado, entities)
        elif intent == "pagar_nomina":
            respuesta = handle_pagar_nomina(empleado, entities)
        elif intent == "registrar_venta":
            respuesta = handle_registrar_venta(empleado, entities)
        elif intent == "consultar_cartera":
            respuesta = handle_consultar_cartera(empleado, entities)
        elif intent == "pagar_fiado":
            respuesta = handle_pagar_fiado(empleado, entities)
        elif intent == "consultar_inventario_pt":
            respuesta = handle_consultar_inventario_pt(empleado, entities)
        elif intent == "reporte_ventas":
            respuesta = handle_reporte_ventas(empleado, entities)
        elif intent == "reporte_produccion":
            respuesta = handle_reporte_produccion(empleado, entities)
        elif intent == "ninguno":
            respuesta = resultado["response"]  # Usar la respuesta generada por Groq
        elif intent == "consultar_facturas_insumos":
          respuesta = handle_consultar_facturas_insumos(empleado, entities)
        else:
            respuesta = "Lo siento, no entendí. Intenta de nuevo."

        # Enviar respuesta
        enviar_mensaje(wa_id, respuesta)

        # Si todo salió bien, podemos limpiar el estado (opcional, dependiendo del flujo)
        # Pero a veces queremos mantenerlo para próximas interacciones. Por ahora, lo dejamos como está.
        # Podríamos resetear el paso a "NINGUNO" pero mantener dato_temp? Mejor no.
        # Si el intent no requiere estado, podemos poner paso a "NINGUNO"
        if not resultado.get("requires_followup"):
            estado.paso = "NINGUNO"
            estado.dato_temp = "{}"
            estado.save()

        return HttpResponse(status=200)
    
def handle_consultar_facturas_insumos(empleado, entities):
    if empleado.rol != 'ADMINISTRADOR':
        return "❌ Solo el administrador puede consultar facturas de insumos."
    
    # Filtros básicos
    facturas = FacturaInsumo.objects.filter(tipo='INSUMO').order_by('-fecha')
    
    proveedor = entities.get('proveedor')
    if proveedor:
        facturas = facturas.filter(
            Q(proveedor__nombre__icontains=proveedor) | Q(vendedor__icontains=proveedor)
        )
    
    insumo_nombre = entities.get('insumo')
    if insumo_nombre:
        # Buscar en el campo detalle (o nombre_tela, que para insumos podría usarse)
        facturas = facturas.filter(
            Q(detalle__icontains=insumo_nombre) | Q(nombre_tela__icontains=insumo_nombre)
        )
    
    if not facturas.exists():
        return "No hay facturas de insumos registradas con esos criterios."
    
    respuesta = "📋 *FACTURAS DE INSUMOS:*\n"
    for f in facturas[:10]:  # Limitamos a 10 para no saturar WhatsApp
        proveedor_str = f.proveedor.nombre if f.proveedor else f.vendedor
        estado = "Crédito" if f.es_credito and not f.pagada else "Pagada" if f.pagada else "Crédito parcial"
        respuesta += f"• {f.fecha.strftime('%d/%m/%Y')} - {proveedor_str}: ${f.total} ({estado})"
        if f.detalle:
            respuesta += f" - {f.detalle}"
        respuesta += "\n"
    
    if facturas.count() > 10:
        respuesta += f"\n... y {facturas.count() - 10} facturas más."
    
    return respuesta


def handle_registrar_factura(empleado, entities, estado=None):
    if empleado.rol != 'ADMINISTRADOR':
        return "❌ Solo el administrador puede registrar facturas."

    # Si hay estado y estamos en medio de un registro, fusionar entidades
    if estado and estado.paso in ["ESPERANDO_DATOS_FACTURA", "ESPERANDO_TIPO", "ESPERANDO_TOTAL", "ESPERANDO_PROVEEDOR"] and estado.dato_temp:
        try:
            datos_previos = json.loads(estado.dato_temp)
            # Combinar, dando prioridad a las nuevas entidades
            for k, v in entities.items():
                datos_previos[k] = v
            entities = datos_previos
        except:
            pass

    tipo = entities.get('tipo', '').upper()
    if not tipo:
        # Preguntar tipo y guardar estado
        if estado:
            estado.paso = "ESPERANDO_TIPO"
            estado.dato_temp = json.dumps(entities)
            estado.save()
        return "❓ ¿Es una compra de TELA o INSUMO?"

    if tipo not in ['TELA', 'INSUMO']:
        return "❌ El tipo debe ser TELA o INSUMO."

    total = entities.get('total', 0)
    if total <= 0:
        if estado:
            estado.paso = "ESPERANDO_TOTAL"
            estado.dato_temp = json.dumps(entities)
            estado.save()
        return "❓ ¿Cuál es el valor total de la compra?"

    proveedor_nombre = entities.get('vendedor') or entities.get('proveedor')
    if not proveedor_nombre:
        if estado:
            estado.paso = "ESPERANDO_PROVEEDOR"
            estado.dato_temp = json.dumps(entities)
            estado.save()
        return "❓ ¿Quién es el proveedor o vendedor?"

    if tipo == 'TELA':
        nombre_tela = entities.get('nombre_tela')
        if not nombre_tela:
            if estado:
                estado.paso = "ESPERANDO_NOMBRE_TELA"
                estado.dato_temp = json.dumps(entities)
                estado.save()
            return "❓ ¿Cuál es el nombre de la tela?"

        metraje = entities.get('metraje', 0)
        if metraje <= 0:
            if estado:
                estado.paso = "ESPERANDO_METRAJE"
                estado.dato_temp = json.dumps(entities)
                estado.save()
            return "❓ ¿Cuántos metros compraste?"

    es_credito = entities.get('es_credito')
    if es_credito is None:
        if estado:
            estado.paso = "ESPERANDO_TIPO_PAGO"
            estado.dato_temp = json.dumps(entities)
            estado.save()
        return f"❓ La compra de {nombre_tela or 'insumo'} por ${total} ¿es a CRÉDITO o CONTADO?"

    # Si llegamos aquí, tenemos todos los datos
    proveedor, _ = Proveedor.objects.get_or_create(nombre=proveedor_nombre)
    factura = FacturaInsumo.objects.create(
        tipo=tipo,
        nombre_tela=nombre_tela if tipo == 'TELA' else '',
        metraje=metraje if tipo == 'TELA' else 0,
        proveedor=proveedor,
        vendedor=proveedor_nombre if not proveedor else '',
        detalle=entities.get('detalle', ''),
        total=total,
        es_credito=es_credito,
        pagada=False if es_credito else True,
        saldo=total if es_credito else 0
    )

    # Limpiar estado si existía
    if estado and estado.paso != "NINGUNO":
        estado.delete()

    msg = f"✅ Factura de {tipo} registrada por ${total}."
    if es_credito:
        msg += f" Queda como crédito pendiente con {proveedor_nombre}."
    else:
        msg += f" Pagada de contado."
    return msg


def handle_consultar_stock_telas(empleado, entities):
    if empleado.rol != 'ADMINISTRADOR':
        return "❌ Solo el administrador puede consultar stock de telas."
    nombre_tela = entities.get('nombre_tela')
    facturas = FacturaInsumo.objects.filter(tipo='TELA')
    if nombre_tela:
        facturas = facturas.filter(nombre_tela__icontains=nombre_tela)
    stocks = facturas.values('nombre_tela').annotate(total_mts=Sum('metraje'))
    if not stocks:
        return "No hay telas en inventario."
    respuesta = "🧵 *STOCK DE TELAS:*\n"
    for s in stocks:
        deudas = facturas.filter(nombre_tela=s['nombre_tela'], es_credito=True, pagada=False).exists()
        respuesta += f"• {s['nombre_tela']}: {s['total_mts']} mts"
        if deudas:
            respuesta += " (con deuda pendiente)"
        respuesta += "\n"
    return respuesta


def handle_consultar_deudas_telas(empleado, entities):
    if empleado.rol != 'ADMINISTRADOR':
        return "❌ Solo el administrador puede consultar deudas."

    deudas = FacturaInsumo.objects.filter(tipo='TELA', es_credito=True, pagada=False)
    total_deuda = deudas.aggregate(Sum('saldo'))['saldo__sum'] or 0
    if total_deuda == 0:
        return "✅ No tienes deudas de tela pendientes."

    respuesta = f"💸 *DEUDA TOTAL TELAS: ${total_deuda}*\n\n"
    for d in deudas:
        prov = d.proveedor.nombre if d.proveedor else d.vendedor
        respuesta += f"• {prov}: ${d.saldo} ({d.nombre_tela})\n"
    return respuesta


def handle_pagar_factura(empleado, entities):
    if empleado.rol != 'ADMINISTRADOR':
        return "❌ Solo el administrador puede pagar facturas."

    proveedor_nombre = entities.get('proveedor')
    if not proveedor_nombre:
        return "❌ Debes indicar el proveedor."

    monto = entities.get('monto', 0)
    if monto <= 0:
        # Si no especifica monto, se asume pago total de todas las facturas de ese proveedor
        monto = None  # luego tratamos

    # Buscar facturas pendientes de ese proveedor
    facturas = FacturaInsumo.objects.filter(
        Q(proveedor__nombre__icontains=proveedor_nombre) | Q(vendedor__icontains=proveedor_nombre),
        es_credito=True, pagada=False
    )

    if not facturas.exists():
        return f"No hay facturas pendientes de {proveedor_nombre}."

    if monto is None:
        # Pagar todas
        total_pagado = 0
        for f in facturas:
            total_pagado += f.saldo
            f.pagada = True
            f.saldo = 0
            f.save()
        return f"✅ Se pagaron todas las facturas de {proveedor_nombre} por un total de ${total_pagado}."
    else:
        # Pagar parcialmente: aplicar monto a la factura más antigua o distribuir? 
        # Simplificamos: aplicamos a la primera factura encontrada.
        factura = facturas.first()
        if factura.saldo <= monto:
            monto_restante = monto - factura.saldo
            factura.pagada = True
            factura.saldo = 0
            factura.save()
            msg = f"✅ Se pagó la factura de {factura.nombre_tela} por ${factura.total}. "
            if monto_restante > 0:
                msg += f"Sobrante: ${monto_restante} (no se aplicó a otras facturas)."
            return msg
        else:
            factura.saldo -= monto
            factura.save()
            return f"✅ Se abonaron ${monto} a la factura de {factura.nombre_tela}. Saldo restante: ${factura.saldo}."
        



def handle_reportar_produccion(empleado, entities):
    # Empleado (no admin) reporta producción
    if empleado.rol == 'ADMINISTRADOR':
        return "❌ Como administrador, no puedes reportar producción. Usa los comandos de gestión."

    referencia = entities.get('referencia')
    if not referencia:
        return "❌ Debes indicar la referencia."

    # Obtener las tallas del dict entities.get('tallas', {})
    tallas = entities.get('tallas', {})
    if not tallas:
        # Si no viene como dict, puede venir cantidad total
        cantidad_total = entities.get('cantidad', 0)
        if cantidad_total <= 0:
            return "❌ Debes indicar la cantidad."
        # Asumimos talla única "Única"
        tallas = {"Única": cantidad_total}

    # Verificar si el empleado tiene precio por prenda definido
    if empleado.pago_por_prenda == 0:
        # Solicitar precio al administrador
        admin = Empleado.objects.filter(rol='ADMINISTRADOR', taller=empleado.taller).first()
        if not admin:
            return "❌ No hay administrador registrado en tu taller."

        # Guardar estado para el admin
        estado_admin, _ = EstadoConversacion.objects.get_or_create(whatsapp_id=admin.whatsapp_id)
        # Guardar datos de la producción pendiente
        data = {
            'empleado_id': empleado.id,
            'referencia': referencia,
            'tallas': tallas,
            'mensaje_original': f"Reporte de {empleado.nombre}: Ref {referencia} con tallas: {tallas}"
        }
        estado_admin.paso = "ASIGNAR_PRECIO"
        estado_admin.dato_temp = json.dumps(data)
        estado_admin.save()

        # Enviar mensaje al admin
        enviar_mensaje(admin.whatsapp_id, 
                       f"🚨 *{empleado.nombre}* reportó producción:\n"
                       f"Referencia: {referencia}\n"
                       f"Tallas: {', '.join([f'{talla}: {cant}' for talla, cant in tallas.items()])}\n"
                       f"¿Cuál es el precio por prenda para esta referencia/operación?")

        return "✅ Reporte enviado al administrador para asignación de precio."
    else:
        # Ya tiene precio, crear el registro
        precio_unitario = empleado.pago_por_prenda
        registro = RegistroProduccion.objects.create(
            empleado=empleado,
            referencia=referencia,
            pagado=False
        )
        total_pago = 0
        for talla, cantidad in tallas.items():
            subtotal = cantidad * precio_unitario
            DetalleProduccion.objects.create(
                registro=registro,
                talla=talla,
                cantidad=cantidad,
                precio_unitario=precio_unitario,
                subtotal=subtotal
            )
            total_pago += subtotal
        return f"✅ Producción registrada. Total a pagar: ${total_pago}"
    


def handle_asignar_precio(empleado, entities, estado):
    # Solo administrador puede asignar precio
    if empleado.rol != 'ADMINISTRADOR':
        return "❌ Solo el administrador puede asignar precios."

    # Verificar que hay un estado con datos de producción pendiente
    if not estado or estado.paso != "ASIGNAR_PRECIO":
        return "❌ No hay ninguna solicitud de precio pendiente."

    precio = entities.get('precio', 0)
    if precio <= 0:
        return "❌ Debes indicar un precio válido."

    try:
        data = json.loads(estado.dato_temp)
    except:
        return "❌ Error en los datos de la solicitud."

    empleado_id = data.get('empleado_id')
    referencia = data.get('referencia')
    tallas = data.get('tallas', {})

    if not empleado_id or not referencia or not tallas:
        return "❌ Datos incompletos en la solicitud."

    try:
        emp = Empleado.objects.get(id=empleado_id)
    except Empleado.DoesNotExist:
        return "❌ El empleado ya no existe."

    # Guardar el precio en el perfil del empleado (opcional, para futuras veces)
    emp.pago_por_prenda = precio
    emp.save()

    # Crear el registro de producción
    registro = RegistroProduccion.objects.create(
        empleado=emp,
        referencia=referencia,
        pagado=False
    )
    total_pago = 0
    for talla, cantidad in tallas.items():
        subtotal = cantidad * precio
        DetalleProduccion.objects.create(
            registro=registro,
            talla=talla,
            cantidad=cantidad,
            precio_unitario=precio,
            subtotal=subtotal
        )
        total_pago += subtotal

    # Limpiar el estado del admin
    estado.delete()

    # Notificar al empleado
    enviar_mensaje(emp.whatsapp_id, f"✅ Tu reporte de Ref {referencia} fue aprobado a ${precio} por prenda. Total: ${total_pago}")

    return f"✅ Precio asignado: ${precio}. Producción registrada para {emp.nombre}."



def handle_consultar_nomina_pendiente(empleado, entities):
    # Si es empleado, solo ve su propia nómina
    if empleado.rol != 'ADMINISTRADOR':
        return handle_consultar_mi_nomina(empleado, entities)

    # Admin ve todos los pendientes, sin preguntas adicionales
    pendientes = RegistroProduccion.objects.filter(pagado=False).values(
        'empleado__nombre', 'empleado__id'
    ).annotate(total=Sum('detalles__subtotal')).order_by('empleado__nombre')

    if not pendientes:
        return "✅ No hay pagos pendientes de nómina."

    respuesta = "💰 *NÓMINA PENDIENTE:*\n"
    for p in pendientes:
        respuesta += f"• {p['empleado__nombre']}: ${p['total']}\n"
    return respuesta



def handle_pagar_nomina(empleado, entities):
    if empleado.rol != 'ADMINISTRADOR':
        return "❌ Solo el administrador puede pagar nómina."

    nombre_empleado = entities.get('nombre_empleado')
    if not nombre_empleado:
        return "❌ Debes indicar el nombre del empleado."

    # Buscar empleado por nombre (puede haber varios, pero asumimos único)
    emp = Empleado.objects.filter(nombre__icontains=nombre_empleado).first()
    if not emp:
        return f"❌ No se encontró empleado con nombre {nombre_empleado}."

    # Marcar todos los registros no pagados de ese empleado como pagados
    registros = RegistroProduccion.objects.filter(empleado=emp, pagado=False)
    if not registros.exists():
        return f"✅ {emp.nombre} no tiene pagos pendientes."

    total = registros.aggregate(total=Sum('detalles__subtotal'))['total'] or 0
    registros.update(pagado=True)
    return f"✅ Nómina de {emp.nombre} pagada: ${total}."




def handle_registrar_venta(empleado, entities):
    if empleado.rol != 'ADMINISTRADOR':
        return "❌ Solo el administrador puede registrar ventas."

    referencia = entities.get('referencia')
    talla = entities.get('talla')
    cantidad = entities.get('cantidad', 0)
    ubicacion = entities.get('ubicacion', '').upper()
    if ubicacion not in ['LOCAL', 'BODEGA']:
        ubicacion = None  # Intentar deducir después

    if not referencia or not talla or cantidad <= 0:
        return "❌ Faltan datos: referencia, talla y cantidad son obligatorios."

    es_fiado = entities.get('es_fiado', False)
    cliente = entities.get('cliente', 'Contado') if es_fiado else 'Contado'

    # Buscar en inventario
    if not ubicacion:
        # Si no especifica, buscar en ambas y ver si hay suficiente
        inv_items = Inventario.objects.filter(referencia=referencia, talla=talla)
        if not inv_items.exists():
            return f"❌ No hay inventario de {referencia} talla {talla}."
        # Elegir la ubicación con suficiente stock
        item_con_stock = inv_items.filter(cantidad__gte=cantidad).first()
        if not item_con_stock:
            return f"❌ Stock insuficiente en todas las ubicaciones para {referencia} talla {talla}."
        ubicacion = item_con_stock.ubicacion
        inventario = item_con_stock
    else:
        inventario = Inventario.objects.filter(referencia=referencia, talla=talla, ubicacion=ubicacion).first()
        if not inventario:
            return f"❌ No hay inventario de {referencia} talla {talla} en {ubicacion}."
        if inventario.cantidad < cantidad:
            return f"❌ Stock insuficiente en {ubicacion}. Disponible: {inventario.cantidad}"

    # Descontar del inventario
    inventario.cantidad -= cantidad
    inventario.save()

    # Calcular total (necesitamos precio de venta - podría venir de entities o de un modelo PrecioProducto)
    # Por ahora asumimos que el total se calcula después o viene en entities.
    total_venta = entities.get('total', 0)
    if total_venta == 0:
        # Si no viene, podemos dejarlo 0 y que el admin lo actualice después
        total_venta = 0

    # Crear venta
    venta = Venta.objects.create(
        cliente=cliente,
        referencia=referencia,
        talla=talla,
        cantidad=cantidad,
        total=total_venta,
        es_fiado=es_fiado,
        saldo=total_venta if es_fiado else 0,
        liquidada=not es_fiado
    )

    msg = f"✅ Venta registrada: {cantidad} {referencia} talla {talla} en {ubicacion}."
    if es_fiado:
        msg += f" Queda como crédito a nombre de {cliente} por ${total_venta}."
    return msg



def handle_consultar_cartera(empleado, entities):
    if empleado.rol != 'ADMINISTRADOR':
        return "❌ Solo el administrador puede consultar cartera."

    deudores = Venta.objects.filter(es_fiado=True, liquidada=False).values('cliente').annotate(
        total_deuda=Sum('saldo')
    ).order_by('cliente')

    if not deudores:
        return "✅ No hay clientes con deudas pendientes."

    respuesta = "📋 *CARTERA (DEUDORES):*\n"
    for d in deudores:
        respuesta += f"• {d['cliente']}: ${d['total_deuda']}\n"
    return respuesta



def handle_pagar_fiado(empleado, entities):
    if empleado.rol != 'ADMINISTRADOR':
        return "❌ Solo el administrador puede registrar pagos de fiados."

    cliente = entities.get('cliente')
    if not cliente:
        return "❌ Debes indicar el nombre del cliente."

    monto = entities.get('monto', 0)
    if monto <= 0:
        return "❌ Debes indicar un monto válido."

    # Buscar ventas fiadas no liquidadas de ese cliente, ordenadas por fecha
    ventas = Venta.objects.filter(cliente__icontains=cliente, es_fiado=True, liquidada=False).order_by('fecha')
    if not ventas.exists():
        return f"❌ No se encontraron deudas para el cliente {cliente}."

    monto_restante = monto
    pagos_aplicados = []
    for venta in ventas:
        if monto_restante <= 0:
            break
        if venta.saldo <= monto_restante:
            monto_restante -= venta.saldo
            venta.saldo = 0
            venta.liquidada = True
            venta.save()
            pagos_aplicados.append(f"Venta {venta.id}: ${venta.total}")
        else:
            venta.saldo -= monto_restante
            venta.save()
            pagos_aplicados.append(f"Venta {venta.id}: abono ${monto_restante}")
            monto_restante = 0

    msg = f"✅ Pago registrado. Monto aplicado: ${monto - monto_restante}. "
    if monto_restante > 0:
        msg += f"Sobrante: ${monto_restante} (no hay más deudas)."
    return msg




def handle_consultar_inventario_pt(empleado, entities):
    if empleado.rol != 'ADMINISTRADOR':
        # Quizás los empleados también pueden ver inventario? Depende.
        return "❌ Solo el administrador puede consultar inventario de producto terminado."

    referencia = entities.get('referencia')
    talla = entities.get('talla')
    ubicacion = entities.get('ubicacion', '').upper()
    if ubicacion and ubicacion not in ['LOCAL', 'BODEGA']:
        ubicacion = None

    inventario = Inventario.objects.all()
    if referencia:
        inventario = inventario.filter(referencia__icontains=referencia)
    if talla:
        inventario = inventario.filter(talla=talla)
    if ubicacion:
        inventario = inventario.filter(ubicacion=ubicacion)

    if not inventario.exists():
        return "No hay productos en inventario con esos criterios."

    respuesta = "📦 *PRODUCTO TERMINADO:*\n"
    for i in inventario:
        respuesta += f"• {i.referencia} T{i.talla} ({i.ubicacion}): {i.cantidad}\n"
    return respuesta


def handle_reporte_ventas(empleado, entities):
    if empleado.rol != 'ADMINISTRADOR':
        return "❌ Solo el administrador puede ver reportes de ventas."

    periodo = entities.get('periodo', 'hoy').lower()
    hoy = timezone.now().date()
    if periodo == 'hoy':
        inicio = hoy
        fin = hoy + timedelta(days=1)
    elif periodo == 'semana':
        inicio = hoy - timedelta(days=hoy.weekday())
        fin = inicio + timedelta(days=7)
    elif periodo == 'mes':
        inicio = hoy.replace(day=1)
        # último día del mes
        if hoy.month == 12:
            fin = hoy.replace(day=31)
        else:
            fin = (hoy.replace(day=1) + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    else:
        return "Periodo no válido. Usa: hoy, semana, mes."

    ventas = Venta.objects.filter(fecha__date__gte=inicio, fecha__date__lt=fin)
    total_contado = ventas.filter(es_fiado=False).aggregate(Sum('total'))['total__sum'] or 0
    total_fiado = ventas.filter(es_fiado=True).aggregate(Sum('total'))['total__sum'] or 0
    total_general = total_contado + total_fiado

    respuesta = f"📊 *REPORTE DE VENTAS ({periodo.capitalize()})*\n"
    respuesta += f"Ventas contado: ${total_contado}\n"
    respuesta += f"Ventas fiado: ${total_fiado}\n"
    respuesta += f"Total: ${total_general}\n"
    respuesta += f"Cantidad de ventas: {ventas.count()}"
    return respuesta


def handle_reporte_produccion(empleado, entities):
    if empleado.rol != 'ADMINISTRADOR':
        # Podría permitir que el empleado vea su propia producción
        empleado_filtro = empleado
        periodo = entities.get('periodo', 'mes').lower()
    else:
        empleado_filtro = None
        if entities.get('empleado'):
            emp_nombre = entities.get('empleado')
            empleado_filtro = Empleado.objects.filter(nombre__icontains=emp_nombre).first()
        periodo = entities.get('periodo', 'mes').lower()

    hoy = timezone.now().date()
    if periodo == 'hoy':
        inicio = hoy
        fin = hoy + timedelta(days=1)
    elif periodo == 'semana':
        inicio = hoy - timedelta(days=hoy.weekday())
        fin = inicio + timedelta(days=7)
    elif periodo == 'mes':
        inicio = hoy.replace(day=1)
        if hoy.month == 12:
            fin = hoy.replace(day=31)
        else:
            fin = (hoy.replace(day=1) + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    else:
        return "Periodo no válido. Usa: hoy, semana, mes."

    registros = RegistroProduccion.objects.filter(fecha__date__gte=inicio, fecha__date__lt=fin)
    if empleado_filtro:
        registros = registros.filter(empleado=empleado_filtro)

    if not registros.exists():
        return "No hay producción en ese período."

    # Agrupar por empleado
    from django.db.models import Sum
    resumen = registros.values('empleado__nombre').annotate(
        total=Sum('detalles__subtotal'),
        unidades=Sum('detalles__cantidad')
    ).order_by('empleado__nombre')

    respuesta = f"📈 *PRODUCCIÓN ({periodo.capitalize()})*\n"
    for r in resumen:
        respuesta += f"• {r['empleado__nombre']}: {r['unidades']} unidades - ${r['total']}\n"
    return respuesta


def handle_consultar_mi_nomina(empleado, entities):
    if empleado.rol == 'ADMINISTRADOR':
        return "Como administrador, usa 'consultar_nomina_pendiente' para ver toda la nómina."
    registros = RegistroProduccion.objects.filter(empleado=empleado, pagado=False)
    total = registros.aggregate(total=Sum('detalles__subtotal'))['total'] or 0
    if total == 0:
        return "No tienes pagos pendientes."
    return f"💰 Tu nómina pendiente: ${total}"


