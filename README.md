<p align="center"><img src="custom_components/lademonitor/brand/icon.png" alt="Lademonitor" width="112"></p>

# Lademonitor – Home Assistant Integration

**Sprache:** Deutsch | [English](README.en.md)

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL%20v3-blue.svg)](LICENSE)

Home-Assistant-Integration für [Lademonitor-Server](https://github.com/iDomi94/Lademonitor-Server)
(selbstgehostete Ladevorgang-Tracking-App für ein E-Auto), direkt über den
**Home Assistant Marketplace** (HACS) installierbar. Holt Statistiken
(Kosten, Verbrauch, gefahrene km, AC/DC-Anteil) als Sensoren in Home
Assistant und stellt Services bereit, um automatisch erkannte Ladevorgänge
an den Server zu übertragen.

Login/Token-Handling läuft komplett über die Integration (Einrichtungsdialog
fragt Server-URL + Zugangsdaten einmalig ab, Token wird intern verwaltet und
bei Bedarf automatisch erneuert) – für Automationen ist kein eigenes
Auth-Handling nötig.

## Installation

<!-- ha-marketplace:exclude-start -->
[![Lademonitor im Marketplace bzw. in HACS öffnen](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=iDomi94&repository=Lademonitor-HA&category=integration)

Lademonitor steht im Katalog des **Home Assistant Marketplace** – ein eigenes
Repository muss nicht mehr hinzugefügt werden. Über den Knopf oben oder von
Hand:

1. **Einstellungen → Marketplace** öffnen (vor Home Assistant 2026.11: HACS)
2. Nach „Lademonitor" suchen und installieren
3. Home Assistant neu starten
<!-- ha-marketplace:exclude-end -->

[![Lademonitor einrichten](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=lademonitor)

1. **Einstellungen → Geräte & Dienste → Integration hinzufügen → Lademonitor**
   (oder der Knopf oben)
2. Server-URL, Benutzername und Passwort deines Lademonitor-Accounts eingeben
   (der Account, dem das Fahrzeug gehört – siehe Hinweis zur
   Pro-Nutzer-Datentrennung in `Lademonitor-Server/CLAUDE.md`)

Voraussetzung ist ein laufender
[Lademonitor-Server](https://github.com/iDomi94/Lademonitor-Server) (selbst
gehostet oder lademonitor.cloud).

### Entfernen

1. **Einstellungen → Geräte & Dienste → Lademonitor → ⋮ → Löschen**
2. Danach im Marketplace (bzw. HACS) „Lademonitor" deinstallieren und Home
   Assistant neu starten.

Die Daten auf dem Lademonitor-Server bleiben dabei unangetastet. Eigene
Automationen, die `lademonitor.*`-Aktionen aufrufen, vorher anpassen.

## Sensoren

Pro Fahrzeug (aus `GET /api/vehicles`) ein Device mit: Gesamtkosten,
Gesamt-kWh, Ø Preis/kWh, Ø Verbrauch kWh/100km, Kosten/100km, gefahrene km
gesamt, AC-/DC-Anteil, Anzahl Ladevorgänge.

**Wie die Daten aktualisiert werden:** die Integration fragt den Server in
festen Abständen ab (Standard alle 15 Minuten, einstellbar unter
*Einstellungen → Geräte & Dienste → Lademonitor → Konfigurieren*, Feld
„Abfrageintervall“, 1-1440 Minuten). Dabei holt sie die Fahrzeugliste und je
Fahrzeug die Statistik. Ein im Server neu angelegtes Fahrzeug erscheint
deshalb beim nächsten Abruf als neues Gerät, ein gelöschtes verschwindet
samt Gerät. Ist der Server nicht erreichbar, werden die Sensoren
„nicht verfügbar“, bis er wieder antwortet. Das Übertragen von Ladevorgängen
(siehe unten) ist davon unabhängig und geschieht sofort beim Aufruf.

**Unterstützte Fahrzeuge:** alle, die im Lademonitor-Server angelegt sind.
Die Integration spricht nur mit dem Server, nicht mit dem Auto. Die Daten
für das Übertragen der Ladevorgänge kommen aus einer Fahrzeug-Integration
in Home Assistant (z.B. MySkoda, Škoda Public API, VW, BMW, Renault) oder
der Wallbox.

Einige Sensoren tragen zusätzlich die Monats-/Anbieter-Aufschlüsselung aus
`GET /api/stats/summary` als Attribut, statt eigener Sensoren dafür:

| Sensor | Attribut(e) |
| --- | --- |
| Gesamtkosten | `monthly` (Monat + Kosten), `by_provider` (Anbieter + Kosten) |
| Gesamt geladene Energie | `monthly` (Monat + kWh), `by_provider` (Anbieter + kWh) |
| Ø Verbrauch | `monthly` (Monat + Ø Verbrauch) |
| Ladevorgänge | `monthly` (Monat + Anzahl Ladevorgänge) |
| AC-Anteil / DC-Anteil | `ac_kwh` / `dc_kwh` (absoluter Wert statt nur Prozent) |

Nutzbar z.B. mit `custom:apexcharts-card` (HACS) für Anbieter-Kuchen- oder
Monats-Balkendiagramme wie in App/Web-UI – mit nativen Lovelace-Karten
lassen sich Listen-Attribute nicht direkt als Chart darstellen.

## Ladevorgänge automatisch übertragen

Für eine Automation, die Ladebeginn und Ladeende an zwei unterschiedlichen
Zeitpunkten erkennt (z.B. über einen Lade-Status-Sensor), gibt es zwei
Services, die zusammenspielen – SoC-Start/Startzeit/Lade-Art müssen dafür
**nirgends selbst zwischengespeichert werden** (kein `input_text`/
`input_number` nötig), die Integration merkt sich das intern und persistent
(übersteht auch einen HA-Neustart mitten im Ladevorgang):

- **`lademonitor.begin_charging_session`** – beim Einstecken/Ladebeginn
  aufrufen, merkt `soc_start`/`charging_type`/`outside_temp_c` intern
  (Startzeit wird automatisch auf „jetzt" gesetzt). Ab Version 0.9.0 meldet
  sie den Ladebeginn außerdem an den Server, der den Vorgang dann als
  „Lädt gerade" ganz oben im Dashboard und in der Ladevorgangsliste zeigt
  (Server 0.45.0 oder neuer; ein älterer Server ignoriert das einfach).
  Ab 0.10.0 nimmt sie optional `latitude`/`longitude` mit (der Blueprint
  füllt sie aus dem Device-Tracker): passt die Position zu einem Ladeort,
  schätzt der Server den Preis mit dessen Anbieter, sonst mit dem
  Durchschnittspreis (Server 0.55.0).
- **`lademonitor.update_charging_session`** – optional während der Ladung,
  z.B. bei jeder Änderung des Akkustands: schickt `soc_current` (und die
  bisher geladenen kWh aus dem Wallbox-Zähler) für die Anzeige „Lädt
  gerade". Der Blueprint macht das ab 0.9.0 von selbst.
- **`lademonitor.end_charging_session`** – bei Ladeende aufrufen, holt die
  gemerkten Werte wieder heraus, kombiniert sie mit den hier übergebenen
  Endwerten und **überträgt den kompletten Ladevorgang an den Server**
  (entspricht `POST /api/sessions/auto`).

### Außentemperatur (für die Verbrauchsauswertung)

Ab Lademonitor-Server 0.23.0 wertet das Dashboard aus, wie der Verbrauch mit
der Außentemperatur zusammenhängt – die Frage „was kostet mich der Winter"
lässt sich damit für das eigene Fahrzeug beantworten statt mit Faustformeln
aus dem Netz.

Dafür braucht der Server einen Wert je Ladevorgang: `outside_temp_c`, in Grad
Celsius, **beim Ladebeginn**. Der Zeitpunkt ist kein Detail, sondern der Kern
der Sache: der Verbrauch, den der Server einem Ladevorgang zurechnet, stammt
von der Fahrt **davor** – und die endet im Moment des Einsteckens. Eine beim
Ladeende gemessene Temperatur wäre nach Stunden an der Wallbox eine andere.

Deshalb merkt sich `begin_charging_session` den Wert intern, genau wie
SoC-Start und Lade-Art, und `end_charging_session` schickt ihn beim Ladeende
mit. Im Blueprint gibt es dafür den optionalen Eingang
**„Außentemperatur-Sensor"**; von Hand:

```yaml
action: lademonitor.begin_charging_session
data:
  vehicle_external_id: enyaq
  soc_start: "{{ states('sensor.skoda_enyaq_battery_percentage') }}"
  charging_type: "{{ states('sensor.skoda_enyaq_charge_type') }}"
  # float(default=None) fängt 'unknown'/'unavailable' ab - sonst lehnt der
  # Server den Wert ab (und nur ihn, der Ladevorgang kommt trotzdem an).
  outside_temp_c: "{{ states('sensor.skoda_enyaq_outside_temperature') | float(default=None) }}"
```

Welcher Sensor, ist offen: der Außentemperatur-Sensor des Fahrzeugs liegt am
nächsten, eine Wetter-Integration oder ein eigenes Thermometer am Stellplatz
tun es genauso. Bei einer `weather.`-Entität steht der Wert im Attribut:

```yaml
  outside_temp_c: "{{ state_attr('weather.zuhause', 'temperature') | float(default=None) }}"
```

Ohne Temperatur funktioniert alles wie bisher – die Auswertung bleibt dann
leer und nennt, wie viele Ladevorgänge ihr fehlen.

### Wallbox-Zähler (gemessene kWh)

Ohne Zähler schätzt der Server die kWh eines automatisch erfassten
Ladevorgangs aus SoC-Hub × Akkukapazität. Das reicht für Kosten und
Verbrauch, aber solche Vorgänge zählen bei **Akku-Index und Ladeverlusten**
nicht mit: eine Schätzung ergäbe dort immer genau 0 % Verlust.

Hat deine Wallbox in Home Assistant einen Energiezähler (go-e, Easee,
openWB, evcc, ein Shelly in der Zuleitung …), kann die Integration ihn ab
Version 0.6.0 auslesen: beim Einstecken merkt sie sich den Stand, beim
Ladeende schickt sie die Differenz als gemessene kWh mit. Im Blueprint gibt es
dafür den optionalen Eingang **„Energiezähler der Wallbox"**; von Hand:

```yaml
action: lademonitor.begin_charging_session
data:
  vehicle_external_id: enyaq
  soc_start: "{{ states('sensor.skoda_enyaq_battery_percentage') }}"
  energy_sensor: sensor.wallbox_energy_total
```

Gemeint ist der **Gesamtzähler**, der immer weiter hochzählt, nicht ein
Sensor „Energie dieser Ladung". Wh und MWh rechnet die Integration selbst um.
Ist die Differenz unplausibel (0, negativ nach einem Zählerreset oder über
200 kWh), lässt sie den Wert weg und der Server schätzt wie bisher. Die kWh
gelten als an der Ladesäule gemessen, auch wenn dein Heim-Anbieter im
Lademonitor auf „Fahrzeug" steht. Braucht Lademonitor-Server 0.31.0.

### Zu spät erkannter Ladebeginn (ab 0.11.0)

Die Fahrzeug-Integrationen lesen den Zustand aus der Hersteller-Cloud, meist
alle 5–30 Minuten. Das Einstecken fällt deshalb erst beim nächsten Abruf auf –
bei DC-Laden kann der Akkustand bis dahin schon um 20 Prozentpunkte gestiegen
sein. Bekommt `begin_charging_session` den Akkustand-Sensor als `soc_sensor`
(der Blueprint macht das von selbst), sucht die Integration im Verlauf von
Home Assistant den letzten Wert vor dem Erkennen und schickt ihn beim
Ladeende mit. Der Server rechnet Start-SoC und Startzeit damit zurück, wie
beim MyŠkoda-Abruf im Server: nur, wenn der Wert davor höchstens eine Stunde
alt ist, und nur so weit, wie in der Lücke physikalisch geladen werden
konnte (Lademonitor-Server 0.58.0; ein älterer Server ignoriert die Felder).

Mit Wallbox-Zähler geht es genauer: der erste Anstieg des Zählers vor dem
Erkennen ist der gemessene Ladebeginn, und die bis dahin geladenen kWh zählen
mit. Beides braucht den Recorder (Standard in Home Assistant).

### Ladekurve (ab 0.13.0)

Beim Ladeende liest die Integration den Verlauf von Ladeleistung und
Akkustand zwischen Ladebeginn und -ende aus dem Recorder und schickt ihn als
Ladekurve mit – einmal, gebündelt im Push, nicht während des Ladens. Der
Lademonitor zeigt daraus je Ladevorgang ein Diagramm und im Dashboard die
mittlere Leistung je 5 % Akkustand (Lademonitor-Server 0.60.0; ein älterer
Server ignoriert das Feld).

Im Blueprint dafür den Sensor **Ladeleistung** auswählen (W oder kW). Am
genauesten ist der Leistungssensor der Wallbox, bei DC die Ladeleistung des
Fahrzeugs – die kommt aus der Hersteller-Cloud und hat oft nur alle paar
Minuten einen neuen Wert. Ohne Leistungssensor besteht die Kurve nur aus dem
Akkustand. Mehr als 600 Punkte werden auf gleich lange Zeitfenster gemittelt
(rund 30 KB je Ladevorgang).

### PV-Anlage/Hausakku: Netzanteil und gemessene Kosten

Lädst du zu Hause mit PV-Anlage oder Hausakku, kommt nur ein Teil der
Ladung aus dem Netz – nur der kostet Geld, oft zu einem Tarif, der sich über
den Tag ändert. Ab Version 0.7.0 kann die Integration zwei selbst gebaute
Zähler genauso auswerten wie den Wallbox-Zähler (Stand bei Ladebeginn
merken, bei Ladeende abziehen): den **Netzbezug des Autos** in kWh und die
**Kosten** dieses Netzbezugs in Euro. Der Server rechnet dann mit den
gemessenen Kosten statt mit dem Preis des Anbieters und weist den
Netzanteil aus. Braucht Lademonitor-Server 0.41.0 oder neuer; ältere Server
ignorieren die Werte.

1. **Template-Sensor „Auto-Netzbezug Leistung"** (kW): das Auto bezieht
   höchstens so viel aus dem Netz, wie das Haus gerade insgesamt bezieht –
   also das Minimum aus Ladeleistung der Wallbox und Netzbezug. Eine
   Einspeisung (negativer Netzbezug) zählt als 0. Liefern deine Sensoren W
   statt kW, vorher durch 1000 teilen.

   ```yaml
   template:
     - sensor:
         - name: Auto-Netzbezug Leistung
           unique_id: auto_netzbezug_leistung
           unit_of_measurement: kW
           device_class: power
           state_class: measurement
           availability: >-
             {{ has_value('sensor.wallbox_leistung')
                and has_value('sensor.netzbezug_leistung') }}
           state: >-
             {% set wallbox = states('sensor.wallbox_leistung') | float(0) %}
             {% set netz = [states('sensor.netzbezug_leistung') | float(0), 0] | max %}
             {{ [wallbox, netz] | min }}
         - name: Auto-Netzbezug Kostenrate
           unique_id: auto_netzbezug_kostenrate
           unit_of_measurement: EUR/h
           state_class: measurement
           availability: "{{ has_value('sensor.strompreis') }}"
           state: >-
             {{ states('sensor.auto_netzbezug_leistung') | float(0)
                * states('sensor.strompreis') | float(0) }}
   ```

2. **Template-Sensor „Auto-Netzbezug Kostenrate"** (€/h, siehe oben):
   Netzbezugsleistung des Autos × aktueller Strompreis in €/kWh aus deiner
   Tarif-Entität (dynamischer Tarif, Tibber, ein Helfer mit HT/NT …).
3. Für beide einen **Integral-Helfer** (Einstellungen → Geräte & Dienste →
   Helfer → „Integral"-Sensor, Methode „Links", Zeiteinheit Stunden) anlegen.
   Daraus werden zwei stetig steigende Zähler: kWh aus dem Netz und Euro.
   Ein „Max. Teilintervall" von z.B. einer Minute hält sie auch dann aktuell,
   wenn sich die Leistung länger nicht ändert.
4. Im Blueprint die beiden Integral-Sensoren bei **„Netzbezug-Zähler des
   Autos"** und **„Kostenzähler des Autos"** auswählen. Von Hand heißen die
   Felder `grid_energy_sensor` und `cost_sensor` (bei
   `begin_charging_session`); feste Werte lassen sich bei
   `end_charging_session`/`push_charging_session` als `grid_energy_kwh` und
   `price_total` übergeben.

Der Kostenzähler muss in Euro zählen, nicht in Cent. Ist ein Zähler beim
Ladeende nicht verfügbar oder wurde er zurückgesetzt (negative Differenz),
fehlt nur dieser Wert – der Ladevorgang wird trotzdem übertragen.

### Blueprint (empfohlen)

[![Open your Home Assistant instance and show the blueprint import dialog with a specific blueprint pre-filled.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fraw.githubusercontent.com%2FiDomi94%2FLademonitor-HA%2Fmain%2Fblueprints%2Fautomation%2Flademonitor%2Fcharging_session.yaml)

Deckt `begin_charging_session`/`end_charging_session` ab, inklusive
optionaler Mobile-App-Benachrichtigung bei Ladeende („Ladevorgang zu
Lademonitor gesendet: Start … → Ende …, SoC …% → …%, AC/DC"). Einfach über
den Button importieren und im Formular den Lade-Status-Sensor, Akkustand-
Sensor sowie (optional) Lade-Art-/Kilometerstand-/Standort-Sensor und die
Notify-Entity für die Benachrichtigung auswählen – Ruhezustand/aktive
Zustände sind mit den Enyaq/MySkoda-Werten vorbelegt, aber für andere
Fahrzeuge anpassbar. Quelle:
[`blueprints/automation/lademonitor/charging_session.yaml`](blueprints/automation/lademonitor/charging_session.yaml).

Der Import-Button verlinkt einfach auf eine rohe YAML-Datei – dafür braucht
es kein Gist, eine Raw-GitHub-URL aus einem öffentlichen Repo (wie hier)
funktioniert genauso.

Die Benachrichtigung nutzt die bei `end_charging_session` neu eingeführte
Service-Response: Der Service liefert den kompletten übertragenen
Ladevorgang (inkl. der bei `begin_charging_session` gemerkten Startwerte)
zurück, abrufbar per `response_variable` – für eigene Automationen z.B. so:

```yaml
- action: lademonitor.end_charging_session
  data:
    vehicle_external_id: enyaq
    soc_end: "{{ states('sensor.skoda_enyaq_battery_percentage') | int }}"
  response_variable: lademonitor_session
- action: notify.send_message
  target:
    entity_id: notify.mein_handy
  data:
    message: >-
      Ladevorgang zu Lademonitor gesendet: Start
      {{ lademonitor_session.start_time }} → Ende {{ lademonitor_session.end_time }},
      SoC {{ lademonitor_session.soc_start }}% → {{ lademonitor_session.soc_end }}%,
      {{ lademonitor_session.charging_type }}
```

### Wenn die Übertragung scheitert

Die Integration meldet jeden gescheiterten Push selbst, ohne Einrichtung.
Seit 0.12.0 steht ein Fehler, bei dem du handeln musst, als **Reparaturhinweis**
unter *Einstellungen → System → Reparaturen*; ein Vorgang, der nur auf den
Server wartet, als **Benachrichtigung** (Glocke in der Seitenleiste). Darin
stehen der Fehler (z.B. „Server nicht erreichbar" oder die Begründung des
Servers wie „Fahrzeug nicht gefunden") und die Werte des Ladevorgangs zum
Nachtragen. Der nächste erfolgreiche Push desselben Fahrzeugs räumt beides
wieder weg. Gemeldet werden ein nicht erreichbarer oder
ablehnender Server, ungültige Werte im Aufruf und ein Ladeende ohne gemerkten
Ladebeginn.

Ab Version 0.8.0 wird ein Ladevorgang, der an einem **vorübergehenden** Fehler
scheitert (Server nicht erreichbar, Serverfehler wie eine ausgefallene
Datenbank, Anmeldung fehlgeschlagen), automatisch nachgereicht: die
Integration merkt sich den fertigen Ladevorgang – auch über einen Neustart von
Home Assistant hinweg – und sendet ihn alle 5 Minuten erneut, bis der Server
ihn annimmt. Endzeit und Endwerte bleiben die vom Ladeende, und das nächste
Einstecken überschreibt ihn nicht. Die Benachrichtigung sagt dann „wird
automatisch erneut gesendet“ und verschwindet nach der erfolgreichen
Übertragung von selbst. Doppelt ankommen kann er nicht, der Server legt jeden
Ladevorgang nur einmal an.

Lehnt der Server den Ladevorgang dagegen inhaltlich ab (z.B. unbekannte
Fahrzeug-ID), hilft ein neuer Versuch nicht. Dann bleibt der gemerkte
Ladevorgang stehen: nach der Korrektur überträgt ihn ein erneuter Aufruf von
`lademonitor.end_charging_session` (die Endzeit ist dann die des neuen
Aufrufs).

Der Blueprint schickt im Fehlerfall zusätzlich eine Warnung an die
eingetragene Mobile-App-Benachrichtigung. Für eigene Automationen feuert die
Integration das Ereignis `lademonitor_push_failed` (Daten: `service`,
`vehicle_external_id`, `error`, `session`):

```yaml
triggers:
  - trigger: event
    event_type: lademonitor_push_failed
actions:
  - action: notify.send_message
    target:
      entity_id: notify.mein_handy
    data:
      message: "Lademonitor: {{ trigger.event.data.error }}"
```

Ein optionaler Sensor (z.B. der Wallbox-Zähler), der leer, unbekannt oder
keine gültige Entität ist, lässt den Push nicht mehr scheitern – er wird
ignoriert, und der Server schätzt die kWh wie ohne Zähler.

### Manuell (ohne Blueprint)

Vollständiges Beispiel für MySkoda/Škoda Enyaq (dieselbe Logik lässt sich auf
jedes Fahrzeug übertragen, das einen Lade-Status-Sensor mit einem
"eingesteckt, aber nicht ladend"-Zustand liefert). Der Škoda-Sensor
`sensor.skoda_enyaq_charging_state` kennt fünf Werte: `connect_cable`
(Ruhezustand/Standard) sowie `ready_for_charging`, `conserving`, `charging`,
`charging_interrupted` (alle vier = „verbunden/aktiv"). Die Session-Grenze
ist der Übergang zwischen `connect_cable` und einem der vier aktiven Werte:

Direkt so in **Einstellungen → Automationen → Automation erstellen → In YAML
bearbeiten** einfügbar (kein `automation:`-Wrapper, kein `id:` nötig – die
UI legt beides selbst an; für `automations.yaml`/ein Package siehe Hinweis
unten):

```yaml
alias: Enyaq Ladevorgang → Lademonitor
triggers:
  - trigger: state
    entity_id: sensor.skoda_enyaq_charging_state
actions:
  - choose:
      # connect_cable -> aktiver Zustand: Ladung beginnt, Startwerte merken
      - conditions:
          - condition: template
            value_template: >-
              {{ trigger.from_state.state == 'connect_cable'
                 and trigger.to_state.state in
                   ['ready_for_charging','conserving','charging','charging_interrupted'] }}
        sequence:
          - action: lademonitor.begin_charging_session
            data:
              vehicle_external_id: enyaq
              soc_start: "{{ states('sensor.skoda_enyaq_battery_percentage') }}"
              # Sensor liefert klein ('ac'/'dc') - Server normalisiert das selbst.
              charging_type: "{{ states('sensor.skoda_enyaq_charge_type') }}"
              # Grundlage der Verbrauchsauswertung nach Temperatur, siehe oben.
              outside_temp_c: "{{ states('sensor.skoda_enyaq_outside_temperature') | float(default=None) }}"
      # aktiver Zustand -> connect_cable: Ladung beendet, Push an Lademonitor
      - conditions:
          - condition: template
            value_template: >-
              {{ trigger.from_state.state in
                   ['ready_for_charging','conserving','charging','charging_interrupted']
                 and trigger.to_state.state == 'connect_cable' }}
        sequence:
          - action: lademonitor.end_charging_session
            data:
              vehicle_external_id: enyaq
              soc_end: "{{ states('sensor.skoda_enyaq_battery_percentage') | int }}"
              odometer_km: "{{ states('sensor.skoda_enyaq_mileage') | int }}"
              latitude: "{{ state_attr('device_tracker.skoda_enyaq_position', 'latitude') }}"
              longitude: "{{ state_attr('device_tracker.skoda_enyaq_position', 'longitude') }}"
            response_variable: lademonitor_session
          - action: notify.send_message
            target:
              entity_id: notify.mein_handy
            data:
              message: >-
                Ladevorgang zu Lademonitor gesendet: Start
                {{ lademonitor_session.start_time }} → Ende {{ lademonitor_session.end_time }},
                SoC {{ lademonitor_session.soc_start }}% → {{ lademonitor_session.soc_end }}%,
                {{ lademonitor_session.charging_type }}
```

`notify.mein_handy` durch die eigene Notify-Entity der Home Assistant App
ersetzen (Einstellungen → Geräte & Dienste → Entitäten → Domäne „notify").
`response_variable` greift auf die neu eingeführte Service-Response von
`end_charging_session` zu (siehe Blueprint-Abschnitt oben) – so müssen
Start-SoC/-Zeit/Lade-Art für die Benachrichtigung nicht separat gemerkt
werden.

Für `automations.yaml` oder ein eigenes Package stattdessen als Listeneintrag
unter dem Top-Level-Key `automation:` ablegen, mit einer zusätzlichen eigenen
`id:` (z.B. `id: enyaq_lademonitor_push`) vor `alias:` – dieselben Felder,
nur eine Einrückungsebene tiefer.

`energy_kwh` vom Fahrzeug wird bewusst nicht mitgeschickt – MySkoda liefert
keine verlässliche kWh-Angabe, der Server schätzt dann aus SoC-Delta ×
Akkukapazität. Besser ist der Energiezähler der Wallbox (siehe oben). Ruft man `end_charging_session` für ein
Fahrzeug auf, ohne dass vorher `begin_charging_session` lief (z.B. HA neu
gestartet, während das Auto schon lud), schlägt der Service mit einer
klaren Fehlermeldung fehl statt einen unvollständigen Datensatz zu senden.

### Alternative: alle Werte in einem Aufruf

Liegen Start- und Endwerte bereits gemeinsam vor (z.B. eine Quelle, die den
kompletten Ladevorgang erst im Nachhinein liefert, statt Beginn und Ende als
getrennte Ereignisse), überträgt **`lademonitor.push_charging_session`** den
Ladevorgang in einem einzigen Aufruf – kein vorheriges `begin_charging_session`
nötig:

```yaml
action: lademonitor.push_charging_session
data:
  vehicle_external_id: enyaq
  external_session_id: "{{ session.id }}"
  start_time: "{{ session.start }}"
  end_time: "{{ session.end }}"
  charging_type: "{{ session.charging_type }}"
  soc_start: "{{ session.soc_start }}"
  soc_end: "{{ session.soc_end }}"
  odometer_km: "{{ session.odometer_km }}"
  latitude: "{{ session.latitude }}"
  longitude: "{{ session.longitude }}"
  outside_temp_c: "{{ session.outside_temp_c }}"
```

## Anwendungsfälle

- Ladevorgänge ohne Handarbeit erfassen: Blueprint einrichten, jede Ladung
  landet mit Start/Ende, Akkustand, kWh und Ort im Lademonitor.
- Kosten im Blick behalten: Gesamtkosten, Preis je kWh und Kosten je 100 km
  als Sensoren, etwa für das Dashboard oder eine Monatsmeldung.
- PV-Überschuss auswerten: mit Netzbezugs- und Kostenzähler zeigt der
  Lademonitor, wie viel Sonnenstrom im Auto gelandet ist.

## Bekannte Einschränkungen

- Die Sensoren zeigen Gesamtwerte über alle Ladevorgänge des Fahrzeugs, keine
  Zeiträume. Monatswerte stehen in den Attributen (siehe „Sensoren“).
- Der Server kennt keine Währung, die Kostensensoren tragen fest „€“.
- Gibt es mehrere Lademonitor-Konten, gehen die Aktionen an das Konto, dem
  das Fahrzeug gehört; kennt es keins, an das zuletzt eingerichtete.
- Ladevorgänge erkennt die Integration nicht selbst – dafür braucht es die
  Automation (Blueprint) mit einer Fahrzeug-Integration.

## Fehlersuche

- **Einrichtung meldet „Server nicht erreichbar“:** die Server-URL so
  eintragen, wie du sie im Browser öffnest, inklusive `http://` bzw.
  `https://` und Port. Aus Home Assistant heraus muss die Adresse
  erreichbar sein (im Docker-Netz nicht `localhost`).
- **Anmeldung scheitert nach einer Passwortänderung:** Home Assistant zeigt
  einen Hinweis „Erneut anmelden“; dort das neue Passwort eintragen. Eine
  neue Server-Adresse trägst du unter *⋮ → Neu konfigurieren* ein.
- **Push scheitert mit „Fahrzeug nicht gefunden“:** die
  `vehicle_external_id` in der Automation muss genau der externen ID in den
  Lademonitor-Einstellungen entsprechen, und das Fahrzeug muss dem
  angemeldeten Konto gehören.
- **Sensoren „nicht verfügbar“:** der Server war beim letzten Abruf nicht
  erreichbar; im Protokoll steht die Ursache.
- **Für ein Issue:** *⋮ → Diagnose herunterladen*. Zugangsdaten, Adresse,
  Namen und Positionen sind darin entfernt.

## Dashboard-Karten

Im selben Stil wie das Dashboard in App/Web-UI: ein Kachel-Raster mit den
Summen-Werten, darunter der AC/DC-Anteil als zwei Gauges in Blau/Orange
(entspricht dem AC/DC-Balken in App/Web-UI). Anbieter-Kuchendiagramme und
Monats-Charts wie in App/Web-UI gibt es weiter unten unter „Anbieter- und
Monats-Charts" – dafür reichen native Lovelace-Karten aber nicht mehr aus.

Kein fertiges Dashboard zum Importieren (Lovelace kennt anders als
Automation-Blueprints keinen URL-Import) – stattdessen unten einzelne
Karten zum Kopieren in ein bestehendes Dashboard: **Dashboard bearbeiten →
Karte hinzufügen → oben rechts „Manuell" → Inhalt einfügen**. Vorher überall
`sensor.skoda_enyaq_...` per Suchen&Ersetzen auf die eigenen entity_ids
anpassen (Entwicklertools → Zustände → nach dem Fahrzeugnamen filtern) –
pro weiterem Fahrzeug einfach nochmal mit anderem Präfix einfügen.

Die `entity_id`s unten orientieren sich am Škoda Enyaq mit englischer
HA-Sprache (Gerätename "Skoda Enyaq" → Präfix `skoda_enyaq`, Rest aus den
englischen Entity-Namen in
[`translations/en.json`](custom_components/lademonitor/translations/en.json)
abgeleitet, z.B. `total_sessions` → "Charging sessions" →
`sensor.skoda_enyaq_charging_sessions`) – bei deutscher HA-Sprache oder
einem anderen Fahrzeugnamen weichen die tatsächlichen IDs davon ab, siehe
Hinweis oben.

Kachel-Raster mit den sieben Summen-Werten:

<details>
<summary>YAML anzeigen</summary>

```yaml
type: grid
columns: 2
square: false
cards:
  - type: tile
    entity: sensor.skoda_enyaq_charging_sessions
    name: Ladevorgänge
    icon: mdi:ev-station
  - type: tile
    entity: sensor.skoda_enyaq_total_energy_charged
    name: Gesamt kWh
    icon: mdi:lightning-bolt
  - type: tile
    entity: sensor.skoda_enyaq_total_cost
    name: Gesamtkosten
    icon: mdi:currency-eur
  - type: tile
    entity: sensor.skoda_enyaq_average_price_per_kwh
    name: "Ø Preis/kWh"
    icon: mdi:cash-multiple
  - type: tile
    entity: sensor.skoda_enyaq_average_consumption
    name: "Ø Verbrauch/100km"
    icon: mdi:speedometer
  - type: tile
    entity: sensor.skoda_enyaq_cost_per_100_km
    name: Preis/100km
    icon: mdi:currency-eur
  - type: tile
    entity: sensor.skoda_enyaq_total_distance_driven
    name: Gefahrene Kilometer
    icon: mdi:map-marker-distance
```

</details>

AC/DC-Anteil als zwei Gauges nebeneinander:

<details>
<summary>YAML anzeigen</summary>

```yaml
type: horizontal-stack
cards:
  - type: gauge
    entity: sensor.skoda_enyaq_ac_share
    name: AC
    min: 0
    max: 100
    segments:
      - from: 0
        color: "#2196f3"
      - from: 100
        color: "#2196f3"
  - type: gauge
    entity: sensor.skoda_enyaq_dc_share
    name: DC
    min: 0
    max: 100
    segments:
      - from: 0
        color: "#ff9800"
      - from: 100
        color: "#ff9800"
```

</details>

### Anbieter- und Monats-Charts (Voraussetzung: `apexcharts-card`)

Für die Anbieter-Kuchendiagramme und Monats-Balken aus App/Web-UI reichen
native Lovelace-Karten nicht mehr – die Daten liegen als Listen-Attribute
(`monthly`, `by_provider`, siehe oben) an den Sensoren, und die kann nur
eine Karte mit eigenem `data_generator` in ein Chart umwandeln. Dafür vorher
[`apexcharts-card`](https://github.com/RomRider/apexcharts-card) über HACS
→ Frontend installieren (kein Bestandteil von Home Assistant selbst).

Anbieter-Verteilung, kWh und Kosten untereinander (Donut, wie im Web-UI).

<img src="docs/screenshots/anbieter-donut.jpg" alt="Anbieter-Verteilung als zwei Donut-Diagramme" width="439">

Wichtig: Bei `chart_type: donut`/`pie` steht **eine Serie für genau eine
Slice** (`apexcharts-card` nimmt pro Serie den letzten berechneten Wert) -
es gibt keinen Automatismus, der eine Liste wie `by_provider` von selbst in
mehrere Slices auffächert, und der Name einer Serie ist ein statischer
YAML-Wert (nicht per `data_generator` dynamisch benennbar). Deshalb sechs
feste Serien-Slots ("Platz 1"–"Platz 5" + "Andere"), deren **Werte** aber
automatisch aus `by_provider` befüllt werden – der Server liefert die Liste
bereits absteigend nach kWh sortiert (siehe `Lademonitor-Server/CLAUDE.md`),
Index 0–4 sind also automatisch die fünf größten Anbieter, alles ab Index 5
läuft automatisch in "Andere". Die Entität wird dafür einmal per
YAML-Anker (`&kwh_entity`/`&cost_entity`) gesetzt und in den restlichen
Serien nur noch referenziert (`*kwh_entity`/`*cost_entity`):

<details>
<summary>YAML anzeigen</summary>

```yaml
type: vertical-stack
cards:
  - type: custom:apexcharts-card
    header:
      show: true
      title: kWh pro Anbieter
    chart_type: donut
    apex_config:
      chart:
        height: 200px
    series:
      - entity: &kwh_entity sensor.skoda_enyaq_total_kwh
        name: Platz 1
        data_generator: |
          const p = entity.attributes.by_provider[0];
          return [[Date.now(), p ? p.total_kwh : 0]];
      - entity: *kwh_entity
        name: Platz 2
        data_generator: |
          const p = entity.attributes.by_provider[1];
          return [[Date.now(), p ? p.total_kwh : 0]];
      - entity: *kwh_entity
        name: Platz 3
        data_generator: |
          const p = entity.attributes.by_provider[2];
          return [[Date.now(), p ? p.total_kwh : 0]];
      - entity: *kwh_entity
        name: Platz 4
        data_generator: |
          const p = entity.attributes.by_provider[3];
          return [[Date.now(), p ? p.total_kwh : 0]];
      - entity: *kwh_entity
        name: Platz 5
        data_generator: |
          const p = entity.attributes.by_provider[4];
          return [[Date.now(), p ? p.total_kwh : 0]];
      - entity: *kwh_entity
        name: Andere
        data_generator: |
          const p = entity.attributes.by_provider[5];
          return [[Date.now(), p ? p.total_kwh : 0]];
  - type: custom:apexcharts-card
    header:
      show: true
      title: Bezahlt pro Anbieter
    chart_type: donut
    apex_config:
      chart:
        height: 200px
    series:
      - entity: &cost_entity sensor.skoda_enyaq_total_cost
        name: Platz 1
        data_generator: |
          const p = entity.attributes.by_provider[0];
          return [[Date.now(), p ? p.total_cost : 0]];
      - entity: *cost_entity
        name: Platz 2
        data_generator: |
          const p = entity.attributes.by_provider[1];
          return [[Date.now(), p ? p.total_cost : 0]];
      - entity: *cost_entity
        name: Platz 3
        data_generator: |
          const p = entity.attributes.by_provider[2];
          return [[Date.now(), p ? p.total_cost : 0]];
      - entity: *cost_entity
        name: Platz 4
        data_generator: |
          const p = entity.attributes.by_provider[3];
          return [[Date.now(), p ? p.total_cost : 0]];
      - entity: *cost_entity
        name: Platz 5
        data_generator: |
          const p = entity.attributes.by_provider[4];
          return [[Date.now(), p ? p.total_cost : 0]];
      - entity: *cost_entity
        name: Andere
        data_generator: |
          const p = entity.attributes.by_provider[5];
          return [[Date.now(), p ? p.total_cost : 0]];
```

</details>

`by_provider` ist bereits serverseitig auf Top-5-+-„Andere" gruppiert
(`sensor.py::_grouped_by_provider`, Port derselben Regel wie in App/Web-UI:
„Ohne Anbieter" landet unabhängig von seiner Größe immer in „Andere", nie
als eigene Slice) – die Karte muss also nur noch stumpf `by_provider[0..5]`
auslesen, kein Sortieren/Filtern/Aufsummieren mehr in der Karten-YAML.

Wichtig zu wissen: Die Anbieter-**Reihenfolge** (welcher Anbieter "Platz 1"
ist) ist damit voll automatisch – der jeweilige **Name** in Legende/Tooltip
bleibt aber der statische Platzhalter "Platz 1" usw., weil `apexcharts-card`
Serien-Namen nicht aus `data_generator` ableiten kann. Wer die echten
Anbieternamen in der Legende sehen will, muss "Platz 1"–"Platz 5" von Hand
durch die aktuell führenden Anbieter ersetzen (Entwicklertools → Zustände,
`by_provider`-Reihenfolge ablesen) – nur dann bei einer Rangänderung erneut
nötig, die Werte/Gruppierung selbst bleiben immer korrekt.

`apex_config` reicht rohe ApexCharts.js-Optionen durch (`chart.height` oben
verkleinert den Durchmesser – ApexCharts richtet den Kreis an der kleineren
der beiden Dimensionen aus, kleinerer Wert = kleinerer Kreis). Für einen
dünneren Ring statt eines kleineren Kreises stattdessen
`plotOptions.pie.donut.size` (z.B. `"75%"`) setzen.

Kosten pro Monat (Balken):

<img src="docs/screenshots/kosten-pro-monat.jpg" alt="Kosten pro Monat" width="437">

<details>
<summary>YAML anzeigen</summary>

```yaml
type: custom:apexcharts-card
header:
  show: true
  title: Kosten pro Monat
graph_span: 180d
series:
  - entity: sensor.skoda_enyaq_total_cost
    type: column
    name: Kosten
    color: "#5b8def"
    data_generator: |
      return entity.attributes.monthly
        .slice()
        .reverse()
        .map(m => [new Date(m.month + "-01").getTime(), m.total_cost]);
```

</details>

kWh pro Monat (Balken):

<img src="docs/screenshots/kwh-pro-monat.jpg" alt="kWh pro Monat" width="430">

<details>
<summary>YAML anzeigen</summary>

```yaml
type: custom:apexcharts-card
header:
  show: true
  title: kWh pro Monat
graph_span: 180d
series:
  - entity: sensor.skoda_enyaq_total_kwh
    type: column
    name: kWh
    color: "#4fd1a5"
    data_generator: |
      return entity.attributes.monthly
        .slice()
        .reverse()
        .map(m => [new Date(m.month + "-01").getTime(), m.total_kwh]);
```

</details>

Ø Verbrauch pro Monat (Balken, Monate ohne berechenbaren Wert werden
übersprungen):

<img src="docs/screenshots/verbrauch-pro-monat.jpg" alt="Ø Verbrauch pro Monat" width="431">

<details>
<summary>YAML anzeigen</summary>

```yaml
type: custom:apexcharts-card
header:
  show: true
  title: Ø Verbrauch pro Monat
graph_span: 180d
series:
  - entity: sensor.skoda_enyaq_average_consumption
    type: column
    name: kWh/100km
    color: "#9b7bde"
    data_generator: |
      return entity.attributes.monthly
        .slice()
        .reverse()
        .filter(m => m.avg_consumption_kwh_per_100km != null)
        .map(m => [new Date(m.month + "-01").getTime(), m.avg_consumption_kwh_per_100km]);
```

</details>

`graph_span` ist ein statischer Wert (kein `data_generator`-Ausdruck) - es
gibt in `apexcharts-card` keine dokumentierte Möglichkeit, das Zeitfenster
automatisch an die tatsächlich vorhandene Anzahl Monate anzupassen. `180d`
oben passt zum aktuellen Datenstand (~6 Monate); wächst die Monats-Historie
darüber hinaus, muss der Wert von Hand hochgesetzt werden. Bewusst in Tagen
statt `6month`/`1year`: Die `apexcharts-card`-Doku warnt ausdrücklich, dass
`month`/`year`-Einheiten bei `graph_span` "inconsistent result[s]" liefern
können, und empfiehlt Tage. Großzügiger wählen (z.B. `730d` für ~2 Jahre)
spart künftiges Nachjustieren, zeigt bis dahin aber etwas Leerraum am Rand.

`monthly` kommt vom Server absteigend sortiert (neuester Monat zuerst,
siehe `Lademonitor-Server/CLAUDE.md`) – das `.slice().reverse()` sorgt dafür,
dass der Zeitverlauf wie im Web-UI von links nach rechts läuft.
