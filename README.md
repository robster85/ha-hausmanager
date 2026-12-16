# Hausmanager

Haushaltsplaner für Home Assistant: wiederkehrende Aufgaben, eine To-do-Liste pro Person und eine gemeinsame Familienliste, Punkte, Level und Belohnungen beim Abhaken.

*A household chore planner for Home Assistant. The user interface is available in German and English.*

Der Code enthält nur die Mechanik. Personen und Aufgaben legst du in Home Assistant an, über den Dialog „Konfigurieren“ oder über Aktionen. Alle Beispiele hier sind erfunden.

> Status: frühe Version 0.2.1. Vorlieben, eine Wochenplanung und eine Dashboard-Karte mit Effekten sind geplant.

## Installation

**Marketplace:** dieses Repository als benutzerdefiniertes Repository vom Typ „Integration“ hinzufügen, „Hausmanager“ installieren und Home Assistant neu starten.

**Manuell:** den Ordner `custom_components/hausmanager` nach `config/custom_components/` kopieren und Home Assistant neu starten.

Danach unter *Einstellungen → Geräte & Dienste → Integration hinzufügen* „Hausmanager“ wählen. Die Einrichtung braucht keine Eingaben und ist nur einmal möglich.

## Pflegen

Unter *Hausmanager → Konfigurieren*:

| Menüpunkt | Inhalt |
|---|---|
| Person hinzufügen / bearbeiten / entfernen | Name, Kind ja/nein, Farbe, optional eine `person`-Entität. Für die Zuteilung: Anteil an der Hausarbeit, Kalender, Puffer um Termine, Kalender und Stichworte für besondere Tage mit eigenem Anteil |
| Aufgabe hinzufügen / bearbeiten / entfernen | Name, Kategorie, Rhythmus, Dauer, Wochentag, Kalenderwoche, Tageszeit, wer infrage kommt, feste Zuständigkeit, max. Aufschub, Bereich, Hinweis zum Auslöser, aktiv |
| Einstellungen | Automatisch zuteilen (ab Werk aus) |

Die ID einer Person oder Aufgabe entsteht beim Anlegen aus dem Namen und bleibt danach gleich, auch wenn du den Namen änderst. Wer viele Einträge auf einmal anlegen will, nimmt die Aktion `hausmanager.import_data` (Beispiel unten).

## Entitäten

| Entität | Beschreibung |
|---|---|
| `todo.hausmanager_familie` | Aufgaben ohne feste Person |
| `todo.hausmanager_<person>` | Aufgaben einer Person. Abhaken vergibt Punkte, Zurücksetzen nimmt sie wieder weg |
| `sensor.hausmanager_<person>_punkte` | Punkte gesamt. Attribute: `level`, `week_points`, `gems`, `gem_list`, `color`, `child`, `person_entity` |
| `button.hausmanager_<aufgabe>` | Pro aktiver Aufgabe mit Rhythmus „Bei Bedarf“: legt die Aufgabe für heute an |

Eine Liste zeigt die fälligen offenen Aufgaben und das, was heute erledigt wurde. Abhaken auf der Familienliste vergibt keine Punkte, weil offen ist, wer es war. Dafür `hausmanager.complete` mit `person` nutzen oder die Aufgabe vorher zuteilen. Entitäten für entfernte Personen und Aufgaben verschwinden automatisch.

## Rhythmen

| Rhythmus | Fällig |
|---|---|
| Täglich | jeden Tag |
| Wöchentlich | am gewählten Wochentag (ohne Angabe Montag) |
| Alle 2 Wochen | am gewählten Wochentag in geraden oder ungeraden Kalenderwochen |
| Monatlich, Quartal, Halbjährlich, Jährlich | gezählt ab der letzten Erledigung, auf Wunsch nur an einem bestimmten Wochentag |
| Bei Bedarf | nie von selbst, nur über den Knopf oder `hausmanager.trigger` |

Neue Termine entstehen, sobald Home Assistant gestartet ist, und jede Nacht kurz nach Mitternacht. Von jeder Aufgabe gibt es höchstens einen offenen Termin und pro Tag höchstens einen neuen, auch nach einem Neustart. Erledigte Termine werden nach 35 Tagen gelöscht.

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

**Besondere Tage:** Pro Person lassen sich ein Kalender und Stichworte angeben. Steht an einem Tag ein Termin darin, dessen Titel eines der Stichworte enthält, gilt an diesem Tag ein anderer Anteil, angegeben in Prozent des normalen (z. B. 50 % an Tagen nach einem Nachtdienst). Groß- und Kleinschreibung spielen keine Rolle.

Anteile, Kalender und Stichworte erscheinen in keiner Entität und in keinem Attribut.

## Punkte und Belohnungen

- 1 Punkt pro angefangene 5 Minuten Dauer, mindestens 1
- alle 10 Punkte: Feuerwerk (`fireworks: true` im Event)
- alle 50 Punkte: ein Edelstein (Rubin, Saphir, Smaragd, Amethyst, Topas, Diamant, dann wieder von vorn)
- Level = 1 + Punkte / 100 (abgerundet)

Punkte sind nur Spielwährung.

## Aktionen

| Aktion | Zweck |
|---|---|
| `hausmanager.complete` | Termin abhaken, optional durch eine andere Person |
| `hausmanager.undo` | Abhaken rückgängig machen, samt Punkten |
| `hausmanager.postpone` | Termin um Tage verschieben, bis zum Maximum der Aufgabe |
| `hausmanager.skip` | Termin auslassen, ohne Punkte. Für den Rhythmus zählt er wie erledigt |
| `hausmanager.assign` | Termin von Hand einer Person oder der Familienliste zuteilen. Die Automatik lässt ihn danach in Ruhe |
| `hausmanager.trigger` | Aufgabe jetzt anlegen (z. B. aus einer Automation), optional für eine Person; gibt `occurrence_id` zurück |
| `hausmanager.generate` | Fällige Termine sofort erzeugen |
| `hausmanager.auto_assign` | Offene Termine ohne Person jetzt verteilen, auch wenn die Automatik aus ist; gibt `assigned` zurück |
| `hausmanager.set_person` / `remove_person` | Person anlegen, ändern oder entfernen |
| `hausmanager.set_task` / `remove_task` | Aufgabe anlegen, ändern oder entfernen |
| `hausmanager.import_data` | Viele Personen und Aufgaben anlegen oder ändern, alles oder nichts |
| `hausmanager.export_data` | Alle Daten als Antwort ausgeben |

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
      share: 40
      calendars: [calendar.kim_schule]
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
    - name: Fahrräder prüfen
      rhythm: monthly
      duration: 30
      weekday: sat
      max_postpone_days: 7
```

## Events

| Event | Daten |
|---|---|
| `hausmanager_task_completed` | `occurrence_id`, `task_id`, `task`, `person`, `points`, `fireworks`, `gems` (neue Edelsteine); wenn eine Person abgehakt hat, zusätzlich `total` und `level` |
| `hausmanager_task_undone` | `occurrence_id`, `task_id` |

Damit lassen sich Effekte auf dem Dashboard oder Ansagen auslösen.

## Daten

Alles bleibt lokal in Home Assistant, im Speicher der Integration (`.storage/hausmanager.data`), und ist in Backups enthalten. Die Datei nicht von Hand bearbeiten, sondern die Aktionen oder den Dialog nutzen.

## Entwicklung

```bash
pip install -r requirements_test.txt
pytest
ruff check . && ruff format --check .
```

Tests und Beispiele verwenden nur erfundene Daten.
