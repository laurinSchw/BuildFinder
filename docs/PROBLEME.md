# Probleme und Vorbehalte

## Gilt heute

- **Kein Build ist im Spiel getestet.** Alle Zahlen kommen aus Path of Building 2 (Version 0.28.0) und unseren Abzügen.
- **„Beste“ heißt beste gefundene.** Die Suche probiert nicht alles. Im erfundenen Testspiel blieb einer von 32 Startwerten bei etwa der Hälfte der besten Wertung hängen. Im echten Spiel lagen drei Suchen mit verschiedenen Startwerten bei Boneshatter bis zu 16 % auseinander, bei Lightning Arrow bis zu 9 %. Für wichtige Skills lohnt es sich, mehrmals zu suchen (`--seed 1`, `--seed 2`).
- **Die neuen Zahlen sind nicht direkt mit den alten Guides vergleichbar.** Die alten nutzten Ringe aus dem Genesis-Baum und Runeforged-Waffen, die hier nicht erlaubt sind.
- **Überraschende Sieger muss man von Hand prüfen.** Die Suche findet auch die Fehler von Path of Building. Die Tabelle unten wächst deshalb weiter.
- **Der Vergleich mit einem echten Spieler fehlt.** callyourname lässt sich noch nicht nachrechnen: Sein Schaden kommt aus dem Support Doedre's Undoing, solche Skills kann die Suche noch nicht wählen. Von seinem Build sind nur alte Messwerte da (1,87 Mio. DPS ohne Dämonenform, 21.000 EHP).
- **Die Preise sind nur ein Anhaltspunkt.** Bei Uniques mit gewürfelten Eigenschaften gilt der Preis des billigsten. Seltene Items und Salbungen haben gar keinen Preis, gute seltene Items können also teurer sein als alle Uniques zusammen.

## Annahmen, die das Ergebnis verschieben

| Annahme | Wert | Folge |
|---|---|---|
| Radius eines Bosses | 1 m | Bei 0,5 m verlieren Regen-Skills etwa die Hälfte |
| Rolls auf Items | Mitte | Perfekte Ausrüstung echter Spieler bleibt stärker |
| Affixe pro Item | 5, nie die beste Stufe ab 4 Stufen, Stiefel immer mit Tempo | Gleich für alle Builds |
| Runeforged-Basen und Eigenschaften aus dem Genesis-Baum | nicht erlaubt | Ringe wie im alten Comet-Guide gibt es nicht |
| Frei gewürfelte Uniques | eine Eigenschaft weniger als möglich | Niemand findet eins, auf dem alles passt |
| Glory und Combo | 1 Einsatz pro 8 oder 4 Sekunden | Geschätzt, nicht gemessen |
| Living Bomb, Arohongui's Bloodmoon, Flame Breath | feste Obergrenzen | Geschätzt aus dem Gem-Text |
| Effektives Leben über 40.000 | bringt kaum noch Punkte | Sonst sammelt die Suche Ausweichen statt Schaden |
| Effektives Leben | höchstens 6-mal der mittlere überlebte Treffer | Fängt den alten Fehler mit 372.000 EHP ab |
| Mana | muss auf Dauer reichen, Flaschen zählen nicht | Vorsichtig gerechnet |
| Skills von Items und Passives | zählen nur, wenn sie dauerhaft an sind | Sigil of Power eines Stabs zählt zum Beispiel nicht |

## Fehler von Path of Building und was sie verhindert

| Fehler | Schutz |
|---|---|
| Supports, die sich gegenseitig ausschließen, zählen zusammen (Zarokh's Refrain mit Zarokh's Revolt) | Verbot in Suche und Regelprüfung |
| Strahlen und Blitze, die nur andere Gegner treffen, zählen beim Boss mit (Lightning Arrow) | Liste der Schadensteile, die einen einzelnen Gegner treffen |
| Boni wie „wenn du kürzlich nicht kritisch getroffen hast“ zählen immer (Moment of Truth) | Beide Fälle werden gerechnet, der schwächere zählt |
| Schaden, der Kills, Leichen oder einen fehlenden Auslöser braucht | Regel `needs` |
| Sturm zählte als immer da, jeder Blitz als Treffer | Regeln `uptime` und `rain` |
| Jeder Zauber zählt als Einschlag, obwohl nur einer kommt (Arohongui's Bloodmoon) | Regel `uses` |
| Stapel und Zustände, die der Build nie hat (Dämonenform, Dark Whispers, geschwächter Gegner) | Alle Einstellungen aus, Test dazu |
| Arc zahlte nur 4 % seines Manas, Blood Mage sein Leben nicht | Regel `sustain` |
| Seltene Blutung zählte als dauerhaft | Regel `luck` |
| Hammer of the Gods ohne genug Glory | Regel `uses` |
| Nachteile von Supports, die Path of Building nicht kennt | 68 Supports bleiben draußen |

## Eigene Fehler und was sie verhindert

| Fehler | Schutz |
|---|---|
| Probierte Buffs blieben im Build | Builds sind unveränderlich |
| Ein Skill von einem Passiv zählte beim ersten Messen nicht mit | Test misst in anderer Reihenfolge und mit neuem Prozess |
| Nach dem Messen eines fremden Builds trug der nächste dessen Ausrüstung | Danach wird alles geleert, Test dazu |
| Support, der nur allein wirkt, blockierte fünf normale | Mehrere Support-Sets nebeneinander, Vergleich mit vollständiger Suche |
| Unique, das zwei Passives gleichzeitig braucht, wurde nie gefunden | Passives werden auch paarweise probiert, Test im erfundenen Spiel |
| Zwei oder drei „Legacy of“-Runen in einem Build, das Spiel erlaubt nur eine. Betraf die ersten vier Guides | Runen mit gemeinsamem Limit zählen zusammen, in Suche und Regelprüfung |
| Zwei Programme schrieben beim ersten Start dieselbe Datei und eins brach ab | Tausch wird wiederholt, Test mit drei Prozessen |
| Drei verschiedene Two-Stone Rings heißen gleich, das Programm kannte nur einen zufälligen davon | Jede Sorte ist eine eigene Basis, auch bei sieben anderen Namen, Test dazu |
| Bei Spark und Ember Fusillade entschied der Zufall, ob der Gem oder ein gleichnamiger Skill eines Items gemeint war | Der Name meint immer den normalen Gem, drei neu gelesene Spieldaten müssen gleich sein |
| Import-Codes verloren die Auswahl bei Passiven wie Projectile Proximity Specialisation, Path of Building zählte dann alle Versionen | Test für jede Auswahl, und jede Suche lädt ihren eigenen Code zur Probe |
| Das Ergebnis hing davon ab, wie viele Prozesse rechnen | Feste Schrittgröße, Test mit einem und sieben Prozessen |
| Jeder Prozess brauchte über 1 GB, bei 16 lief der Arbeitsspeicher voll | Alte Items werden regelmäßig verworfen, Test dazu |
| Zweiter Fluch, den das Spiel nicht erlaubt | Harte Regel, Wertung 0 |
| Suche hing bei Klassen mit vielen Zweigen | Festes Budget an Messungen je Schritt |
| Guter Skill oder gute Klasse flog zu früh raus | Schrittweise Halbierung statt fester Vorauswahl |
