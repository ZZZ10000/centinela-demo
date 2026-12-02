# Centinela: agente de IA local que decide con datos de sensores

## Archivos

| Archivo | Qué es |
|---|---|
| `centinela_demo.py` | La demo: agente + malla de 3 nodos simulados. Escenarios `incendio` y `aire` |
| `sensor_real.py` | Cómo conectar el mismo agente a sensores reales (ESP32 por USB/serial) |

## Instalación (Windows)

1. Ollama instalado y `ollama pull qwen2.5:7b` (listo).
2. Python 3.12 (listo). Si `python` abre la Microsoft Store, apaga los alias de *python.exe* y *python3.exe* en *Configuración > Aplicaciones > Configuración avanzada de aplicaciones > Alias de ejecución de aplicaciones*. Mientras tanto, usa el atajo:
   ```
   cd C:\Users\makey\centinela
   echo @"%LOCALAPPDATA%\Programs\Python\Python312\python.exe" centinela_demo.py %* > demo.bat
   ```
3. Usa **Windows Terminal** con la letra a 16-18 pt para compartir pantalla.

## Comandos

| Comando | Para qué |
|---|---|
| `demo` | Incendio, avanzas con Enter |
| `demo --escenario aire` | Calidad del aire (sirve para el proyecto de Rosario) |
| `demo --auto 4` | Ensayo: avanza solo cada 4 s |
| `demo --sin-llm` | **Respaldo**: mismas herramientas, reglas fijas, sin modelo |

Durante la demo: `Enter` (siguiente ciclo), `punta 2` (valor anómalo en el nodo 2), `q` (salir).

## Checklist del martes

- [ ] Correr los **dos** escenarios completos con el modelo real, 2 o 3 veces cada uno. Comprueba:
  - Incendio: alerta preventiva en el ciclo 3 y roja en el ciclo 5 o 6.
  - Aire: **no** emite alerta en el ciclo 3 (solo un nodo sobre 35); emite preventiva en el ciclo 4 y roja en el ciclo 5.
  - `punta 1` en el ciclo 2: dice "posible falla de sensor" y no emite roja.
- [ ] Si `qwen2.5:7b` se equivoca seguido, prueba `--modelo qwen3:8b` o `llama3.1:8b`.
- [ ] Mide cuánto tarda cada ciclo en tu GPU.
- [ ] Graba un video de respaldo de una corrida buena (Win+G).
- [ ] Ten abierto `centinela_demo.py` en VS Code, con letra grande, en las secciones 3, 4 y 5.

## Guion de 10 minutos (enfocado en "cómo construirlo")

**0:00-1:00 | El problema**
"Hay sensores en todas partes: en un bosque, en una ciudad. El problema es que alguien tiene que mirar los datos y decidir. Y donde hay incendios o mala señal, la nube no siempre llega. Hoy armamos un agente que decide solo, en un notebook, sin internet."

**1:00-3:00 | La demo funcionando**
1. `ollama ps` para mostrar el modelo cargado. **Apaga el WiFi frente a la audiencia.**
2. Corre `demo` y avanza hasta la alerta preventiva del ciclo 3.
3. **El momento clave:** `punta 1`. El agente consulta a los vecinos, no confirman, y responde "posible falla de sensor". "Esto no es un `if humo > 150`: el agente verifica antes de actuar."

**3:00-8:00 | Cómo se construye (abrir el código)**
Las tres piezas, en este orden:
1. **Herramientas** (sección 3): son funciones normales de Python. Lo que el modelo ve es la descripción en JSON (`TOOLS_SCHEMA`). "Si la descripción es mala, el agente usa mal la herramienta."
2. **El ciclo del agente** (sección 5, `ciclo_llm`): unas 20 líneas. Le mandas mensajes al modelo; si te responde con `tool_calls`, ejecutas la función y le devuelves el resultado; repites hasta que responde con texto. "Eso es todo un agente."
3. **El prompt con los criterios** (sección 1): aquí vive el conocimiento del experto, por ejemplo la regla 30-30-30 de CONAF.

Remate: corre `demo --escenario aire`. "Mismo agente, mismas herramientas. Solo cambié los datos y los criterios. Esto podría ser la red de sensores de calidad del aire de Rosario."

**8:00-9:30 | De simulado a real**
Muestra `sensor_real.py`: el ESP32 envía una línea JSON por USB, y lo único que cambia es de dónde vienen las lecturas. Para varios nodos se usa MQTT o LoRa; el patrón es el mismo.
Si queda tiempo, comenta el caso de la punta en el aire: un PM2.5 mayor que el PM10 es físicamente imposible, así que es una señal de sensor dañado.

**9:30-10:00 | Cierre**
"Ollama, un modelo de 7 mil millones de parámetros y un archivo de Python sin dependencias. La IA no tiene que vivir en un datacenter: puede vivir al lado del sensor." Ofrece compartir el código.

## Límites (para responder con honestidad en las preguntas)

- Los datos de la demo son simulados. Es una demo de la lógica del agente, no un sistema validado en terreno.
- Un modelo de 7B puede equivocarse. En producción, las decisiones críticas llevan reglas de seguridad además del modelo (el modo `--sin-llm` muestra justamente esa capa).
- Los umbrales de aire son de referencia (AQI de la EPA de EE.UU.); cada país tiene su norma. Los de incendio usan la regla 30-30-30 de CONAF.
- En un nodo con placa solar, el modelo tendría que ser más pequeño (1-3B) o correr en un nodo central que recibe datos de todos.
