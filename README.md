# Sistema Web para Billar

Sistema web para administrar un billar: control de mesas por tiempo, venta de consumos con inventario y estadísticas del negocio.

**Tecnologías:** Python 3 · Flask · PostgreSQL · psycopg2 · Chart.js (gráficos)

## Módulos

| Módulo | Qué hace |
|---|---|
| **Control de mesas y tiempo** | Panel con todas las mesas (libre / ocupada), cronómetro en vivo, abrir mesa, cerrar y cobrar, ticket imprimible, anular sesión abierta por error |
| **Venta de consumos** | Cargar productos a la mesa, quitar consumos, inventario con stock, reponer stock, aviso de stock bajo |
| **Estadísticas y reportes** | Ingreso total, sesiones, horas jugadas, ticket promedio (con % de cambio frente al período anterior), ingresos por día, horas pico, día de la semana, rendimiento y ocupación por mesa, productos más vendidos, historial filtrable y exportación a CSV (Excel) |
| Configuración | Registrar mesas (número, tipo, tarifa por hora), activar / desactivar |

## Instalación (Windows, Linux o Mac)

1. **Instala PostgreSQL** (https://www.postgresql.org/download/) y Python 3.10 o más nuevo.

2. **Crea la base de datos.** En pgAdmin o en `psql` como usuario `postgres`:
   ```sql
   CREATE ROLE billar LOGIN PASSWORD 'billar';
   CREATE DATABASE billar OWNER billar;
   ```

3. **Carga las tablas y los datos de prueba** (desde la carpeta del proyecto):
   ```bash
   psql -U billar -d billar -h localhost -f database/schema.sql
   psql -U billar -d billar -h localhost -f database/datos_prueba.sql
   ```
   `datos_prueba.sql` crea 8 mesas, 12 productos y unos 60 días de historial para que las estadísticas tengan datos. Para empezar desde cero, carga solo `schema.sql`.

4. **Instala las dependencias de Python:**
   ```bash
   python -m venv venv
   venv\Scripts\activate          # Windows
   source venv/bin/activate       # Linux / Mac
   pip install -r requirements.txt
   ```

5. **Ejecuta el sistema:**
   ```bash
   python app.py
   ```
   Abre http://127.0.0.1:5000 en el navegador.

Si tu usuario o contraseña de PostgreSQL es otro, define la variable `DATABASE_URL` antes de ejecutar:
```bash
set DATABASE_URL=postgresql://usuario:clave@localhost:5432/billar        # Windows (cmd)
export DATABASE_URL=postgresql://usuario:clave@localhost:5432/billar     # Linux / Mac
```

> Los gráficos usan Chart.js desde internet (CDN). Sin conexión, las tablas de estadísticas siguen funcionando pero los gráficos no se dibujan.

## Estructura del proyecto

```
billar/
├── app.py                 # Rutas Flask de los 3 módulos
├── db.py                  # Conexión y funciones consultar() / ejecutar()
├── requirements.txt
├── database/
│   ├── schema.sql         # Tablas, restricciones, triggers, función y vistas
│   └── datos_prueba.sql   # Datos de demostración
├── templates/             # Páginas HTML (Jinja2)
└── static/
    ├── css/estilos.css
    └── js/temporizador.js # Cronómetro en vivo de las mesas
```

## Base de datos (modelo)

```
mesas (1) ────< sesiones (1) ────< consumos >──── (1) productos
```

- **mesas**: número, tipo (Pool / Carambola / Snooker), tarifa por hora, activa.
- **sesiones**: cada uso de una mesa: inicio, fin, minutos, monto por tiempo, monto por consumo y `total` (columna calculada).
- **productos**: nombre, categoría, precio, stock.
- **consumos**: producto vendido dentro de una sesión, cantidad, precio en el momento de la venta y `subtotal` (columna calculada).

Puntos para explicar en la defensa:

- **El estado de la mesa no se guarda**: una mesa está ocupada si tiene una sesión con `estado = 'abierta'`. Un **índice único parcial** (`ux_una_sesion_abierta_por_mesa`) impide abrir dos sesiones en la misma mesa.
- **Trigger `trg_descontar_stock`**: al vender, descuenta el stock; si no alcanza, lanza el error *"Stock insuficiente"*, que el sistema muestra en pantalla. **`trg_devolver_stock`** devuelve el stock si se quita un consumo.
- **Función `cerrar_sesion(id)`**: calcula los minutos (redondeados hacia arriba), el cobro por tiempo `minutos / 60 × tarifa` y el total de consumos, en una sola operación.
- Se guarda `precio_unitario` en cada consumo para que los reportes antiguos no cambien si después se sube el precio.
- **Vistas** `v_ventas_diarias`, `v_resumen_mesas`, `v_productos_vendidos` para consultas rápidas.
- Las estadísticas usan `generate_series` para mostrar también los días y horas sin ventas (con 0).

## Ideas para ampliar

- Login con roles (administrador / cajero).
- Reservas de mesas.
- Tarifa distinta en horario nocturno o fines de semana.
- Cierre de caja diario.
