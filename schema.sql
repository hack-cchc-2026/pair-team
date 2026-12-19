-- Testigo de Obra · esquema de la base de datos simulada
-- Portable: solo usa TEXT, INTEGER y REAL. Probado en SQLite.
-- Los ids son TEXT (códigos legibles); en las tablas de ejecución los genera la aplicación.
-- Fechas como TEXT ISO: 'AAAA-MM-DD' y 'AAAA-MM-DD HH:MM'.

-- ---------------------------------------------------------------- datos base
CREATE TABLE obra (
  id TEXT PRIMARY KEY,
  nombre TEXT NOT NULL,
  pisos INTEGER NOT NULL,
  etapa TEXT NOT NULL,
  semana_inicio TEXT NOT NULL,          -- lunes de la semana simulada
  ahora_simulado TEXT NOT NULL          -- momento que representa la carga inicial
);

CREATE TABLE empresas (
  id TEXT PRIMARY KEY,
  nombre TEXT NOT NULL,
  tipo TEXT NOT NULL CHECK (tipo IN ('constructora', 'subcontrato'))
);

CREATE TABLE personas (
  id TEXT PRIMARY KEY,
  nombre TEXT NOT NULL,
  rol TEXT NOT NULL CHECK (rol IN ('jefe_obra', 'oficina_tecnica', 'jefe_terreno', 'bodega', 'capataz', 'contacto_subcontrato')),
  empresa_id TEXT NOT NULL REFERENCES empresas (id),
  telefono TEXT,
  chat_id TEXT                           -- id del canal de mensajería; se llena al conectar el bot
);

CREATE TABLE cuadrillas (
  id TEXT PRIMARY KEY,
  nombre TEXT NOT NULL,
  especialidad TEXT NOT NULL,
  capataz_id TEXT NOT NULL REFERENCES personas (id),
  empresa_id TEXT NOT NULL REFERENCES empresas (id),
  trabajadores INTEGER NOT NULL
);

CREATE TABLE recintos (
  id TEXT PRIMARY KEY,                   -- P3-302-DOR
  piso INTEGER NOT NULL,
  depto TEXT,                            -- NULL en el pasillo
  tipo TEXT NOT NULL CHECK (tipo IN ('PAS', 'EST', 'DOR', 'BAN')),
  nombre TEXT NOT NULL,
  x0 REAL NOT NULL, z0 REAL NOT NULL, x1 REAL NOT NULL, z1 REAL NOT NULL,   -- rectángulo en planta, en metros
  area_m2 REAL NOT NULL
);

CREATE TABLE partidas (
  id TEXT PRIMARY KEY,                   -- TAB-PLA
  nombre TEXT NOT NULL,
  unidad TEXT NOT NULL,
  especialidad TEXT NOT NULL,
  orden INTEGER NOT NULL,                -- posición en la secuencia constructiva de un recinto
  rendimiento_dia REAL NOT NULL,         -- unidades por día de una cuadrilla
  precio_unitario_clp INTEGER NOT NULL,  -- inventado
  verificable_imagen TEXT NOT NULL CHECK (verificable_imagen IN ('si', 'parcial', 'no')),
  pregunta_visual TEXT,                  -- pregunta simple para el modelo de visión
  eett TEXT NOT NULL                     -- especificación técnica resumida, inventada
);

CREATE TABLE itemizado (
  id TEXT PRIMARY KEY,
  recinto_id TEXT NOT NULL REFERENCES recintos (id),
  partida_id TEXT NOT NULL REFERENCES partidas (id),
  cantidad REAL NOT NULL,
  monto_clp INTEGER NOT NULL,
  estado TEXT NOT NULL CHECK (estado IN ('no_iniciada', 'en_curso', 'terminada')),  -- último estado en el control de avance
  UNIQUE (recinto_id, partida_id)
);

-- ---------------------------------------------------------------- recursos
CREATE TABLE materiales (
  id TEXT PRIMARY KEY,
  nombre TEXT NOT NULL,
  unidad TEXT NOT NULL,
  stock REAL NOT NULL                    -- stock en bodega en el momento simulado
);

CREATE TABLE pedidos (
  id TEXT PRIMARY KEY,
  material_id TEXT NOT NULL REFERENCES materiales (id),
  cantidad REAL NOT NULL,
  fecha_llegada TEXT NOT NULL,
  estado TEXT NOT NULL CHECK (estado IN ('solicitado', 'confirmado', 'atrasado', 'recibido'))
);

CREATE TABLE receta_material (            -- material que consume una unidad de partida
  partida_id TEXT NOT NULL REFERENCES partidas (id),
  material_id TEXT NOT NULL REFERENCES materiales (id),
  cantidad_por_unidad REAL NOT NULL,
  PRIMARY KEY (partida_id, material_id)
);

CREATE TABLE receta_requisito (           -- lo demás que debe estar listo antes de partir
  partida_id TEXT NOT NULL REFERENCES partidas (id),
  tipo TEXT NOT NULL CHECK (tipo IN ('equipo', 'protocolo')),
  referencia TEXT NOT NULL,              -- id de equipo o tipo de protocolo
  PRIMARY KEY (partida_id, tipo, referencia)
);

CREATE TABLE equipos (
  id TEXT PRIMARY KEY,
  nombre TEXT NOT NULL,
  cantidad INTEGER NOT NULL
);

CREATE TABLE disponibilidad_equipo (
  equipo_id TEXT NOT NULL REFERENCES equipos (id),
  fecha TEXT NOT NULL,
  disponibles INTEGER NOT NULL,
  nota TEXT,
  PRIMARY KEY (equipo_id, fecha)
);

CREATE TABLE asistencia_cuadrilla (
  cuadrilla_id TEXT NOT NULL REFERENCES cuadrillas (id),
  fecha TEXT NOT NULL,
  requeridos INTEGER NOT NULL,
  confirmados INTEGER NOT NULL,
  PRIMARY KEY (cuadrilla_id, fecha)
);

CREATE TABLE confirmacion_subcontrato (
  empresa_id TEXT NOT NULL REFERENCES empresas (id),
  fecha TEXT NOT NULL,
  estado TEXT NOT NULL CHECK (estado IN ('confirmado', 'sin_respuesta', 'rechazado')),
  PRIMARY KEY (empresa_id, fecha)
);

CREATE TABLE protocolos (
  id TEXT PRIMARY KEY,
  recinto_id TEXT NOT NULL REFERENCES recintos (id),
  tipo TEXT NOT NULL,                    -- instalaciones_en_tabique
  estado TEXT NOT NULL CHECK (estado IN ('aprobado', 'pendiente', 'rechazado')),
  fecha TEXT
);

-- ---------------------------------------------------------------- plan
CREATE TABLE tareas (
  id TEXT PRIMARY KEY,
  recinto_id TEXT NOT NULL REFERENCES recintos (id),
  partida_id TEXT NOT NULL REFERENCES partidas (id),
  cuadrilla_id TEXT NOT NULL REFERENCES cuadrillas (id),
  cantidad REAL NOT NULL,
  fecha_inicio TEXT NOT NULL,
  fecha_fin TEXT NOT NULL,
  estado TEXT NOT NULL CHECK (estado IN ('pendiente', 'verificando', 'liberada', 'bloqueada', 'en_ejecucion', 'cumplida', 'desviada')),
  holgura_dias INTEGER NOT NULL,         -- 0 = crítica dentro del plan semanal
  sucesoras INTEGER NOT NULL             -- tareas del plan que dependen de esta, directa o indirectamente
);

CREATE TABLE dependencias (
  tarea_id TEXT NOT NULL REFERENCES tareas (id),
  depende_de TEXT NOT NULL REFERENCES tareas (id),
  PRIMARY KEY (tarea_id, depende_de)
);

CREATE TABLE tareas_reserva (             -- trabajo listo para ejecutar si una tarea del plan se bloquea
  id TEXT PRIMARY KEY,
  recinto_id TEXT NOT NULL REFERENCES recintos (id),
  partida_id TEXT NOT NULL REFERENCES partidas (id),
  cuadrilla_id TEXT NOT NULL REFERENCES cuadrillas (id),
  cantidad REAL NOT NULL
);

-- ---------------------------------------------------------------- terreno
CREATE TABLE reportes (                   -- notas de voz ya transcritas
  id TEXT PRIMARY KEY,
  fecha_hora TEXT NOT NULL,
  persona_id TEXT NOT NULL REFERENCES personas (id),
  transcripcion TEXT NOT NULL,
  audio_archivo TEXT
);

CREATE TABLE reporte_tarea (              -- lo que el agente extrajo de cada reporte
  reporte_id TEXT NOT NULL REFERENCES reportes (id),
  tarea_id TEXT NOT NULL REFERENCES tareas (id),
  avance_declarado_pct INTEGER NOT NULL,
  causa TEXT CHECK (causa IN ('material', 'mano_obra', 'equipo', 'subcontrato')),
  PRIMARY KEY (reporte_id, tarea_id)
);

CREATE TABLE capturas_360 (
  id TEXT PRIMARY KEY,
  dia TEXT NOT NULL,                     -- D1, D2
  fecha_hora TEXT NOT NULL,
  recinto_id TEXT NOT NULL REFERENCES recintos (id),
  archivo TEXT NOT NULL,                 -- ruta de la imagen de verificación del recinto
  x REAL NOT NULL, z REAL NOT NULL
);

CREATE TABLE verdad_terreno (             -- estado real, para medir aciertos de la verificación
  dia TEXT NOT NULL,
  recinto_id TEXT NOT NULL REFERENCES recintos (id),
  partida_id TEXT NOT NULL REFERENCES partidas (id),
  estado_real TEXT NOT NULL CHECK (estado_real IN ('no_iniciada', 'en_curso', 'terminada')),
  PRIMARY KEY (dia, recinto_id, partida_id)
);

-- ---------------------------------------------------------------- respuestas esperadas (para pruebas y demo)
CREATE TABLE casos_demo (
  caso TEXT PRIMARY KEY,
  tarea_id TEXT REFERENCES tareas (id),
  descripcion TEXT NOT NULL,
  resultado_esperado TEXT NOT NULL
);

CREATE TABLE problemas_sembrados (        -- restricciones que el agente de destrabes debería encontrar
  id TEXT PRIMARY KEY,
  tarea_id TEXT NOT NULL REFERENCES tareas (id),
  tipo TEXT NOT NULL CHECK (tipo IN ('material', 'mano_obra', 'equipo', 'subcontrato', 'protocolo', 'tarea_previa')),
  detalle TEXT NOT NULL,
  responsable_id TEXT NOT NULL REFERENCES personas (id)
);

-- ---------------------------------------------------------------- ejecución (parten vacías; las escribe el agente)
CREATE TABLE restricciones (
  id TEXT PRIMARY KEY,
  tarea_id TEXT NOT NULL REFERENCES tareas (id),
  tipo TEXT NOT NULL CHECK (tipo IN ('material', 'mano_obra', 'equipo', 'subcontrato', 'protocolo', 'tarea_previa')),
  detalle TEXT NOT NULL,
  origen TEXT NOT NULL CHECK (origen IN ('revision_plan', 'reporte')),
  responsable_id TEXT REFERENCES personas (id),
  estado TEXT NOT NULL CHECK (estado IN ('abierta', 'en_seguimiento', 'escalada', 'liberada')),
  creada TEXT NOT NULL,
  actualizada TEXT NOT NULL
);

CREATE TABLE mensajes (
  id TEXT PRIMARY KEY,
  fecha_hora TEXT NOT NULL,
  direccion TEXT NOT NULL CHECK (direccion IN ('saliente', 'entrante')),
  persona_id TEXT NOT NULL REFERENCES personas (id),
  tarea_id TEXT REFERENCES tareas (id),
  restriccion_id TEXT REFERENCES restricciones (id),
  texto TEXT NOT NULL
);

CREATE TABLE verificaciones (
  id TEXT PRIMARY KEY,
  tarea_id TEXT NOT NULL REFERENCES tareas (id),
  captura_id TEXT REFERENCES capturas_360 (id),
  estado TEXT NOT NULL CHECK (estado IN ('verificada', 'con_diferencia', 'no_verificable')),
  explicacion TEXT NOT NULL,
  validada_por TEXT REFERENCES personas (id),   -- quién de la oficina técnica confirmó o corrigió
  creada TEXT NOT NULL
);

CREATE TABLE eventos_tarea (              -- bitácora de cambios de estado
  id TEXT PRIMARY KEY,
  tarea_id TEXT NOT NULL REFERENCES tareas (id),
  fecha_hora TEXT NOT NULL,
  estado_anterior TEXT NOT NULL,
  estado_nuevo TEXT NOT NULL,
  motivo TEXT NOT NULL,
  actor TEXT NOT NULL                    -- 'agente' o id de persona
);
