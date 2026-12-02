"""
sensor_real.py - Como conectar el agente Centinela a sensores reales.

La unica pieza que cambia es DE DONDE vienen las lecturas. El agente, las
herramientas y el prompt quedan iguales.

Idea: cada nodo (ESP32, Arduino, Raspberry Pi) envia una linea JSON por
puerto serial (USB), por ejemplo:

    {"nodo": 2, "pm25_ugm3": 42, "pm10_ugm3": 70, "viento_kmh": 3}

Uso:
    pip install pyserial
    python sensor_real.py --puerto COM3 --escenario aire
    python sensor_real.py --puerto lecturas.txt --escenario aire   # probar sin hardware

En una red real con varios nodos se usa normalmente MQTT (broker Mosquitto
local) o LoRa con un gateway; el patron es el mismo: llega un JSON, se guarda
en malla.lecturas, y el agente lo lee con su herramienta leer_sensores.

---------------------------------------------------------------------------
Sketch de ejemplo para ESP32 (Arduino IDE) - sensor de material particulado
---------------------------------------------------------------------------
    void setup() { Serial.begin(115200); }

    void loop() {
      float pm25 = leerPM25();   // segun tu sensor (PMS5003, SDS011, etc.)
      float pm10 = leerPM10();
      Serial.printf("{\"nodo\": 2, \"pm25_ugm3\": %.0f, \"pm10_ugm3\": %.0f, \"viento_kmh\": 0}\n",
                    pm25, pm10);
      delay(10000);              // una lectura cada 10 s
    }
---------------------------------------------------------------------------
"""

import argparse
import json
import sys
import time

import centinela_demo as cd


class MallaReal(cd.Malla):
    """Igual que la Malla simulada, pero las lecturas llegan desde una fuente real."""

    def __init__(self, esc, fuente):
        super().__init__(esc)
        self.fuente = fuente
        # Un nodo que no ha reportado NO debe parecer "todo normal" (0 = aire limpio)
        for n, info in self.nodos.items():
            self.lecturas[n] = {"nodo": info["nombre"], "hora": "--:--",
                                "estado": "SIN DATOS: el nodo no ha reportado"}

    def avanzar(self):
        self.ciclo += 1
        hora = time.strftime("%H:%M:%S")
        recibidas = 0
        for linea in self.fuente.leer_lote():
            try:
                dato = json.loads(linea)
                n = int(dato.pop("nodo"))
            except (ValueError, KeyError):
                continue  # linea corrupta: se ignora (pasa seguido con sensores reales)
            if n not in self.nodos:
                continue
            lectura = {"nodo": self.nodos[n]["nombre"], "hora": hora, **dato}
            self.lecturas[n] = lectura
            self.historial[n].append(lectura)
            recibidas += 1
        cd.p(f"  ({recibidas} lecturas recibidas)", "gris")

    def hora(self):
        return time.strftime("%H:%M")


class FuenteSerial:
    def __init__(self, puerto, baudios=115200):
        import serial  # pip install pyserial
        self.s = serial.Serial(puerto, baudios, timeout=1)

    def leer_lote(self, segundos=5):
        """Junta todo lo que llegue durante unos segundos."""
        fin, lineas = time.time() + segundos, []
        while time.time() < fin:
            linea = self.s.readline().decode("utf-8", errors="ignore").strip()
            if linea:
                lineas.append(linea)
        return lineas


class FuenteArchivo:
    """Para probar sin hardware: cada 'ciclo' lee 3 lineas de un archivo de texto."""

    def __init__(self, ruta):
        with open(ruta, encoding="utf-8") as f:
            self.lineas = [l.strip() for l in f if l.strip()]

    def leer_lote(self):
        lote, self.lineas = self.lineas[:3], self.lineas[3:]
        return lote


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--puerto", required=True, help="COM3, /dev/ttyUSB0 o un archivo .txt")
    ap.add_argument("--escenario", default="aire", choices=list(cd.ESCENARIOS))
    ap.add_argument("--modelo", default="qwen2.5:7b")
    ap.add_argument("--ciclos", type=int, default=5)
    args = ap.parse_args()

    esc = cd.ESCENARIOS[args.escenario]
    fuente = FuenteArchivo(args.puerto) if args.puerto.endswith(".txt") else FuenteSerial(args.puerto)
    malla = MallaReal(esc, fuente)

    llm = cd.Ollama(args.modelo)
    error = llm.verificar()
    if error:
        cd.p(error, "rojo")
        sys.exit(1)

    cd.cabecera(esc, f"{args.modelo} via Ollama (localhost) - SENSORES REALES")
    system = cd.PROMPT_BASE.format(contexto=esc["contexto"], criterios=esc["criterios"])
    memoria = [{"role": "system", "content": system}]

    for _ in range(args.ciclos):
        malla.avanzar()
        cd.p(f"\n--- {malla.hora()} ---", "negrita")
        cd.ciclo_llm(malla, llm, memoria)


if __name__ == "__main__":
    main()
