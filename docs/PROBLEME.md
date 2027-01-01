# Probleme und Vorbehalte

## Gilt heute

- **Kein Build ist im Spiel getestet.** Alle Zahlen kommen aus Path of Building 2 (Version 0.28.0) und unseren Abzügen.
- **„Beste“ heißt beste gefundene.** Die Suche probiert nicht alles. Im erfundenen Testspiel blieb einer von 32 Startwerten bei etwa der Hälfte der besten Wertung hängen. Im echten Spiel lagen drei Suchen mit verschiedenen Startwerten bei Boneshatter bis zu 16 % auseinander, bei Lightning Arrow bis zu 9 %. Für wichtige Skills lohnt es sich, mehrmals zu suchen (`--seed 1`, `--seed 2`).
- **Die neuen Zahlen sind nicht direkt mit den alten Guides vergleichbar.** Die alten nutzten Ringe aus dem Genesis-Baum und Runeforged-Waffen, die hier nicht erlaubt sind.
- **Überraschende Sieger muss man von Hand prüfen.** Die Suche findet auch die Fehler von Path of Building. Die Tabelle unten wächst deshalb weiter.
- **Der Vergleich mit echten Spielern ist klein.** Bei sechs vergleichbaren Skills war unser Build nach Punkten dreimal besser und dreimal schlechter, am schwächsten bei Shattering Palm ([VALIDATION.md](VALIDATION.md)). callyourname lässt sich noch nicht nachrechnen: Von seinem Build sind nur alte Messwerte da (1,87 Mio. DPS ohne Dämonenform, 21.000 EHP).
- **Sehr hohe Werte sind ungeprüft.** Flameblast (7,5 Mio. DPS) und Viper Strike (1,9 Mio.) kommen vor allem aus einem Ignite und aus Gift. Ein Rechenfehler wurde nicht gefunden, im Spiel hat es niemand probiert.
- **Die Preise sind nur ein Anhaltspunkt.** Bei Uniques mit gewürfelten Eigenschaften gilt der Preis des billigsten. Seltene Items haben gar keinen Preis, deshalb gibt es für sie nur die Grenze bei den guten Affixen.
- **poe.ninja bittet Programme um eine Kontaktadresse und um einen eigenen Zwischenspeicher.** Das Programm fragt höchstens einmal am Tag und nennt keinen Kontakt. Wer es an viele Leute weitergibt, sollte das ändern.

## Annahmen, die das Ergebnis verschieben

| Annahme | Wert | Folge |
|---|---|---|
| Radius eines Bosses | 1 m | Bei 0,5 m verlieren Regen-Skills etwa die Hälfte |
| Rolls auf Items | Mitte | Perfekte Ausrüstung echter Spieler bleibt stärker |
| Affixe pro Item | 5, davon je nach Budget 1 bis 3 gute, nie die beste Stufe ab 3 Stufen, Stiefel immer mit Tempo | Geschätzt. Path of Building kennt keine Wahrscheinlichkeiten für Affixe |
| Runeforged-Basen und Eigenschaften aus dem Genesis-Baum | nicht erlaubt | Ringe wie im alten Comet-Guide gibt es nicht |
| Frei gewürfelte Uniques | mindestens 10 passende Angebote, alle Eigenschaften gleich wahrscheinlich | poe.ninja zählt höchstens 10.000 Angebote, bei sehr häufigen ist die Grenze also etwas streng |
| Skills, die einen Frenzy Charge brauchen (Eviscerate, Wind Serpent's Fury) | ein Charge alle 4 Sekunden durch Parieren (Frenzied Riposte), bei Eviscerate drei Treffer pro Charge. Zwischen zwei Einsätzen läuft eine Blutung aus. Kann die Waffe nicht parieren, muss eine in den zweiten Waffensatz, das steht im Guide |
| Der stärkste Ignite und die stärkste Blutung laufen weiter, während der Spieler flucht oder Infusions einsammelt | sie verlieren keine Zeit, nur die Auswahl wird kleiner | Vorher zählte die verlorene Zeit für allen Schaden, das war für Comet mit Ignite zu wenig | Geschätzt, Parieren und Ablenken kann niemand ausrechnen |
| Glory und Combo | 1 Einsatz pro 8 oder 4 Sekunden | Geschätzt, nicht gemessen |
| Living Bomb, Arohongui's Bloodmoon, Flame Breath | feste Obergrenzen | Geschätzt aus dem Gem-Text |
| Infusions einsammeln | 2 Sekunden Weg für drei Stück, in der Zeit fällt kein Schaden an | Geschätzt. Sie liegen unter dem Boss. Vorher zählte jeder Comet als infused, ohne dass es Zeit kostete, das waren bis zu 35 % zu viel |
| Effektives Leben über 40.000 | bringt kaum noch Punkte | Sonst sammelt die Suche Ausweichen statt Schaden |
| Effektives Leben | höchstens 6-mal der mittlere überlebte Treffer | Fängt den alten Fehler mit 372.000 EHP ab |
| Barrage | wiederholt einen Schuss pro Abklingzeit | Path of Building verdoppelt jeden Schuss. Bei hohem Angriffstempo lohnt sich Barrage ohne Frenzy Charges nicht |
| Freezing Mark und Voltaic Mark | 10 Sekunden nach jedem Einfrieren oder Lähmen durch den Hauptskill | Etwas zu streng, wenn ein zweiter Skill den Boss lähmt |
| Perfektes Timing (Perfect Strike, Snipe, Gathering Storm) | gelingt in 75 % der Fälle | Geschätzt |
| Mehrere Fertigkeiten, die nur einen Teil der Zeit helfen | ihre Anteile werden multipliziert | Als kämen sie unabhängig voneinander |
| Minion Pact | zählt nie | Jeder Einsatz kostet einen Diener 150 % des eigenen Lebens, das hält beim Boss keiner aus. Keiner der 35 angesehenen Charaktere benutzt es |
| Pain Offering | 70 % der Zeit | Geschätzt, ein Boss zerstört den Knochenspieß manchmal |
| Lebensflasche | die Hälfte zahlt für Skills, die Leben kosten | Geschätzt, die andere Hälfte muss heilen |
| Sprüche von Triggern | so oft, wie Path of Building es für einen Boss mit Stärke 20 rechnet | Gegen viele Gegner lösen sie öfter aus |
| Mana | muss mit einer gewöhnlichen Manaflasche für etwa 30 Sekunden Dauerfeuer reichen | Alle bekommen dieselbe Flasche. Die Dauer ist geschätzt |
| Skills von Items und Passives | zählen, wenn sie dauerhaft an sind. Für Sigil of Power und Demon Form gibt es eigene Regeln | Alle anderen, die man selbst wirken müsste, zählen nicht |
| Flaschen und Charms in einem eingelesenen Build | bleiben im Build, ihre Wirkung zählt nicht | Path of Building zeigt mehr, wenn sie dort eingeschaltet sind |
| Von Hand eingetippte Modifikatoren und Buffs von Mitspielern in einem eingelesenen Build | zählen nicht | Der Guide sagt es dazu |
| Belohnungen der Kampagne | hat jeder Charakter, auch wenn sie im eingelesenen Build fehlen | Bei neuen Builds wählt die Suche selbst, wo es eine Auswahl gibt |
| Runic Ward als Kosten des Hauptskills (Scouring Flame, Runic Extraction) | nur so viele Einsätze, wie nachwächst. Was übrig bleibt, bekommt Powered by Verisium. Dieses Ward schützt niemanden | Der volle Vorrat am Anfang des Kampfes zählt nicht, das ist etwas zu streng |
| Anzahl der Diener | so viele, wie Spirit bezahlt, Rudel laut Gem, beschworene nach Dauer und Zauberzeit | Die im Build eingetippte Zahl zählt nur bei Dienern, die einzeln Spirit kosten |
| Befehle an Diener | einer pro Sekunde für alle zusammen, jeder erreicht einen Diener | Geschätzt |
| Fähigkeit eines Spectres oder Begleiters | es zählt nur die im Build gewählte. Ist sie nicht seine erste und ohne bekannte Abklingzeit, höchstens alle 4 Sekunden | Was er wirklich benutzt, entscheidet das Spiel. Die 4 Sekunden sind geschätzt |
| Bonebreaker der Skeletal Brutes | alle 8 Sekunden | Geschätzt, braucht einen fast betäubten Gegner |
| Raging Spirits | zwei pro Sekunde, wenn der Build einen Feuerzauber hat, sonst keine | Geschätzt |
| Tote Diener, Opfergaben, Buffs von Spectres | Diener sterben nie, Pain Offering und Buffs sind immer an | Zu großzügig, wenn Diener oft sterben |
| Diener, deren Zahl niemand kennt | zählen 0: Zombies und Bone Constructs beim Boss (brauchen Leichen), Wardbound Minions, Azmerian Swarms, Corpse Beetles, Ancestral Spirits. Diener von Items und Passives nur beim Verbessern eines Builds | Zu streng, zum Beispiel bei Zombies aus Power Charges |
| Mehrere Sorten Diener | alle zusammen. Pain Offering hilft jeder Sorte so viel wie der des Hauptskills | Auf wenige Prozent genau, halbiert die Rechenzeit |
| Spectres und Begleiter in einer Datei aus dem Spiel | Vaal Guard wie bei den zwei starken Charakteren, die wir angesehen haben. Bei Begleitern das stärkste Monster für den Build. Die Datei nennt keins | Steht im Guide. Wer ein anderes hat, wählt es in Path of Building und exportiert neu |
| Anzahl der Diener in einer Datei aus dem Spiel | immer eins pro Sorte, so steht es in der Datei | Wer schon mehr hat, bekommt das Auffüllen trotzdem als Änderung angezeigt. Steht im Guide |
| Mehr reserviertes Spirit, als der Charakter hat | alle Auren aus der Datei zählen, auch die im Spiel ausgeschalteten | Der Schaden vorher ist dann zu hoch. Keine Änderung verschlimmert es |
| Mehr Flüche in der Datei, als gleichzeitig wirken können | erlaubt, aber nicht mehr als vorher | Die Datei sagt nicht, welche benutzt werden |
| Rigwald's Ferocity im zweiten Waffenset | zählt wie im ersten | Der Schaden weicht von der Datei ab, steht im Guide |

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
| Eviscerate zählt ohne Pause, obwohl jeder Einsatz einen Frenzy Charge braucht | Regel `uses` |
| Barrage verdoppelt jeden Schuss, obwohl es nur den nächsten verstärkt | Regel `empowered` |
| Marks wirken immer, auch wenn der Boss nie eingefroren wird | Regel `helper`, Anteil der Zeit aus dem Aufbau |
| Ohne Auslöser zählt ein getriggerter Skill, als würde man ihn selbst benutzen | Gilt als Fehler, Wertung 0 |
| Thunderstorm trifft einmal in 500 Sekunden statt alle 0,5 Sekunden | Wird umgerechnet |
| Totems zählen einzeln und ohne ihre Dauer | Anzahl und Kosten kommen aus dem Skill, der sie aufstellt |
| Nachteile von Supports, die Path of Building nicht kennt | Für neun gibt es eigene Regeln, 60 Supports bleiben draußen |
| „Full DPS“ von Dienern ist Schaden mal eingetippte Zahl, auch wenn der Spirit nicht reicht | Anzahl wird aus dem Build berechnet |
| Ein Spectre kostet immer 50 Spirit und ein Begleiter nichts, solange sein Gem nicht angezeigt wurde | Kosten des Monsters werden gesetzt, Test dazu |
| Supports werden am Gem geprüft statt an dem, was das Monster tut (Controlled Destruction machte den Biss eines Wolfs 41 % stärker) | Es zählen nur Supports, die zur benutzten Fähigkeit passen |
| „Wenn du kürzlich getroffen hast“ für Diener (Emboldening Lead) gilt schon, wenn der Diener trifft | Zählt nur, wenn der Build einen eigenen Schadensskill hat |
| Vier Spectres ohne Angriffszeit greifen 30-mal pro Sekunde an (Firebreather, Riptide, Krell Throatgnasher, Blackbark Demolisher) | Höchstens ein Angriff alle 1,5 Sekunden, geschätzt |
| Explosionen sterbender Diener zählen pausenlos (Minion Instability, Explosive Demise) | Regel `needs` |
| Items und Gems zählen voll, auch wenn dem Charakter Attribute fehlen und er sie gar nicht benutzen kann | Kostet Wertung, und der Guide sagt es. Fehlen sie erst durch die Verbesserung, steht es als Fehler auf der Seite |
| Ein Item braucht mindestens das Level seiner Runen, das rechnet niemand nach | Beim Verbessern nur Runen, die der Charakter schon tragen kann, in Suche und Regelprüfung |
| Kurgal's Leash zählt, als gäbe man ununterbrochen Befehle | Bleibt in der Suche draußen |

| Mit dem Passiv Grasping Wounds (Blood Mage) lebt ein Charakter nach einem tödlichen Treffer weiter, sein EHP war bis zu zehnmal zu hoch. Der Blood Mage gewann dadurch fast jede Suche | Der Treffer ist wieder tödlich, Test mit so einem Build |
| Fallen fliegen so schnell, wie die Hand werfen kann, ihre Abklingzeit zählt nicht (3- bis 10-mal zu viel Schaden) | Höchstens ein Wurf je Abklingzeit, und jeder kostet Mana |
| Bei Ailments zählt der beste aus vielen Treffern, auch wenn der Skill nur selten benutzt werden kann | Regel `roll`: nur so viele Treffer, wie es wirklich gibt |
| Zwei Sceptres gleichzeitig und gemischte Waffenpaare gelten als erlaubt | Erlaubt ist nur, was einer von 248.356 Charakteren auf poe.ninja trägt, die ganze Liste steht im Test |
| Äxte, Klauen und Flegel stehen in den Daten, aber noch nicht im Spiel | Werden nicht angeboten |

## Eigene Fehler und was sie verhindert

| Fehler | Schutz |
|---|---|
| Ladungen, die der Hauptskill verbraucht, zählten trotzdem als vorhanden | Test mit einem Skill, der sie verbraucht |
| Zuerst gab es keine Manaflasche, keine zweite Waffe und nur den ersten Schadensteil jedes Skills. Aufgefallen ist das erst beim Vergleich mit starken Charakteren von poe.ninja | Liste der Mechaniken in MECHANICS.md, Test für jeden Skill, der angeboten wird |
| Eine lange Suche brauchte 9 GB Speicher | Von jeder Messung bleibt nur das Nötige |
| Probierte Buffs blieben im Build | Builds sind unveränderlich |
| Ein Skill von einem Passiv zählte beim ersten Messen nicht mit | Test misst in anderer Reihenfolge und mit neuem Prozess |
| Nach dem Messen eines fremden Builds trug der nächste dessen Ausrüstung | Danach wird alles geleert, Test dazu |
| Support, der nur allein wirkt, blockierte fünf normale | Mehrere Support-Sets nebeneinander, Vergleich mit vollständiger Suche |
| Unique, das zwei Passives gleichzeitig braucht, wurde nie gefunden | Passives werden auch paarweise probiert, Test im erfundenen Spiel |
| Jedes seltene Item hatte fünf Affixe der zweitbesten Stufe, und Megalomaniac genau die zwei besten Passiven. Betraf alle Guides vom 28.12. mittags | Grenzen für gute Affixe und für Angebote, in Suche und Regelprüfung |
| Zwei oder drei „Legacy of“-Runen in einem Build, das Spiel erlaubt nur eine. Betraf die ersten vier Guides | Runen mit gemeinsamem Limit zählen zusammen, in Suche und Regelprüfung |
| Zwei Programme schrieben beim ersten Start dieselbe Datei und eins brach ab | Tausch wird wiederholt, Test mit drei Prozessen |
| Drei verschiedene Two-Stone Rings heißen gleich, das Programm kannte nur einen zufälligen davon | Jede Sorte ist eine eigene Basis, auch bei sieben anderen Namen, Test dazu |
| Bei Spark und Ember Fusillade entschied der Zufall, ob der Gem oder ein gleichnamiger Skill eines Items gemeint war | Der Name meint immer den normalen Gem, drei neu gelesene Spieldaten müssen gleich sein |
| Import-Codes verloren die Auswahl bei Passiven wie Projectile Proximity Specialisation, Path of Building zählte dann alle Versionen | Test für jede Auswahl, und jede Suche lädt ihren eigenen Code zur Probe |
| Das Ergebnis hing davon ab, wie viele Prozesse rechnen | Feste Schrittgröße, Test mit einem und sieben Prozessen |
| Jeder Prozess brauchte über 1 GB, bei 16 lief der Arbeitsspeicher voll | Alte Items werden regelmäßig verworfen, Test dazu |
| Summon Spectre galt als Aura und wurde als Buff angeboten | Diener sind als solche markiert, Test dazu |
| Zweiter Fluch, den das Spiel nicht erlaubt | Harte Regel, Wertung 0 |
| Suche hing bei Klassen mit vielen Zweigen | Festes Budget an Messungen je Schritt |
| Guter Skill oder gute Klasse flog zu früh raus | Schrittweise Halbierung statt fester Vorauswahl |
| Skills, die Stufen aufladen, zählten mit einer Stufe (Flameblast mit 1 von 10) | Alle Stufen, dazu die Zeit nach dem Loslassen, Test dazu |
| Dem Import-Code fehlten Rage, Withered, Ladungen und Infusions. Path of Building zeigte dann viel weniger als wir | Sie stehen als Einstellungen im Code, Test dazu |
| Ein Gem, für den Attribute fehlten, flog sofort raus. Ein Build endete mit einem einzigen Gem und 213 freiem Spirit | Attribute werden umgestellt, bevor der Gem bewertet wird, Test dazu |
| Ein Stab hatte +4 auf Feuer- und +4 auf Kälte-Zauber. Zauber-Affixe zweier Elemente schließen sich im Spiel aus. Betraf von allen fertigen Builds nur Tornado | Regel in Suche und Regelprüfung, Test dazu |
| Die Suche endete mitten im Umbauen, einzelne Plätze waren nicht auf dem besten Stand. Ein geordneter Durchgang brachte bei vier fertigen Builds 33 bis 96 % mehr Punkte | Jede Suche endet jetzt mit diesem Durchgang |
