# Hausmanager

Haushaltsplaner für Home Assistant: wiederkehrende Aufgaben, eine To-do-Liste pro Person und eine gemeinsame Familienliste, Punkte, Level und Belohnungen beim Abhaken.

*A household chore planner for Home Assistant. The user interface is available in German and English.*

Der Code enthält nur die Mechanik. Personen und Aufgaben legst du in Home Assistant an, über den Dialog „Konfigurieren“ oder über Aktionen. Alle Beispiele hier sind erfunden.

> Status: frühe Version 0.1.0. Die automatische Zuteilung (Kalender, Vorlieben) und eine Dashboard-Karte mit Effekten sind geplant.

## Installation

**Marketplace:** dieses Repository als benutzerdefiniertes Repository vom Typ „Integration“ hinzufügen, „Hausmanager“ installieren und Home Assistant neu starten.

**Manuell:** den Ordner `custom_components/hausmanager` nach `config/custom_components/` kopieren und Home Assistant neu starten.

Danach unter *Einstellungen → Geräte & Dienste → Integration hinzufügen* „Hausmanager“ wählen. Die Einrichtung braucht keine Eingaben und ist nur einmal möglich.

## Pflegen

Unter *Hausmanager → Konfigurieren*:

| Menüpunkt | Inhalt |
|---|---|
| Person hinzufügen / bearbeiten / entfernen | Name, Kind ja/nein, Farbe, optional eine `person`-Entität |
| Aufgabe hinzufügen / bearbeiten / entfernen | Name, Kategorie, Rhythmus, Dauer, Wochentag, Kalenderwoche, Tageszeit, wer infrage kommt, feste Zuständigkeit, max. Aufschub, Bereich, Hinweis zum Auslöser, aktiv |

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

Neue Termine entstehen beim Start und jede Nacht kurz nach Mitternacht. Von jeder Aufgabe gibt es höchstens einen offenen Termin. Erledigte Termine werden nach 35 Tagen gelöscht.

**Zuteilung:** feste Zuständigkeit, sonst die einzige Person, die infrage kommt, sonst die Familienliste.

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
| `hausmanager.assign` | Termin einer Person oder der Familienliste zuteilen |
| `hausmanager.trigger` | Aufgabe jetzt anlegen (z. B. aus einer Automation); gibt `occurrence_id` zurück |
| `hausmanager.generate` | Fällige Termine sofort erzeugen |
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
    - name: Kim
      child: true
      color: "#ff9800"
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
