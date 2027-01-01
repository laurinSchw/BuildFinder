# Build Finder für Path of Exile 2

[English version](README.md)

Du wählst einen Skill und eine Klasse, der Build Finder sucht dafür die stärksten Supports, Auren, Passives und Items. Den fertigen Build siehst du direkt auf der Seite wie in Path of Building 2, mit Passivbaum, Items, Skills und allen Werten.

Das ist die Neufassung vom 28.12.2026. Vom alten Programm wurde kein Code übernommen, nur das Wissen darüber, was schiefgegangen ist.

**Stand:** Er sucht 244 Skills mit allen 27 Klassen: Zauber, Angriffe, Totems und Diener. Zauber können auch durch Gems wie Cast on Critical ausgelöst werden. Er kann auch einen vorhandenen Build verbessern, auch einen mit Dienern. Welche Mechaniken er kennt und was noch fehlt, steht in `docs/MECHANICS.md`. Was du über die Zahlen wissen solltest, steht in `docs/PROBLEMS.md` (Englisch).

## Einrichten

Braucht Windows und Python 3.12 oder neuer, sonst nichts. Path of Building 2 gehört in den Ordner `pob` und ist nicht Teil dieses Repos. Falls er fehlt:

```powershell
git clone --depth 1 --branch v0.28.0 https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2.git pob
```

## Path of Building

Gerechnet wird mit dem echten [Path of Building 2](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2) der Path of Building Community (MIT-Lizenz, Copyright (c) 2016 David Gowor). Es läuft unverändert in eigenen Prozessen, der Build Finder stellt ihm Builds ein und liest die Ergebnisse. Sein Code liegt nicht in diesem Repo. Eine kleine Funktion in `view.lua`, die Bögen im Passivbaum berechnet, folgt der Formel aus dessen `PassiveTree.lua`.

## Starten

`Build finder.cmd` doppelklicken. Auf der Seite einen Skill wählen und „Find a build“ drücken. Der Build öffnet sich, sobald die Suche fertig ist. „Save“ legt ihn links unter „Saved builds“ ab, „Copy import code“ kopiert ihn für Path of Building.

Ohne Seite geht es auch, in PowerShell:

```powershell
python -m buildfinder search "Comet" --level 90 --effort quick
```

Einen fremden Build nach denselben Regeln messen (Datei mit Import-Code oder gespeicherter Build):

```powershell
python -m buildfinder measure build.txt
```

`--classes "Titan,Lich"` sucht nur diese Klassen, `--without "Mageblood"` ohne ein bestimmtes Unique.

## Der Weg bis dahin

Der Reiter **Levelling** zeigt, ab welchem Level der Skill überhaupt benutzbar ist, was man bis dahin spielt und wann man wechselt. Für etwa acht Level stehen dort die Gems, die Passives in der Reihenfolge, in der man sie nimmt, und worauf man bei der Ausrüstung achtet, jeweils mit eigenem Import-Code.

## Den besten Skill für eine Klasse finden

Auf der Seite „Any skill: find a strong one for this class“ ankreuzen und nur die Klasse wählen. Oder in PowerShell den Skill weglassen:

```powershell
python -m buildfinder search --classes "Titan" --effort quick
```

Erst bekommen alle Skills der Klasse einen kurzen Blick, die besseren mehr Arbeit, und der Sieger eine normale Suche. Der Guide nennt auch die nächstbesten. Die haben viel weniger Arbeit bekommen, ihre Zahlen sind deshalb zu niedrig. Skills, die nur stark sind, wenn etwas anderes sie auslöst, können durchfallen.

## Eigenen Build verbessern

Auf der Seite „Improve mine“ wählen, den Import-Code aus Path of Building einfügen und „Improve my build“ drücken. Oder in PowerShell, mit einer Datei, in der der Code steht, oder einem gespeicherten Build:

```powershell
python -m buildfinder improve build.txt --effort quick
```

Heraus kommt eine kurze Liste von Änderungen, die beste zuerst, jeweils mit dem Gewinn an Schaden und effektivem Leben. Jede baut auf denen darüber auf, man kann also überall aufhören. Dazu gibt es den Import-Code des verbesserten Builds.

- **Bleibt gleich:** Klasse, Ascendancy, Level und Hauptskill. Eigene Items zählen mit ihren echten Werten.
- **Neue Items** müssen die Grenzen unten einhalten.
- **Diener:** Beschwört der Hauptskill Diener, zählt der Schaden aller Diener zusammen, und freies Spirit wird mit weiteren gefüllt. Dateien aus dem Spiel nennen immer nur einen Diener pro Sorte und kein Monster für Spectres. Beides kannst du vorher in Path of Building eintragen.
- **Was das Programm nicht versteht, bleibt, wie es ist.** Ascendancy-Passives, Keystones und eigene Uniques, die Path of Building nicht mitzählt, tauscht es nicht aus. Bei anderen Passives steht es dabei.
- **Eine Änderung kann Schaden kosten**, wenn der Build unter einem Mindestwert liegt, zum Beispiel unter 20.000 effektivem Leben auf Level 90. Die Liste sagt, wofür sie gut ist.
- **Dauer:** `quick` misst 60.000 Builds, `normal` 200.000, `deep` 600.000. Mit 5 Prozessen dauerte `quick` vier Minuten, mit 6 Prozessen `normal` zehn bis zwölf.

## Budget und Grenzen für Ausrüstung

`--budget` legt fest, was ein Build kosten darf:

| Stufe | Höchstens pro Unique, Lineage-Support, Rune oder Salbung | Gute Affixe pro seltenem Item |
|---|---|---|
| `cheap` | 1 Divine | 1 |
| `medium` (voreingestellt) | 10 Divine | 2 |
| `high` | 100 Divine | 3 |
| `any` | Keine Grenze, auch Dinge ohne bekannten Preis | 5 |
| `--price 25` | Eine eigene Grenze | 2, oder mit `--good` eine eigene Zahl |

`--no-uniques` lässt Uniques ganz weg, `--hard-to-buy` erlaubt auch solche, die kaum jemand verkauft. `--exotic` erlaubt auch Runeforged- und Runemastered-Basen sowie Ringe und Gürtel aus dem Genesis-Baum, die schwer zu bekommen sind. Alle Schalter zeigt `py -3 -m buildfinder search --help`. Auf der Seite stehen sie unter „Options“, der Browser merkt sich deine Wahl.

Sonst gilt:

- **Zu selten:** Ein Unique braucht mindestens 50 Angebote. Bei gewürfelten Eigenschaften müssen rechnerisch mindestens 10 davon genau die gewünschten haben. Ein Megalomaniac mit einem bestimmten Passiv geht also, mit zwei bestimmten nicht.
- **Seltene Items:** höchstens fünf nützliche Affixe mit mittleren Werten, nie die beste Stufe. Als gut zählen die zweit- und drittbeste Stufe, der Rest ist ab der viertbesten. Hat ein Affix weniger als sechs Stufen, zählt nur die zweitbeste als gut.
- **Ohne Preis:** Was auf poe.ninja keinen Preis hat, ist nicht erlaubt.

`--total 50` begrenzt, was der ganze Build zusammen kosten darf. Den Preis seltener Items schätzen wir dabei nach ihren guten Affixen, denn niemand kennt ihn. Die Tabelle dazu steht im [englischen README](README.md#budget-and-gear-limits). `--league "Standard"` nimmt die Preise einer anderen Liga, `py -3 -m buildfinder leagues` zeigt alle.

Die Preise gelten ohne diese Angabe für die aktuelle Softcore-Liga und werden höchstens einmal am Tag geholt. Ohne Internet gelten die letzten weiter. Der Guide nennt sie mit Datum und für jedes Unique über 1 Divine eine günstige Alternative.

## Testen

```powershell
python run_tests.py
python run_tests.py engine
```

Der erste Befehl prüft alles am kleinen erfundenen Spiel, dessen beste Lösung bekannt ist. Der zweite prüft gegen das echte Path of Building. Tests und Suchen benutzen höchstens ein Viertel des Prozessors. Mehr geht mit `$env:BUILDFINDER_WORKERS = "16"` vor dem Befehl, jeder Prozess braucht bis zu 1 GB Arbeitsspeicher.

## Aufbau

| Datei | Aufgabe |
|---|---|
| `model.py` | Ein Build als unveränderlicher Wert |
| `treegraph.py` | Wege und Zusammenhang im Passivbaum |
| `realism.py` | Regeln gegen Zahlen, die im Spiel nicht erreichbar sind |
| `packs.py` | Wie schnell ein Build Gruppen von Monstern tötet, für Maps |
| `evaluator.py` | Bewertet Builds, merkt sich Ergebnisse, nutzt mehrere Prozesse |
| `prices.py` | Holt die Preise von poe.ninja und trägt sie in die Spieldaten ein |
| `money.py` | Was ein ganzer Build kostet, mit der Schätzung für seltene Items |
| `gamedata.py` | Was die Suche über Gems, Items und Passives wissen muss |
| `search/` | Die Suche: Supports, Buffs, Baum, Ausrüstung und der Gesamtablauf |
| `check.py` | Unabhängige Regelprüfung, teilt absichtlich keinen Code mit der Suche |
| `watch.py` | Zeigt im Terminal, wie weit Suchen sind: `python -m buildfinder watch` |
| `guide.py` | Schreibt den Guide |
| `levelling.py` | Der Weg von Level 1 bis zum fertigen Build |
| `jobs.py`, `server.py`, `page.html` | Suchaufträge und die Seite im Browser |
| `engine/` | Einzige Verbindung zu Path of Building: `host.py` startet es ohne Fenster, `bridge.lua` stellt Builds ein und liest Zahlen, `game.py` bereitet die Spieldaten auf, `view.lua` holt die Ansicht für die Seite |
| `docs/guides/` | Fertige Guides der neuen Version |
| `reference/` | Vier Guides der alten Version samt Builds, als Vergleich |

## So sucht er

1. Die gewählte Klasse wird mit jedem Startplan kurz probiert. Hast du mehrere gewählt, gilt das für jede.
2. Die bessere Hälfte bekommt doppelt so viel Rechenzeit, immer wieder, bis wenige übrig sind.
3. Bei den Finalisten wird ein Teil herausgerissen oder etwas erzwungen (Unique, Keystone, Buff, andere Waffe) und der Rest darum herum neu angepasst. Am Anfang darf er von einem etwas schwächeren Build aus weitersuchen, der beste bleibt immer gespeichert.
4. Zum Schluss geht er beim besten Build der Reihe nach durch alle Plätze, Supports, Auren und Passives, bis nichts mehr besser wird.

Die Wertung ist Schaden mal Wurzel aus effektivem Leben. Mit `--for maps` zählt statt des Schadens an einem Boss, wie viel Leben Gruppen von Monstern pro Sekunde wirklich verlieren, der Weg zur nächsten Gruppe eingerechnet. Wem Schaden oder Überleben wichtiger ist, stellt das ein. Fehlende Attribute kosten Punkte, ebenso jeder Punkt unter den Mindestwerten. Die sind alle wählbar, voreingestellt sind:

- **Feuer, Kälte und Blitz:** 75 %, das normale Maximum.
- **Chaosresistenz:** 0 %.
- **Effektives Leben:** 20.000 ab Level 90, darunter entsprechend weniger.

Verfehlt ein Build einen davon, steht es im Guide ganz oben.
