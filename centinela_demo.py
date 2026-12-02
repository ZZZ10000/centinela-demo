"""
Centinela Demo - Agente de IA local que toma decisiones a partir de sensores.
Makey E.I.R.L. - Demo para "Camino al Project Showcase Cono Sur" (Global Shapers)

Un agente con un modelo de lenguaje corriendo en tu propio computador (Ollama),
sin nube, que vigila una malla de 3 nodos de sensores simulados, usa
herramientas (leer sensores, consultar historial, pedir verificacion a nodos
vecinos, emitir alertas) y decide cuando y como alertar.

El mismo agente sirve para distintos problemas: solo cambian los datos y los
criterios del prompt. Escenarios incluidos:
    incendio  -> predio forestal (temperatura, humedad, viento, humo, camara)
    aire      -> calidad del aire urbana (PM2.5, PM10, viento)

Uso:
    python centinela_demo.py                      # incendio, paso a paso
    python centinela_demo.py --escenario aire     # calidad del aire
    python centinela_demo.py --auto 4             # avanza solo cada 4 s
    python centinela_demo.py --sin-llm            # respaldo sin modelo (reglas)
    python centinela_demo.py --modelo qwen3:8b

Durante la demo, en el prompt puedes escribir:
    Enter          -> siguiente ciclo del escenario
    punta N        -> inyecta un valor anomalo en el nodo N (1, 2 o 3)
    q              -> salir

Solo usa la biblioteca estandar de Python (no requiere pip install).
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

# --------------------------------------------------------------------------
# Consola (Windows CMD / Windows Terminal): colores ANSI y UTF-8
# --------------------------------------------------------------------------
os.system("")  # activa secuencias ANSI en Windows 10/11
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

C = {
    "reset": "\033[0m", "gris": "\033[90m", "rojo": "\033[91m",
    "verde": "\033[92m", "amarillo": "\033[93m", "azul": "\033[94m",
    "magenta": "\033[95m", "cian": "\033[96m", "negrita": "\033[1m",
    "fondo_rojo": "\033[41m\033[97m", "fondo_amarillo": "\033[43m\033[30m",
    "fondo_azul": "\033[44m\033[97m",
}


def p(texto, color="reset"):
    print(f"{C[color]}{texto}{C['reset']}", flush=True)


# ==========================================================================
# 1. ESCENARIOS: lo unico que cambia entre un problema y otro
# ==========================================================================
# Cada escenario define: nodos y vecinos, campos que mide cada sensor,
# los ciclos de datos simulados, los criterios (prompt) y, para el modo
# de respaldo, que se considera "riesgo", "critico" y "confirmacion".

PROMPT_BASE = """Eres Centinela, un agente de alerta temprana que corre localmente, sin internet. {contexto}

En cada ciclo:
1. Usa leer_sensores para ver el estado de la malla.
2. Si algo es anomalo, usa consultar_historial o pedir_verificacion antes de decidir.
3. Decide y, solo si el nivel de alerta debe CAMBIAR, usa emitir_alerta.

Criterios:
{criterios}
- Un valor critico en UN solo nodo con vecinos normales puede ser falla del sensor o una fuente puntual. NO emitas alerta roja; dilo en tu respuesta y vuelve a revisar en el proximo ciclo.
- No repitas una alerta del mismo nivel que ya esta activa.

Al terminar, responde en espanol con UNA o DOS frases: que viste y que decidiste."""

ESCENARIOS = {
    "incendio": {
        "titulo": "alerta temprana de incendios - predio forestal, Nuble",
        "nodos": {
            1: {"nombre": "N1 Ladera norte", "vecinos": [2]},
            2: {"nombre": "N2 Quebrada", "vecinos": [1, 3]},
            3: {"nombre": "N3 Acopio de astillas", "vecinos": [2]},
        },
        "campos": [("temperatura_c", "C"), ("humedad_pct", "%"), ("viento_kmh", "km/h"),
                   ("humo_ppm", "ppm humo"), ("camara", "cam")],
        "ciclos": [  # temperatura, humedad, viento, humo, camara (cada ciclo = 10 min)
            {1: (24, 48, 8, 5, "nada"), 2: (23, 52, 6, 4, "nada"), 3: (25, 46, 9, 6, "nada")},
            {1: (29, 35, 18, 6, "nada"), 2: (28, 38, 15, 5, "nada"), 3: (30, 33, 19, 7, "nada")},
            {1: (33, 25, 32, 7, "nada"), 2: (32, 27, 31, 6, "nada"), 3: (34, 24, 33, 8, "nada")},
            {1: (33, 24, 33, 8, "nada"), 2: (33, 26, 32, 25, "persona"), 3: (34, 23, 34, 9, "nada")},
            {1: (34, 24, 34, 12, "nada"), 2: (38, 21, 33, 220, "nada"), 3: (35, 22, 35, 60, "nada")},
            {1: (35, 23, 35, 40, "nada"), 2: (46, 15, 36, 650, "humo visible"), 3: (39, 18, 36, 310, "humo visible")},
        ],
        "punta": {"humo_ppm": 450},
        "contexto": "Vigilas un predio forestal en Nuble, Chile, con una malla de 3 nodos (temperatura, humedad, viento, humo y camara).",
        "criterios": """- Regla 30-30-30 de CONAF: temperatura > 30 C, humedad < 30 % y viento > 30 km/h al mismo tiempo = riesgo alto -> alerta 'preventiva'.
- Humo > 150 ppm confirmado por un nodo vecino (vecino con humo > 30 ppm), o humo visible en camara -> alerta 'roja'.
- Una persona detectada en condiciones de riesgo alto merece mencionarse en el motivo, pero sin humo no es por si sola alerta roja.""",
        "riesgo": lambda l: l["temperatura_c"] > 30 and l["humedad_pct"] < 30 and l["viento_kmh"] > 30,
        "critico": lambda l: l["humo_ppm"] > 150 or l["camara"] == "humo visible",
        "confirma": lambda l: l["humo_ppm"] > 30 or l["camara"] == "humo visible",
        "motivo_riesgo": "Regla 30-30-30 cumplida",
        "motivo_critico": lambda l: f"Humo {l['humo_ppm']} ppm confirmado por nodos vecinos",
    },
    "aire": {
        "titulo": "calidad del aire - red urbana de sensores",
        "nodos": {
            1: {"nombre": "N1 Barrio centro", "vecinos": [2]},
            2: {"nombre": "N2 Zona industrial", "vecinos": [1, 3]},
            3: {"nombre": "N3 Escuela / parque", "vecinos": [2]},
        },
        "campos": [("pm25_ugm3", "PM2.5"), ("pm10_ugm3", "PM10"), ("viento_kmh", "km/h")],
        "ciclos": [  # PM2.5, PM10 (ug/m3), viento km/h (cada ciclo = 10 min)
            {1: (8, 18, 12), 2: (11, 25, 12), 3: (6, 14, 12)},
            {1: (14, 28, 6), 2: (22, 41, 5), 3: (10, 20, 6)},
            {1: (31, 52, 3), 2: (42, 70, 2), 3: (24, 40, 3)},
            {1: (38, 60, 2), 2: (48, 81, 2), 3: (37, 58, 2)},
            {1: (52, 85, 1), 2: (88, 140, 1), 3: (61, 95, 1)},
            {1: (64, 101, 1), 2: (120, 190, 1), 3: (79, 122, 1)},
        ],
        "punta": {"pm25_ugm3": 150},
        "contexto": "Vigilas la calidad del aire de una ciudad con una malla de 3 nodos (PM2.5, PM10 y viento).",
        "criterios": """- Umbrales de referencia (indice AQI de la EPA de EE.UU. para PM2.5; ajustar a la norma local):
  PM2.5 > 35 ug/m3 en dos o mas nodos = danino para grupos sensibles -> alerta 'preventiva'.
  PM2.5 > 55 ug/m3 confirmado por un nodo vecino (vecino > 35) = danino para todos -> alerta 'roja'.
- Viento muy bajo (< 5 km/h) significa que los contaminantes se acumulan: mencionalo en el motivo.
- Si el nodo cercano a la escuela supera el umbral, destacalo en el motivo.""",
        "riesgo": lambda l: l["pm25_ugm3"] > 35,
        "critico": lambda l: l["pm25_ugm3"] > 55,
        "confirma": lambda l: l["pm25_ugm3"] > 35,
        "min_nodos_riesgo": 2,
        "motivo_riesgo": "PM2.5 sobre 35 ug/m3 (danino para grupos sensibles)",
        "motivo_critico": lambda l: f"PM2.5 {l['pm25_ugm3']} ug/m3 confirmado por nodos vecinos",
    },
}


# ==========================================================================
# 2. LA MALLA DE SENSORES (simulada; ver sensor_real.py para hardware)
# ==========================================================================
class Malla:
    def __init__(self, esc):
        self.esc = esc
        self.nodos = esc["nodos"]
        self.ciclo = -1
        self.historial = {n: [] for n in self.nodos}
        self.lecturas = {}
        self.alertas = []
        self.inyecciones = {}

    def hora(self):
        minutos = 14 * 60 + max(self.ciclo, 0) * 10
        return f"{minutos // 60:02d}:{minutos % 60:02d}"

    def avanzar(self):
        self.ciclo = min(self.ciclo + 1, len(self.esc["ciclos"]) - 1)
        for n, valores in self.esc["ciclos"][self.ciclo].items():
            lectura = {"nodo": self.nodos[n]["nombre"], "hora": self.hora()}
            lectura.update({campo: v for (campo, _), v in zip(self.esc["campos"], valores)})
            lectura.update(self.inyecciones.get(n, {}))
            self.lecturas[n] = lectura
            self.historial[n].append(lectura)
        self.inyecciones = {}

    def inyectar(self, nodo):
        """Valor anomalo en un nodo, ahora y en el proximo ciclo."""
        if nodo not in self.nodos:
            return False
        self.lecturas[nodo].update(self.esc["punta"])
        self.historial[nodo][-1] = dict(self.lecturas[nodo])
        self.inyecciones[nodo] = dict(self.esc["punta"])
        return True


# ==========================================================================
# 3. HERRAMIENTAS: funciones normales de Python que el agente puede usar
# ==========================================================================
NIVELES = ["normal", "preventiva", "roja"]


def tool_leer_sensores(malla, nodo=None):
    if nodo in (None, "", 0, "todos"):
        return list(malla.lecturas.values())
    return malla.lecturas.get(int(nodo), {"error": f"nodo {nodo} no existe"})


def tool_consultar_historial(malla, nodo, ultimos=3):
    return malla.historial.get(int(nodo), [])[-int(ultimos):]


def tool_pedir_verificacion(malla, nodo):
    """Red cooperativa: los nodos vecinos reportan lo que ven."""
    nodo = int(nodo)
    vecinos = malla.nodos.get(nodo, {}).get("vecinos", [])
    return {"nodo_consultado": malla.nodos[nodo]["nombre"],
            "reportes_vecinos": [malla.lecturas[v] for v in vecinos]}


def tool_emitir_alerta(malla, nivel, nodo, motivo):
    nivel = str(nivel).lower().strip()
    if nivel not in NIVELES:
        return {"error": f"nivel invalido, usa uno de {NIVELES}"}
    nombre = malla.nodos.get(int(nodo), {}).get("nombre", f"nodo {nodo}")
    previa = malla.alertas[-1]["nivel"] if malla.alertas else "normal"
    if nivel == previa:
        return {"resultado": f"ya hay una alerta '{nivel}' activa; no se repite"}
    registro = {"hora": malla.hora(), "nivel": nivel, "nodo": nombre, "motivo": motivo}
    malla.alertas.append(registro)
    with open("alertas.log", "a", encoding="utf-8") as f:
        f.write(json.dumps(registro, ensure_ascii=False) + "\n")
    mostrar_alerta(registro)
    return {"resultado": "alerta emitida y registrada en alertas.log", **registro}


TOOLS_IMPL = {
    "leer_sensores": tool_leer_sensores,
    "consultar_historial": tool_consultar_historial,
    "pedir_verificacion": tool_pedir_verificacion,
    "emitir_alerta": tool_emitir_alerta,
}

# La descripcion en JSON es lo que el modelo "ve" para decidir que herramienta usar.
TOOLS_SCHEMA = [
    {"type": "function", "function": {
        "name": "leer_sensores",
        "description": "Lee las lecturas actuales de la malla. Sin 'nodo' devuelve todos los nodos.",
        "parameters": {"type": "object", "properties": {
            "nodo": {"type": "integer", "description": "1, 2 o 3. Omitir para todos."}}}}},
    {"type": "function", "function": {
        "name": "consultar_historial",
        "description": "Devuelve las ultimas lecturas de un nodo para ver tendencias.",
        "parameters": {"type": "object", "properties": {
            "nodo": {"type": "integer"}, "ultimos": {"type": "integer"}},
            "required": ["nodo"]}}},
    {"type": "function", "function": {
        "name": "pedir_verificacion",
        "description": "Pide a los nodos vecinos de un nodo que reporten lo que ven, para confirmar o descartar una anomalia.",
        "parameters": {"type": "object", "properties": {
            "nodo": {"type": "integer"}}, "required": ["nodo"]}}},
    {"type": "function", "function": {
        "name": "emitir_alerta",
        "description": "Emite una alerta. Niveles: 'normal' (volver a normalidad), 'preventiva' (condiciones de riesgo), 'roja' (situacion critica confirmada).",
        "parameters": {"type": "object", "properties": {
            "nivel": {"type": "string", "enum": NIVELES},
            "nodo": {"type": "integer"},
            "motivo": {"type": "string", "description": "Explicacion breve en espanol"}},
            "required": ["nivel", "nodo", "motivo"]}}},
]


# ==========================================================================
# 4. EL CEREBRO: cliente de Ollama (API local en localhost:11434)
# ==========================================================================
class Ollama:
    def __init__(self, modelo, url="http://localhost:11434"):
        self.modelo = modelo
        self.url = url

    def chat(self, mensajes):
        cuerpo = json.dumps({
            "model": self.modelo, "messages": mensajes, "tools": TOOLS_SCHEMA,
            "stream": False, "options": {"temperature": 0},
        }).encode("utf-8")
        req = urllib.request.Request(f"{self.url}/api/chat", data=cuerpo,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                return json.loads(r.read().decode("utf-8"))["message"]
        except urllib.error.HTTPError as e:
            detalle = e.read().decode("utf-8", errors="ignore").strip()
            raise RuntimeError(f"Ollama respondio error {e.code}: {detalle}") from None
        except (urllib.error.URLError, TimeoutError) as e:
            raise RuntimeError(f"No se pudo hablar con Ollama: {e}") from None

    def verificar(self):
        try:
            with urllib.request.urlopen(f"{self.url}/api/tags", timeout=5) as r:
                modelos = [m["name"] for m in json.loads(r.read())["models"]]
        except urllib.error.URLError:
            return "Ollama no responde en localhost:11434. Abre Ollama y reintenta."
        if not any(m == self.modelo or m.startswith(self.modelo + ":") for m in modelos):
            return f"Falta el modelo. Ejecuta: ollama pull {self.modelo}"
        return None


# ==========================================================================
# 5. EL CICLO DEL AGENTE: percibir -> razonar -> actuar -> repetir
# ==========================================================================
def ejecutar_tool(malla, nombre, args):
    args = args or {}
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except json.JSONDecodeError:
            args = {}
    args_txt = ", ".join(f"{k}={v!r}" for k, v in args.items())
    p(f"  [herramienta] {nombre}({args_txt})", "cian")
    fn = TOOLS_IMPL.get(nombre)
    if not fn:
        return {"error": f"herramienta desconocida: {nombre}"}
    try:
        resultado = fn(malla, **args)
    except Exception as e:  # el modelo puede inventar argumentos
        resultado = {"error": str(e)}
    if nombre != "emitir_alerta":
        mostrar_resultado(malla, resultado)
    return resultado


def ciclo_llm(malla, llm, memoria):
    """Un ciclo de razonamiento del agente con tool calling."""
    estado = malla.alertas[-1]["nivel"] if malla.alertas else "normal"
    memoria.append({"role": "user", "content":
                    f"Ciclo de las {malla.hora()}. Alerta activa: '{estado}'. Revisa la malla."})
    for _ in range(8):  # tope de pasos por ciclo
        t0 = time.time()
        msg = llm.chat(memoria)                       # el modelo razona...
        p(f"  ({time.time() - t0:.1f} s en GPU local)", "gris")
        memoria.append(msg)
        llamadas = msg.get("tool_calls") or []
        if not llamadas:                              # ...y responde, o
            texto = (msg.get("content") or "").strip()
            if texto:
                p(f"\n  [Centinela] {texto}", "verde")
            return
        for ll in llamadas:                           # ...pide usar herramientas
            f = ll["function"]
            res = ejecutar_tool(malla, f["name"], f.get("arguments"))
            memoria.append({"role": "tool", "tool_name": f["name"],
                            "content": json.dumps(res, ensure_ascii=False)})
    p("  [Centinela] (tope de pasos alcanzado en este ciclo)", "gris")


def ciclo_reglas(malla):
    """Respaldo sin LLM: mismas herramientas, decision por reglas fijas."""
    esc = malla.esc
    ejecutar_tool(malla, "leer_sensores", {})
    estado = malla.alertas[-1]["nivel"] if malla.alertas else "normal"
    criticos = [n for n, l in malla.lecturas.items() if esc["critico"](l)]
    if criticos:
        n = criticos[0]
        ver = ejecutar_tool(malla, "pedir_verificacion", {"nodo": n})
        confirmado = any(esc["confirma"](v) for v in ver["reportes_vecinos"])
        if confirmado:
            if estado != "roja":
                ejecutar_tool(malla, "emitir_alerta", {"nivel": "roja", "nodo": n,
                              "motivo": esc["motivo_critico"](malla.lecturas[n])})
            else:
                p("\n  [Centinela/reglas] Alerta roja sigue activa.", "verde")
            return
        p(f"\n  [Centinela/reglas] Valor critico en {malla.lecturas[n]['nodo']} sin confirmacion "
          "de vecinos: posible falla de sensor. Reviso en el proximo ciclo.", "verde")
        return
    riesgo = [n for n, l in malla.lecturas.items() if esc["riesgo"](l)]
    if len(riesgo) >= esc.get("min_nodos_riesgo", 1) and estado == "normal":
        ejecutar_tool(malla, "emitir_alerta", {"nivel": "preventiva", "nodo": riesgo[0],
                      "motivo": f"{esc['motivo_riesgo']} en {len(riesgo)} nodos"})
    else:
        p("\n  [Centinela/reglas] Sin cambios en el nivel de alerta.", "verde")


# ==========================================================================
# Presentacion en consola
# ==========================================================================
def mostrar_resultado(malla, res):
    if isinstance(res, list):
        filas = res
    elif isinstance(res, dict):
        filas = res.get("reportes_vecinos", [res])
    else:
        filas = []
    esc = malla.esc
    for l in filas:
        if not (isinstance(l, dict) and "nodo" in l and "hora" in l):
            continue
        if any(c not in l for c, _ in esc["campos"]):
            p(f"      {l['nodo']:<22} {l.get('estado', 'datos incompletos')}", "magenta")
            continue
        color = "rojo" if esc["critico"](l) else "amarillo" if esc["riesgo"](l) else "gris"
        valores = "  ".join(f"{l[c]:>4} {u}" if not isinstance(l[c], str) else f"{u}: {l[c]}"
                            for c, u in esc["campos"])
        p(f"      {l['nodo']:<22} {valores}", color)


def mostrar_alerta(a):
    estilo = {"roja": "fondo_rojo", "preventiva": "fondo_amarillo"}.get(a["nivel"], "fondo_azul")
    p("")
    p(f"  {' ALERTA ' + a['nivel'].upper() + ' ':*^60}", estilo)
    p(f"  {a['hora']} | {a['nodo']}", "negrita")
    p(f"  {a['motivo']}", "negrita")
    p("")


def cabecera(esc, modo):
    p("=" * 64, "azul")
    p("  CENTINELA - agente de IA local", "negrita")
    p(f"  Escenario: {esc['titulo']}", "azul")
    p(f"  Cerebro: {modo}", "azul")
    p("  Todo corre en este computador. Puedes desconectar el WiFi.", "azul")
    p("=" * 64, "azul")


# ==========================================================================
# Main
# ==========================================================================
def main():
    ap = argparse.ArgumentParser(description="Demo agente IA local - Centinela")
    ap.add_argument("--escenario", default="incendio", choices=list(ESCENARIOS))
    ap.add_argument("--modelo", default="qwen2.5:7b")
    ap.add_argument("--sin-llm", action="store_true", help="respaldo por reglas")
    ap.add_argument("--auto", type=float, default=0, help="segundos entre ciclos")
    args = ap.parse_args()
    esc = ESCENARIOS[args.escenario]

    if os.path.exists("alertas.log"):
        os.remove("alertas.log")

    llm = None
    if not args.sin_llm:
        llm = Ollama(args.modelo)
        error = llm.verificar()
        if error:
            p(error, "rojo")
            p("Tip: usa --sin-llm para correr el respaldo por reglas.", "amarillo")
            sys.exit(1)
        p(f"Cargando {args.modelo} en la GPU...", "gris")
        try:
            llm.chat([{"role": "user", "content": "Responde solo: listo"}])  # precalienta
        except RuntimeError as e:
            p(str(e), "rojo")
            p("Prueba: cierra Ollama desde la bandeja, abrelo de nuevo y reintenta.", "amarillo")
            p("Respaldo inmediato: demo --sin-llm", "amarillo")
            sys.exit(1)

    cabecera(esc, f"{args.modelo} via Ollama (localhost)" if llm else "reglas fijas (respaldo)")
    malla = Malla(esc)
    system = PROMPT_BASE.format(contexto=esc["contexto"], criterios=esc["criterios"])
    memoria = [{"role": "system", "content": system}]
    ultimo = len(esc["ciclos"]) - 1

    while True:
        if args.auto:
            time.sleep(args.auto)
            orden = ""
        else:
            orden = input(f"\n{C['gris']}[Enter = siguiente ciclo | punta N | q]{C['reset']} ").strip().lower()

        if orden == "q":
            break
        if orden.startswith("punta"):
            n = orden.partition(" ")[2]
            if malla.ciclo < 0 or not n.isdigit() or not malla.inyectar(int(n)):
                p("  Uso: punta 2  (despues del primer ciclo)", "gris")
                continue
            p(f"  >> Valor anomalo inyectado en {malla.nodos[int(n)]['nombre']}", "magenta")
        else:
            if malla.ciclo == ultimo:
                p("  Fin del escenario.", "gris")
                if args.auto:
                    break
                continue
            malla.avanzar()

        p(f"\n--- {malla.hora()} | ciclo {malla.ciclo + 1}/{ultimo + 1} ---", "negrita")
        if llm:
            try:
                ciclo_llm(malla, llm, memoria)
            except RuntimeError as e:  # en plena demo: no se cae, usa reglas este ciclo
                p(f"  {e}", "rojo")
                p("  Modelo no disponible: este ciclo lo resuelven las reglas de respaldo.", "amarillo")
                ciclo_reglas(malla)
                continue
            if len(memoria) > 40:  # mantiene el contexto acotado
                corte = next(i for i in range(len(memoria) - 24, len(memoria))
                             if memoria[i]["role"] == "user")
                memoria = memoria[:1] + memoria[corte:]
        else:
            ciclo_reglas(malla)

    p(f"\nAlertas emitidas: {len(malla.alertas)} (ver alertas.log)", "azul")


if __name__ == "__main__":
    main()
