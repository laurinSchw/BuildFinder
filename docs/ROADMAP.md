# Roadmap

Stand 01.01.2027. Ein Vorschlag für die Reihenfolge, keine Termine. Einzelne Punkte stehen in [TODO.md](TODO.md), fehlende
Mechaniken in [MECHANICS.md](MECHANICS.md), bekannte Fehler in [PROBLEME.md](PROBLEME.md).

**Leitlinie:** erst den Zahlen trauen können, dann die Suche verbessern, dann Neues anbauen. Jede neue Funktion baut auf den
Zahlen auf.

**PC** heißt: braucht das echte Path of Building, also Windows. **Cloud** heißt: geht mit dem erfundenen Testspiel.

| Etappe | Ergebnis | Wo |
|---|---|---|
| 1. Zahlen absichern | Wir wissen, wie gut die jetzige Version ist | PC und im Spiel |
| 2. Suche verlässlicher | Ein Lauf reicht, auch unter Level 65 | Cloud, Kontrolle am PC |
| 3. Mehr einstellen | Mindestwerte und Gesamtbudget auf der Seite | Cloud |
| 4. Neue Fragen | Bester Skill für eine Klasse, Karten, Levelweg | beides |

## 1. Zahlen absichern

- [ ] **Vergleich mit echten Charakteren wiederholen (PC).** Die acht Suchen in [VALIDATION.md](VALIDATION.md) liefen vor dem
  geordneten Schlussdurchgang, der bei vier fertigen Builds 33 bis 96 % mehr Punkte brachte. Die Tabelle beschreibt also nicht
  mehr die jetzige Suche. *Fertig, wenn* alle acht mit einem festen Commit neu gemessen sind.
- [ ] **Shattering Palm klären (PC).** Dort war die Suche am weitesten zurück (10 gegen 94 Mio. Punkte). Mit Budget `high` suchen
  und den Charakter mit `improve` verbessern. *Fertig, wenn* bekannt ist, wie viel am Budget liegt und wie viel an der Suche.
- [ ] **Flameblast und Viper Strike prüfen (im Spiel).** Ihre hohen Werte kommen aus einem Ignite und aus Gift, niemand hat sie
  probiert. *Fertig, wenn* ein Test im Spiel sie bestätigt oder ein Fehler in PROBLEME.md steht.
- [ ] **Prüfen, ob Path of Building auch unter Linux läuft (Cloud).** Heute lädt `engine/lua.py` eine Windows-DLL. Mit einem LuaJIT
  für Linux könnten Engine-Tests überall laufen. Ob die übrigen mitgelieferten DLLs ersetzbar sind, ist offen. Erst ein kurzer
  Versuch, bei Problemen streichen.
- [ ] **Tests bei jedem Push (Cloud).** Es gibt noch keine automatische Prüfung. Die schnellen Tests brauchen mit vier Prozessen etwa
  eine Minute.

## 2. Suche verlässlicher

- [ ] **Gewöhnliche Suche unter Level 65.** Die Seite erlaubt Level ab 20, aber die Suche nimmt dort Runen, die der Charakter noch nicht
  tragen kann, und unter 52 Stiefel, die die Regelprüfung ablehnt. Beim Verbessern stimmt es schon (`Search.item_level`).
  Das ist der einzige bekannte Fehler, den Nutzer heute direkt treffen, deshalb zuerst.
- [ ] **Streuung neu messen (PC).** Vor dem Schlussdurchgang lagen Suchen mit verschiedenen Startwerten bis zu 16 %
  auseinander. Drei Startwerte für vier Skills. *Ziel:* höchstens 5 %.
- [ ] **Falls das Ziel verfehlt wird: mehrere Startwerte in einem Auftrag**, der beste gewinnt. Gleiche Eingabe muss weiter das
  gleiche Ergebnis geben.

## 3. Mehr einstellen

- [ ] **Mindestwerte auf der Seite.** `Goal` kennt sie schon, sie fehlen in `jobs.Request`, auf der Seite und in der Kommandozeile.
- [ ] **Obergrenze für den ganzen Build** statt nur pro Item. Muss in die Suche und getrennt davon in `check.py`. Seltene Items haben
  keinen Preis, die Summe gilt also nur für den Rest, und der Guide muss das sagen.

## 4. Neue Fragen

- [ ] **Bester Skill für eine Klasse.** Geht erst nach Etappe 1: Fehlt eine Mechanik, ist nur dieser eine Skill zu niedrig, und die
  Rangliste wäre falsch. Zuerst grob über alle Skills, dann wenige gründlich.
- [ ] **Wertung für Karten.** „Normale Monster“ kann man wählen, aber gewertet wird weiter der Schaden an einem Gegner. Fläche und
  Tempo zählen nicht. Braucht zuerst eine Entscheidung, was ein guter Kartenbuild ist.
- [ ] **Levelweg.** Braucht die Suche unter Level 65 aus Etappe 2.
- [ ] **Skills, deren Schaden aus einem Support kommt**, wie bei callyourname (Doedre's Undoing). Sein vollständiger Build fehlt noch,
  ohne ihn lässt sich das Ziel von 90 % nicht prüfen.

## Nebenbei

- **Fehlende Mechaniken** in der Reihenfolge von MECHANICS.md. Bei Punkt 1 und 3 steht
  nirgends, wie schnell oder wie lange etwas wirkt. Das müsste jemand im Spiel messen.
- **Neue Version von Path of Building oder des Spiels** geht vor allem anderen: Engine-Tests, dann die Listen in `engine/game.py`
  und die Annahmen in PROBLEME.md durchgehen.
- **Vor einer Weitergabe an viele Leute:** Kontakt und Zwischenspeicher für poe.ninja, siehe PROBLEME.md.

## Kommt nicht

Runeforged-Basen, Eigenschaften aus dem Genesis-Baum, Timeless Jewels und der Rest der Liste „Stays out, and why“ in
MECHANICS.md. Das ist begründet entschieden.
