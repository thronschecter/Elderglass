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

## 3. Aufbau

Wie beim Lore ([PLAN.md](../LoreP2/PLAN.md), Abschnitt 3), mit dem Cloudburst zwischen
Send 2 und Return 2. QC auf 48 kHz, DAW geschlossen, Pegel danach nicht mehr ändern.

Am Pedal:
- I/O-Schalter hinten auf **mono**, normale TS-Kabel.
- **Decay 0, Pre-Delay 0, Mod 0, Mix 100, Tone 12 Uhr.** Pedal an, LED leuchtet.
- Freeze und Infinite aus, kein Expression-Pedal.

Auch bei Decay 0 bleibt ein kurzer Hall. Take 02 misst ihn, und die Auswertung rechnet ihn
heraus. Dafür müssen Tone, Decay und Mix in allen Takes gleich stehen (außer Decay in Take 10).

## 4. Takes

Ein Take dauert 2:26 min. Fett = Kernpaket, rund 10 min reine Laufzeit.

| Take | Ensemble | Level | Decay | Zweck |
|---|---|---|---|---|
| **01** | - | - | - | Patchkabel statt Pedal |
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

Aufnehmen: `record.bat` starten, Take wählen, Start. Wie beim Lore-Messplatz.

## 5. Auswertung

```
python evaluate.py
```

Schreibt `report/report.md` mit Teiltonpegeln (E1, E7), Pegelreihe (E2), Zeiten (E3),
Verstimmung (E4), Zweiklängen (E5) und Sweep-Bildern. `plucks` (E6) ist für den Vergleich
mit unserem Modell gedacht und wird noch nicht ausgewertet.

Geprüft mit simulierten Takes (48 Bänder, Teiltöne 2-8, Hall, 24 Bit, Versatz): Die
Teiltonpegel stimmen auf 0,1 dB. Das gilt nur, wenn der Hall bei Mod 0 stillsteht. Bewegt
er sich trotzdem, zeigen das Take 04 und die Streuung in der Schwebungstabelle.

## 6. Umsetzung im Plugin

Eine vorläufige Fassung ist eingebaut (`Source/DSP/Ensemble.h`). Verfahren und Ort stehen,
alle Zahlen in `EnsembleTuning` sind geschätzt: Teiltonpegel, Bandlage und -breite,
Ein- und Ausschwingen, Reglerkurve. Nach der Messung werden nur diese ersetzt, sofern das
Pedal nicht grundsätzlich anders arbeitet (z. B. Schwebung, E4).

- **Verfahren:** 48 komplexe Bandfilter. Je Band wird die Phase vervielfacht
  (z^n / |z|^(n-1)), das ergibt den n-ten Teilton mit der Lautstärke des Bandes. Das ist
  unsere Annahme, nicht Strymons veröffentlichtes Verfahren. Es passt zur Beschreibung,
  braucht keine Tonhöhenerkennung und keinen FFT-Block. Verwandt:
  [Thuillier, polyphone Oktave für Gitarre](https://aaltodoc.aalto.fi/items/6fd2cfc9-db61-4b0a-b11f-ea8c2925509f).
- **Ort:** ein globaler Regler `Ensemble` (0-100 %). Die Fläche geht nur in den Effektweg des
  ersten aktiven Pedals, bei Parallel in beide, nie in das trockene Signal. Das entspricht dem
  Hall-Eingang beim Cloudburst.
- **Kennlinie:** 0 = aus, 100 = forte, dazwischen aus den Takes 06-09.
- 0 % muss bitgleich zum heutigen Klang sein, alte Projekte laden mit 0 %.
- Teiltöne oberhalb der halben Abtastrate weglassen, sonst entsteht Aliasing.

Passt, wenn (Streuung aus Take 03/04 geht vor): Teiltonpegel höchstens 2 dB, Einschwingzeit
höchstens 20 % Abweichung, und im Blindvergleich mit Gitarre keine klare Zuordnung.

Grenze: Elderglass hat einen anderen Hall als das Cloudburst. Angeglichen wird die Fläche,
nicht der ganze Pedalklang.
