# Build Finder für Path of Exile 2

Du nennst einen Skill, der Build Finder sucht dafür die stärkste Klasse, Supports, Passives und Ausrüstung und schreibt einen Guide mit Import-Code für Path of Building 2.

Das ist die Neufassung vom 28.12.2026. Vom alten Programm wurde kein Code übernommen, nur das Wissen darüber, was schiefgegangen ist.

**Stand:** Er sucht Zauber und Angriffe, die man selbst benutzt (183 Skills), mit allen 27 Klassen. Diener, Trigger, Totems und einiges mehr fehlen noch, siehe `docs/TODO.md`. Was du über die Zahlen wissen solltest, steht in `docs/PROBLEME.md`.

## Einrichten

Braucht Windows und Python 3.12 oder neuer, sonst nichts. Path of Building 2 gehört in den Ordner `pob` und ist nicht Teil dieses Repos. Falls er fehlt:

```powershell
git clone --depth 1 --branch v0.28.0 https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2.git pob
```

## Starten

`Build finder.cmd` doppelklicken. Oder in PowerShell:

```powershell
python -m buildfinder search "Comet" --level 90 --effort quick
```

Einen fremden Build nach denselben Regeln messen (Datei mit Import-Code oder gespeicherter Build):

```powershell
python -m buildfinder measure build.txt
```

`--classes "Titan,Lich"` sucht nur diese Klassen, `--without "Mageblood"` ohne ein bestimmtes Unique.

## Budget

`--budget` legt fest, was ein einzelnes Unique, ein Lineage-Support oder eine Rune höchstens kosten darf:

| Stufe | Höchstens pro Item |
|---|---|
| `cheap` | 1 Divine |
| `medium` (voreingestellt) | 10 Divine |
| `any` | jeder Preis |
| `none` | keine Uniques, der Rest zu jedem Preis |

Die Preise kommen von poe.ninja (aktuelle Softcore-Liga) und werden höchstens einmal am Tag geholt. Ohne Internet gelten die letzten weiter. Was dort keinen Preis hat, ist mit `cheap` und `medium` nicht erlaubt. Der Guide nennt die Preise mit Datum und für jedes Unique über 1 Divine eine günstige Alternative.

## Testen

```powershell
python run_tests.py
python run_tests.py engine
```

Der erste Befehl prüft alles am kleinen erfundenen Spiel, dessen beste Lösung bekannt ist. Der zweite prüft gegen das echte Path of Building. Tests und Suchen benutzen höchstens ein Viertel des Prozessors. Mehr geht mit `$env:BUILDFINDER_WORKERS = "16"` vor dem Befehl, jeder Prozess braucht etwa 0,5 GB Arbeitsspeicher.

## Aufbau

| Datei | Aufgabe |
|---|---|
| `model.py` | Ein Build als unveränderlicher Wert |
| `treegraph.py` | Wege und Zusammenhang im Passivbaum |
| `realism.py` | Regeln gegen Zahlen, die im Spiel nicht erreichbar sind |
| `evaluator.py` | Bewertet Builds, merkt sich Ergebnisse, nutzt mehrere Prozesse |
| `prices.py` | Holt die Preise von poe.ninja und trägt sie in die Spieldaten ein |
| `gamedata.py` | Was die Suche über Gems, Items und Passives wissen muss |
| `search/` | Die Suche: Supports, Buffs, Baum, Ausrüstung und der Gesamtablauf |
| `check.py` | Unabhängige Regelprüfung, teilt absichtlich keinen Code mit der Suche |
| `guide.py` | Schreibt den Guide |
| `jobs.py`, `server.py`, `page.html` | Suchaufträge und die Seite im Browser |
| `engine/` | Einzige Verbindung zu Path of Building: `host.py` startet es ohne Fenster, `bridge.lua` stellt Builds ein und liest Zahlen, `game.py` bereitet die Spieldaten auf |
| `docs/guides/` | Fertige Guides der neuen Version |
| `reference/` | Vier Guides der alten Version samt Builds, als Vergleich |

## So sucht er

1. Jede Klasse wird mit jedem Startplan kurz probiert.
2. Die bessere Hälfte bekommt doppelt so viel Rechenzeit, immer wieder, bis wenige übrig sind.
3. Bei den Finalisten wird ein Teil herausgerissen oder etwas erzwungen (Unique, Keystone, Buff, andere Waffe) und der Rest darum herum neu angepasst. Am Anfang darf er von einem etwas schwächeren Build aus weitersuchen, der beste bleibt immer gespeichert.

Die Wertung ist Schaden mal Wurzel aus effektivem Leben. Fehlende Resistenzen und Attribute kosten Punkte.
