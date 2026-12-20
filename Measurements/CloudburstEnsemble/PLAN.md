# Messplan: Ensemble des Strymon Cloudburst

Ziel: Ensemble als stufenlosen Regler in Elderglass, abgestimmt auf das echte Pedal.

## 1. Was bekannt ist

| Aussage | Quelle |
|---|---|
| 48 Frequenzbänder werden laufend analysiert. Aus jedem Band entstehen höhere Teiltöne. | [Strymon](https://www.strymon.net/cloudburst) |
| Keine Tonhöhenerkennung. Anschlagort, Tonabnehmer und Lautstärkeverlauf prägen den Klang. | [Strymon](https://www.strymon.net/cloudburst) |
| Die Teiltöne werden dem **Eingang des Halls** beigemischt. | [Strymon](https://www.strymon.net/cloudburst) |
| Kein Chorus und kein üblicher Shimmer, aber Anklänge an eine Oktave nach oben. | [Sound on Sound](https://www.soundonsound.com/reviews/strymon-cloudburst) |
| forte ist fest (Maximum). mp ist von Aus bis Maximum stufenlos einstellbar, auch über MIDI CC 17 im Level-Adjust-Modus. | [Anleitung Rev D](https://www.strymon.net/manuals/cloudburst_UserManual_RevD.pdf), S. 13, 14, 31 |
| Das Cloudburst-Plugin hat statt des Schalters einen stufenlosen Amount-Regler. | [Plugin-Anleitung](https://www.strymon.net/manuals/Cloudburst_Plugin_UserManual_RevA.pdf), S. 15-16 |

Nicht veröffentlicht: welche Teiltöne, wie laut, wie schnell sie einschwingen, wo die
Bänder liegen.

## 2. Fragen an das Pedal

| # | Frage | Signalteil |
|---|---|---|
| E1 | Welche Teiltöne entstehen und wie laut? Gleich für alle Tonhöhen? | `tones`, `sweep` |
| E2 | Folgt der Pegel dem Eingang linear? | `levels` |
| E3 | Wie schnell schwingt die Fläche ein und aus? | `bursts` |
| E4 | Schweben oder verstimmen sich die Teiltöne? | `long` |
| E5 | Wie breit sind die Bänder? Was passiert mit zwei nahen Tönen? | `pairs`, `sweep` |
| E6 | Was passiert mit Gitarrentönen, die selbst Obertöne haben? | `plucks` |
| E7 | Ändert der Level-Regler nur die Lautstärke oder auch den Klang? | Takes 05-09 |
| E8 | Verarbeitet Ensemble links und rechts getrennt? | `left`, `right` |

## 3. Aufbau

Das Cloudburst hängt in Stereo an den Effektwegen 1 (links) und 2 (rechts):

```
PC Ausgang 5/6 -> QC Zeile 1: USB Input 5/6 -> Send 1/2    -> Cloudburst IN  (Tip links, Ring rechts)
PC Eingang 5/6 <- QC Zeile 2: USB Output 5/6 <- Return 1/2 <- Cloudburst OUT
PC Ausgang 7   -> QC Zeile 3: USB Input 7   -> USB Output 7 -> PC Eingang 7   (Referenz)
```

Das Routing setzt der Knopf "Quad Cortex einrichten" in `record.py`. Dafür ein leeres Preset
laden und Cortex Control schließen. Gespeichert wird nichts, der Stand davor landet in `qc/`.
Nach einem Presetwechsel noch einmal klicken.

QC auf 48 kHz, DAW geschlossen, Pegel nach Take 01 nicht mehr ändern.

Am Pedal:
- I/O-Schalter hinten auf **stereo**, TRS-Kabel auf zwei TS-Kabel an Ein- und Ausgang.
- **Decay 0, Pre-Delay 0, Mod 0, Mix 100, Tone 12 Uhr.** Pedal an, LED leuchtet.
- Freeze und Infinite aus, kein Expression-Pedal.

Auch bei Decay 0 bleibt ein kurzer Hall. Take 02 misst ihn, und die Auswertung rechnet ihn
heraus. Dafür müssen Tone, Decay und Mix in allen Takes gleich stehen (außer Decay in Take 10).

## 4. Takes

Ein Take dauert 2:33 min. Fett = Kernpaket, rund 10 min reine Laufzeit.

| Take | Ensemble | Level | Decay | Zweck |
|---|---|---|---|---|
| **01** | - | - | - | zwei Patchkabel: Send 1 -> Return 1, Send 2 -> Return 2 |
| **02** | off | - | 0 | nur der Hall |
| **03** | forte | - | 0 | Hauptmessung |
| **04** | forte | - | 0 | Wiederholung: zeigt die Messstreuung |
| 05 | mp | unverändert | 0 | mp, wie es gerade eingestellt ist |
| 06-09 | mp | 25 / 50 / 75 / 100 | 0 | Kennlinie für unseren Regler |
| 10 | forte | - | 50 | Läuft die Fläche wirklich durch den Hall? |

**Take 05 vor 06 aufnehmen:** Ab Take 06 wird der gespeicherte mp-Level überschrieben.
Das Pedal zeigt den alten Wert nur grob über die LED-Farbe.

Level einstellen (Takes 06-09):
1. Schalter auf mp. Fußschalter 1 s halten und loslassen, die LED blinkt einmal rot.
   Nicht 3 s halten, das öffnet den Speichermodus.
2. Mit dem **Mix-Regler** den Level einstellen: 25 = ca. 9:30, 50 = 12:00, 75 = ca. 14:30,
   100 = Rechtsanschlag.
3. Fußschalter drücken: gespeichert, Modus beendet.
4. Mix-Regler kurz bewegen und wieder ganz nach rechts stellen.

Aufnehmen mit `record.bat`:
1. "Quad Cortex einrichten".
2. Take wählen und die Regler wie im Bild stellen.
3. "Verkabelung testen": prüft Kabel und Seiten in 6 s. Beim ersten Take und nach dem
   Umstecken auf das Pedal sinnvoll.
4. "Start". Danach springt das Programm zum nächsten Take.

## 5. Auswertung

```
python evaluate.py
```

Schreibt `report/report.md` mit Teiltonpegeln (E1, E7), Pegelreihe (E2), Zeiten (E3),
Verstimmung (E4), Zweiklängen (E5), Stereo (E8) und Sweep-Bildern. `plucks` (E6) ist für den Vergleich
mit unserem Modell gedacht und wird noch nicht ausgewertet.

Geprüft mit simulierten Stereo-Takes (Teiltöne 2-8, Hall, 24 Bit, Versatz). Am Pedal
schwanken einzelne Teiltöne zwischen gleichen Takes um bis zu 7 dB, weil die Oszillatoren frei
laufen. Verlässlich sind Mittel über viele Töne oder Teiltöne (etwa 1 dB).

## 6. Umsetzung im Plugin

Eingebaut in `Source/DSP/Ensemble.h`, abgestimmt auf die Takes 01-05 (Abschnitt 7).

- **Verfahren:** 48 Halbtonfilter (F2 bis E6). Jedes steuert Tonhöhe und Lautstärke eines
  eigenen Sägezahn-Oszillators.
- **Ort:** ein globaler Regler `Ensemble` (0-100 %). Die Fläche geht nur in den Effektweg des
  ersten aktiven Pedals, bei Parallel in beide, nie in das trockene Signal. Das entspricht dem
  Hall-Eingang beim Cloudburst.
- **Kennlinie:** 0 = aus, 100 = forte, dazwischen quadratisch (63 % = das gemessene mp). Die
  Takes 06-09 könnten das noch an die Kennlinie des Pedals anpassen.
- 0 % muss bitgleich zum heutigen Klang sein, alte Projekte laden mit 0 %.
- Die Sprünge des Sägezahns werden geglättet (polyBLEP), sonst entsteht Aliasing.

Passt, wenn (Streuung aus Take 03/04 geht vor): Teiltonpegel höchstens 2 dB, Einschwingzeit
höchstens 20 % Abweichung, und im Blindvergleich mit Gitarre keine klare Zuordnung.

Grenze: Elderglass hat einen anderen Hall als das Cloudburst. Angeglichen wird die Fläche,
nicht der ganze Pedalklang.

## 7. Ergebnisse (Takes 01-05, 20.12.2026)

Was das Pedal macht (Tone 12 Uhr, Decay, Pre-Delay und Mod 0):

| Frage | Ergebnis |
|---|---|
| E1 | Sägezahn: Teiltöne mit 1/n bis über den 70., samt Grundton. Bei -18 dBFS liegt die Oktave 8 dB unter dem Eingang. |
| E2 | Leise linear, laut gesättigt: etwa 1 / (1 + Pegel / -18 dBFS). Gezupfte Akkorde sprechen für eine gemeinsame Kompression aller Bänder. |
| E3 | Schnell. Der Hall allein braucht schon 100 ms bis 50 %, mit Ensemble sind es 120-140 ms. |
| E4 | Der Ton selbst ist exakt gestimmt. Daneben klingt eine um 5 Cent verstimmte Kopie, vermutlich aus den Nachbarbändern. Die Phasen sind von Take zu Take verschieden. |
| E5 | Ein Band pro Halbton, 12 pro Oktave, auf A = 440 Hz. Aktiv von MIDI 40,6 bis 88,6, also F2 bis E6. Das tiefe E (82 Hz) liegt knapp darunter und klingt 15 dB leiser. |
| E7 | forte ist 8 dB lauter als das eingestellte mp, bei gleicher Klangfarbe. |
| E8 | Das Pedal bildet vor Ensemble und Hall die Mono-Summe. |

Der Hall steht bei Mod 0 still (Take 02 zeigt keine Seitenbänder).

Modell gegen Pedal (forte), durch den in Take 02 gemessenen Hall gerechnet, Original darin
mit Faktor 0,25 wie am Pedal:
- Klavierstück (Mondscheinsonate, 75 s), nur die Fläche: 87 Hz bis 1,4 kHz höchstens 1,2 dB
  daneben, über 2 kHz 2-3 dB zu laut, unter 87 Hz 5 dB zu leise.
- Dauertöne: Teiltöne 2-16 meist unter 1 dB daneben, die höchsten Töne 2-5 dB zu leise,
  der tiefste 5 dB zu leise. Pegelreihe bis 1,4 dB daneben.
- Gezupfte Töne: über 1 kHz im Mittel etwa 3 dB zu laut, beim tiefen E 4-6 dB.
- Zweiklänge: Das Modell ist sauberer als das Pedal.

In der Klavieraufnahme waren die Pedal-Ausgänge vertauscht (Faktor 0,25 ergab sich nur über
Kreuz). Der Verkabelungstest mit Pedal kann das nicht erkennen, weil das Pedal mono summiert.

Diese Werte gelten vor dem Tiefpass der Fläche (3,2 kHz). Er gleicht aus, dass der Hall des
Cloudburst dunkler ist als unserer: bei 4 / 10 kHz -10 / -30 dB gegen -4 / -12 dB in
Reverse-Programm II. In dunkleren Programmen (IV, Granular) klingt die Fläche etwas dumpfer
als am Pedal.

Übernommen: Auf forte geht das Originalsignal nur mit Faktor 0,25 (-12 dB) in den Hall.
Das ist die phasengleiche Messung aus Rauschen und Sweep in Take 03 und 04; die frühere Angabe
von 4-6 dB war falsch, weil der Grundton der Fläche mitgezählt wurde. Der Regler in Elderglass
senkt das Original im Hallweg ebenso ab, stufenlos von 0 dB (0 %) bis -12 dB (100 %), der
trockene Anteil bleibt gleich. Der Verlauf dazwischen ist gewählt, nicht gemessen. Sind beide
Pedale in Reihe aktiv, gilt das nur für das erste. Nicht nachgebildet: das Aliasing.

Noch offen: `plucks` (E6) genauer, Takes 06-10, Hörvergleich mit Gitarre.
