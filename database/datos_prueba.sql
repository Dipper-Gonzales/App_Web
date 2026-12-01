-- =====================================================================
--  DATOS DE PRUEBA: mesas, productos y ~60 días de historial
--  (para que el módulo de estadísticas tenga qué mostrar en la demo)
--  Ejecutar DESPUÉS de schema.sql
-- =====================================================================

INSERT INTO mesas (numero, tipo, tarifa_hora) VALUES
 (1, 'Pool', 20), (2, 'Pool', 20), (3, 'Pool', 20), (4, 'Pool', 20),
 (5, 'Pool', 25), (6, 'Carambola', 25), (7, 'Carambola', 25), (8, 'Snooker', 30);

INSERT INTO productos (nombre, categoria, precio, stock) VALUES
 ('Cerveza Paceña 620ml',  'Bebidas',  18, 120),
 ('Cerveza Huari 620ml',   'Bebidas',  20,  80),
 ('Coca-Cola 500ml',       'Bebidas',   7, 100),
 ('Agua Vital 600ml',      'Bebidas',   5,  90),
 ('Jugo Del Valle',        'Bebidas',   8,  40),
 ('Singani Casa Real (copa)','Bebidas',15,  60),
 ('Papas fritas',          'Snacks',   10,  50),
 ('Salchipapa',            'Comida',   20,  30),
 ('Maní salado',           'Snacks',    6,  70),
 ('Hamburguesa',           'Comida',   22,  25),
 ('Tiza para taco',        'Accesorios', 3, 200),
 ('Cigarrillos (unidad)',  'Otros',     2, 150);

-- Historial: se desactiva el trigger de stock solo para cargar datos antiguos
ALTER TABLE consumos DISABLE TRIGGER trg_descontar_stock;

DO $$
DECLARE
    d          DATE;
    m          RECORD;
    n          INT;
    i          INT;
    h          INT;
    v_inicio   TIMESTAMP;
    v_min      INT;
    v_sesion   INT;
    k          INT;
    v_prod     RECORD;
BEGIN
    PERFORM setseed(0.42);
    FOR d IN SELECT generate_series(CURRENT_DATE - 60, CURRENT_DATE - 1, '1 day')::DATE LOOP
        FOR m IN SELECT * FROM mesas LOOP
            -- más clientes viernes y sábado; la mesa de snooker se usa menos
            n := floor(random() * 3)::INT
                 + CASE WHEN EXTRACT(DOW FROM d) IN (5, 6) THEN 2 ELSE 0 END
                 - CASE WHEN m.tipo = 'Snooker' THEN 1 ELSE 0 END;
            FOR i IN 1..GREATEST(n, 0) LOOP
                -- horas pico por la noche (14:00 a 23:00, sesgado hacia 19-22)
                h := LEAST(23, 14 + floor(sqrt(random()) * 10)::INT);
                v_inicio := d + make_time(h, floor(random() * 60)::INT, 0);
                v_min := 30 + floor(random() * 150)::INT;

                INSERT INTO sesiones (mesa_id, inicio, fin, minutos, monto_tiempo, estado)
                VALUES (m.id, v_inicio, v_inicio + v_min * INTERVAL '1 minute', v_min,
                        ROUND(v_min / 60.0 * m.tarifa_hora, 2), 'cerrada')
                RETURNING id INTO v_sesion;

                FOR k IN 1..floor(random() * 4)::INT LOOP
                    SELECT * INTO v_prod FROM productos
                     ORDER BY random() * CASE WHEN categoria = 'Bebidas' THEN 0.4 ELSE 1 END
                     LIMIT 1;
                    INSERT INTO consumos (sesion_id, producto_id, cantidad, precio_unitario, fecha)
                    VALUES (v_sesion, v_prod.id, 1 + floor(random() * 3)::INT, v_prod.precio,
                            v_inicio + floor(random() * v_min) * INTERVAL '1 minute');
                END LOOP;

                UPDATE sesiones
                   SET monto_consumo = COALESCE((SELECT SUM(subtotal) FROM consumos
                                                  WHERE sesion_id = v_sesion), 0)
                 WHERE id = v_sesion;
            END LOOP;
        END LOOP;
    END LOOP;
END $$;

ALTER TABLE consumos ENABLE TRIGGER trg_descontar_stock;

-- Dos mesas ocupadas "ahora mismo" para ver el temporizador en vivo
INSERT INTO sesiones (mesa_id, cliente, inicio) VALUES
 (2, 'Juan Mamani', LOCALTIMESTAMP - INTERVAL '47 minutes'),
 (6, NULL,          LOCALTIMESTAMP - INTERVAL '1 hour 12 minutes');
INSERT INTO consumos (sesion_id, producto_id, cantidad, precio_unitario)
SELECT s.id, 1, 2, 18 FROM sesiones s WHERE s.mesa_id = 2 AND s.estado = 'abierta';
