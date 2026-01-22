from pydantic import BaseModel
from typing import Optional, Literal, Union
import json
import ollama
#per testare se qwen è operativo eseguire su cmd: ollama run qwen2.5:7b


class Command(BaseModel): #serve a creare un modello base per le istanze di 'Command'
    action: Literal["get_status", "set_actuator", "set_sensor"]
    target: Optional[str] = None  # temperature, humidity, motor
    value: Optional[Union[float, str]] = None
    delta: Optional[float] = None
    device: Optional[str] = None

class ThingShadow:
    def __init__(self, name: str, reported: dict):
        self.name = name
        self.reported = reported
        self.desired = {}

    def update_reported(self, key, value):  # restituisce lo stato del dispositivo
        self.reported[key] = value

    def update_desired(self, key, value):  # l'utente chiede l'aggiornamento dello stato
        self.desired[key] = value

    def apply_desired(self):  # il dispositivo applica i comandi ricevuti
        for k, v in self.desired.items():
            self.reported[k] = v
        self.desired = {}

SYSTEM_PROMPT = """Sei un interprete di comandi per un sistema IoT simulato.

Restituisci SOLO JSON valido che rispetti ESATTAMENTE questo schema:

{
  "action": "get_status" | "set_actuator" | "set_sensor",
  "target": string | null,
  "value": number | string | null,
  "delta": number | null
}

Device possono essere solo:
- salotto
- bagno
- camera
- cucina

Se l'utente dice "stato del dispositivo in X":
- action = get_status
- device = X
- target = null

Se l'utente menziona un dispositivo (es. "in cucina"),
imposta il campo "device".

Se NON menziona alcun dispositivo,
lascia "device" = null.

Regole:
- Non inventare MAI nuovi target
- Target validi possono essere solo: temperature, humidity, light, motor
- "riscaldamento", "caldaia", "heater" → motor

Interpretazione:
- "porta X a Y" → value = Y
- "alza X di Y" → delta = +Y
- "abbassa X di Y" → delta = -Y
- ON/OFF → value = "ON" | "OFF" """


def interpreta_prompt(user_input: str):
    response = ollama.chat(
        model="qwen2.5:7b",
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_input}
        ],
        #format="json"
    )
    content = response["message"]["content"]
    data = json.loads(content)  # trasformo il json in diz
    return Command(**data)

def esegui_command(cmd: Command, devices: dict, current_device: str):

    #aggiorna dispositivo se specificato
    if cmd.device and cmd.device in devices:
        current_device = cmd.device

    #usa il current_device
    shadow = devices[current_device]

    #riporta lo stato di un target specifico altrimenti ritorna lo stato complessivo
    if cmd.action == "get_status":
        # Caso: stato COMPLETO del dispositivo (es. "stato del dispositivo in cucina")
        if cmd.target is None:
            return {current_device: shadow.reported}, current_device

        # Caso: stato di un target specifico (es. "dimmi la temperatura")
        return {current_device: {cmd.target: shadow.reported.get(cmd.target)}}, current_device

    #aggiorna lo stato secondo specifiche per attuatori stringa (es. 'motor')
    if cmd.action == "set_actuator":
        if cmd.target not in shadow.reported:
            return {
                "error": f"L'attuatore '{cmd.target}' non è disponibile nel dispositivo '{current_device}'"
            }, current_device
        shadow.update_desired(cmd.target, cmd.value)
        shadow.apply_desired()
        return {current_device: shadow.reported}, current_device

    #aggiorna lo stato secondo specifiche per sensori numerici ('temperature','humidity')
    if cmd.action == "set_sensor":
        if cmd.target not in shadow.reported:
            return {
                "error": f"L'attuatore '{cmd.target}' non è disponibile nel dispositivo '{current_device}'"
            }, current_device
        #per comandi 'delta' (es. 'alza/abbassa di 3')
        if cmd.delta is not None:
            shadow.update_reported(
                cmd.target,
                shadow.reported[cmd.target] + cmd.delta
            )
        #per valori assoluti (es. 'alza/abbassa a 25')
        elif cmd.value is not None:
            shadow.update_reported(cmd.target, cmd.value)

        return {current_device: shadow.reported}, current_device


#regole automatiche
def rule_overheat(shadow: ThingShadow):
    # Se troppo caldo → spegni riscaldamento
    if "temperature" in shadow.reported:
        if shadow.reported["temperature"] > 28:
            shadow.update_desired("motor", "OFF")

def rule_auto_ventilation(shadow: ThingShadow):
    # Se fresco → accendi riscaldamento
    if "temperature" in shadow.reported:
        if shadow.reported["temperature"] < 20 and shadow.reported["motor"] == "OFF":
            shadow.update_desired("motor", "ON")

rules = [
    rule_overheat,
    rule_auto_ventilation
]

def apply_rules(devices: dict):
    for shadow in devices.values():
        for rule in rules:
            rule(shadow)
        shadow.apply_desired()
#**fine regole automatiche

#elenco dispositivi
def init_devices():

    devices = {
        "salotto": ThingShadow(
            name="salotto",
            reported={
                "temperature": 22.0,
                "humidity": 40,
                "motor": "OFF"
            }
        ),
        "camera": ThingShadow(
            name="camera",
            reported={
                "temperature": 20.0,
                "light": "OFF"
            }
        ),
        "bagno": ThingShadow(
            name="bagno",
            reported={
                "humidity": 55
            }
        ),
        "cucina": ThingShadow(
            name="cucina",
            reported={
                "temperature": 25.0,
                "humidity": 35
            }
        )
    }
    current_device = "salotto"
    return devices, current_device

if __name__ == '__main__':

    devices, current_device = init_devices()
    print("Simulatore IoT avviato.")

    while True:
        #applico regole automatiche
        apply_rules(devices)


        #interagisco con il modello
        user_input = input(">>> ")
        try:
            cmd = interpreta_prompt(user_input)
            result, current_device = esegui_command(cmd, devices, current_device)
            print("Risultato:", result)
        except Exception as e:
            print("Errore comando:", e)