"""Preguntas de negocio por WhatsApp (verificación R8, lente negocio_competencia; ESPEC §21.6): competencia, qué gana
cada rol, precio y cobro, modelo de negocio, clientes y ahorro.

Solo reglas y textos oficiales: ESPEC §1, §2, §10 y §18.1, y el banco de preguntas (N1, N2, N14, N17 y C1). Nada lo
redacta el modelo, no hay precio inventado y las cifras salen de `demo/cifras.json` con su rótulo de ensayo.

`responder(texto, rol)` devuelve la respuesta o None. Devuelve None si la pregunta nombra algo de la obra (una tarea,
un material, una cuadrilla, un recinto, un pedido o un código): «¿cuánto cuesta el yeso cartón?» sigue siendo de la
obra.
"""
import json
import re
import unicodedata

# ---------------------------------------------------------------- textos oficiales
FRASE = "El software de planificación anota o detecta la restricción; Cancha Lista sale a buscarla."

# ESPEC §10, respuesta de 20 segundos (tal cual)
BOT_EL_CONSTRUCTOR = (
    "Bot el Constructor es un buen registro de Last Planner en WhatsApp: la gente le cuenta y él anota y mide. Su propio "
    "sitio dice que nunca inicia una conversación. Cancha Lista hace el trabajo que viene después de anotar: la tarde "
    "anterior cruza la receta de cada tarea con stock, órdenes de compra, cuadrilla, equipo, subcontrato y protocolo, le "
    "escribe primero a quien lo puede resolver, insiste, escala y propone la reserva. Además recoge el cierre de jornada "
    "para saber qué puede partir mañana. Son complementarios.")

# banco C1
OUTBUILD = (
    "Outbuild es donde vive el plan y es bueno en eso: plan intermedio, plan semanal, restricciones y PPC. Según su sitio, "
    "sus agentes trabajan a pedido sobre el programa, para el planificador. Nosotros hacemos el trabajo de terreno: salir "
    "a buscar la restricción por WhatsApp y conseguirla. Lo razonable es conectarnos a Outbuild como fuente y destino. "
    "Son complementarios.")

# §1 + §10: «¿en qué se diferencian?», «otras herramientas»
OTRAS_HERRAMIENTAS = (
    FRASE + " Los programas de planificación viven en la oficina y esperan que alguien anote; yo me conecto a ellos como "
    "fuente y destino. " + BOT_EL_CONSTRUCTOR)

# ESPEC §2, columna «Qué gana» (tal cual; solo la primera letra en minúscula al ir después de los dos puntos)
GANA = {
    "jefe_terreno": ("el jefe de terreno", "Deja de perseguir confirmaciones por teléfono. Llega a las 07:00 sabiendo qué "
                     "parte y qué no, con la decisión ya tomada. Atiende primero lo que más cuesta."),
    "capataz": ("el capataz", "Su cuadrilla no llega a quedarse parada. No tiene que ir a bodega a preguntar. Lo que "
                "reporta le vuelve como plan confirmado. Nunca lo acusan: ante una diferencia, primero le preguntan."),
    "bodega": ("el bodeguero", "Preguntas concretas y agrupadas en vez de llamadas sueltas y urgencias a las 07:30. "
               "Prepara el despacho la tarde anterior."),
    "contacto_subcontrato": ("el contacto del subcontrato", "Sabe con anticipación qué frente le toca y que está libre. "
                             "Menos viajes perdidos."),
    "oficina_tecnica": ("oficina técnica", "Protocolos firmados a tiempo. El programa se actualiza con cambios trazables "
                        "(quién aprobó, cuándo, por qué)."),
    "jefe_obra": ("el jefe de obra", "Ve si la obra cumple lo que promete y por qué no, con datos y no con impresiones."),
    "empresa": ("la empresa", "Menos horas-hombre perdidas por cuadrillas detenidas, menos atraso, y un registro de causas "
                "para aprender entre obras."),
}
ORDEN_ROLES = ("jefe_terreno", "capataz", "bodega", "contacto_subcontrato", "oficina_tecnica", "jefe_obra", "empresa")

# ESPEC §18.1 y banco N2: cobro y costo, separados y nunca bajo el mismo rótulo
PRECIO = ("Cobro: suscripción mensual por obra (hipótesis; el precio no está decidido). Aparte, nuestro costo variable: "
          "menos de US$ 50 por obra al mes (estimación). El valor se mide en horas de cuadrilla detenida que se evitan, "
          "no en mensajes.")
# banco N1 y N14
MODELO = (PRECIO + " Paga la constructora, con gastos generales de la obra; piloto de 4 semanas en una obra en "
          "terminaciones.")
QUIEN_PAGA = ("Paga la constructora, con cargo a los gastos generales de la obra; lo decide el jefe de obra o el gerente "
              "de operaciones. Lo paga porque una cuadrilla parada es plata perdida todos los días, y un día de atraso de "
              "la obra cuesta mucho más que nuestro costo de un mes. En la obra, mi dueño es el jefe de terreno. " + PRECIO)
# banco N17
CLIENTES = ("Todavía no: es un prototipo hecho para la Hack, con una obra ficticia, y nadie se ha comprometido a pagarlo. "
            "Lo que sigue es un piloto de 4 semanas en una obra en terminaciones, que mide contra la línea base de la "
            "propia obra si la gente responde, si se liberan restricciones y si se pierden menos horas de cuadrilla.")
AHORRO_SIN_CIFRAS = ("No prometemos plata. En una obra real el ahorro se mide en el piloto de 4 semanas: horas de "
                     "cuadrilla detenida contra la semana 1, que es la línea base. Las cifras del ensayo están en la "
                     "pantalla Semana.")

# R10-NEGOCIO (VERIFICACION_R9_material, negocio_competencia): textos del banco 19 y de la ESPEC, al largo de un WhatsApp
PRIMER_CLIENTE = ("Es hipótesis, y la decimos así. Primer cliente: una constructora con obras de edificación en "
                  "terminaciones, a la que llegamos por la red de la Cámara y de este hackatón. Decide el jefe de obra o el "
                  "gerente de operaciones, y se paga con gastos generales de la obra. El ciclo: un piloto de cuatro semanas "
                  "y, si cumple, suscripción por obra.")                                                    # banco N16
CRECIMIENTO = ("Obra por obra: cada obra tiene su propia configuración (equipo por rol, carga semanal y receta) y su jefe "
               "de terreno como dueño. El prototipo de la Hack corre una obra ficticia. El crecimiento que planteamos es "
               "hipótesis: de la obra piloto a las otras obras de la misma constructora, con suscripción por obra.")  # N16
DATOS_ENTRENAR = ("No. Nosotros no entrenamos ningún modelo con los datos de la obra, y con la cuota pagada Google no usa "
                  "lo enviado para mejorar sus productos. Al modelo solo le llega el mensaje que tiene que entender y, si es "
                  "una respuesta, mi pregunta; nunca una base completa: ni el programa, ni el kárdex, ni los precios. Y si "
                  "la empresa no quiere IA externa, el agente funciona solo con reglas.")      # informe 18 §14 e informe 21
PILOTO_PRECIO = ("El precio del piloto no está decidido: son condiciones a conversar con la constructora. El piloto son 4 "
                 "semanas en una obra en terminaciones: la semana 1 es la línea base (solo el cierre de las 17:00) y de la "
                 "segunda a la cuarta funcionan la revisión, la persecución y la reserva.")              # ESPEC §18.3
QUE_OFREZCO = (FRASE + " Soy un agente en WhatsApp que trabaja para el jefe de terreno y hace dos trabajos: al cierre de la "
               "jornada recojo lo que se hizo hoy, y la tarde anterior dejo lista la obra de mañana: cruzo la receta de cada "
               "tarea con los datos, le escribo primero a quien puede resolver lo que falta, insisto una vez, escalo si nadie "
               "responde y propongo una tarea de reserva para que ninguna cuadrilla pierda el día.")       # ESPEC §1
QUE_MIDO = ("PPC diario y semanal, a partir del cierre de jornada; causas de no cumplimiento con las seis variables de la "
            "receta; y horas de cuadrilla protegidas por las reservas. Y guardamos la hora de cada pregunta y de cada "
            "respuesta: en el piloto, eso da el % de preguntas respondidas antes de las 19:30, por rol (criterio de éxito, "
            "hipótesis); el % por rol no se calcula ni se muestra hoy. El SPI es del programa oficial: lo calcula quien "
            "tiene el programa.")                                                                       # banco BC12
N7 = ("Porque lo difícil no es la pantalla, es el trabajo de terreno: cruzar la receta con stock y órdenes de compra, "
      "homologar códigos, escribirle primero a la persona correcta, insistir sin molestar y escalar a tiempo. Los programas "
      "de planificación viven en la oficina y esperan que alguien anote. Nosotros nos conectamos a ellos como fuente y "
      "destino.")
BC4 = ("Sería bueno para la industria y confirmaría que el problema es real. Pero perseguir sin receta es mandar "
       "recordatorios: lo difícil es saber qué perseguir, a quién y cuándo. Eso exige cruzar la receta con stock y órdenes "
       "de compra, homologar códigos, plazos por tiempo de reacción, reserva y orden de impacto.")
BC8 = ("Nada. Partimos de nuestra idea original: recoger lo que se hizo al final de la jornada. El diseño viene de la "
       "teoría: las siete precondiciones de Koskela y los criterios de Ballard. Usamos el mismo canal y el mismo método "
       "porque WhatsApp y Last Planner son lo que usa la obra chilena. Lo que hacemos distinto es salir a buscar la "
       "restricción.")
N9 = ("Porque coinciden tres cosas. WhatsApp ya está en el bolsillo de toda la obra y su API permite escribir primero con "
      "plantillas. Los modelos de lenguaje entienden un mensaje de obra por unos pocos pesos. Y Last Planner ya es lenguaje "
      "común en las constructoras chilenas: la restricción se anota, pero casi nadie tiene tiempo de perseguirla.")
N10 = ("Una semana. Cargamos el programa, el presupuesto y el stock que la obra ya tiene; el agente propone la "
       "homologación de códigos y la oficina técnica la confirma en unas horas. El jefe de terreno registra a cada persona "
       "por su cargo, con su teléfono, en «Configuración de la obra», y tramitamos las plantillas de WhatsApp. Desde ahí, "
       "el agente hace su primera revisión de las 18:00 y nadie tuvo que instalar nada.")
N13 = ("La unidad es la obra activa en terminaciones. Un dato público para dimensionar: según el INE, en 2024 se declararon "
       "855 certificados de recepción de conjuntos habitacionales, con 72.170 viviendas; cada certificado es una obra, o "
       "una etapa, que ya pasó por terminaciones. No es lo mismo que obras activas hoy, y no calculamos ingresos: el precio "
       "no está decidido.")
C4 = ("Procore tiene agentes de IA, y eso confirma la tendencia. Son agentes de oficina dentro de la plataforma Procore, "
      "para el libro diario, las consultas y el análisis del programa, con aprobación humana. Nosotros no le pedimos a la "
      "obra que cambie de plataforma: trabajamos en WhatsApp, donde está la gente que puede resolver la restricción, el "
      "bodeguero, el capataz y el subcontrato.")
BC3 = ("Estaríamos abiertos, y tiene sentido técnico: su registro de restricciones podría ser una fuente más para nuestra "
       "revisión de las 18:00, y lo que nosotros encontramos podría entrar como restricción a su plan semanal. Pero no "
       "hemos conversado con ellos y no vamos a decir que hay algo. Primero queremos demostrar lo nuestro en un piloto.")
BC7 = ("Para un registro es una decisión razonable, y la respetamos. Para nosotros, escribir primero es el producto: la "
       "restricción que nadie cuenta no existe para un sistema que espera. El costo es bajo, unos dos centavos de dólar por "
       "mensaje, y la molestia la controlamos: un mensaje por persona y por ronda, un recordatorio como máximo y silencio "
       "de noche.")
BC10 = ("No tiene por qué. El jefe de terreno usa Cancha Lista, que trabaja para él la tarde anterior. Si la obra ya tiene "
        "Bot el Constructor para la reunión semanal, lo sensato a futuro es que los dos se hablen por archivo o por API, para "
        "que nadie escriba dos veces. Mientras tanto, son conversaciones distintas, con fines distintos y horarios distintos.")
USO_REAL = ("Todavía no en una obra real: es un prototipo hecho para la Hack, con una obra ficticia, y no tiene clientes "
            "todavía. Está hecho para el jefe de terreno, que es su dueño, y para los capataces, el bodeguero, los contactos "
            "de los subcontratos, oficina técnica y el jefe de obra. Lo que sigue es un piloto de 4 semanas en una obra en "
            "terminaciones.")

# ---------------------------------------------------------------- reglas
# Lo que hace que la pregunta sea de la obra y no del negocio: entonces no se contesta aquí.
OBRA = re.compile(r"\b(tarea|tareas|cuadrilla|cuadrillas|cielo|cielos|tabique|tabiques|pintura|ceramica|puerta|puertas|"
                  r"ventana|ventanas|material|materiales|recinto|bano|dormitorio|pasillo|yeso|carton|plancha|"
                  r"planchas|pasta|latex|saco|sacos|adhesivo|perfil|perfiles|montante|montantes|tornillo|tornillos|"
                  r"artefacto|artefactos|andamio|pedido|pedidos|orden de compra|oc|despacho|manana|hoy|ayer|"
                  r"\d{3}|(t|tr|ped|oc|rep|pro|r)-?\s?\d+)\b")

BOT = re.compile(r"\bbot\s*(el |del )?constructor\b|\bbotelconstructor\b")
OUT = re.compile(r"\bout ?build\b")
OTRAS_MARCAS = re.compile(r"\b(procore|aconex|fieldwire|plangrid|touchplan|vplanner|autodesk build)\b")
COMPETENCIA = re.compile(
    r"\bcompetencia\b|\bcompetidor\w*\b|\bcompiten\b|\bcompetir\b|"
    r"\b(en )?que (te |los |se |nos |lo )diferenci\w*\b|\bcomo (te |se |los )diferenci\w*\b|"
    r"\b(diferencia|diferente|distinto)s? (de|a|con) (otros|otras|lo que (ya )?(hay|existe)|los demas|lo demas)\b|"
    r"\botr[oa]s (herramientas|soluciones|software|softwares|apps|aplicaciones|bots|plataformas|productos|sistemas)\b|"
    r"\b(ya )?(existe|hay) (algo|otro|otra|otros|otras) (parecido|parecida|igual|asi|similar|similares)\b|"
    r"\bque (tiene|tienen|tienes) de (distinto|diferente|nuevo|especial)\b|\bpor que (elegirlos|elegirte|ustedes)\b")

ROL_NOMBRADO = (
    ("jefe_terreno", re.compile(r"\bjef[ae]s? de terreno\b|\bjt\b")),
    ("jefe_obra", re.compile(r"\bjef[ae]s? de obra\b|\badministrador de obra\b")),
    ("capataz", re.compile(r"\bcapata(z|ces)\b|\bmaestros?\b")),
    ("bodega", re.compile(r"\bbodeguer[oa]s?\b|\bbodega\b")),
    ("contacto_subcontrato", re.compile(r"\bsubcontrat\w*\b|\bcontratistas?\b")),
    ("oficina_tecnica", re.compile(r"\boficina tecnica\b|\bplanificador\w*\b")),
    ("empresa", re.compile(r"\bempresas?\b|\bconstructoras?\b|\bgerencia\b|\bgerente\b|\bmandante\b")),
)
GANA_VERBO = re.compile(r"\b(que|cual es el|cuales son los|en que|para que) (le |les |me |nos )?(gana|ganan|gano|ganamos|"
                        r"ganaria|ganarian|beneficio|beneficios|beneficia|benefician|sirve|sirves|saca|sacan|aporta|"
                        r"aportas|ofrece|ofreces)\b|\bbeneficios? (para|del|de los|de la)\b|\bganan(cia)? (para|del|de los)\b")
YO_GANO = re.compile(r"\bque (gano|ganamos)( yo| nosotros)?( con (esto|esta|el agente|cancha lista|usarte|usarlo))?$|"
                     r"\b(de |para )?que me sirve\b|\bque gano con\b|\bpor que (lo|te) (usaria|usariamos|voy a usar)\b")
USUARIOS = re.compile(r"\bquienes (son|serian) (tus|los|sus) usuarios\b|\b(tus|sus|los) usuarios\b|\bquienes (lo |la |te )?"
                      r"(usan|usarian|ocupan)\b|\bpara quien(es)? (es|sirve|esta hecho)\b|\ba quien(es)? (le )?sirve\b|"
                      r"\bque gana cada (uno|rol|usuario)\b|\bque ganan (todos|los usuarios)\b|\bpublico objetivo\b")

PRECIO_RE = re.compile(
    r"^(y )?cuanto (cuesta|cuestas|vale|vales|sale|cobran|cobras|cobra|cobrarian|cobraria|costaria|saldria|valdria)"
    r"( (el|este|tu) (agente|servicio|sistema|bot|producto|plan)| cancha lista| esto| eso| usarlo| usarte| usarla| al mes|"
    r" por obra| mensual| mensualmente| la suscripcion| la licencia| implementarlo| tenerlo| el uso)*$|"
    r"\bcuanto (cobran|cobras|cobrarian|cobrarias|cobraran)\b|"
    r"\bcuanto (cuesta|vale|sale|cobra|costaria) (el agente|cancha lista|el servicio|el sistema|el bot|usarlo|usarte|"
    r"implementarlo|tenerlo|la suscripcion|la licencia|esto)\b|"
    r"\b(precio|precios|tarifa|tarifas|suscripcion|licencia|mensualidad)\b|"
    r"\b(costo|valor) (del agente|de cancha lista|del servicio|del sistema|mensual|por obra|de usarlo|de la suscripcion)\b|"
    r"\b(es|sale|seria|saldria) (muy )?(caro|cara|barato|barata|gratis)\b|\bes gratis\b|\bcomo (cobran|cobrarian|se cobra|"
    r"lo cobran|lo cobrarian)\b")
MODELO_RE = re.compile(r"\bmodelo (de negocio|de negocios|comercial|de cobro|de ingresos|de monetizacion|de venta)\b|"
                       r"\bmonetiz\w*\b|\bcomo (ganan|ganarian|van a ganar|hacen|harian) (plata|dinero|lucas|platita)\b|"
                       r"\bes (un )?negocio\b|\bcual es el negocio\b|\bnegocio\b")
PAGA_RE = re.compile(r"\bquien (paga|pagaria|lo paga|lo pagaria|la paga|financia|lo financia|pone la plata|compra esto)\b|"
                     r"\bpor que (lo )?pagaria\b|\bquien (lo )?(compra|compraria)\b")
CLIENTES_RE = re.compile(
    r"\bclientes?\b|\b(tienen|tienes|hay) (ventas|contratos|usuarios reales|obras reales)\b|\bvalidaron\b|\bvalidado\b|"
    # «¿alguna empresa ya les compró esto?», «¿alguien ya lo compró?» (IA-VIVO 19:06: antes caía en «No compro…»)
    r"\b(alguien|nadie|alguna empresa|alguna constructora|algun cliente|una empresa|una constructora|empresas|"
    r"constructoras)( ya)? (les |nos |te |se )?(lo |la |los )?(pagaria|pagarian|ha pagado|han pagado|pago|pagaron|"
    r"compro|compraron|ha comprado|han comprado|compraria|comprarian|contrato|contrataron|usa|usan|ha usado|han usado|"
    r"lo usa|lo usan|esta usando|estan usando)\b|"
    # «¿ya lo vendieron?», «¿han vendido alguno?»
    r"\b(ya )?(lo |la |los )?(vendieron|han vendido|vendiste|has vendido|vendido)\b|"
    # «¿tienen empresas usándolo?»
    r"\b(tienen|tienes|hay) (empresas|constructoras|obras|clientes)( que)? (usandolo|usandola|usando esto|usando cancha "
    r"lista|lo usan|lo usen|lo estan usando|con esto)\b|\b(empresas|constructoras) (usandolo|que lo usan|que lo usen)\b|"
    r"\b(usado|probado|funcionando) en (una )?obra real\b|\bfactur(an|amos|arian|aron|acion)\b|\btraccion\b")
AHORRO_RE = re.compile(r"\bcuant[oa] (ahorr\w*|plata|dinero|se ahorra|me ahorra|nos ahorra|le ahorra)\b|"
                       r"\b(cual es el|que) ahorro\b|\bahorr\w* (de )?(plata|dinero|tiempo|costos?)\b|"
                       r"\b(retorno|roi|beneficio economico|impacto economico|retorno de la inversion)\b|"
                       r"\bcuanto (se )?(gana|ganaria) la (obra|empresa|constructora)\b")
# R10-NEGOCIO: antes del filtro de obra (llevan «mañana»), N7 y BC4
PRE_REGLAS = (
    (re.compile(r"\bagreg\w* (la )?persecucion\b|\b(suman|incorporan|copian|hacen) (la )?persecucion\b"), BC4),
    (re.compile(r"\bno (es )?una funcion\b|\bfuncion(alidad)? que (manana |despues |luego )?(agrega|agregue|agregan|suma)\b"),
     N7),
)
PROD_REGLAS = (
    (re.compile(r"\bentren\w*\b.*\b(datos|informacion|mensajes|ia|modelo|google|gemini)\b|"
                r"\b(datos|informacion|mensajes|ia|modelo)\b.*\bentren\w*\b"), DATOS_ENTRENAR),
    (re.compile(r"\bpiloto\b.*\b(cuesta|vale|cobr\w*|precio|costo|sale|gratis|pagar\w*)\b|"
                r"\b(cuanto|precio|costo)\b.*\bpiloto\b"), PILOTO_PRECIO),
    (re.compile(r"\bprimer(os)? clientes?\b|\bquien firma\b|\bquien (es|seria|sera) (el|tu|su) cliente\b|"
                r"\bcual (es|seria) (el|tu|su) cliente\b|\bcliente objetivo\b"), PRIMER_CLIENTE),
    (re.compile(r"\bpor que (una constructora |la constructora |la empresa |una empresa |alguien |el cliente )?"
                r"(te |les |lo |nos |me )?(pagaria\w*|pagarian|compraria\w*|comprarian)\b"), QUIEN_PAGA),
    (re.compile(r"\b(varias|muchas|otras|mas|todas las) obras\b|\bescalabilidad\b|\bescalable\b|\bcrecimiento\b"),
     CRECIMIENTO),
    (re.compile(r"\bpuesta en marcha\b|\bponer(lo|la)? (a andar|a funcionar|en marcha)\b|\becharlo a andar\b"), N10),
    (re.compile(r"\bmercado\b|\bcuantas obras hay en (chile|el pais)\b"), N13),
    (re.compile(r"^(y |pero )?por que (ahora|justo ahora|en este momento|recien ahora)( y no antes)?$"), N9),
    (re.compile(r"\b(les |te |nos )?copiaron\b"), BC8),
    (re.compile(r"\bcopi(e|en|ar|arlos|arte|arlo)\b|\bcompetitiv\w*\b"), N7),
    (re.compile(r"\bque (mides|miden|medimos|mide (el agente|cancha lista|esto))\b|\bque (metricas|indicadores|kpis?)\b|"
                r"\btiempos? de respuesta\b|\b(mides|miden)\b"), QUE_MIDO),
    (re.compile(r"\b(lo usa|lo usan|lo ocupa|lo ocupan) (alguien|alguna obra|alguna empresa|alguna constructora)\b|"
                r"\bquien(es)? (usa|usan|ocupa|ocupan) (esto|cancha lista|el agente|este agente)\b|"
                r"\b(ya )?se usa en (alguna|una|otra) obra\b"), USO_REAL),
    (re.compile(r"\basoci(an|arse|arian|arnos|en)\b"), BC3),
    (re.compile(r"\bno escribir primero\b"), BC7),
    (re.compile(r"\bdos (bots|agentes)\b"), BC10),
)
OFRECE = re.compile(r"^(y )?que (me |nos )?(ofreces|ofrecen|vendes|venden)$|^(y )?que ofrece (cancha lista|el agente)$|"
                    r"\bpropuesta de valor\b")
CIFRA_LIVE = re.compile(r"\bhh\b|horas?[ -]?hombre|horas de cuadrilla|\bproteg\w*|\bdestrab\w*|\breservas?\b|"
                        r"\bsemana\b|\bppc\b")


def plano(texto):
    t = unicodedata.normalize("NFD", (texto or "").lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    t = re.sub(r"[¿?¡!.,;:«»\"]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _cifras_ensayo():
    """33,2 HH protegidas y 52,9 HH destrabadas: de `demo/cifras.json`, nunca escritas a mano (ESPEC §21.7)."""
    try:
        from .db import RAIZ
        d = json.loads((RAIZ / "demo" / "cifras.json").read_text(encoding="utf-8"))
        prot, des = d["hh_protegidas"], d["hh_destrabadas"]
        return prot["hh"], prot.get("cubrieron_bloqueada"), des["hh"], des.get("tareas")
    except Exception:
        return None


def _numero(x):
    return str(int(x)) if float(x).is_integer() else f"{x}".replace(".", ",")


def ahorro():
    c = _cifras_ensayo()
    if not c:
        return AHORRO_SIN_CIFRAS
    prot, n_prot, des, n_des = c
    return (f"En el ensayo de la semana simulada (obra ficticia): {_numero(prot)} HH protegidas por las reservas "
            f"aceptadas{f' ({n_prot} cubrieron una tarea bloqueada)' if n_prot else ''} y {_numero(des)} HH destrabadas"
            f"{f' en {n_des} tareas' if n_des else ''} que liberó una respuesta antes de partir. Son horas de cuadrilla y "
            "no prometemos plata: en una obra real el ahorro se mide en el piloto de 4 semanas, contra la semana 1 como "
            "línea base.")


def _gana(rol):
    quien, que = GANA[rol]
    return f"Lo que gana {quien}: {que[0].lower()}{que[1:]}"


def usuarios():
    partes = [f"{GANA[r][0]}, {GANA[r][1].split('.')[0][0].lower()}{GANA[r][1].split('.')[0][1:]}" for r in ORDEN_ROLES]
    return ("Mi dueño es el jefe de terreno; también me usan los capataces, el bodeguero, los contactos de los subcontratos, "
            "oficina técnica y el jefe de obra. Qué gana cada uno: " + "; ".join(partes) + ". Pregúntame por uno, por "
            "ejemplo «¿qué gana el capataz?».")


def _roles_nombrados(t):
    return [rol for rol, patron in ROL_NOMBRADO if patron.search(t)]


def responder(texto, rol=None):
    """La respuesta oficial a una pregunta de negocio, o None si no es de negocio (o si nombra algo de la obra)."""
    t = plano(texto)
    if not t:
        return None
    for patron, respuesta in PRE_REGLAS:          # R10-NEGOCIO: N7 y BC4 traen «mañana»
        if patron.search(t):
            return respuesta
    marca = BOT.search(t) or OUT.search(t) or OTRAS_MARCAS.search(t)
    if OBRA.search(t) and not marca:
        return None
    if re.search(r"\bprocore\b", t):          # banco C4
        return C4
    if not (BOT.search(t) or OUT.search(t)):
        for patron, respuesta in PROD_REGLAS:          # R10-NEGOCIO: preguntas de producto y negocio (banco 19)
            if patron.search(t):
                return respuesta
        if OFRECE.search(t):
            return QUE_OFREZCO
    # competencia: por nombre primero (no se ataca a nadie y nunca se dice «competidor»)
    if BOT.search(t):
        return BOT_EL_CONSTRUCTOR
    if OUT.search(t):
        return OUTBUILD
    if OTRAS_MARCAS.search(t) or COMPETENCIA.search(t):
        return OTRAS_HERRAMIENTAS
    # modelo de negocio antes que precio («modelo de cobro»), y antes que el «modelo» de IA de consultas
    if MODELO_RE.search(t):
        return MODELO
    if PAGA_RE.search(t):
        return QUIEN_PAGA
    if CLIENTES_RE.search(t):
        return CLIENTES
    if AHORRO_RE.search(t) and not CIFRA_LIVE.search(t):
        return ahorro()
    if PRECIO_RE.search(t):
        return PRECIO
    # usuarios: qué gana cada rol (§2)
    if USUARIOS.search(t):
        return usuarios()
    if GANA_VERBO.search(t) or re.search(r"\b(gana|ganan|gano|ganamos)\b", t):
        roles = _roles_nombrados(t)
        if len(roles) == 1:
            return _gana(roles[0])
        if len(roles) > 1:
            return " ".join(_gana(r) + ("" if GANA[r][1].endswith(".") else ".") for r in roles)
        if YO_GANO.search(t) and rol in GANA:
            return _gana(rol)
        if YO_GANO.search(t) or re.search(r"\b(con esto|cancha lista|el agente|usarte|usarlo)\b", t):
            return usuarios()
    return None
