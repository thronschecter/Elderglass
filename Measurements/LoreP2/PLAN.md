# Messplan: Lore Programm 2 (Reverse Delay -> Octave-Up Reverb)

Ziel: herausfinden, wie sich Feedback und Regen am echten Pedal verhalten, und
`case 1` in `Source/DSP/ReverseModel.h` danach abstimmen.

Prinzip: Eine feste Testdatei läuft über den Quad Cortex (QC) durch das Pedal und wird
synchron aufgenommen. Dieselbe Datei läuft offline durch unser Modell. Beide Aufnahmen
gehen durch dieselbe Auswertung.

## 1. Was unser Modell heute macht

Offline nachgemessen: 48 kHz, Mix 100 %, Mod 0, Time 450 ms, Tone 60 %.

**"Kaum hörbar": Feedback geht im Hall unter.** A-Dur-Dreiklang, 1 s lang, X 50 %,
Regen 0. Pegel relativ zum Eingang:

| Feedback | 1-2 s | 2-4 s | 4-8 s |
|---|---|---|---|
| 0 %   | -5,8 dB | -21,0 dB | -54,0 dB |
| 50 %  | -6,2 dB | -21,0 dB | -49,7 dB |
| 75 %  | -6,0 dB | -18,7 dB | -37,3 dB |
| 100 % | -5,5 dB | -13,5 dB | -22,8 dB |

Die untere Reglerhälfte ändert in den ersten 4 s höchstens 0,4 dB. Bei Regen hängt die
Wirkung stark von X ab: 100 % statt 0 % bringt bei 2-4 s +6 dB (X 20 %), aber
+7 dB auf einem 27 dB lauteren Hall (X 80 %).

**"Klingt schief": Der Octaver trifft die Oktave nicht.** `PitchShifter` allein, Sinus,
Fenster 150 ms, Verhältnis 2:

| Eingang | Soll | Ist (stärkste Anteile) |
|---|---|---|
| 110,0 Hz | 220,0 Hz | 216,7 Hz (-26 Cent) und 230,0 Hz (+77 Cent, 13 dB leiser) |
| 146,8 Hz | 293,7 Hz | 293,5 Hz (passt zufällig) |
| 196,0 Hz | 392,0 Hz | 396,0 Hz (+18 Cent) und 382,7 Hz (-42 Cent, 12 dB leiser) |
| 329,6 Hz | 659,3 Hz | 662,9 Hz (+10 Cent) und 649,6 Hz (-26 Cent, 11 dB leiser) |
| 440,0 Hz | 880,0 Hz | 880,0 Hz (passt) |

Ursache: Die zwei Leseköpfe wiederholen sich alle 75 ms. Dadurch entstehen nur Töne im
Abstand von 13,3 Hz zum Eingangston. Jeder Ton eines Akkords liegt anders daneben, und
die Regen-Schleife schickt das Ergebnis erneut durch den Octaver.

Offen ist, was davon auch das Original macht. Ein einfacher Octaver im Pedal könnte
ähnliche Fehler haben, nur mit anderem Fenster. Das klärt die Messung.

## 2. Fragen an das Pedal

| # | Frage | Betrifft im Code |
|---|---|---|
| F1 | Wie laut ist jede Wiederholung je Feedback-Stellung? | `maxFeedbackGain`, Reglerkurve |
| F2 | Wie laut ist das Delay gegenüber dem Hall? | `0.7f * a + b` |
| F3 | Wie stark wirkt Regen, und hängt das von X ab? | `maxRegenGain`, Kurve, evtl. Ausgleich über X |
| F4 | Wie sauber ist die Oktave, welches Fenster hat der Octaver? | `shiftB.prepare(..., 0.15f)`, evtl. anderes Verfahren |
| F5 | Wo sitzt der Octaver? Gibt es ihn auch bei Regen 0? Läuft Regen zurück in das Delay oder nur in den Hall? | Signalfluss in `case 1` |
| F6 | Wann und wie sättigen die Schleifen, schwingen sie selbst? | `AnalogFeedbackPath`, `softClip` |
| F7 | Hallzeit je X, Filter je Tone, Zeitbereich von Time? | `decay`, `setDamping`, `setLowpass`, `Ranges::timeMs` |

F5 ist die wichtigste. Das Blockdiagramm auf Seite 3 der Lore-Anleitung zeigt:

```
IN -> [DSP A] -> [DSP B] -> OUT
       ^  ^  |          |
       |  +-(x) Feedback|
       +------------(x) Regen
```

Regen geht also vom Ausgang von DSP B zurück an den Eingang von DSP A. Unser Modell
schickt ihn in Programm 2 und 3 nur um den Hall herum. Das ist eine Abweichung von der
Anleitung. Offen bleibt, was das Diagramm nicht zeigt: wo der Octaver sitzt und ob DSP A
das Regen-Signal wirklich durch das Reverse-Delay schickt. Ist der Signalfluss falsch,
hilft Nachstellen der Regler nicht.

Alle fünf Programme des Fable-Modells (`GranularModel.h`) entsprechen dem gleichen
Diagramm in der Fable-Anleitung.

## 3. Aufbau

```
PC Ausgang 5 -> QC Zeile 1: USB Input 5 -> Send 2   -> Lore IN
PC Eingang 5 <- QC Zeile 2: USB Output 5 <- Return 2 <- Lore OUT
PC Ausgang 6 -> QC Zeile 3: USB Input 6 -> USB Output 6 -> PC Eingang 6   (Referenz)
```

- Neues, leeres QC-Preset. Keine Blöcke, kein Gate, alle Pegel auf 0 dB. Der
  FX-Loop-Block entfällt, weil die Zeilen Send und Return direkt benutzen.
- Laut Handbuch sind die USB-Kanäle 5-8 frei im Grid belegbar; 1-4 sind fest
  ([QC-Handbuch, "USB Channels"](https://neuraldsp.com/manual/quad-cortex)).
- Abspielen und Aufnehmen übernimmt `record.bat` (siehe Abschnitt 5) über den
  Neural-DSP-ASIO-Treiber. Eine DAW ist nicht nötig und sollte geschlossen sein.
- Kanal 6 macht den Versatz jeder Aufnahme sichtbar. Wiedergabe und Aufnahme laufen mit
  demselben Takt, es gibt also keine Drift.
- Lore am gewohnten Netzteil, mindestens 15 min warmlaufen lassen.

### Pegel einstellen

1. Gitarre wie gewohnt spielen und den Pegel ansehen, der im normalen Preset am Send
   ankommt. Den Send-Pegel so einstellen, dass der erste Akkord der Testdatei dazu passt.
   Nur so arbeitet die Sättigung des Pedals im üblichen Bereich.
2. Lautesten Take proben (Take 28). Er darf am Return nicht übersteuern.
3. Ab jetzt keinen Pegel mehr ändern. Statt des Pedals ein Patchkabel zwischen Send 2 und
   Return 2 stecken und Take 01 aufnehmen. Damit rechnet die Auswertung die Schleife heraus.

## 4. Testdatei

`stimulus.wav`, für alle Takes dieselbe, 2:00 min, beide Kanäle gleich:

| Teil | Inhalt | Dauer mit Ausklang | Beantwortet |
|---|---|---|---|
| Stille | - | 3 s | Rauschen, alte Fahnen |
| Akkord | Sinus-Dreiklang 220/277/330 Hz, 1 s, -18 dBFS | 21 s | F1, F2, F3, F5 |
| Akkord leise / laut | derselbe mit -30 und -6 dBFS | 26 s | F6 |
| Einzeltöne | Sinus 113,3 / 151,9 / 207,1 / 331,7 / 457,3 Hz, je 4 s plus 4 s Pause | 40 s | F3, F4, F7 (Zeit) |
| Rauschen | rosa, 5 s | 15 s | F7 (Filter, Hallzeit) |
| Sweep | 110 bis 880 Hz, 8 s | 15 s | F5, zum Ansehen im Spektrogramm |

- Alles ist synthetisch. Die Gitarre kommt erst nach dem Abstimmen dran, als Hörvergleich
  mit zwei bis drei Takes.
- Der Sweep wird nur im Spektrogramm angesehen und nicht entfaltet. Entfaltung setzt ein
  System voraus, das sich zeitlich nicht ändert; Reverse-Delay und Octaver tun das.
- Die Einzeltöne sind absichtlich krumm. Gestimmte Töne liegen fast auf einem gemeinsamen
  Raster, dann lässt sich das Fenster des Reverse-Delays nicht eindeutig bestimmen.

## 5. Takes

Immer: Programm 2, Mix 100 %, Mod 0, kein Dive/Rise.
Reglerstellungen: 0 = Linksanschlag, 25 = ca. 9:30, 50 = 12:00, 75 = ca. 14:30,
100 = Rechtsanschlag. Time steht bis auf Take 24, 25 und 29 fest auf 12:00, Tap nicht berühren.

| Take | Feedback | Regen | X | Tone | Zweck |
|---|---|---|---|---|---|
| **01** | - | - | - | - | Patchkabel statt Pedal |
| 02 | 0 | 0 | 50 | 50 | Mix 0 %: trockener Weg des Pedals |
| **03** | 0 | 0 | 50 | 50 | **Grundstellung** |
| **04-07** | 25 / 50 / 75 / 100 | 0 | 50 | 50 | Feedback allein |
| **08-11** | 0 | 25 / 50 / 75 / 100 | 50 | 50 | Regen allein |
| 12-15 | 0 | 0 | 0 / 25 / 75 / 100 | 50 | Hallzeit |
| 16-17 | 0 | 50 / 100 | 0 | 50 | Regen bei kurzem Hall |
| 18-19 | 0 | 50 / 100 | 100 | 50 | Regen bei langem Hall |
| 20-23 | 0 | 0 | 50 | 0 / 25 / 75 / 100 | Filterkurve |
| 24-25 | 50 | 0 | 0 | 50 | Time auf Minimum / Maximum |
| **26** | 50 | 50 | 50 | 50 | alles auf 12 Uhr |
| **27** | 0 | 0 | 50 | 50 | Grundstellung wiederholt: zeigt die Messstreuung |
| 28 | 100 | 100 | 100 | 50 | Maximum, Selbstschwingung |
| **29** | 0 | 100 | 0 | 50 | **Weg von Regen (F5), Time auf Maximum** |

**Kernpaket (fett): 13 Takes, rund 26 min reine Laufzeit.** Das reicht für die beiden
eigentlichen Beschwerden und den Signalweg. Alle 29 sind es rund 60 min plus Umstellen.
Ist die Zeit knapp, zuerst 01, 03 und 29: Sie klären F5.

Einmalig: `pip install numpy matplotlib sounddevice`.

Ablauf pro Take:
1. Regler einstellen, Foto machen. Kleine Stellfehler sind die größte Fehlerquelle.
2. Warten, bis das Pedal still ist. Alte Fahnen verfälschen den Take.
3. In `record.bat` den Test wählen und starten. Das Programm zeigt die Reglerstellungen,
   nimmt auf, prüft auf grobe Fehler und speichert `takes/NN.wav`.
4. Abweichungen und Auffälligkeiten in `takes/notizen.md` notieren.

Die Regler werden nur in eine Richtung bewegt, also 25 -> 50 -> 75 -> 100.

## 6. Auswertung

```
python stimulus.py                                          # Testdatei für render_model
cmake -S . -B build
cmake --build build --config Release
build/Release/render_model.exe stimulus.f32 takes.csv model/plugin
python analyze.py --pedal takes --model model/plugin --out report
```

Das Modell benutzt die Time-Kennlinie aus `ReverseModel.h`. `analyze.py` richtet die Takes über die Referenz aus,
korrigiert Pegel und Laufzeit mit Take 01 und schreibt `report/report.md` mit Bildern.

- **F1/F2:** Pegel in Zeitfenstern nach dem Akkord, Takes 04-07 gegen 03.
- **F3:** Pegel von Grundton und Oktaven, Takes 08-11 und 16-19.
- **F4:** Verstimmung der Oktave in Cent und die einzelnen Anteile in Hz. Ihr Abstand verrät
  das Fenster des Octavers (bei uns 13,3 Hz = 2 / 150 ms).
- **F5:** Take 29, zeitlicher Abstand zwischen Grundton und Oktave. Dazu
  `direction.py`: Läuft die Oktave im Sweep vorwärts, ging Regen durch das Delay.
- **F6:** Änderung gegen den leisen und lauten Akkord. Bis etwa 4 dB können auch ohne
  Sättigung entstehen.
- **F7:** Hallzeit je Oktave, Filterkurve, Delayzeit. Die Delayzeit ist bei X 0 zuverlässig
  (Take 12, 16, 17), bei Time Maximum nicht. Dort die blinkende LED stoppen.

Grenze: Jeder Akkord trifft das Reverse-Fenster anders. Take 27 zeigt, wie stark einzelne
Pegel dadurch schwanken. Unterschiede in dieser Größe sind kein Befund.

Der Aufbau ist mit nachgestellten Aufnahmen geprüft (24 Bit, Versatz, halber Pegel,
Rauschen) und hat sich mit den ersten drei Takes am echten Pedal bewährt.

## 7. Umsetzung im Plugin

Reihenfolge, weil jeder Schritt die folgenden beeinflusst:
Signalfluss (F5) -> Octaver (F4) -> Hallzeit und Filter (F7) -> Mischung (F2) ->
Reglerkurven (F1, F3) -> Sättigung (F6) -> Ausgangspegel (`programTrimDb`).

Vorschlag, wann es passt (Streuung aus Take 03/27 geht vor):
- Pegelverlauf in den Fenstern aus Abschnitt 1: höchstens 2 dB Abweichung
- Verstimmung des stärksten Oktavanteils: höchstens 5 Cent Unterschied zum Pedal
- Hallzeit: höchstens 15 % Abweichung
- Blindvergleich mit Gitarre: keine klare Zuordnung mehr möglich

Ist das Original selbst verstimmt, entscheidet das Ohr: originalgetreu oder sauberer.

`PitchShifter` und `case 2` (Programm 3) teilen sich Code mit Programm 2. Änderungen dort
müssen auch in den Programmen 3-5 geprüft werden.

## 8. Erste Ergebnisse (Takes 01, 03, 29; 19.12.2026)

Aufnahmen in Ordnung: Laufzeit in allen drei Takes gleich, keine Übersteuerung,
Schleife -4,93 dB. Modellwerte bei gleicher Delayzeit (495 ms, Take 29).

| Punkt | Pedal | Plugin | Modell mit Signalweg der Anleitung |
|---|---|---|---|
| Laufrichtung der Oktave im Sweep (F5) | vorwärts | rückwärts | vorwärts |
| Oktave nach dem Grundton, Schwerpunkt | 0,63 s | 0,33 s | 0,74 s |
| Oktave gegen Grundton, Regen 100, X 0 | -5 dB | -19 dB | -14 dB |

- **F5 entschieden:** Regen läuft durch das Reverse-Delay. Vorwärts heißt zweimal
  umgedreht. Die zweite Oktave läuft wieder rückwärts.
- **Delayzeit:** Time 100 = ca. 490 ms, Time 50 = ca. 250-260 ms (Länge eines rückwärts
  gespielten Stücks). Unser Regler geht bis 2000 ms, Mitte 450 ms.
- **Einsatz:** Das Pedal beginnt jedes Stück mit dem gerade Gespielten. Unser Modell
  setzt bei langen Zeiten erst deutlich später ein.
- **Hall bei Time 50, X 50:** RT60 5-6 s, bei 4 kHz 4,7 s. Modell: 4 s, bei 4 kHz 1,3 s.
- **Sättigung:** Bei -6 dBFS bleibt das Pedal 2-3 dB zurück, das Modell nicht.
- **Stimmung der Oktave (F4) offen:** Auch das Pedal verschmiert sie um etwa 20-50 Cent.

Werkzeuge: `explore.py` (Hüllkurven, Sweep-Bilder), `direction.py` (Laufrichtung, Delayzeit).

### Schon umgebaut (19.12.2026)

- Regen geht vom ganzen Ausgang von DSP B (Delay und Hall) durch den Octaver zurück ins
  Reverse-Delay. Nur den Hall zurückzuführen ergab eine zweite, zu starke Wiederholung.
- Reverse-Delay in Programm 2: ein Stück nach dem anderen, jedes beginnt mit dem gerade
  Gespielten, 10 ms Überblendung (geschätzt).
- Time: 20-490 ms, 12 Uhr = 255 ms. Das Minimum ist geschätzt, Take 24 klärt es.
- Trim -9 statt -7 dB, damit Programm 2 so laut bleibt wie die anderen.

Take 29, Pedal gegen neues Modell: Oktave im Alter von 0,9 s bei beiden, Pegel -5,2 gegen
-6,3 dB, Abstand zum Grundton 0,63 gegen 0,67 s.

Abschnitt 1 beschreibt den Stand vor dem Umbau. Programm 3 hat laut Anleitung denselben
Signalweg und ist noch nicht geändert.

## 9. Abstimmung auf das Kernpaket (Takes 01, 03-11, 26-29; 19.12.2026)

Was das Pedal macht (Tone 50, Mod 0):
- Reverse-Stück 264 ms bei Time 50, 495 ms bei Time 100.
- Hallzeit bei X 50: 3,9 / 5,2 / 6,1 / 6,3 / 5,6 / 4,6 / 3,5 s bei 125 / 250 / 500 / 1k / 2k /
  4k / 8k Hz. Regen ändert sie kaum, Feedback 100 verlängert sie um etwa 1 s.
- Tone ist bei 50 ein sanfter Tiefpass am Ausgang (6 dB/Okt., ca. 2,3 kHz).
- Die Rückwege sättigen früh: Ein lauter Akkord (-6 dBFS) klingt bei Feedback 100 fast so
  schnell aus wie bei Feedback 0.

Übernommen in `ReverseModel.h` (nur Programm 2): Hall 2,5-15,5 s über X, eigene
Schleifenfilter, Sättigung vor dem Hall und in beiden Rückwegen, Kurven für Feedback und
Regen, Trim +5,2 dB (das Pedal ist leiser als die anderen Programme im Plugin).

Geprüft ist das nur für die gemessenen Stellungen. Noch offen:
- X 0 und 100 stammen aus Takes mit vollem Regen: 12-15 (X-Kurve).
- Tone außer 50 ist die alte Kurve: 20-23.
- Time-Minimum (33 ms) ist hochgerechnet: 24.
- Pegel, ab dem die Sättigung greift, gilt relativ zum Testsignal (QC Send 2 auf -5 dB).
