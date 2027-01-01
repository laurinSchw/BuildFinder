# Build Finder: Arbeitsnotiz für Claude

Sucht für Path of Exile 2 zu einem Skill und einer Klasse den stärksten Build. Gerechnet wird mit dem echten, unveränderten
Path of Building 2 (PoB, v0.28.0) in eigenen Prozessen. Reines Python ab 3.12 ohne Pakete, dazu Lua für die Brücke und eine
einzelne HTML-Seite.

Bedienung steht in `README.md`. Diese Datei sagt, wie der Code zusammenhängt und worauf man beim Ändern achten muss.

## Zuerst wissen

- **Das echte PoB läuft nur unter Windows.** `engine/lua.py` lädt `lua51.dll` mit `os.add_dll_directory`. In einer
  Linux-Umgebung (Claude in der Cloud) geht nur das erfundene Testspiel, auch wenn man `pob/` klont.
- **„0 groups failed“ bei den Engine-Tests heißt nichts, wenn darunter SKIPPED steht.** Ohne PoB werden sie übersprungen.
  Änderungen an `engine/`, vor allem `bridge.lua`, sind unter Linux also ungetestet. Das dem Nutzer immer sagen und ihn
  `py -3 run_tests.py engine` unter Windows laufen lassen.
- Nicht im Repo (`.gitignore`): `pob/`, `guides/` (Ergebnisse des Nutzers), `cache/` (Spieldaten und Preise).

## Befehle

```bash
BUILDFINDER_WORKERS=4 python3 run_tests.py      # schnelle Tests, 4 Kerne: etwa 1 Minute, mit einem Prozess 3
python3 run_tests.py engine                     # braucht PoB, also Windows
python3 run_tests.py all
python3 -m unittest tests.test_realism          # eine Datei
# das ganze Programm mit dem erfundenen Spiel, ohne PoB:
BUILDFINDER_BACKEND=tests.world:backend python3 -m buildfinder skills
BUILDFINDER_BACKEND=tests.world:backend python3 -m buildfinder serve --no-browser --folder /tmp/bf
```

Unterbefehle von `python -m buildfinder`: `serve` (Port 8765), `search`, `improve`, `measure`, `watch`, `skills` und intern
`work <ordner>`. Unter Windows `py -3` statt `python3`.

| Variable | Wirkung |
|---|---|
| `BUILDFINDER_WORKERS` | Anzahl Prozesse, sonst ein Viertel der Kerne. Mit PoB bis zu 1 GB je Prozess |
| `BUILDFINDER_BACKEND` | `modul:funktion` statt PoB |
| `BUILDFINDER_POB` | anderer Ordner für PoB |

## Ablauf einer Suche

```
server.py / __main__.py -> jobs.run(ordner)                      (improving.run beim Verbessern)
  backend.load()      -> Backend: GameData, Engines, export, picture, reimport
  search/finder.py    -> erzeugt Builds
    Evaluator(build)  -> Engine.measure: text.py -> host.py -> bridge.lua -> PoB  = Facts
                      -> realism.judge(Facts, Goal)                               = Verdict (dps, ehp, score)
  check.check()       -> unabhängige Regelprüfung
  jobs.verify()       -> neu messen und den eigenen Import-Code laden, beides muss dieselben Zahlen geben
  guide.write()       -> guide.md, dazu build.json und view.json
```

Ein Auftrag ist ein Ordner in `guides/` und die einzige Wahrheit: `request.json`, `state.json`, `progress.log`, `best.json`,
bei Fehlern `error.log`. Die Dateien `stop` und `saved` sind Schalter.

## Wo was steht

| Datei in `buildfinder/` | Inhalt |
|---|---|
| `model.py` | `Build`, `Group` (Gem mit Supports), `Item`, `Affix`, `Goal`. Unveränderlich, `with_*` gibt Kopien, `key` ist der Cache-Schlüssel |
| `gamedata.py` | `GameData`: was die Suche wählen darf, Budgets, Grenzen für Affixe und Uniques |
| `treegraph.py` | Wege im Passivbaum |
| `realism.py` | `Source`, `Facts`, `judge`. Eine kleine Funktion je Regel, `SOURCE_RULES`, Mindestwerte, Wertung |
| `evaluator.py` | Merkt sich Urteile, verteilt auf Prozesse |
| `check.py` | Zweite, eigene Umsetzung aller Regeln |
| `importer.py`, `improving.py` | Fremden Build einlesen, Auftrag „Improve mine“ |
| `prices.py`, `uniques.py`, `pobcode.py` | Preise von poe.ninja, Texte der Uniques, Import-Codes |
| `jobs.py`, `server.py`, `page.html`, `watch.py` | Aufträge, lokale Seite, Fortschritt im Terminal |
| `engine/__init__.py` | Prozesse, Messung -> `Facts`, geschätzte Obergrenzen wie `USES` und `SLOW` |
| `engine/game.py` | PoB-Daten -> `GameData`, Listen der erlaubten und gesperrten Skills und Startpläne |
| `engine/bridge.lua` | Alles in PoB: `bf_extract`, `bf_measure`, `bf_save`, `bf_measure_xml`, `bf_read_xml`. 3.100 Zeilen, mit `grep -nE '^(local )?function'` orientieren |
| `engine/view.py`, `view.lua` | Ansicht für die Seite |
| `search/core.py` | `State`, `Search`, `Locks`, Budget in gemessenen Builds |
| `search/finder.py` | Gesamtablauf: Startpläne, Halbierung, `Moves` (Umbauten), `settle`/`tidy` (geordneter Schlussdurchgang) |
| `search/supports.py`, `buffs.py`, `tree.py`, `gear.py`, `army.py` | Je ein Teil des Builds |
| `search/home.py`, `improve.py`, `changes.py` | Nur beim Verbessern: Preis je Änderung, Liste der Schritte |

`tests/world.py` ist das erfundene Spiel mit bekannter bester Lösung. `tests/player.py` liefert dafür den Build eines Spielers.

## Regeln, die nicht brechen dürfen

- **Nur `engine/` kennt PoB.** `search/` sieht nur `GameData` und den Evaluator.
- **`check.py` teilt absichtlich keinen Code mit der Suche.** Eine neue Regel kommt an beide Stellen, getrennt geschrieben.
  Nicht zusammenlegen, auch wenn es doppelt aussieht.
- **Gleicher Build, gleiche Zahl**, egal in welcher Reihenfolge und mit wie vielen Prozessen. Das Budget zählt Messungen statt
  Sekunden, `BATCH` ist fest, Zufall kommt nur aus `Search.rng`.
- **Builds nie verändern**, immer einen neuen machen.
- **Dieselben Regeln für eigene und fremde Builds.**
- **PoB ist oft zu großzügig, und die Suche findet jeden seiner Fehler.** Ein überraschend hoher Wert ist erst einmal ein
  Verdacht. Korrekturen gehören in `realism.py` oder `bridge.lua`, im Zweifel vorsichtig, und müssen im Guide erscheinen.
- **Dateien, die mehrere Prozesse benutzen**, mit `files.swap_in` schreiben und mit `files.patient` lesen.
- **poe.ninja höchstens einmal am Tag fragen**, nur nach Preisen. Keine Namen oder Dateien echter Charaktere ins Repo.

## Was zu einer Änderung gehört

1. Ein eigener Test. Fertig ist etwas erst, wenn er und alle alten bestehen.
2. Neue Mechanik: Suche, `check.py`, Test und eine Zeile in `docs/MECHANICS.md`.
3. Neue Annahme, PoB-Fehler oder eigener Fehler: eine Zeile in `docs/PROBLEME.md`.
4. Ändert sich die Bedienung, `README.md` und `README.de.md` zusammen anpassen.

Stil: Code, Kommentare und Commits auf einfachem Englisch. Kommentare sagen, warum etwas so ist. Commit-Titel beschreiben, was
jetzt gilt. `docs/PROBLEME.md` und `docs/TODO.md` sind deutsch, `MECHANICS.md` und `VALIDATION.md` englisch.

## Weiterarbeiten

- Reihenfolge der nächsten Schritte: `docs/ROADMAP.md`. Offene Punkte: `docs/TODO.md`, fehlende Mechaniken nach Reihenfolge: `docs/MECHANICS.md`, „Still missing“.
- Vor Änderungen an Zahlen `docs/PROBLEME.md` lesen: geschätzte Werte und bekannte PoB-Fehler stehen dort mit Begründung.
- `docs/VALIDATION.md` vergleicht mit echten Charakteren. Kein Build ist im Spiel getestet.
- `docs/guides/` sind Beispiele der jetzigen Version. `reference/` stammt von der alten und ist nicht direkt vergleichbar.
