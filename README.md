# Loma La Cruz · Avance de terrazas vs carta Gantt

App web (Streamlit) que muestra el estado de las terrazas de los 48 sitios comparado con la carta Gantt,
y permite actualizar el estado desde una tabla por sitio. Los datos se guardan en una planilla de Google Sheets.

## Archivos
- `app.py`: la app.
- `storage.py`: lectura y guardado (Google Sheets; sin credenciales, modo prueba).
- Plano único para los tres frentes (`LLC_Plano_dashboard_simple.dxf` de Fer): `data/plano.json` (sitios y terrazas; las del sitio 25 no salen del DXF sino de los cortes `TERRAZAS_25` de `plano_unico.py`), `data/casas.json` (planta de cada casa), `data/contexto.json` (calles, edificios ED-1/ED-2 y números de sitio) y `data/muros.json` (muros). Terrazas, muros y fundaciones se ven sobre el mismo dibujo; cada vista pinta solo su capa. Se regeneran con `python herramientas/plano_unico.py <LLC_Plano_dashboard_simple.dxf> herramientas/muros_referencia_dashboardmuros.json` (necesita ezdxf, shapely y numpy).
- `data/gantt.csv`: carta Gantt de terrazas (de GANTT.xlsx: inicio = semana de "Entrega de plataformas por urbanizadora", fin = semana de "Relleno compactado" (fila 23)). Acceso y living de cada sitio comparten fechas; fondo de patio aún sin fechas.
- `data/gantt_plantilla.csv`: plantilla vacía de la Gantt (una fila por sitio y terraza).

## Publicarla (una sola vez, ~30 minutos)

### 1. Planilla de Google
1. Crea una planilla nueva en Google Sheets (ej. "Loma La Cruz - avance").
2. La carta Gantt ya viene en la app (`data/gantt.csv`). Si quieres cambiarla desde la planilla, crea una hoja **gantt**
   con las columnas `sitio, terraza, inicio, fin` (fechas AAAA-MM-DD); si esa hoja tiene datos, la app la usa en vez del archivo.
3. La hoja **estados** la crea la app sola la primera vez que se guarda algo.

### 2. Cuenta de servicio de Google (para que la app pueda escribir en la planilla)
1. Entra a https://console.cloud.google.com, crea un proyecto.
2. En "APIs y servicios" habilita **Google Sheets API** y **Google Drive API**.
3. En "Credenciales" crea una **Cuenta de servicio**; dentro de ella, en "Claves", crea una clave **JSON** y descárgala.
4. Comparte la planilla (botón Compartir) con el correo de la cuenta de servicio (`...@...iam.gserviceaccount.com`) como **Editor**.

### 3. GitHub
1. Crea una cuenta en https://github.com si no tienes.
2. Crea un repositorio nuevo (puede ser privado) y sube todos los archivos de esta carpeta
   (botón "Add file > Upload files"), incluida la carpeta `data/`. No subas ningún archivo con claves.

### 4. Streamlit Community Cloud (gratis)
1. Entra a https://share.streamlit.io con tu cuenta de GitHub.
2. "Create app" > elige el repositorio, rama `main`, archivo `app.py`.
3. En "Advanced settings > Secrets" pega el contenido de `.streamlit/secrets.toml.example`
   reemplazando `sheet_url` por el link de tu planilla y los campos de `[gcp_service_account]` por los del JSON descargado.
   Opcional: `clave_edicion` pide una clave antes de cargar información.
4. "Deploy". Obtendrás un link tipo `https://loma-la-cruz.streamlit.app` que abre desde cualquier computador o celular.
   Para que sea público sin iniciar sesión, en Settings > Sharing deja la app como pública.

## Cómo se compara
- **Corte semanal**: el avance se mira al viernes de cada semana. El corte cambia el viernes a las 12:00 (hora de Chile): lo cargado desde un viernes a las 12:00 hasta el viernes siguiente a las 12:00 se guarda con la fecha del primer viernes (por ejemplo, el viernes 18 dic 2026 la página sigue en el corte del 11 dic hasta las 12:00). La página abre en el corte de la semana actual y deja elegir otros viernes.
- **Terrazas por sitio**: el estado de terrazas se presenta por sitio. El sitio está *Listo* cuando su acceso y su living están listos, *En proceso* si alguna empezó. La Gantt del sitio va del primer inicio al último fin de esas dos terrazas. Al cargar un sitio se guarda el mismo estado para acceso y living en la hoja `estados`. En el plano el color del sitio va en acceso y living; el fondo de patio (sin fechas aún) se ve en blanco.
- **Planificado**: al viernes elegido, un sitio (o tramo de muro, o fundación) está *No iniciado* antes del inicio, *En proceso* entre inicio y fin, *Listo* desde el fin.
- **Real**: último estado cargado con fecha de corte igual o anterior a la elegida (las hojas de estados guardan el historial completo).
- **Diferencias**: Coincide, Atrasado (real detrás del plan), Adelantado, No iniciado.

- **Tabla (real | planificado)**: una fila por tramo, sitio o elemento con su cantidad, y al pie el total y el % de avance. Lo que está *En proceso* o *Listo* suma su cantidad completa. Unidades: alcantarillado, colectores, drenes y muros en m; terrazas en m² (acceso + living); fundaciones, estanques y sumideros por unidad. Muros y terrazas se miden en el plano (25 unidades = 1 m).

## Probar en tu computador
```
pip install -r requirements.txt
streamlit run app.py
```
Sin el archivo `.streamlit/secrets.toml` corre en modo prueba (guarda en `data/estados_local.csv`).

## Muros de contención
- Plano: `data/muros.json` = los tramos de cada muro de DashboardMuros (zona casa y fondo de patio) llevados al plano único: `herramientas/plano_unico.py` ajusta la posición para que calcen con los deslindes del plano de Fer y los pega a ellos. La referencia (`herramientas/muros_referencia_dashboardmuros.json`, con las correcciones pedidas por Fer) salió de `python herramientas/muros_desde_github.py <dxf> herramientas/transformacion_muros.npy <salida.json>`.
- Gantt: `data/gantt_muros.csv` (filas 26 Excavación a 41 Relleno de la carta Gantt, solo zona casa). Si la planilla tiene una hoja `gantt_muros` (tramo, sitio, inicio, fin), se usa esa.
- Estados: hoja `estados_muros` (tramo, estado, fecha, registrado, usuario), la crea la app sola al primer uso.

## Fundaciones de casas
- Plano: `data/casas.json` = planta de cada casa (capas CASA_01…CASA_48 de LLC_Plano_dashboard_simple.dxf), sobre el mismo plano único.
- Gantt: `data/gantt_fundaciones.csv` (fila 52 Excavación fundaciones con miniexcavadora a fila 62 Hormigón de fundaciones). Se regenera con `python herramientas/fundaciones_desde_dxf.py <plano.dxf> <GANTT.xlsx> [fila_inicio] [fila_fin]`. Si la planilla tiene una hoja `gantt_fundaciones` (sitio, inicio, fin), se usa esa.
- Estados: hoja `estados_fundaciones` (sitio, estado, fecha, registrado, usuario), la crea la app sola al primer uso.

## Programa por orden constructivo (V5)
- Desde el programa V5 (6 dic 2026) la Gantt viene numerada por **orden constructivo**, no por sitio. La equivalencia está en `data/orden_constructivo.csv` (47 casas; el sitio 4 es la casa piloto y no está en el programa).
- Colores del programa: verde y azul = 100 % (Listo); amarillo y naranjo = 50 % (En proceso).
- `herramientas/programa_a_estados.py` lee el programa y arma la Gantt y los estados por sitio: terrazas filas 12→23, muros zona casa 26→41, fundaciones 52→62. Fechas: En proceso desde la primera semana marcada y Listo en la semana marcada de la fila final (nunca después del viernes de corte del programa: el V5 del 6 dic 2026 queda en el corte del viernes 4 dic).

## Aguas lluvias
- Plano: `data/aguas_lluvias.json` = la red de aguas lluvias del plano all_REV16 (la lámina oficial es el PDF; el DXF es el mismo dibujo con las medidas exactas), llevada al plano de la app con una similitud ajustada a los deslindes de sitio. Se regenera con `python3 -I herramientas/aguas_lluvias/gen_all.py <all_REV16.dxf> data` (necesita ezdxf, scipy, shapely y numpy).
- Elementos, cada uno con su estado y su código:
  - 27 drenes de fondo de patio (`DREN 12` … `DREN 48b`; canaleta 0,3×0,3 rellena de gravilla y dren, con su caja). Tienen dren los sitios 12 a 24, 26 a 36, 47 y 48 (dos en el 48).
  - 27 tramos de colector entre cámaras o hasta un estanque, nombrados en el sentido del escurrimiento (`COL 4-5`, `COL 11-E1`; entre la C.I. 1 decantadora y la 18 hay dos tuberías: `COL 1D-18Q` descarga de caudal controlado y `COL 1D-18V` vertedero de seguridad).
  - 4 estanques de retención (`EST 1` … `EST 4`).
  - 15 sumideros dobles S3 con su descarga (`SUM 4`, `SUM 14a`…), nombrados por la cámara a la que descargan.
- Fechas planificadas: `data/gantt_aguas_lluvias.csv`, con los colectores, estanques y drenes que tienen semana en el programa de urbanización (lunes de la primera a viernes de la última); lo genera `herramientas/programa_urbanizacion.py`. Los drenes son la línea "Cámara Especial albañilería", repartida según el orden constructivo (`data/orden_constructivo.csv`) en proporción al % de cada semana. Los 15 sumideros llevan todos las semanas de su línea (5.10, SEM 30 a 42), porque el programa no los separa. Si la planilla tiene una hoja `gantt_aguas_lluvias` (elemento, inicio, fin), se usa esa.
- Estados: hoja `estados_aguas_lluvias` (elemento, estado, fecha, registrado, usuario), la crea la app sola al primer uso.

## Electricidad
- Plano: `data/electricidad.json` = la red del plano ENEL, llevada al plano de la app ajustando los deslindes. Se regenera con `python3 -I herramientas/electricidad/gen_elec.py <ENEL.dxf> data` (necesita ezdxf, scipy, shapely, numpy y `data/pavimento.json`).
- Elementos, cada uno con su estado y su código:
  - 3 zanjas de media tensión, de la cámara C03 al transformador C06 (`MT C03-C04`…; 63 m).
  - 31 zanjas de baja tensión entre camarillas (`BT C13-C15`…; 730 m; el programa trae 729 m). El plano repite el rótulo C35: la cámara del acceso es `C35A`.
  - 49 acometidas (`ACOM 1` … `ACOM 48` y `ACOM PORTERIA`).
- Fechas planificadas: `data/gantt_electricidad.csv`, que genera `herramientas/programa_urbanizacion.py`. El programa trae la baja tensión por calle y PK (filas 266 a 272): cada zanja toma las semanas del tramo de calle donde cae su punto medio. Media tensión: semanas de la fila 258. Acometidas: todas las de la fila 264, porque el programa no las separa. Las 3 zanjas del acceso (`BT C06-C07`, `BT C07-C08`, `BT C07-C35A`) no tienen semana. Si la planilla tiene una hoja `gantt_electricidad` (elemento, inicio, fin), se usa esa.
- Término de la partida: fila 262 (excavación de zanjas y ductos BT), SEM 39. No incluye el alumbrado, que es otra partida del programa.
- Estados: hoja `estados_electricidad` (elemento, estado, fecha, registrado, usuario), la crea la app sola al primer uso. Parte vacía.

## Programa semanal (solo lo planificado)
- Hoja "Programa semanal": para la semana elegida muestra, por partida, los metros (o terrazas y estanques) que deben estar completados y en proceso, y la lista de tramos. No usa los estados reales.
- Datos: `data/programa_urbanizacion.json`. Con cada versión nueva del programa de urbanización se regenera con `python3 -I herramientas/programa_urbanizacion.py <programa.xlsx> data/programa_urbanizacion.json` (necesita openpyxl). Lee solo la hoja `PROGRAMA FLUJO (base)`.
- Las líneas que dicen PROFORMA no se consideran (Fer, 23 dic 2026). La fecha de cada sitio en movimiento de tierra es la de su excavación (marcas bajo la fila 16, "Excavación en terreno natural"), no la del relleno.
- Término planificado de cada partida: viernes de la última semana con % de su línea principal (`LINEA_TERMINO` en la herramienta); también se muestra el de toda la partida. Muros y fundaciones se rigen por su propia carta Gantt.
- Semanas: SEM 23 = lunes 30 nov 2026. Completado = la última semana marcada con X es anterior a la elegida; En proceso = la semana elegida está entre la primera y la última marcada.
- El programa escribe 37 tramos de aguas servidas. Los 21 intermedios toman la semana del tramo programado al que descargan aguas abajo (regla de Fer; los de C.I. 46 a 57 van con "CI 57 a CI 42", confirmado por él) y salen marcados como "(intermedio)", con su largo del plano. La misma herramienta genera `data/gantt_alcantarillado.csv`.

## Movimiento de tierra
- Va antes de Terrazas. El plano muestra por sitio el % de **escarpe y corte**, no de rellenos, como mapa de calor: verde 100 %, amarillo menos de 100 % (más intenso con más avance), gris 0 %, blanco sin dato.
- Corte real por sitio: `data/corte_sitios.csv`, transcrito de la lámina "Avance y Proyección Corte TERR" (m³ de escarpe y corte, m³ a botadero y % de avance). Es del viernes 18 dic 2026 (confirmado por Fer). Las filas naranjas de la lámina son m³ adicionales a botadero (`adicional_m3`): se muestran con un punto naranja en el plano y en su propia tabla, y no suman al % ni a los totales. Lo que se carga en la app queda en la hoja `estados_movimiento_tierra` (sitio, porcentaje, fecha, registrado, usuario), que se crea sola, y manda sobre la lámina.
- Sitios bajo 100 %: en el plano real se separan en acceso, living y fondo de patio; acceso y living se dan por listos y el % del sitio se asigna tal cual al fondo de patio. Los m³ y los totales siguen siendo los del sitio completo.
- Tabla por sitio (vista Tablas): Sitio N° | Programado | Real (Plataforma y Fondo Patio) en %, con las columnas de la planilla de Fer. Plataforma = acceso y living. Regla de Fer: un sitio al 100 % hasta el momento se escribe Plataforma 100 % y Fondo Patio 90 %, y cuenta como 100 % en el total.
- Corte planificado por sitio: el % acumulado de la fila 16 del programa, igual para todos los sitios, para que calce con el total (Fer, 23 dic 2026). El programa no trae el % por sitio; la semana marcada de cada uno ("Terraza N") sale al pasar el mouse.
- Totales de la partida (métricas y pie de la tabla por sitio): acumulado de la fila 16 del programa, "Excavación en terreno natural" (Fer, 23 dic 2026): 91,6 % planificado a la SEM 25. El real del pie sale de los sitios, sin escarpe.
- La partida es solo escarpe y excavación, sin rellenos (Fer, 23 dic 2026). La tabla por línea muestra real, planificado y meta (m³ al terminar) de cada una y de la suma: 32.321 m³.
- m³ del capítulo 3, sin las líneas PROFORMA (el archivo trae también los rellenos, que la app no muestra), y semanas por sitio: `data/movimiento_tierra.json`. Con cada versión nueva del programa se regenera con `python3 -I herramientas/movimiento_tierra.py <programa.xlsx> data/movimiento_tierra.json` (necesita openpyxl). El planificado sale de `PROGRAMA FLUJO (base)` y el real de `AVANCE (INGRESO)`.

## Pavimento
- La pavimentación aún no se ejecuta: la hoja muestra el **corte** de las calles, por tramo, con los mismos colores de Movimiento de tierra, y la partida completa queda "En proceso" aunque el corte llegue a 100 %.
- Tramos: `data/pavimento.json` (calle principal cada 20 m según PK, pasajes 1 a 6 y acceso, que son las calles de entrada y salida). Sale de `Pav Urba.dxf` con `herramientas/pavimento/gen_pav.py`.
- Corte real por tramo: `data/corte_pavimento.csv`, transcrito de la lámina "Avance y Proyección Corte PAV". La lámina no trae fecha; se supuso el viernes 18 dic 2026, porque su 96,9 % es el mismo avance que trae el programa a la SEM 25 (96,8 %). Su fila "140-180" se leyó como 140-160. Lo que se carga en la app queda en la hoja `estados_pavimento` (tramo, porcentaje, fecha, registrado, usuario), que se crea sola, y manda sobre la lámina.
- El % total es sobre el presupuesto de la lámina (20.670 m³). Sus tramos suman 21.096 m³, por eso el total no se muestra como 100 % mientras quede un tramo pendiente.
- Corte planificado y total real de semanas anteriores: `data/corte_pavimento_programa.json` (línea 12.1 del programa), con `herramientas/pavimento/programa_corte.py`. El programa no detalla el corte por tramo, así que el plano planificado pinta todos los tramos con el % total: amarillo mientras va en proceso y verde al 100 % (pedido de Fer, 22 dic 2026). Al pasar el mouse sale cuándo se pavimenta cada tramo (`data/programa_urbanizacion.json`).
- Estos m³ no están en Movimiento de tierra, que son los de los sitios (capítulo 3 del programa).
