# Harness Insights · Guía de uso

Consulta el [README](../README.md) para arrancar en Windows o macOS y añadir perfiles de Codex y Claude Code. En Windows, `Open-HarnessInsights.ps1` abre [Resumen](http://127.0.0.1:18741/#0) en una ventana de Chrome o Edge cuando están disponibles.

Pulsa un ranking o el nombre de Serena, RTK, Context7 o Playwright para abrir [Capacidades](http://127.0.0.1:18741/#2). Filtra por evidencia y ordena por ejecuciones, lecturas, referencias, hilos o aporte. Una skill de instrucciones puede aplicarse sin ejecutar scripts. En herramientas se distinguen llamadas directas, bloques con una invocación MCP explícita al inicio y respuesta del bloque, y comandos RTK aislados con salida correcta. Las demás referencias anidadas quedan sin confirmar. Terminal es una muestra de disponibilidad y la detección de ejecución por comando está limitada a RTK.

En Agentes, el mapa se ajusta al tamaño de la ventana con un máximo inicial del 88 %. Las ramas unen cada tarea con quien la delegó. El pulso indica la dirección de un intercambio reciente o el alta del subagente. Los mensajes entre pares siguen la línea discontinua. La animación respeta la preferencia de movimiento reducido.

## Cómo usarlo

En Agentes, **Solo mapa** oculta el inspector y **Ampliar** ocupa la ventana. **Ver detalle** recupera el inspector. Utiliza la rueda o separa dos dedos sobre el mapa para ampliar alrededor del puntero. Arrastra para desplazarte y pulsa el porcentaje para encajar todos los agentes. El mapa muestra el rol técnico, la tarea, el modelo y el esfuerzo del turno cuando figuran en la traza. La vibración indica actividad reciente y el punto recorre el sentido de la comunicación o delegación registrada. Un día aislado se representa con barras comparativas.

El panel abre en modo oscuro. El sol o la luna cambia el tema y el navegador recuerda tu elección. Filtros despliega o recoge la selección. Los encabezados de fecha y los indicadores se recalculan para el período elegido.

### Seguimiento y reproducción

Codex escribe las trazas locales mientras se utiliza. No hay que iniciar una grabación. Si cierras el panel, la siguiente consulta recupera los archivos que sigan presentes. No se graba la pantalla ni se ejecutan modelos para analizar las trazas. Los cambios de configuración entre lecturas pueden pasar inadvertidos.

Abre [Agentes](http://127.0.0.1:18741/#5). Al entrar se prioriza el chat con actividad más reciente. El selector superior contiene los títulos de Codex y destaca con un punto los chats con actividad. El nodo morado es el agente al que escribes y muestra el último modelo observado en el instante elegido. Los demás son tareas que ese agente o sus colaboradores han delegado. Los nombres de tarea y alias se toman del registro. Un agente sin rol específico usa la opción predeterminada de Codex. Esto no indica que haya aparecido por su cuenta.

- Pulsa **Ampliar** para ocupar la ventana. Esc vuelve a la vista normal. El porcentaje encaja todo el mapa y la mira centra tu chat. Arrastra el fondo, usa los signos de zoom y pliega o despliega una rama con el número de tareas de su tarjeta.
- La línea continua muestra la relación de origen. La línea discontinua une agentes que se han comunicado entre sí. Las cifras verdes abren mensajes y órdenes en ambas direcciones con su hora y estado. Una respuesta de la herramienta no acredita que el agente leyera el mensaje. Los destinos ambiguos figuran fuera del mapa. Un vínculo de origen no demuestra que otro agente estuviera bloqueado esperando un resultado.
- En **Mensajes**, pulsa **Leer encargo** o **Leer mensaje** cuando Codex haya guardado texto legible. También puedes abrir **Publicado en el chat** para consultar notas de delegación explícitas. El panel solicita un extracto local de hasta 4.000 caracteres y aplica el filtro de valores sensibles. Cierra el extracto para reanudar el seguimiento en directo.

### Registrar delegaciones futuras

Para registrar encargos, seguimientos y resultados en **Publicado en el chat**, puedes añadir una instrucción global en el [`AGENTS.md` de tu perfil de Codex](https://learn.chatgpt.com/docs/agent-configuration/agents-md). Pide a Codex que use estos encabezados en el primer renglón de mensajes de progreso independientes y coloque el cuerpo debajo.

- `**Encargo para <tarea>**` antes de lanzar el subagente.
- `**Seguimiento para <tarea>**` antes de enviar nuevas instrucciones.
- `**Resultado de <tarea>**` al recibir una respuesta relevante.

Sustituye `<tarea>` por el nombre corto exacto que usó Codex al delegar. Los extractos se recuperan al pulsar **Leer nota del chat**.

Si ejecutas Harness desde una copia del código, puedes registrar texto adicional con el [hook oficial `PreToolUse` de Codex](https://learn.chatgpt.com/docs/hooks). Añade un grupo como este a `hooks.json` del perfil activo de Codex y ajusta las rutas absolutas y el ejecutable de Python.

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "^(spawn_agent|Agent|followup_task|send_message)$",
        "hooks": [{
          "type": "command",
          "command": "python3 -s -B /ruta/a/harness-insights/delegation_hook.py --output /ruta/al/perfil/harness-insights/agent-dispatches.jsonl",
          "timeout": 3
        }]
      }
    ]
  }
}
```

Revisa y marca como confiable esa definición en **Configuración → Hooks** o con `/hooks` en el CLI. El archivo de salida va dentro del perfil que Harness tiene configurado como fuente. El visor identifica los extractos del hook cuando coinciden con la sesión, la llamada y la herramienta. La cobertura depende de qué argumentos entrega legibles tu versión de Codex.
- ▶ reproduce eventos. Las flechas avanzan de uno en uno. La barra selecciona un instante y **Volver al directo** recupera los datos actuales. El estado Reciente significa que se observó actividad en los últimos 120 segundos sin cierre posterior. Turno cerrado e Interrumpido provienen de eventos explícitos. El silencio no demuestra que el proceso haya terminado.
- En Resumen, Sesiones y Agentes se consultan cambios de archivos cada 4 segundos mientras el panel está visible y libre de interacciones que requieren una pausa. El tiempo de lectura y la escritura de Codex añaden latencia. Las demás vistas se actualizan cada dos minutos si están visibles e inactivas. Con **Actualizar** se fuerza la consulta.

En [Sesiones](http://127.0.0.1:18741/#1), busca por título, tarea, proyecto, modelo o identificador. **Con actividad** acota la lista. Despliega la flecha para ver tareas delegadas. El nombre abre el árbol y la evaluación abre el detalle. Un filtro puede coincidir solo con una tarea. Sus familiares se incluyen como contexto en estas dos vistas y se identifican como fuera del filtro. Las métricas globales y la exportación siguen acotadas a la selección.

En [Arquitectura](http://127.0.0.1:18741/#6), las capas agrupan instrucciones y métodos, capacidades y conexiones, ejecución y modelos. El centro destaca el modelo con mayor consumo de la selección. Los recuentos de modelos pueden solaparse en chats que cambiaron de modelo. Pulsa una categoría y busca un componente, por ejemplo Serena en Servidores MCP. El contador de un rol permite abrir un hilo real.

El nombre de la tarjeta es la tarea encargada, por ejemplo `quality`. El rol técnico describe el perfil solicitado o registrado, por ejemplo `reviewer`. **Rol en tu perfil** indica que el nombre del rol coincide con una definición actual. **Predeterminado** identifica una petición de tipo `default` o un lanzamiento inequívoco sin `agent_type`. **Rol fuera del perfil** indica que la definición actual carece de ese nombre. **Sin evidencia** y **Discrepancia** marcan límites de atribución. La línea de delegación identifica al agente padre cuando la traza permite enlazarlo.

Las guías se identifican por nombre y los métodos por títulos de segundo nivel de methodologies.md. Los scripts de evaluación se descubren bajo harness/evals. Terminal comprueba una selección de binarios presentes en PATH. Plugins diferencia configuración y caché. Los filtros acotan la actividad. El inventario refleja el estado actual al consultar. No se hacen pruebas de conectividad ni se ejecutan hooks.

En historiales migrados, los eventos pueden compartir la misma marca temporal. Se usan también los límites de turno registrados. Si aparece «Horas agrupadas», la cronología es aproximada y las duraciones individuales pueden quedar en cero. Los lanzamientos sintéticos que envuelven el historial del padre se contrastan con el primer turno con consumo propio cuando existe.

1. El Resumen abre en **Hoy**. En **Filtros**, elige **Ayer**, **Esta semana**, **Todo el historial** o un intervalo de fechas. La semana empieza el lunes. Los tokens y las señales se asignan al día en que ocurrieron, también en hilos abiertos antes. **Datos diarios** abre la tabla.
2. En Qué revisar, abre una sesión por su identificador corto. Revisa las llamadas con fallos, el intervalo, las repeticiones y los pasos. La cronología usa metadatos. Para cotejar el contenido, vuelve al cliente original por fecha y proyecto.
3. En Sesiones, revisa el resultado frente a los criterios del encargo. Usa Aceptada o Rechazada y un código breve sin datos privados. Pendiente se muestra como Sin evaluar. El campo de contribución expresa tu verificación de una skill concreta. Para eliminar una atribución elige Sin atribución y guarda.
4. En Capacidades, filtra por **Evidencia** para encontrar skills con lectura, con ejecución o sin señales en el período. También puedes buscar plugins en caché, herramientas directas y referencias en bloques.
5. En Consumo, consulta los modelos y abre los hilos más caros en tokens. Los filtros de modelo acotan sus tokens, mientras las señales de actividad y el número de pasos corresponden al hilo completo. Exportar CSV guarda los agregados de las sesiones filtradas, sin la cronología.
6. En Evaluación, elige un día de cambio del historial o escribe una fecha. Antes usa fechas anteriores y Desde el corte incluye esa fecha. La tabla de modelos excluye hilos mixtos para comparar actividad. La lista de cambios detectados recoge los componentes observados entre consultas.
7. Actualizar relee los archivos modificados.  Al cerrar el navegador el servidor local puede seguir disponible. El lanzador reutiliza su puerto. Para cerrarlo, identifica con `Get-NetTCPConnection -LocalPort 18741 -State Listen` el PID y verifica en el Administrador de tareas que corresponde al server.py de este proyecto antes de finalizarlo.

## Evidencia y evaluación

- Una sesión es un hilo. Un hilo puede cubrir varios encargos. Autonomía aproximada usa principales con un solo mensaje sobre principales con mensajes humanos. Seguimientos cuenta mensajes posteriores al primero. La detección de correcciones es lingüística y puede confundir un cambio de alcance o una petición nueva. Un cierre es un evento del agente. Los secundarios se cuentan aparte y los guardianes automáticos se excluyen.
- Se muestran llamadas directas por ID, referencias a herramientas en código y resultados con error reconocible. Los envoltorios pueden ejecutar varias operaciones. Las referencias dentro de código, incluidos RTK o MCP, pueden quedar sin ejecutar. Los resultados sin código reconocido quedan sin clasificar. Los tiempos miden ida y vuelta hasta el resultado, incluidos esperas y bloqueos. Una repetición concuerda en nombre y argumentos. Puede ser intencional. Un comando de pruebas detectado y su salida 0 son evidencia parcial. La finalización, la calidad de la prueba y la aceptación se juzgan por separado.
- Las columnas de skills cuentan sesiones y pueden solaparse. Presencia actual se descubre por SKILL.md. Mención corresponde a una ruta de skill en una acción o una invocación por nombre del inventario con $. Lectura detecta las instrucciones seleccionadas por Codex, el resultado de una lectura del archivo o la cabecera devuelta. Uso exige una ejecución identificable de un script o de la herramienta Skill. Las guías de texto pueden aplicarse sin dejar esa señal. Aporte recoge aceptación y atribución manual. La mera coincidencia temporal carece de fuerza causal.
- Los cambios de configuración se detectan comparando huellas de manifiestos, agentes, MCP, hooks y guías. El instante es el de observación. Los cambios intermedios entre lecturas y los cambios exclusivos del cuerpo de un script pueden pasar inadvertidos. El historial anterior al primer uso se basa en fechas de CHANGELOG. Los nuevos nombres de herramientas y modelos se descubren al aparecer. Los eventos desconocidos requieren ampliar el adaptador para extraer nuevas métricas.
- Los totales de Codex prefieren token_usage_record por hilo y response_id. El contador alternativo descuenta acumulados consecutivos y usa el primer incremento disponible. Los huecos en sesiones parcialmente instrumentadas limitan la cobertura. Entradas incluyen caché. Salidas incluyen razonamiento. Claude suma entrada ordinaria, escritura y lectura de caché y salida, consolidando por mensaje. Un valor ausente de razonamiento o caché se trata como cero medible. El porcentaje de caché es lectura sobre entrada. No estima la cuota de una suscripción.
- Los precios en vendor/pricing.json son una referencia estática del proyecto de origen. Se calcula un equivalente API para coincidencias exactas con tarifa y sin escrituras de caché. Revisa tarifa, fecha y contexto antes de interpretarlo. Sin tarifa indica falta de cobertura. El coste real del plan y las tarifas de modelos no registrados quedan pendientes.
- La clasificación de tarea usa palabras del primer mensaje. El tiempo es el intervalo de eventos, incluye inactividad y puede solaparse con agentes hijos. Las métricas se asignan al día local de inicio. Un hilo largo puede provocar un pico ese día. El detector contrasta hasta siete días activos anteriores y requiere tres, más del doble de la media y un millón de tokens.

## Experimentos con el harness

Reutiliza `%USERPROFILE%\.codex\harness\evals\README.md`, `cases.py` y `check.py` si están instalados. Ejecuta `python -B test_cases.py` en esa carpeta para verificar los fixtures. Conserva los casos R para confirmación independiente. Entrega al agente únicamente el enunciado y el directorio de ensayo. Evalúa el estado final con el verificador y la rúbrica. Si el verificador pide navegador, completa ese recorrido antes de marcar aceptación.

Para comparar agentes, empareja casos con idéntico estado inicial, permisos, herramientas, presupuesto y rúbrica. Alterna el orden y repite. Para medir una skill, usa el mismo agente y modelo y varía solo esa skill. Registra el código del caso y la variante A o B en cada hilo. Prioriza aceptación y efectos autorizados, después correcciones, tiempo y tokens de los éxitos. La tabla agrupa los resultados registrados. Con pocos casos, selección distinta o ausencia de Claude, la comparación queda abierta. Las recomendaciones solo proponen revisión.

## Arquitectura y privacidad

`metrics.py` normaliza ambos proveedores y reduce los registros a métricas antes de persistirlos. `server.py` indexa los JSONL de `%USERPROFILE%\.codex\sessions`, `archived_sessions` y `.claude\projects`. Reprocesa archivos por tamaño y hora de modificación. Consolida copias por ID conservando el hilo más reciente. SQLite en `%LOCALAPPDATA%\HarnessInsights\insights.sqlite` guarda resúmenes, revisiones y huellas con transacciones serializadas. Se omiten líneas inválidas, revisiones automáticas y archivos sin metadatos suficientes. La base incluye nombres de proyectos locales, modelos y herramientas. El CSV también contiene identificadores abreviados y nombres de proyecto. Trátalos como información privada.

El servidor escucha en 127.0.0.1 y comprueba Host, origen y tipo de contenido. También sirve los títulos obtenidos del índice local de Codex y permite consultar extractos de comunicaciones entre agentes mediante POST del mismo origen. Los títulos no se copian a SQLite ni al CSV. Los nombres de las tareas y alias sí se conservan en SQLite. Otros procesos de la misma máquina pueden acceder al puerto. No almacena mensajes, salidas ni comandos completos. No usa analítica remota, llamadas a modelos, tareas programadas ni credenciales. Para compartir el programa distribuye solo el código y sus licencias. No incluyas bases, capturas ni CSV.

Ejecuta `python -B -m unittest -v` y, si dispones de Node 22 o superior, `node --test test_monitor.mjs` en el repositorio. La prueba de interfaz se realizó con Chrome en escritorio y móvil emulado. Próximas mejoras sujetas a evidencia incluyen métricas por tarea dentro de hilos largos, cobertura adicional de comandos anidados, tarifas fechadas por proveedor y un importador de resultados estructurados del evaluador si llega a producirlos.

Consulta [la investigación y las atribuciones](../RESEARCH.md).
