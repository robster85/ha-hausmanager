# Hausmanager

Haushaltsplaner für Home Assistant: wiederkehrende Aufgaben, eine To-do-Liste pro Person und eine gemeinsame Familienliste, Punkte, Wochenziele mit Sternen, Edelsteine und Level, dazu eine eigene Dashboard-Karte.

*A household chore planner for Home Assistant. The user interface is available in German and English.*

Der Code enthält nur die Mechanik. Personen und Aufgaben legst du in Home Assistant an, über den Dialog „Konfigurieren“, die Pflege-Ansicht der Karte oder über Aktionen. Alle Beispiele hier sind erfunden.

> Status: frühe Version 0.15.0. Eine Wochenplanung ist geplant.

## Installation

**Marketplace:** dieses Repository als benutzerdefiniertes Repository vom Typ „Integration“ hinzufügen, „Hausmanager“ installieren und Home Assistant neu starten.

**Manuell:** den Ordner `custom_components/hausmanager` nach `config/custom_components/` kopieren und Home Assistant neu starten.

Danach unter *Einstellungen → Geräte & Dienste → Integration hinzufügen* „Hausmanager“ wählen. Die Einrichtung braucht keine Eingaben und ist nur einmal möglich.

## Pflegen

Unter *Hausmanager → Konfigurieren*:

| Menüpunkt | Inhalt |
|---|---|
| Person hinzufügen / bearbeiten / entfernen | Name, Kind ja/nein, Farbe, optional eine `person`-Entität. Für die Zuteilung: Anteil an der Hausarbeit, Kalender, Puffer um Termine, Kalender und Stichworte für besondere Tage mit eigenem Anteil. Bei Kindern optional Geburtstag (dann gilt die Alterstabelle) und ein Zu- oder Abschlag. Punkte anzeigen ja/nein |
| Aufgabe hinzufügen / bearbeiten / entfernen | Name, Kategorie, Rhythmus, Dauer, Wochentage, Woche (gerade/ungerade), Tageszeit, wer infrage kommt, feste Zuständigkeit, max. Aufschub, Zeit dafür, nur an Tagen mit Termin in einem Kalender, eigene Pflicht, Punkte (voll, halb, keine), Danke-Satz, Bereich, Hinweis zum Auslöser, Symbol für die Karte, erstmals fällig ab, Folgeaufgaben (danach) mit Wartezeit, nicht an Tagen mit Termin in einem Kalender, nur in bestimmten Monaten, aktiv. Regeln „von außen“ gibt es in der Pflege-Ansicht der Karte |
| Einstellungen | Automatisch zuteilen (ab Werk aus), Anteil nach Alter (Tabelle), Pause für alle über eine Entität und einen Zustand (z. B. ein `input_select` mit „Urlaub“), Pflegen dürfen auch (Benutzer ohne Adminrechte, die Aufgaben auf der Karte pflegen dürfen, z. B. ein Familien-Tablet) |

Aufgaben lassen sich bequemer in der Pflege-Ansicht der Karte anlegen und ändern (siehe unten). Personen, Anteile und Kalender gibt es nur hier.

Die ID einer Person oder Aufgabe entsteht beim Anlegen aus dem Namen und bleibt danach gleich, auch wenn du den Namen änderst. Wer viele Einträge auf einmal anlegen will, nimmt die Aktion `hausmanager.import_data` (Beispiel unten).

Aufgaben auf der Karte pflegen dürfen Admins und die Benutzer, die unter *Einstellungen → Pflegen dürfen auch* ausgewählt sind. Personen und Einstellungen bleiben Admins vorbehalten, ebenso die Aktionen: `set_person`, `remove_person`, `set_task`, `remove_task`, `import_data` und `export_data` lehnen Aufrufe aller anderen Benutzer ab. Automationen und Skripte dürfen sie immer nutzen.

## Entitäten

| Entität | Beschreibung |
|---|---|
| `todo.hausmanager_familie` | Aufgaben ohne feste Person |
| `todo.hausmanager_<person>` | Aufgaben einer Person. Abhaken vergibt Punkte, Zurücksetzen nimmt sie wieder weg |
| `sensor.hausmanager_<person>_punkte` | Punkte gesamt. Attribute siehe unten |
| `button.hausmanager_<aufgabe>` | Pro aktiver Aufgabe mit Rhythmus „Bei Bedarf“: legt die Aufgabe für heute an |

Eine Liste zeigt die fälligen offenen Aufgaben und das, was heute erledigt wurde. Die Familienliste zeigt nur Offenes: Wer dort etwas mit `hausmanager.complete` und `person` abhakt (oder auf der Karte sagt, wer es war), bekommt den Termin samt Punkten auf die eigene Liste, Rückgängig gibt ihn wieder an alle. Abhaken direkt in der Familienliste vergibt keine Punkte, weil offen ist, wer es war. Entitäten für entfernte Personen und Aufgaben verschwinden automatisch.

Attribute des Punkte-Sensors:

| Attribut | Inhalt |
|---|---|
| `week_points`, `week_goal`, `week_full` | Punkte dieser Woche, Wochenziel, voller Anteil (erst darüber zählt Bonus) |
| `week_reached`, `week_stars` | Wochenziel erreicht, Sterne dieser Woche (Ziel plus Bonussterne) |
| `bonus_pot`, `bonus_cap`, `bonus_capped` | Bonustopf in Punkten, höchstens zählender Bonus pro Woche, ob diese Woche voll ist |
| `stars`, `stars_total`, `level` | Sterne der Saison, alle Sterne, Level |
| `gems`, `gem`, `gem_list`, `treasure` | Edelsteine der Saison (Anzahl, höchster, alle), Edelsteine früherer Saisons |
| `season`, `season_week`, `season_weeks` | Saison, ihre laufende Woche, Wochen pro Saison |
| `person`, `child`, `color`, `person_entity` | Angaben zur Person |

## Dashboard-Karte

Die Integration bringt eine eigene Karte mit, die ohne Eintrag unter „Ressourcen“ in jedem Dashboard zur Verfügung steht. Nach einem Update einmal die Seite neu laden. Fehlt die Karte in der App, hilft es, dort den Frontend-Cache zurückzusetzen.

```yaml
type: custom:hausmanager-card
title: Haushalt        # optional, Überschrift
show_on_demand: true   # optional, Kacheln für „bei Bedarf“
pflege: true           # optional, Knopf „Pflege“ für Admins und freigegebene Benutzer
```

Am besten in einer Ansicht vom Typ *Panel*, dann nutzt die Karte die ganze Breite. Sie zeigt oben „Für alle“ mit dem Familienstern, darunter eine Spalte pro Person mit Sternen, Level, Edelstein, einem Ring um das Bild für das Wochenziel und dem Bonustopf, unten die Aufgaben „bei Bedarf“ (ohne Folgeaufgaben, die kommen von selbst). Wochenziel und Bonustopf stehen in Prozent vom eigenen Ziel, nicht in Punkten: 100 % sind für alle gleich viel wert. Die Texte der Karte sind deutsch.

- **Kreis antippen:** abhaken, mit Konfetti, einem Danke (dem Danke-Satz der Aufgabe oder „… erledigt, danke!“), bei Übernommenem „für … übernommen“, dazu Feuerwerk und Hinweis auf Stern, Bonusstern, Edelstein oder Level. Bei „Für alle“ fragt die Karte, wer es war.
- **Familienstern:** Ring in „Für alle“, wie viel der Wochenarbeit alle zusammen geschafft haben. Reine Anerkennung, keine Belohnung.
- **Punkte ausblenden:** Wer im Profil „Punkte anzeigen“ ausschaltet, sieht in der eigenen Spalte keinen Ring, keine Sterne und keine Punkte mehr, und nach dem Abhaken nur das Danke. Gezählt wird weiter.
- **Aufgabe antippen:** wer hat es erledigt, abgeben an eine andere Person oder an alle, auf morgen verschieben, heute überspringen, Zeitaufwand anpassen. Bei Erledigtem: wieder öffnen.
- **Verlauf:** Knopf „Verlauf“ oben (und „Verlauf ansehen“ im Profil): wer wann was erledigt oder übersprungen hat, für diese Woche, letzte Woche oder 4 Wochen (Wochen ab Montag), nach Person gefiltert, mit Minuten je Person. Marken zeigen angepasste Zeit, Übernahmen, „aus Für alle“ und Verspätung; Antippen zeigt Details. Erledigtes bleibt eine Saison (26 Wochen) im Verlauf, auch nachdem der Termin selbst nach 35 Tagen gelöscht ist.
- **Zeitaufwand anpassen:** mit − und + in 5-Minuten-Schritten, nur für diesen einen Termin und höchstens 30 min weniger oder mehr als im Katalog, aber nie unter 5 min. Die Punkte und die Wochenminuten der automatischen Zuteilung gehen mit. Erledigtes lässt sich in der laufenden Woche noch korrigieren; beim nächsten Termin gilt wieder der Katalogwert. Jeder darf das, auch ohne Adminrechte.
- **Gedrückt halten und ziehen:** Aufgabe an eine andere Spalte abgeben. Mit der Maus reicht Ziehen.
- **Heute · Morgen · Übermorgen:** Morgen und Übermorgen zeigen als Vorschau, was dann ansteht. Antippen und eine Person wählen holt die Aufgabe auf heute: Sie zählt mit den Punkten für heute und kommt an ihrem Tag nicht noch einmal. Fest Zugeteiltes zeigt den Namen, tägliche Aufgaben stehen nur als Hinweis darunter. „Zurück auf morgen“ gibt eine vorgezogene Aufgabe wieder ab.
- **Als Nächstes:** Folgeaufgaben, die noch warten, mit Uhrzeit, ab der sie von selbst kommen. Antippen und eine Person wählen (oder automatisch verteilen) macht sie gleich fällig. Nach dem Abhaken nennt der Hinweis, was danach kommt.
- **Profil** (für alle, auch über Bild und Namen einer Spalte): Level, die laufende Woche mit Ziel und Bonustopf, die Saison mit ihren Edelsteinen, Erfolge (Ziel so viele Wochen in Folge geschafft, Wochen mit Stern, erledigte Aufgaben, davon pünktlich), Schatzkiste, ein Balkendiagramm „Punkte pro Woche“ mit Wochenziel und die am häufigsten erledigten Aufgaben der Saison. Dazu zählt, wie oft jemand eine Aufgabe für eine andere Person übernommen hat. Unter „Profil verwalten“ lassen sich Anzeigename, Farbe und „Punkte anzeigen“ ändern; das Bild kommt aus der verknüpften Person in Home Assistant. Ohne Auswahl öffnet „Profil“ die Person des angemeldeten Benutzers.
- **Vorlieben:** eine Bewertungsrunde pro Person, Aufgabe für Aufgabe mit „mag ich“, „egal“ oder „lieber nicht“, danach eine Liste zum Ändern.
- **Länger offen:** Ab 3 Tagen bekommt eine Aufgabe eine Sanduhr, und oben steht, wie viele schon länger warten, ohne Namen.
- **Rückgängig:** jede Aktion lässt sich ein paar Sekunden lang im Hinweis unten zurücknehmen.
- **Punkte-Regeln:** erklärt Wochenziel, Bonustopf, Familienstern, Edelsteine und Level, ohne Punktzahlen einzelner Personen.
- **Pflege** (für Admins und freigegebene Benutzer): alle Aufgaben in Reitern nach Rhythmus (täglich, wöchentlich, alle 2 Wochen, monatlich und seltener, bei Bedarf) oder nach Person (eigene Pflichten, immer diese Person, teilt sich mit anderen, für alle), jeweils mit Anzahl. In einem Reiter stehen die Aufgaben nach Kategorie gruppiert mit den Minuten pro Woche, Pausiertes zugeklappt am Ende. Jede Zeile zeigt wann, wie lange und wer, dazu Zeichen für eigene Pflicht, halbe oder keine Punkte, Kalender, Zeit dafür und Folgeschritt, und einen Schalter zum Pausieren. Die Suche geht über alle Reiter. Das Formular fasst die Aufgabe oben in einem Satz zusammen und nennt den nächsten Termin nach Plan. Darunter stehen Rhythmus, Tage, Tageszeit, Dauer und wer es macht (alle, ein Teil der Familie oder genau eine Person, dann fest). Unter „Mehr Einstellungen“: Kategorie, Bereich, Aufschub, Zeit dafür, nur an Tagen mit Termin in einem Kalender, erstmals fällig ab, eigene Pflicht, Punkte (voll, halb, keine), Danke-Satz, Folgeschritte mit Wartezeit, Notiz, aktiv. Steht eine Aufgabe nach dem Speichern woanders, sagt die Karte es vorher. Neu anlegen, duplizieren und löschen gehen dort auch; Löschen fragt nach, Erledigtes und Punkte bleiben. `pflege: false` blendet den Knopf auf einem Dashboard aus.

Symbole kommen aus dem Feld „Symbol“ der Aufgabe (z. B. `mdi:broom`), ohne Angabe ein Besen. Die Karte bekommt nur Anzeigedaten: Anteile, Kalender und Stichworte für besondere Tage bleiben in der Integration.

## Einkaufskarte

Die Integration bringt eine zweite Karte mit, `custom:hausmanager-einkauf-card`, für das Einkaufen im Laden am Handy. Sie zeigt eine To-do-Liste nach Abteilungen sortiert, hakt mit einem Tippen ab (mit Rückgängig) und sammelt Abgehaktes unter „Im Wagen“. Oben trägt man Neues ein.

Mit einer Mealie-Einkaufsliste liest die Karte Menge, Einheit und das Label des Lebensmittels als Abteilung. Neues trägt sie über `mealie.parse_ingredient` und `mealie.add_ingredient` ein, damit das Label greift. Jede andere To-do-Liste geht auch, dann ohne Abteilungen.

Ohne Verbindung zeigt die Karte den letzten Stand. Was dann abgehakt oder eingetragen wird, holt sie nach, sobald Home Assistant wieder erreichbar ist. Ein Neustart der App ganz ohne Verbindung geht nicht, weil das Dashboard selbst von Home Assistant kommt.

```yaml
type: custom:hausmanager-einkauf-card
entity: todo.beispiel_einkaufsliste
title: Einkauf
mealie_config_entry: 0123456789abcdef   # Eintrags-ID der Mealie-Integration, optional
order:                                  # Abteilungen in Laufreihenfolge
  - Obst & Gemüse
  - Backwaren
  - Milchprodukte
other_label: Sonstiges                  # Einträge ohne Label
actions:                                # optionale Knöpfe oben
  - name: Bestellen
    icon: mdi:cart-arrow-right
    entity: script.beispiel
    confirm: Offene Einträge übertragen?
```

Abteilungen, die nicht in `order` stehen, folgen alphabetisch, „Sonstiges“ steht immer am Ende.

## Rhythmen

| Rhythmus | Fällig |
|---|---|
| Täglich | jeden Tag |
| Wöchentlich | an jedem gewählten Wochentag (ohne Angabe Montag), z. B. Montag bis Freitag |
| Alle 2 Wochen | an den gewählten Wochentagen in geraden oder ungeraden Wochen, fortlaufend gezählt (kein Sprung zum Jahreswechsel, bis Ende 2026 gleich der Kalenderwoche) |
| Monatlich, Quartal, Halbjährlich, Jährlich | gezählt ab der letzten Erledigung, auf Wunsch nur an bestimmten Wochentagen |
| Bei Bedarf | nie von selbst, nur über den Knopf oder `hausmanager.trigger` |

Mit „Erstmals fällig ab“ wird eine Aufgabe vor diesem Tag nie fällig. So lassen sich z. B. monatliche Aufgaben über den Monat verteilen.

**Nur an Tagen mit Termin:** Ist bei einer Aufgabe ein Kalender gewählt, entsteht sie nur an Tagen, an denen dieser Kalender mindestens einen Termin hat (auch ganztägig). Tage ohne Termin fallen aus, z. B. im Urlaub. Die Integration liest dafür die laufende Woche und die nächsten 14 Tage. Ist der Kalender nicht lesbar oder ein Tag weiter weg, gilt der Tag, als gäbe es keinen Filter. Von solchen Kalendern bekommt nur die Pflege-Ansicht etwas zu sehen, und zwar nur, an welchen Tagen etwas eingetragen ist, nie die Termine selbst.

**Zeit dafür:** So viele Tage nach dem Fälligkeitstag gilt ein Termin noch nicht als überfällig. Ein Termin am Montag mit 6 Tagen Zeit steht auf der Karte mit „bis Sonntag“ und ist erst ab dem folgenden Montag überfällig. Ohne Angabe (0) ist er ab dem nächsten Tag überfällig.

Neue Termine entstehen, sobald Home Assistant gestartet ist, und jede Nacht kurz nach Mitternacht. Von jeder Aufgabe gibt es höchstens einen offenen Termin und pro Tag höchstens einen neuen, auch nach einem Neustart. Erledigte Termine werden nach 35 Tagen gelöscht. Ändert sich eine Aufgabe (Pflege, `set_task`, `import_data`), ziehen die Termine von heute gleich mit: Ist sie heute nicht mehr fällig, fällt ihr heutiger Termin weg, solange ihn niemand angefasst hat (von Hand zugeteilt, verschoben, vorgezogen oder erledigt bleibt). Ist sie neu fällig, entsteht der Termin sofort.

## Folgeaufgaben

Manche Arbeit kommt in Schritten. Unter „Danach“ trägt man bei einer Aufgabe ein, welche Aufgaben folgen, und unter „Wartezeit davor“, wann:

| Wartezeit | Die Folgeaufgaben werden fällig |
|---|---|
| 0 | sofort nach dem Abhaken |
| Minuten (bis 7 Tage) | nach dieser Zeit, früher mit Knopf, Aktion oder Karte |
| leer (`null`) | erst, wenn etwas sie freigibt: ihr Knopf, `hausmanager.release` (z. B. aus einer Automation, wenn ein Gerät fertig ist) oder die Karte |

Jedes Abhaken bringt eigene Folgeaufgaben, zwei Durchgänge stehen also zweimal an. Überspringen löst keine Folgeaufgaben aus. Wird das Abhaken rückgängig gemacht, fallen offene und wartende Folgeaufgaben daraus wieder weg. Folgeaufgaben bekommen beim Fälligwerden eine Person wie Aufgaben „bei Bedarf“. Meist sind sie selbst „bei Bedarf“, damit sie nicht auch noch nach Rhythmus kommen. Wartendes überdauert einen Neustart; ist die Zeit inzwischen abgelaufen, wird es gleich nach dem Start fällig.

Beispiel mit erfundenen Daten: Erst wird der Brotbackautomat befüllt, das Auskühlen beginnt, wenn er fertig ist, und eine Stunde danach wird geschnitten.

```yaml
action: hausmanager.import_data
data:
  tasks:
    - name: Brotbackautomat befüllen
      rhythm: on_demand
      duration: 10
      then: [brot_auskuhlen_lassen]
      then_wait: null
    - name: Brot auskühlen lassen
      rhythm: on_demand
      duration: 5
      then: [brot_schneiden]
      then_wait: 60
    - name: Brot schneiden
      rhythm: on_demand
      duration: 5
```

In der Automation, die das Ende des Geräts erkennt, genügt dann:

```yaml
action: hausmanager.release
data:
  task_id: [brot_auskuhlen_lassen]
```

Nennt `release` mehrere Aufgaben, wird nur fällig, was davon gerade wartet. Wartet nichts, passiert nichts.

## Von außen

Aufgaben können auf Zustände in Home Assistant reagieren, ohne eigene Automation. Jede Aufgabe hat bis zu acht Regeln:

| Feld | Bedeutung |
|---|---|
| `effect` | `set`: die Aufgabe wird fällig (nur bei „bei Bedarf“; bei Folgeaufgaben, die warten, wird stattdessen die wartende fällig). `resolve`: ein offener Termin hat sich von selbst erledigt |
| `entity` | die Entität, deren Zustand zählt |
| `to` / `from` | Zustandswechsel nach bzw. von einem Wert (eins von beiden oder beide) |
| `below` / `above` | statt Zustand: Zahl fällt unter bzw. steigt über den Wert (strikt) |
| `for_minutes` | so lange muss der neue Zustand mindestens anhalten (0 bis 1440) |
| `label` | kurzer Grund, die Karte zeigt ihn am Termin (bis 40 Zeichen) |

Wechsel aus oder nach `unknown`, `unavailable` oder leer zählen nicht, ein Neustart löst also nichts aus. Ein Termin, der schon offen ist, wird nicht doppelt angelegt.

Hat sich ein Termin von selbst erledigt, ist er ohne Person und ohne Punkte erledigt. Zwölf Stunden lang fragt die Karte „Wer war's?“: wer sich meldet, bekommt die Punkte (`hausmanager.claim`). Danach bleibt er ohne Punkte erledigt.

```yaml
action: hausmanager.set_task
data:
  name: Beispiel ausräumen
  rhythm: on_demand
  duration: 10
  rules:
    - effect: set
      entity: sensor.beispiel_geraet
      to: fertig
      label: Gerät fertig
    - effect: resolve
      entity: sensor.beispiel_geraet
      to: läuft
```

Außerdem:

- **Nicht an Tagen mit Termin** (`skip_calendar`): An Tagen mit einem Termin im genannten Kalender (z. B. freie Tage) ist die Aufgabe nicht fällig. Ist der Kalender nicht erreichbar, gilt die Aufgabe wie sonst.
- **Nur in bestimmten Monaten** (`months`, 1 bis 12): sonst ruht die Aufgabe.
- **Aussetzen** (`hausmanager.suspend`, `until` optional, einschließlich): eine Aufgabe ruht (ohne Enddatum pausiert, mit Enddatum erstmals wieder fällig am Tag danach). Eine Person bekommt nichts zugeteilt, ihre eigenen Pflichten ruhen, ihr Offenes geht an die anderen; die Ziele bleiben, wie sie sind. Ohne Aufgabe und Person gilt eine Pause für alle: Es kommen keine neuen Termine dazu, und die Tage zählen nicht zum Wochenziel (eine ganze Woche Pause ist eine Woche ohne Ziel). `hausmanager.resume` beendet das Aussetzen.
- **Pause für alle über einen Zustand:** In den Einstellungen eine Entität und einen Zustand wählen. Solange die Entität diesen Zustand hat, gilt die Pause für alle.

## Zuteilung

Wer einen Termin bekommt, entscheidet sich in dieser Reihenfolge:

1. **Fest:** die feste Zuständigkeit der Aufgabe, sonst die einzige Person, die infrage kommt.
2. **Von Hand:** mit `hausmanager.assign` oder beim Auslösen mit Person. Daran ändert die Automatik danach nichts mehr, auch nicht an einer Zuteilung zur Familienliste.
3. **Automatisch** (unter *Konfigurieren → Einstellungen*, ab Werk aus): Unter denen, die infrage kommen und Zeit haben, bekommt den Termin, wer in dieser Woche im Verhältnis zum eigenen Anteil am wenigsten hat. Gezählt werden die Minuten von offen Zugeteiltem und Erledigtem. Lange Aufgaben werden zuerst verteilt.
4. Sonst bleibt der Termin auf der Familienliste.

Die Automatik läuft beim Einschalten, nach dem Anlegen neuer Termine und mit `hausmanager.auto_assign`. Ein Anteil von 0 % heißt: nie automatisch.

**Zeit** hat, wer in keinem der eigenen Kalender einen Termin im Zeitfenster der Tageszeit hat. Der Puffer der Person (z. B. für Wege) kommt vor und nach jedem Termin dazu. Ganztägige Termine zählen nicht, Aufgaben ohne Tageszeit prüfen keinen Kalender. Bei Aufgaben „bei Bedarf“ zählen die nächsten zwei Stunden.

| Tageszeit | Zeitfenster |
|---|---|
| Morgens | 6:30–9:00 |
| Nachmittags | 14:00–18:00 |
| Abends | 18:00–21:00 |

**Vorlieben:** Jede Person kann Aufgaben mit „mag ich“, „egal“ oder „lieber nicht“ bewerten (auf der Karte unter „Vorlieben“ oder mit `hausmanager.set_preference`). Die Automatik rechnet das Verhältnis aus Wochenlast und Anteil mal einen Faktor: 0,8 für „mag ich“, 1,0 für „egal“, 1,3 für „lieber nicht“. Die Faktoren einer Person werden auf ihren Durchschnitt 1 gebracht. Vorlieben ändern also nur, welche Aufgaben jemand bekommt, nicht wie viele: Wer alles mit „lieber nicht“ bewertet, bekommt genauso viel wie vorher. Die Wochenlast bleibt die Hauptregel. Bewerten lässt sich nur, was die Automatik der Person geben kann.

**Besondere Tage:** Pro Person lassen sich ein Kalender und Stichworte angeben. Steht an einem Tag ein Termin darin, dessen Titel eines der Stichworte enthält, gilt an diesem Tag ein anderer Anteil, angegeben in Prozent des normalen (z. B. 50 % an Tagen nach einem Nachtdienst). Groß- und Kleinschreibung spielen keine Rolle.

Anteile, Kalender und Stichworte erscheinen in keiner Entität und in keinem Attribut.

## Punkte und Belohnungen

Belohnt wird, wer seinen Teil schafft, nicht wer am meisten macht. Alle Ziele hängen am eigenen Anteil, deshalb haben Kinder mit kleinem Anteil dieselbe Chance auf Sterne und Edelsteine.

- **Punkte:** 1 Punkt pro angefangene 5 Minuten Dauer, mindestens 1. Punkte sind nur Spielwährung. Pro Aufgabe lässt sich das Gewicht einstellen: *voll*, *halb* (zählt wie die halbe Dauer) oder *keine* (bleibt als Aufgabe mit Haken, gibt keine Punkte und zählt nicht ins Wochenziel). So bleiben z. B. Erinnerungen auf der Karte, ohne das Ziel zu verschieben.
- **Anteil nach Alter:** Hat ein Kind einen Geburtstag eingetragen, kommt sein Anteil aus einer Tabelle, die für alle Kinder gleich gilt (ab Werk 6:20, 8:25, 10:30, 12:40, 14:50, 16:60, also z. B. 25 % ab 8 Jahren; jünger als die erste Stufe gilt die erste). Der Anteil steigt am Geburtstag von selbst, mitten in der Woche zählt der Durchschnitt der Tage. Ein Zu- oder Abschlag (−50 bis +50) passt ihn je Kind an, z. B. −5 bei langen Wegen. Die Tabelle steht unter *Konfigurieren → Einstellungen*. Ohne Geburtstag gilt der Anteil von Hand.
- **Wochenarbeit:** Zu Wochenbeginn rechnet die Integration aus, wie viele Punkte in der Woche anfallen: alle Aufgaben mit festem Rhythmus plus der Tagesdurchschnitt der Aufgaben „bei Bedarf“ aus den letzten 4 Wochen.
- **Voller Anteil** einer Person: Wochenarbeit × eigener Anteil / Summe aller Anteile, besondere Tage eingerechnet, plus die eigenen Pflichten der Person. Der Anteil an der Wochenarbeit steht dann für die ganze Woche fest.
- **Eigene Pflicht:** eine Aufgabe mit fester Zuständigkeit, die nur diese Person betrifft. Sie zählt nicht zur Wochenarbeit aller, sondern kommt mit ihren Punkten nur auf den vollen Anteil dieser Person. Die Automatik rechnet sie bei der Verteilung der übrigen Aufgaben nicht an. Eigene Pflichten rechnet die Integration laufend: Bis heute zählen die Termine, die es tatsächlich gab (Übersprungenes nicht), ab morgen der Plan. Kommt eine eigene Pflicht unter der Woche dazu, zählt sie also erst ab ihrem ersten Tag.
- **Wochenziel:** 90 % des vollen Anteils. Erreicht gibt es einen Stern, einmal pro Woche.
- **Bonustopf:** Punkte über dem vollen Anteil, pro Woche höchstens ein halbes Wochenziel. Liegt ein ganzes Wochenziel im Topf, gibt es einen Bonusstern, der Rest bleibt drin.
- **Saison:** 26 Wochen. Wochen ohne fällige Aufgaben zählen nicht mit. Alle 6 Sterne der Saison gibt es einen Edelstein: Rubin, Saphir, Smaragd, Amethyst, Topas, Diamant. Wer jede Woche sein Ziel schafft, hat am Ende den Amethyst, Topas und Diamant gibt es nur mit Bonussternen. Zum Saisonende wandern die Edelsteine in die Schatzkiste (`treasure`), dann beginnt die Reihe neu.
- **Familienstern:** Liegen die Wochenpunkte aller zusammen mindestens bei der Summe ihrer Wochenziele, gibt es beim Wochenabschluss einen Stern für die Familie. Wer wie viel beigetragen hat, spielt keine Rolle. Der Stern ist reine Anerkennung, es hängt keine Belohnung daran. Familiensterne zählen je Saison.
- **Übernommen:** Hakt jemand einen Termin ab, der einer anderen Person zugeteilt war, zählt das im Profil als „für andere übernommen“. Was von der Familienliste kommt, zählt nicht.
- **Neue Saison:** `hausmanager.new_season` beendet die laufende Saison sofort (Edelsteine in die Schatzkiste, Sterne der Saison, Bonustopf und Familiensterne auf 0), z. B. für einen Neustart mit geänderten Regeln. Level und Sterne insgesamt bleiben.
- **Level:** zählt alle Sterne, auch über Saisons hinweg. Jedes Level braucht einen Stern mehr als das vorige: Level 2 bei 2 Sternen, 3 bei 5, 4 bei 9, 5 bei 14 …
- Es wird nie etwas abgezogen. Gezählt wird ab dem ersten Start dieser Version, die erste Woche ab diesem Tag.
- **Profil-Zähler:** Jede abgeschlossene Woche kommt mit Punkten, Ziel und Stern in den Verlauf der Person (bis zu 52 Wochen). Erledigte Aufgaben zählen je Saison mit, ebenso, wie viele davon pünktlich waren (am Fälligkeitstag oder innerhalb der Zeit dafür), und je Aufgabe. Zum Saisonende beginnen diese Zähler neu, die Summe über alle Saisons bleibt. Beim ersten Start füllt die Integration die Zähler aus den gespeicherten Terminen.

Beispiel mit erfundenen Zahlen: Fallen in einer Woche 130 Punkte an und haben Alex 100 % und Kim 30 %, ist Alex' voller Anteil 100 Punkte (Ziel 90, Bonus über 100 bis 45 Punkte) und Kims 30 Punkte (Ziel 27, Bonus über 30 bis 14 Punkte).

## Aktionen

| Aktion | Zweck |
|---|---|
| `hausmanager.complete` | Termin abhaken, optional durch eine andere Person. Von der Familienliste aus wandert er zu dieser Person |
| `hausmanager.undo` | Abhaken samt Punkten oder Überspringen rückgängig machen. Bei einem offenen Termin: das letzte Verschieben oder das Vorziehen zurücknehmen |
| `hausmanager.postpone` | Termin um Tage verschieben, bis zum Maximum der Aufgabe |
| `hausmanager.set_duration` | Zeitaufwand nur für diesen Termin (`minutes`, ±30 min, nicht unter 5 min; leer oder 0 = Katalogwert). Erledigtes nur in der laufenden Woche, die Punkte gehen mit |
| `hausmanager.skip` | Termin auslassen, ohne Punkte. Für den Rhythmus zählt er wie erledigt |
| `hausmanager.assign` | Termin von Hand einer Person oder der Familienliste zuteilen. Die Automatik lässt ihn danach in Ruhe. Mit `manual: false` gilt er wieder als automatisch zugeteilt |
| `hausmanager.trigger` | Aufgabe jetzt anlegen (z. B. aus einer Automation), optional für eine Person; gibt `occurrence_id` zurück. Wartet die Aufgabe als Folgeaufgabe, wird stattdessen diese fällig |
| `hausmanager.release` | Wartende Folgeaufgaben jetzt fällig machen: eine bestimmte (`occurrence_id`) oder alle wartenden der genannten Aufgaben (`task_id`), optional für eine Person; gibt `released` zurück |
| `hausmanager.pull` | Aufgabe, die in den nächsten Tagen ansteht (`day`, ohne Angabe der nächste Tag bis eine Woche voraus), auf heute vorziehen, optional für eine Person. An ihrem Tag entsteht dann kein neuer Termin. Tägliche Aufgaben gehen nicht. Gibt `occurrence_id` zurück |
| `hausmanager.resolve` | Offenen Termin als von selbst erledigt schließen, ohne Person und Punkte: einen bestimmten (`occurrence_id`) oder alle offenen der genannten Aufgaben (`task_id`); gibt `resolved` zurück |
| `hausmanager.claim` | Von selbst Erledigtes innerhalb von 12 Stunden einer Person gutschreiben (`occurrence_id`, `person`) |
| `hausmanager.suspend` / `resume` | Eine Aufgabe (`task_id`), eine Person (`person`) oder ohne beides alle aussetzen, optional bis `until`; `resume` hebt das auf |
| `hausmanager.set_preference` | Vorliebe einer Person für eine Aufgabe setzen: `like`, `neutral` oder `dislike` |
| `hausmanager.generate` | Fällige Termine sofort erzeugen |
| `hausmanager.auto_assign` | Offene Termine ohne Person jetzt verteilen, auch wenn die Automatik aus ist; gibt `assigned` zurück |
| `hausmanager.set_person` / `remove_person` | Person anlegen, ändern oder entfernen |
| `hausmanager.set_task` / `remove_task` | Aufgabe anlegen, ändern oder entfernen. Beim Entfernen fallen offene und wartende Termine weg, Erledigtes bleibt für die Wochenpunkte |
| `hausmanager.import_data` | Viele Personen und Aufgaben anlegen oder ändern, alles oder nichts |
| `hausmanager.export_data` | Alle Daten als Antwort ausgeben |
| `hausmanager.new_season` | Die laufende Saison jetzt beenden (nur Admins) |

`set_person` und `set_task` ändern einen bestehenden Eintrag, wenn `person_id` bzw. `task_id` angegeben ist oder der Name schon existiert. Sonst legen sie einen neuen an.

Beispiel mit erfundenen Daten:

```yaml
action: hausmanager.import_data
data:
  persons:
    - name: Alex
      calendars: [calendar.alex]
      load_calendar: calendar.alex_dienstplan
      load_keywords: [Nachtdienst]
      load_share: 50
    - name: Kim
      child: true
      color: "#ff9800"
      birthday: "2016-05-03"
      share_offset: -5
      calendars: [calendar.kim]
      buffer: 30
  tasks:
    - name: Briefkasten leeren
      rhythm: daily
      duration: 5
      eligible: [kim]
    - name: Vogelhäuschen auffüllen
      rhythm: on_demand
      duration: 5
      trigger_hint: Futter leer
      icon: mdi:bird
    - name: Fahrräder prüfen
      rhythm: monthly
      duration: 30
      weekdays: [sat]
      max_postpone_days: 7
      start: "2027-01-09"
    - name: Beispiel werktags
      rhythm: weekly
      duration: 15
      weekdays: [mon, tue, wed, thu, fri]
      default_assignee: kim
      own_duty: true
      point_weight: none
      deadline_days: 1
      day_calendar: calendar.beispiel
    - name: Beispiel Danke
      rhythm: weekly
      duration: 20
      thanks: Danke, jetzt ist alles wieder frei!
```

## Events

| Event | Daten |
|---|---|
| `hausmanager_task_completed` | `occurrence_id`, `task_id`, `task`, `person`, `points`, `from_family` (von der Familienliste übernommen), `helped_for` (für wen übernommen, sonst leer), `thanks` (Danke-Satz der Aufgabe), `fireworks`, `gems` (gerade erreichte Edelsteine). Wenn eine Person abgehakt hat, zusätzlich `total` (Punkte gesamt), `week_points`, `goal`, `full` (voller Anteil), `capped` / `was_capped` (Bonus dieser Woche jetzt / vorher schon voll), `gained` (neue Sterne), `reached` (Wochenziel gerade erreicht), `bonus_star` (gerade einen Bonusstern bekommen), `bonus_pot`, `stars` (Sterne der Saison), `level`, `level_up` und `day_done` (eigene Liste für heute leer). `fireworks` ist wahr bei Wochenziel, Bonusstern oder leerer Liste |
| `hausmanager_task_undone` | `occurrence_id`, `task_id` |
| `hausmanager_task_released` | `occurrence_id`, `task_id`, `task`, `person`: eine Folgeaufgabe ist fällig geworden, z. B. für eine Nachricht an die Person |
| `hausmanager_task_resolved` | `occurrence_id`, `task_id`, `task`, `assignee`, `claim_until`: ein Termin hat sich von selbst erledigt |

`hausmanager_task_completed` enthält außerdem `follow_ups`: die Folgeaufgaben, die dabei entstanden sind, mit `status` (`open` oder `waiting`), `ready_at` und `assignee`.

Damit lassen sich Effekte auf dem Dashboard oder Ansagen auslösen.

Für die Karte gibt es Websocket-Befehle, die jeder angemeldete Benutzer nutzen darf: `hausmanager/board/subscribe` schickt die Anzeigedaten sofort und nach jeder Änderung (auch `upcoming`, die Vorschau auf morgen und übermorgen, und `waiting`, die wartenden Folgeaufgaben), `hausmanager/complete` (`occurrence_id`, `person`) hakt ab und gibt dieselben Daten wie das Event zurück, `hausmanager/claim` (`occurrence_id`, `person`) schreibt von selbst Erledigtes gut, `hausmanager/preferences` liefert für die Bewertungsrunde pro Person die Aufgaben mit ihrer Vorliebe. `hausmanager/profiles/subscribe` schickt fürs Profil je Person den Stand, den Verlauf der Saison (Punkte, Ziel und Stern je abgeschlossener Woche), die Zähler und die am häufigsten erledigten Aufgaben, `hausmanager/profile/update` (`person_id`, `name`, `color`, `show_points`) ändert Anzeigename, Farbe und ob Punkte angezeigt werden. Das Board enthält außerdem `family` (Familienstern: Punkte und Ziel aller zusammen, Prozent, Sterne, die letzte Woche), `age_rule` (ob die Alterstabelle gilt) und je Person `week_percent` und `show_points`. Geburtstage und Anteile stehen nicht darin. Anteile, Kalender und Stichworte gibt es dort nicht.

Ob der Benutzer pflegen darf, steht im Board unter `can_maintain`. Die Pflege-Ansicht nutzt drei Befehle nur für Admins und freigegebene Benutzer: `hausmanager/catalog/subscribe` schickt alle Aufgaben mit ihren Einstellungen (dazu Personen nur mit Name und Farbe sowie die Bereiche), `hausmanager/task/save` legt eine Aufgabe an (ohne `task_id`, die ID entsteht aus dem Namen und überschreibt nie eine vorhandene) oder ändert sie (mit `task_id`, auch nur einzelne Felder), `hausmanager/task/remove` löscht sie.

## Daten

Alles bleibt lokal in Home Assistant, im Speicher der Integration (`.storage/hausmanager.data`), und ist in Backups enthalten. `hausmanager.export_data` gibt auch den Wochenstand aus (`score`: Beginn der Zählung, letzte ausgewertete Woche, Saison, Ziele der laufenden Woche). Die Datei nicht von Hand bearbeiten, sondern die Aktionen oder den Dialog nutzen.

## Entwicklung

```bash
pip install -r requirements_test.txt
pytest
ruff check . && ruff format --check .
```

Tests und Beispiele verwenden nur erfundene Daten.
