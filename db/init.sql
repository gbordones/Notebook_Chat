CREATE TABLE IF NOT EXISTS public.preguntas_respuestas (
    id SERIAL PRIMARY KEY,
    nombre_ia VARCHAR(255),
    correo VARCHAR(255),
    pregunta TEXT,
    respuesta TEXT,
    tpregunta INTEGER DEFAULT 0,
    trespuesta INTEGER DEFAULT 0,
    ttotal INTEGER DEFAULT 0,
    fecha TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_preguntas_fecha ON public.preguntas_respuestas(fecha);
