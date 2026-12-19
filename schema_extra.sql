-- Cancha Lista · tablas nuevas (MOTOR-B). Se cargan después de schema.sql y antes de seed.sql.
-- No dependen de filas de la semilla. Todas con IF NOT EXISTS: cargar dos veces no rompe nada.
-- Fechas como TEXT ISO: 'AAAA-MM-DD' y 'AAAA-MM-DD HH:MM'.

-- ---------------------------------------------------------------- cambios al programa (ESPEC §8)
-- El paquete de actualización del programa. El agente propone; una persona acepta o rechaza con un botón.
-- Cancha Lista NO escribe en MS Project ni en el ERP: esto se exporta (CSV y XML MSPDI) y lo carga la oficina técnica.
CREATE TABLE IF NOT EXISTS cambios_programa (
  id TEXT PRIMARY KEY,                    -- CP-0001
  tarea_id TEXT NOT NULL,                 -- tarea del programa (T-0xx) o de la bolsa de reservas (TR-xx)
  campo TEXT NOT NULL CHECK (campo IN ('fecha_inicio', 'alta', 'orden', 'cuadrilla', 'estado', 'otro')),
  valor_anterior TEXT,
  valor_nuevo TEXT,
  motivo TEXT NOT NULL,
  propuesto_por TEXT NOT NULL,            -- 'agente' o id de persona
  propuesto_en TEXT NOT NULL,
  estado TEXT NOT NULL DEFAULT 'propuesto' CHECK (estado IN ('propuesto', 'aceptado', 'rechazado')),
  decidido_por TEXT,                      -- id de persona (rol en la vista)
  decidido_en TEXT,
  origen TEXT NOT NULL CHECK (origen IN ('reserva', 'reprogramacion', 'otro')),
  tarea_reemplazada TEXT,                 -- reserva: la tarea bloqueada que cubre
  fecha_objetivo TEXT,                    -- el día al que se refiere el cambio (D)
  decide_rol TEXT NOT NULL DEFAULT 'jefe_terreno',   -- capataz | jefe_terreno
  nota_decision TEXT
);
CREATE INDEX IF NOT EXISTS ix_cambios_estado ON cambios_programa (estado, fecha_objetivo);

-- ---------------------------------------------------------------- registro del Last Planner (ESPEC §9)
-- Un compromiso por tarea y día. Es lo que mide el PPC: cumplidas según compromiso / comprometidas.
CREATE TABLE IF NOT EXISTS compromisos (
  fecha TEXT NOT NULL,
  tarea_id TEXT NOT NULL,
  cuadrilla_id TEXT NOT NULL,
  origen TEXT NOT NULL CHECK (origen IN ('plan_semanal', 'reserva', 'adelantada')),
  estado TEXT NOT NULL DEFAULT 'comprometida' CHECK (estado IN ('comprometida', 'cumplida', 'no_cumplida', 'reprogramada')),
  causa TEXT CHECK (causa IN ('tarea_previa', 'material', 'cuadrilla', 'equipo', 'subcontrato', 'protocolo', 'clima', 'otra')),
  detalle TEXT,
  causa_confirmada TEXT,                  -- id de quien confirmó la causa (el capataz); NULL = la propuso el agente
  origen_causa TEXT,                      -- cierre | reporte | confirmada | restriccion | imagen | sin_cierre
  cambio_id TEXT,                         -- cambios_programa que lo originó (reserva o adelanto)
  registrado_por TEXT NOT NULL DEFAULT 'agente',
  registrado_en TEXT NOT NULL,
  cerrado_por TEXT,
  cerrado_en TEXT,
  PRIMARY KEY (fecha, tarea_id)
);

-- Semanas anteriores de la misma obra ficticia, para la tendencia del PPC en el mensaje del viernes.
CREATE TABLE IF NOT EXISTS ppc_semanas_anteriores (
  semana_inicio TEXT PRIMARY KEY,
  comprometidas INTEGER NOT NULL,
  cumplidas INTEGER NOT NULL,
  causas TEXT NOT NULL                    -- JSON {"material": 3, ...}
);

-- ---------------------------------------------------------------- fuentes y frescura (ESPEC §5)
CREATE TABLE IF NOT EXISTS cargas (
  id TEXT PRIMARY KEY,                    -- CAR-0001
  fuente TEXT NOT NULL CHECK (fuente IN ('programa', 'receta', 'stock', 'ordenes_compra', 'protocolos', 'avance',
                                         'cuadrillas', 'subcontratos')),
  origen TEXT NOT NULL,                   -- archivo o canal: «stock_bodega_20261215.csv», «WhatsApp»
  nivel INTEGER NOT NULL DEFAULT 1,       -- escalera de integración: 0 WhatsApp, 1 archivo manual, 2 exportación automática, 3 API
  cargado_en TEXT NOT NULL,
  filas INTEGER NOT NULL DEFAULT 0,
  en_cuarentena INTEGER NOT NULL DEFAULT 0,   -- filas que no se usan hasta que alguien las confirme
  motivo TEXT                             -- por qué hay filas en cuarentena
);
CREATE INDEX IF NOT EXISTS ix_cargas_fuente ON cargas (fuente, cargado_en);

-- ---------------------------------------------------------------- homologación de códigos (ESPEC §3.1, obstáculo 1)
-- El modelo (o la regla) propone la equivalencia; la oficina técnica la confirma una sola vez.
CREATE TABLE IF NOT EXISTS homologacion (
  id TEXT PRIMARY KEY,                    -- HOM-001
  tipo TEXT NOT NULL CHECK (tipo IN ('material', 'tarea')),
  codigo_apu TEXT,                        -- material del APU (MAT-xxx) o partida (TAB-PLA); NULL si se rechazó
  codigo_erp TEXT NOT NULL,               -- código en el ERP (material) o en el programa (tarea)
  nombre_bodega TEXT NOT NULL,            -- cómo lo llama bodega o el programa
  unidad_origen TEXT,                     -- unidad en el ERP o en bodega
  unidad_destino TEXT,                    -- unidad del APU
  factor REAL NOT NULL DEFAULT 1,         -- cantidad_apu = cantidad_origen / factor
  similitud REAL,                         -- 0 a 1, de la propuesta
  propuesto_por TEXT NOT NULL CHECK (propuesto_por IN ('modelo', 'regla')),
  propuesto_en TEXT NOT NULL,
  confirmado_por TEXT,                    -- rol que confirmó: «Oficina técnica»
  confirmado_en TEXT,
  preguntado_en TEXT,                     -- se pregunta una sola vez
  estado TEXT NOT NULL CHECK (estado IN ('propuesta', 'confirmada', 'rechazada')),
  UNIQUE (tipo, codigo_erp)
);

-- ---------------------------------------------------------------- salidas de bodega (ESPEC §3.1, obstáculo 2)
-- Lo que bodega registra como entregado a obra. Se compara con el consumo teórico (avance confirmado × receta).
CREATE TABLE IF NOT EXISTS salidas_bodega (
  id TEXT PRIMARY KEY,                    -- SAL-0001
  fecha TEXT NOT NULL,
  material_id TEXT NOT NULL,              -- código del APU (ya homologado)
  codigo_erp TEXT,
  cantidad REAL NOT NULL,                 -- en la unidad del APU
  destino TEXT,                           -- recinto o frente
  registrado_en TEXT NOT NULL
);

-- ---------------------------------------------------------------- respaldo: cierre de jornada (pilar 1, tabla de MOTOR-A)
-- Si schema.sql ya la define (lo normal), esta línea no hace nada. Existe para que seed_extra.sql nunca falle.
CREATE TABLE IF NOT EXISTS cierre_tarea (
  fecha TEXT NOT NULL,
  tarea_id TEXT NOT NULL,
  persona_id TEXT NOT NULL,
  resultado TEXT NOT NULL CHECK (resultado IN ('terminada', 'parcial', 'no_se_hizo')),
  avance_pct INTEGER NOT NULL,
  cantidad REAL,
  causa TEXT,
  causa_texto TEXT,
  hora TEXT NOT NULL,
  confirmado INTEGER NOT NULL DEFAULT 0,
  reporte_id TEXT,
  PRIMARY KEY (fecha, tarea_id)
);

-- ---------------------------------------------------------------- UID de las tareas en el programa MS Project de la obra
-- Para que el paquete XML de cambios use el identificador real de cada tarea (y no pise otra al combinarlo).
CREATE TABLE IF NOT EXISTS programa_uid (
  tarea_id TEXT PRIMARY KEY,              -- T-017
  uid INTEGER NOT NULL,                   -- 312 en EMI-PLA-PRG-0001-R8
  nombre TEXT NOT NULL,                   -- nombre de la tarea en el programa
  wbs TEXT,
  comienzo TEXT,                          -- fecha de comienzo en el programa (las reservas de la bolsa están más adelante)
  archivo TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS programa_archivo (
  archivo TEXT PRIMARY KEY,
  uid_max INTEGER NOT NULL,               -- las tareas nuevas (bolsa de reservas) van sobre este número
  tareas INTEGER NOT NULL,
  tareas_plan_semanal INTEGER NOT NULL
);
