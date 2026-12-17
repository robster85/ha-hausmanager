/*
 * Hausmanager-Karte: das Heute-Brett für Home Assistant.
 *
 * Oben „Für alle“, darunter eine Spalte pro Person mit Wochenziel und Bonustopf,
 * unten die Kacheln für Aufgaben „bei Bedarf“. Antippen öffnet die Aktionen,
 * der Kreis hakt ab, gedrückt halten und ziehen gibt eine Aufgabe ab.
 * „Morgen“ und „Übermorgen“ zeigen eine Vorschau, aus der man Aufgaben auf
 * heute vorziehen kann. „Vorlieben“ öffnet eine Bewertungsrunde: mag ich,
 * egal oder lieber nicht, Aufgabe für Aufgabe. „Pflege“ (nur für Admins)
 * öffnet die Liste aller Aufgaben zum Anlegen, Ändern, Pausieren und Löschen.
 *
 * Die Karte bekommt nur Anzeigedaten (Websocket hausmanager/board/subscribe)
 * und braucht keine weiteren Dateien. Sie wird von der Integration ausgeliefert.
 */

const CARD_VERSION = "0.9.0";
const FAMILY = "family";
const FAMILY_COLOR = "#546e7a";
const DEFAULT_ICON = "mdi:broom";
const LONG_PRESS_MS = 330;
// Ab so vielen Tagen bekommt eine offene Aufgabe die Sanduhr
const LONG_WAIT_DAYS = 3;
const DAY_TABS = ["Heute", "Morgen", "Übermorgen"];

const GLYPHS = {
  house: "M3 11l9-7 9 7M5 10v10h14V10M10 20v-6h4v6",
  check: "M5 12.5l4.5 4.5L19 7.5",
  close: "M6 6l12 12M18 6L6 18",
  clock: "M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18zM12 7.5V12l3 2",
  skip: "M6 5.5l8.5 6.5L6 18.5zM18 5.5v13",
  undo: "M9 14L4 9l5-5M4 9h11a5 5 0 0 1 0 10h-3",
  sun: "M12 8a4 4 0 1 0 0 8a4 4 0 1 0 0-8zM12 2.5v2M12 19.5v2M4.6 4.6L6 6M18 18l1.4 1.4M2.5 12h2M19.5 12h2M4.6 19.4L6 18M18 6l1.4-1.4",
  moon: "M19.5 14.5A7.5 7.5 0 1 1 9.5 4.5a6 6 0 0 0 10 10z",
  gem: "M7 4h10l4 5-9 11L3 9zM3 9h18M9.5 4L12 9l2.5-5M12 20L8.5 9M12 20l3.5-11",
  star: "M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1-4.4-4.3 6.1-.9z",
  target: "M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18zM12 7.5a4.5 4.5 0 1 0 0 9a4.5 4.5 0 1 0 0-9zM12 11a1 1 0 1 0 0 2a1 1 0 1 0 0-2z",
  levelUp: "M6 12.5l6-6 6 6M6 18.5l6-6 6 6",
  sparkle: "M12 3l1.8 4.7 4.7 1.8-4.7 1.8L12 16l-1.8-4.7L5.5 9.5l4.7-1.8zM18.5 14.5l.9 2.1 2.1.9-2.1.9-.9 2.1-.9-2.1-2.1-.9 2.1-.9z",
  hourglass: "M6.5 3h11M6.5 21h11M8 3v2.5a4 4 0 0 0 1.7 3.3L12 10.5l2.3-1.7A4 4 0 0 0 16 5.5V3M8 21v-2.5a4 4 0 0 1 1.7-3.3L12 13.5l2.3 1.7a4 4 0 0 1 1.7 3.3V21",
  calendar: "M4 6h16v14H4zM4 10.5h16M8.5 3.5v4M15.5 3.5v4",
  pull: "M19 12H6M11 7l-5 5 5 5M20 5v14",
  like: "M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18zM9 9v1.5M15 9v1.5M8.2 13.8a4.6 4.6 0 0 0 7.6 0",
  neutral: "M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18zM9 9v1.5M15 9v1.5M8.5 15h7",
  dislike: "M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18zM9 9v1.5M15 9v1.5M8.2 16.4a4.6 4.6 0 0 1 7.6 0",
  back: "M15 5l-7 7 7 7",
};

// Vorlieben: Reihenfolge der Knöpfe, Beschriftung, Farbe aus dem Thema
const PREFS = [
  { key: "like", label: "Mag ich", color: "good" },
  { key: "neutral", label: "Egal", color: "muted" },
  { key: "dislike", label: "Lieber nicht", color: "lateText" },
];

const GEMS = ["Rubin", "Saphir", "Smaragd", "Amethyst", "Topas", "Diamant"];
const GEM_PAINT = {
  Rubin: ["#e53950", "#8f1022"],
  Saphir: ["#2f6fe4", "#12397f"],
  Smaragd: ["#1fa66e", "#0b5a3a"],
  Amethyst: ["#9b59d0", "#55237f"],
  Topas: ["#f4b234", "#8a5a00"],
  Diamant: ["#bfe9ff", "#3a7ca5"],
};
const STAR_PAINT = ["#ffd54f", "#a86b00"];
const TIMES = { morning: "morgens", afternoon: "nachmittags", evening: "abends" };
const TIME_RANK = { morning: 0, afternoon: 2, evening: 3 };

const THEMES = {
  light: {
    bg: "#f2f3f5", card: "#ffffff", chip: "#f4f5f7", text: "#15181c", muted: "#5a626c", border: "#e1e4e8",
    track: "#e6e9ed", good: "#2e7d32", lateBg: "#fff0d4", lateText: "#8a4b00", onInk: "#ffffff",
    toastBg: "#1d2126", toastText: "#f5f6f7", toastAction: "#8ab4ff", gold: "#e0a100", goldInk: "#8a5a00",
  },
  dark: {
    bg: "#101317", card: "#1b1f24", chip: "#242a31", text: "#e9ecef", muted: "#a7afb9", border: "#2c333b",
    track: "#2c333b", good: "#5cb85f", lateBg: "#3d2b0c", lateText: "#ffc56b", onInk: "#1b1f24",
    toastBg: "#e9ecef", toastText: "#16191d", toastAction: "#1a56c4", gold: "#ffca28", goldInk: "#ffd54f",
  },
};

const STYLE = `
:host { display: block; }
:host([panel]) .root { border-radius: 0; min-height: calc(100vh - var(--header-height, 56px)); }
.root, .layer { font-family: Inter, var(--ha-font-family-body, Roboto), system-ui, -apple-system, "Segoe UI", sans-serif;
  -webkit-font-smoothing: antialiased; color: var(--text); -webkit-user-select: none; user-select: none; -webkit-touch-callout: none; }
.root { background: var(--bg); border-radius: var(--ha-card-border-radius, 12px); padding: 20px 24px 28px; box-sizing: border-box; }
button { font: inherit; color: inherit; border: 0; background: none; padding: 0; margin: 0; cursor: pointer; text-align: inherit;
  -webkit-tap-highlight-color: transparent; touch-action: manipulation; }
button:disabled { cursor: default; }
button:focus-visible { outline: 3px solid #1e88e5; outline-offset: 2px; }
svg { display: block; flex: none; }
ha-icon { display: flex; }
.press { transition: transform .12s ease; }
.press:active { transform: scale(.97); }
.clamp { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.sr { position: absolute; width: 1px; height: 1px; margin: -1px; padding: 0; border: 0; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
.muted { color: var(--muted); }
@keyframes hmUp { from { transform: translateY(28px); opacity: 0 } to { transform: none; opacity: 1 } }
@keyframes hmFade { from { opacity: 0 } to { opacity: 1 } }
@keyframes hmPop { 0% { transform: scale(.5); opacity: 0 } 60% { transform: scale(1.08); opacity: 1 } 100% { transform: scale(1) } }
@keyframes hmBump { 0%, 100% { transform: scale(1) } 40% { transform: scale(1.35) } }
@keyframes hmFloat { 0% { transform: translateY(4px); opacity: 0 } 15% { opacity: 1 } 100% { transform: translateY(-30px); opacity: 0 } }
@keyframes hmSway { 0%, 100% { transform: rotate(-6deg) scale(1) } 50% { transform: rotate(6deg) scale(1.06) } }

.main { max-width: 1400px; margin: 0 auto; display: flex; flex-direction: column; gap: 16px; container: board / inline-size; }
.head { display: flex; flex-wrap: wrap; align-items: flex-end; justify-content: space-between; gap: 12px 24px; }
.date { font-size: 13px; font-weight: 500; color: var(--muted); }
h1 { margin: 2px 0 0; font-size: 28px; line-height: 1.15; font-weight: 700; letter-spacing: -0.015em; }
h2 { margin: 0; font-size: 16px; font-weight: 600; }
h3 { margin: 0; font-size: 14px; font-weight: 600; }
.progress { display: flex; align-items: center; gap: 12px; flex: 0 1 600px; min-width: 220px; }
.pills { display: flex; gap: 8px; flex: none; }
@container board (max-width: 560px) { .progress { flex-wrap: wrap; flex-basis: 100%; } .pills { flex: 1 1 100%; } .pills .pill { flex: 1; text-align: center; } }
.progress .label { font-size: 14px; color: var(--muted); white-space: nowrap; }
.bar { flex: 1; height: 8px; border-radius: 999px; background: var(--track); overflow: hidden; }
.bar > div { height: 100%; border-radius: 999px; transition: width .4s ease; }
.pill { min-height: 44px; padding: 0 14px; border-radius: 999px; font-weight: 600; white-space: nowrap;
  box-shadow: inset 0 0 0 1px var(--border); background: var(--card); }

.lane { box-sizing: border-box; background: var(--card); box-shadow: inset 0 0 0 1px var(--border); border-radius: 18px; padding: 14px;
  display: flex; flex-direction: column; gap: 12px; transition: background .15s, box-shadow .15s; }
.lane.over { background: var(--tint); box-shadow: inset 0 0 0 2px var(--ink); }
.lane-head { position: relative; display: flex; align-items: center; gap: 10px; }
.avatar { width: 40px; height: 40px; border-radius: 50%; background: var(--tint); color: var(--ink); display: flex;
  align-items: center; justify-content: center; font-size: 17px; font-weight: 700; flex: none; }
.grow { flex: 1; min-width: 0; }
.count { font-size: 13px; font-weight: 600; color: var(--muted); }
.sub { font-size: 13px; color: var(--muted); }
.stats { display: flex; flex-wrap: wrap; align-items: center; gap: 2px 8px; font-size: 13px; color: var(--muted); }
.stars { display: inline-flex; align-items: center; gap: 3px; font-weight: 700; color: var(--ink); }
.gemtag { display: inline-flex; align-items: center; gap: 3px; font-weight: 600; color: var(--text); }
.float { position: absolute; left: 46px; top: -10px; font-size: 16px; font-weight: 700; color: var(--ink);
  pointer-events: none; animation: hmFloat 1.2s ease-out forwards; }
.week { display: flex; flex-direction: column; gap: 5px; }
.week .bar { flex: none; }
.week-row { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; font-size: 12.5px; color: var(--muted); }
.week-row b { font-weight: 700; color: var(--ink); display: inline-block; }
.week-row .gold { font-weight: 700; color: var(--goldInk); white-space: nowrap; }
.bump { animation: hmBump .6s ease-out; }
.bonus-label { display: inline-flex; align-items: center; gap: 4px; min-width: 0; }
.thin { height: 5px; }

.fam-items { display: flex; flex-wrap: wrap; align-items: flex-start; gap: 10px; }
.fam-items .chip { flex: 1 1 260px; max-width: 380px; }
.cols { display: flex; gap: 14px; overflow-x: auto; scroll-snap-type: x mandatory; padding-bottom: 2px; }
.col { flex: 1 0 200px; min-width: 0; scroll-snap-align: start; padding: 14px 12px; gap: 10px; container: col / inline-size; }
@container board (max-width: 560px) { .col { flex-basis: 82%; } }
.chip { display: flex; align-items: stretch; background: var(--chip); border-radius: 14px; transition: opacity .15s; min-width: 0; }
.chip.lifted { opacity: .35; }
@container col (max-width: 214px) { .chip .ticon { display: none; } .chip .chip-main { padding-left: 12px; } }
.chip-main { flex: 1; min-width: 0; display: flex; align-items: center; gap: 10px; padding: 10px 4px 10px 10px;
  min-height: 60px; border-radius: 14px; text-align: left; }
.ticon { width: 34px; height: 34px; border-radius: 10px; background: var(--tint); color: var(--ink); display: flex;
  align-items: center; justify-content: center; flex: none; --mdc-icon-size: 20px; }
.chip-text { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 3px; }
.chip-name { font-size: 14.5px; line-height: 1.3; font-weight: 500; }
.meta { display: flex; flex-wrap: wrap; align-items: center; gap: 3px 8px; font-size: 12.5px; color: var(--muted); }
.meta .tod { display: inline-flex; align-items: center; gap: 3px; }
.late { display: inline-flex; align-items: center; gap: 3px; padding: 1px 6px; border-radius: 6px; background: var(--lateBg);
  color: var(--lateText); font-weight: 600; }
.pulled { display: inline-flex; align-items: center; gap: 3px; font-weight: 600; color: var(--ink); }
.check { width: 48px; flex: none; display: flex; align-items: center; justify-content: center; border-radius: 0 14px 14px 0; }
.ring { width: 28px; height: 28px; border-radius: 50%; box-shadow: inset 0 0 0 2px var(--ink); color: var(--ink); display: flex;
  align-items: center; justify-content: center; }
.ring svg { opacity: .35; }
.empty { display: flex; flex-direction: column; align-items: center; gap: 6px; padding: 16px 8px; color: var(--muted);
  font-size: 13.5px; text-align: center; }
.fam-empty { font-size: 14px; color: var(--muted); padding: 4px 4px 0; }
.done-list { display: flex; flex-direction: column; gap: 2px; margin-top: 2px; }
.done-title { font-size: 12.5px; font-weight: 600; color: var(--muted); padding: 0 8px 2px; }
.done-row { display: flex; align-items: center; gap: 8px; padding: 6px 8px; min-height: 44px; border-radius: 10px;
  text-align: left; color: var(--muted); }
.done-dot { width: 20px; height: 20px; border-radius: 50%; background: var(--ink); color: var(--onInk); display: flex;
  align-items: center; justify-content: center; flex: none; }
.done-name { flex: 1; min-width: 0; font-size: 13.5px; text-decoration: line-through; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.done-when { font-size: 12.5px; white-space: nowrap; }

.needs { display: flex; flex-direction: column; gap: 10px; margin-top: 4px; }
.needs-head { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 12px; }
.needs-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(124px, 1fr)); gap: 10px; }
.need { display: flex; flex-direction: column; align-items: flex-start; gap: 8px; padding: 12px; min-height: 92px; box-sizing: border-box;
  border-radius: 14px; background: var(--card); box-shadow: inset 0 0 0 1px var(--border); text-align: left; }
.need .nicon { width: 32px; height: 32px; border-radius: 9px; background: var(--chip); color: var(--text); display: flex;
  align-items: center; justify-content: center; --mdc-icon-size: 19px; }
.need .nname { font-size: 13.5px; line-height: 1.3; font-weight: 500; }
.need.open { box-shadow: inset 0 0 0 2px var(--border); }
.need .nstate { font-size: 12px; color: var(--muted); }
.daybar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px 16px; margin-top: -4px; }
.seg { display: inline-flex; gap: 2px; padding: 4px; border-radius: 999px; background: var(--track); }
.seg-btn { display: inline-flex; align-items: center; gap: 6px; min-height: 44px; padding: 0 18px; border-radius: 999px;
  font-size: 14.5px; font-weight: 600; color: var(--muted); transition: background .15s, color .15s; }
.seg-btn.on { background: var(--card); color: var(--text); box-shadow: 0 1px 3px rgba(0,0,0,.14); }
.seg-count { min-width: 20px; padding: 1px 6px; box-sizing: border-box; border-radius: 999px; background: var(--chip);
  font-size: 12px; font-weight: 700; text-align: center; color: var(--muted); }
.seg-btn.on .seg-count { background: var(--track); color: var(--text); }
.waiting { display: inline-flex; align-items: center; gap: 6px; min-height: 36px; padding: 0 14px; border-radius: 999px;
  background: var(--lateBg); color: var(--lateText); font-size: 13.5px; font-weight: 600; }
.preview .fam-items .chip { flex: 1 1 280px; max-width: 420px; }
.pv .chip-main { padding-right: 12px; }
.pv .pv-go { width: 36px; height: 36px; border-radius: 50%; flex: none; display: flex; align-items: center; justify-content: center;
  background: var(--card); color: var(--ink); box-shadow: inset 0 0 0 1px var(--border); }
.who { display: inline-flex; align-items: center; gap: 4px; font-weight: 600; color: var(--ink); }
.who i { width: 8px; height: 8px; border-radius: 50%; background: var(--color); display: inline-block; }
.moved { padding: 1px 6px; border-radius: 6px; background: var(--track); font-weight: 600; }
.nexts .fam-items .chip { flex: 1 1 240px; max-width: 360px; }
.nx { background: transparent; box-shadow: inset 0 0 0 1.5px var(--border); }
.nx .ticon { background: var(--chip); color: var(--muted); }
.nx .chip-name { color: var(--muted); }
.nx .after { font-size: 12.5px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.daily-note { font-size: 13.5px; line-height: 1.45; color: var(--muted); padding: 2px 4px 0; }
.prefs-dialog { max-width: 620px; }
.still, .still .dialog { animation: none; }
.prefs-who { display: flex; align-items: center; gap: 10px; }
.prefs-who .avatar { width: 40px; height: 40px; }
.steps { display: flex; align-items: center; gap: 10px; font-size: 13px; color: var(--muted); }
.steps .bar { height: 6px; }
.rate { display: flex; flex-direction: column; align-items: center; gap: 10px; padding: 18px 12px; border-radius: 20px;
  background: var(--chip); text-align: center; animation: hmPop .3s ease-out; }
.rate .big-icon { width: 72px; height: 72px; border-radius: 20px; --mdc-icon-size: 40px; }
.rate .rname { font-size: 22px; line-height: 1.25; font-weight: 700; }
.rate .rmeta { font-size: 14px; color: var(--muted); }
.choices { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; }
.choice { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 8px; min-height: 112px;
  padding: 12px 6px; border-radius: 18px; background: var(--chip); color: var(--fc); font-size: 15px; font-weight: 700; text-align: center; }
.choice.on { background: var(--card); box-shadow: inset 0 0 0 3px var(--fc); }
.prefs-foot { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px; }
.prefs-foot .action { flex: 0 1 auto; }
.prow { display: flex; align-items: center; gap: 10px; padding: 6px 0; border-bottom: 1px solid var(--border); }
.prow:last-child { border-bottom: 0; }
.prow .ticon { width: 34px; height: 34px; background: var(--chip); color: var(--text); }
.prow .pname-row { flex: 1; min-width: 0; font-size: 14.5px; line-height: 1.3; }
.prow .pname-row small { display: block; font-size: 12px; color: var(--muted); }
.faces { display: flex; gap: 4px; flex: none; }
.face { width: 44px; height: 44px; border-radius: 50%; display: flex; align-items: center; justify-content: center; color: var(--muted); }
.face.on { background: var(--fc); color: var(--onInk); }
.ptally { font-size: 13.5px; color: var(--muted); }
.notice { padding: 16px; border-radius: 14px; background: var(--card); box-shadow: inset 0 0 0 1px var(--border); color: var(--muted); }

.pf-modal { align-items: stretch; }
.pf { position: relative; width: 100%; max-width: 1180px; height: 100%; box-sizing: border-box; display: flex; flex-direction: column;
  background: var(--bg); color: var(--text); border-radius: 22px; overflow: hidden; overflow: clip; box-shadow: 0 24px 60px rgba(0,0,0,.28);
  animation: hmUp .22s ease-out; container: pf / inline-size; }
.layer.pf-open .toast-wrap { bottom: 96px; }
.pf:focus { outline: none; }
.pf input, .pf select { -webkit-user-select: text; user-select: text; }
.pf-head { display: flex; align-items: center; gap: 12px; padding: 16px 18px 12px; }
.pf-head h2 { font-size: 21px; font-weight: 700; }
.pf-head .pill { display: inline-flex; align-items: center; gap: 6px; }
.pf-sum { margin-top: 2px; font-size: 13px; color: var(--muted); }
.pf-body { flex: 1; min-height: 0; display: grid; grid-template-columns: minmax(300px, 390px) minmax(0, 1fr); border-top: 1px solid var(--border); }
.pf-list-pane { min-height: 0; overflow-y: auto; border-right: 1px solid var(--border); }
.pf-tools { position: sticky; top: 0; z-index: 2; display: flex; flex-direction: column; gap: 10px; padding: 12px 12px 8px; background: var(--bg); }
.pf-tools .seg { align-self: flex-start; max-width: 100%; overflow-x: auto; }
.pf-tools .seg-btn { min-height: 36px; padding: 0 12px; font-size: 13.5px; }
.pf-searchbox { position: relative; display: block; color: var(--muted); }
.pf-searchbox svg { position: absolute; left: 12px; top: 13px; pointer-events: none; }
.pf-input, .pf-search { width: 100%; min-height: 44px; box-sizing: border-box; padding: 0 12px; border: 0; border-radius: 12px; font: inherit;
  font-size: 16px; color: var(--text); background: var(--card); box-shadow: inset 0 0 0 1px var(--border); -webkit-appearance: none; appearance: none; }
.pf-search { padding-left: 38px; }
select.pf-input { padding-right: 34px; background-image: linear-gradient(45deg, transparent 50%, var(--muted) 50%), linear-gradient(135deg, var(--muted) 50%, transparent 50%);
  background-position: calc(100% - 18px) 50%, calc(100% - 13px) 50%; background-size: 5px 5px; background-repeat: no-repeat; }
.pf-input:focus, .pf-search:focus { outline: none; box-shadow: inset 0 0 0 2px #1e88e5; }
.pf-big { font-size: 18px; font-weight: 600; }
.pf-date { width: auto; min-width: 170px; }
.pf-list { display: flex; flex-direction: column; gap: 2px; padding: 0 8px 20px; }
.pf-cat { padding: 12px 8px 4px; font-size: 12.5px; font-weight: 700; color: var(--muted); }
.pf-cat span { font-weight: 600; opacity: .8; }
.pf-row { display: flex; align-items: center; gap: 2px; border-radius: 14px; }
.pf-row.sel { background: var(--card); box-shadow: inset 0 0 0 2px #1e88e5; }
.pf-pick { flex: 1; min-width: 0; display: flex; align-items: center; gap: 10px; min-height: 58px; padding: 7px 4px 7px 8px; border-radius: 14px; text-align: left; }
.pf-row .ticon, .pf-then .ticon { background: var(--chip); color: var(--text); }
.pf-row.off .ticon, .pf-row.off .pf-name { opacity: .5; }
.pf-name { font-size: 14.5px; line-height: 1.3; font-weight: 500; }
.pf-tag { display: inline-flex; align-items: center; gap: 3px; padding: 1px 6px; border-radius: 6px; background: var(--track);
  font-size: 12px; font-weight: 600; white-space: nowrap; color: var(--text); }
.pf-tag.off { background: var(--lateBg); color: var(--lateText); }
.pf-switch { position: relative; width: 56px; height: 44px; flex: none; }
.pf-switch::before { content: ""; position: absolute; left: 8px; top: 11px; width: 40px; height: 22px; border-radius: 999px; background: var(--track);
  box-shadow: inset 0 0 0 1px var(--border); transition: background .15s; }
.pf-switch::after { content: ""; position: absolute; left: 10px; top: 13px; width: 18px; height: 18px; border-radius: 50%; background: #fff;
  box-shadow: 0 1px 3px rgba(0,0,0,.3); transition: transform .15s; }
.pf-switch[aria-checked="true"]::before { background: var(--good); box-shadow: none; }
.pf-switch[aria-checked="true"]::after { transform: translateX(18px); }
.pf-edit-pane { min-height: 0; overflow-y: auto; display: flex; flex-direction: column; gap: 12px; padding: 14px 18px 0; }
.pf-ehead { display: flex; align-items: center; gap: 10px; min-height: 36px; }
.pf-ehead h2 { font-size: 17px; }
.pf-back { display: none; align-items: center; gap: 4px; min-height: 44px; padding: 0 12px 0 6px; border-radius: 12px; background: var(--chip); font-weight: 600; }
.pf-sec { display: flex; flex-direction: column; gap: 10px; padding: 14px; border-radius: 18px; background: var(--card); box-shadow: inset 0 0 0 1px var(--border); }
.pf-top { display: flex; align-items: flex-end; gap: 12px; }
.pf-iconbtn { width: 56px; height: 56px; flex: none; display: flex; align-items: center; justify-content: center; border-radius: 16px;
  background: var(--chip); box-shadow: inset 0 0 0 1px var(--border); --mdc-icon-size: 30px; }
.pf-field { display: flex; flex-direction: column; gap: 5px; }
.pf-label { font-size: 12.5px; font-weight: 600; color: var(--muted); }
.pf-chips { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.pf-gap { width: 1px; height: 24px; margin: 0 4px; background: var(--border); }
.pf-chip { display: inline-flex; align-items: center; gap: 6px; min-height: 40px; padding: 0 13px; border-radius: 999px; background: var(--chip);
  font-size: 14px; font-weight: 600; color: var(--muted); }
.pf-chip.on { background: var(--text); color: var(--card); }
.pf-chip i { width: 9px; height: 9px; border-radius: 50%; display: inline-block; }
.pf-inline { margin-left: 4px; }
.pf-inline-row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.pf-small { flex: none; min-height: 44px; }
.pf-icons { display: grid; grid-template-columns: repeat(auto-fill, minmax(46px, 1fr)); gap: 6px; }
.pf-icon { height: 46px; display: flex; align-items: center; justify-content: center; border-radius: 12px; background: var(--chip); --mdc-icon-size: 22px; }
.pf-icon.on { background: var(--card); box-shadow: inset 0 0 0 2px #1e88e5; }
.pf-stepper { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.pf-stepper .pf-input { width: 84px; text-align: center; -moz-appearance: textfield; }
.pf-stepper input::-webkit-inner-spin-button, .pf-stepper input::-webkit-outer-spin-button { -webkit-appearance: none; margin: 0; }
.pf-next { display: flex; align-items: flex-start; gap: 8px; padding: 9px 11px; border-radius: 12px; background: var(--chip); font-size: 13.5px; line-height: 1.4; }
.pf-next svg { margin-top: 1px; }
.pf-then { display: flex; align-items: center; gap: 10px; font-size: 14.5px; }
.pf-then .ticon { width: 32px; height: 32px; --mdc-icon-size: 18px; }
.pf-x { width: 40px; height: 40px; }
.pf-two { display: grid; grid-template-columns: repeat(2, minmax(0, 160px)); gap: 10px; }
.pf-switchrow { display: flex; align-items: center; gap: 10px; font-size: 14.5px; font-weight: 600; }
.pf-switchrow small { display: block; margin-top: 2px; font-size: 12.5px; font-weight: 400; color: var(--muted); }
.pf-foot { position: sticky; bottom: 0; z-index: 2; display: flex; flex-direction: column; gap: 8px; margin: auto -18px 0; padding: 10px 18px 14px;
  background: var(--bg); border-top: 1px solid var(--border); }
.pf-btns { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.pf-btns .action { flex: 0 0 auto; }
.action.pf-primary { background: #1e88e5; color: #fff; }
.action.pf-danger { color: var(--lateText); }
.pf-err[hidden] { display: none; }
.pf-err { padding: 8px 10px; border-radius: 10px; background: var(--lateBg); color: var(--lateText); font-size: 13.5px; }
.pf-empty { margin: auto; max-width: 440px; display: flex; flex-direction: column; align-items: center; gap: 10px; padding: 40px 10px; text-align: center; }
.pf-confirm { position: absolute; inset: 0; z-index: 5; display: flex; align-items: center; justify-content: center; padding: 16px; }
.pf-confirm .dialog { max-width: 460px; }
.pf-confirm .actions .action { flex: 1 1 120px; }
@container pf (max-width: 760px) {
  .pf-body { grid-template-columns: minmax(0, 1fr); }
  .pf-list-pane { border-right: 0; }
  .pf-body.editing .pf-list-pane, .pf-body:not(.editing) .pf-edit-pane { display: none; }
  .pf-back { display: inline-flex; }
  .pf-edit-pane { padding: 12px 12px 0; }
  .pf-foot { margin: auto -12px 0; padding: 10px 12px 12px; }
  .pf-btns .grow { display: none; }
  .pf-btns .action { flex: 1 1 130px; }
}
@container pf (max-width: 480px) { .pf-head .pf-new span { display: none; } .pf-head .pf-new { padding: 0 12px; } }

.layer { position: fixed; inset: 0; pointer-events: none; z-index: 1000; }
.ghost { position: fixed; z-index: 40; pointer-events: none; display: flex; align-items: center; gap: 10px; padding: 10px 12px;
  min-height: 60px; box-sizing: border-box; border-radius: 14px; background: var(--card); color: var(--text);
  box-shadow: 0 18px 40px rgba(0,0,0,.25), inset 0 0 0 2px var(--ink); transform: rotate(-2deg) scale(1.03); }
.ghost .gname { flex: 1; min-width: 0; font-size: 14.5px; font-weight: 600; }
.ghost .ghint { font-size: 12.5px; font-weight: 700; color: var(--ink); white-space: nowrap; }
.modal { position: fixed; inset: 0; z-index: 50; pointer-events: auto; display: flex; align-items: flex-end; justify-content: center; padding: 12px;
  box-sizing: border-box; animation: hmFade .15s ease-out; }
.scrim { position: absolute; inset: 0; background: rgba(12,16,20,.42); cursor: default; border-radius: 0; }
.dialog { position: relative; width: 100%; max-width: 540px; max-height: calc(100vh - 24px); overflow-y: auto; box-sizing: border-box;
  background: var(--card); color: var(--text); border-radius: 22px; padding: 18px 18px 20px; display: flex; flex-direction: column;
  gap: 16px; box-shadow: 0 24px 60px rgba(0,0,0,.28); animation: hmUp .22s ease-out; }
.dialog:focus { outline: none; }
.dialog.wide { max-width: 560px; gap: 14px; }
.dialog-head { display: flex; align-items: flex-start; gap: 12px; }
.dialog-head h2 { font-size: 19px; line-height: 1.25; font-weight: 700; }
.dialog-meta { margin-top: 3px; font-size: 13.5px; line-height: 1.4; color: var(--muted); }
.big-icon { width: 44px; height: 44px; border-radius: 12px; background: var(--tint); color: var(--ink); display: flex;
  align-items: center; justify-content: center; flex: none; --mdc-icon-size: 24px; }
.round { width: 44px; height: 44px; border-radius: 50%; display: flex; align-items: center; justify-content: center; background: var(--chip); flex: none; }
.group { display: flex; flex-direction: column; gap: 10px; }
.people { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; }
.person { display: flex; flex-direction: column; align-items: center; gap: 6px; padding: 12px 4px 8px; border-radius: 14px; background: var(--chip); }
.person .avatar { width: 48px; height: 48px; font-size: 19px; }
.person .pname { font-size: 13.5px; font-weight: 600; }
.person .caption { font-size: 12px; line-height: 15px; min-height: 15px; color: var(--muted); }
.actions { display: flex; flex-wrap: wrap; gap: 8px; }
.action { flex: 1 1 180px; display: flex; align-items: center; justify-content: center; gap: 8px; min-height: 48px; padding: 0 14px;
  border-radius: 14px; background: var(--chip); font-weight: 600; }
.action:disabled { opacity: .45; }
.note { font-size: 12.5px; color: var(--muted); }
.done-text { font-size: 15px; line-height: 1.45; }
.rule { display: flex; align-items: flex-start; gap: 12px; }
.rule-icon { width: 36px; height: 36px; border-radius: 10px; background: var(--chip); display: flex; align-items: center; justify-content: center; flex: none; }
.rule-text { flex: 1; min-width: 0; padding-top: 7px; font-size: 14.5px; line-height: 1.45; }
.ladder { display: grid; grid-template-columns: repeat(auto-fit, minmax(76px, 1fr)); gap: 8px; }
.rung { display: flex; flex-direction: column; align-items: center; gap: 3px; padding: 10px 4px 8px; border-radius: 14px; background: var(--chip); text-align: center; }
.rung .rname { font-size: 13px; font-weight: 700; }
.rung .rat { font-size: 12px; color: var(--muted); }
.rung .rtag { font-size: 11.5px; line-height: 15px; min-height: 15px; font-weight: 700; }
.cele-wrap { position: fixed; inset: 0; z-index: 55; display: flex; align-items: center; justify-content: center; padding: 24px; pointer-events: none; }
.cele { pointer-events: auto; display: flex; flex-direction: column; align-items: center; gap: 10px; padding: 28px 36px; max-width: 360px;
  border-radius: 24px; background: var(--card); color: var(--text); box-shadow: 0 30px 80px rgba(0,0,0,.3); animation: hmPop .45s ease-out; text-align: center; }
.cele svg { animation: hmSway 1.6s ease-in-out infinite; }
.cele .ctitle { font-size: 24px; font-weight: 700; }
.cele .csub { font-size: 15px; line-height: 1.4; color: var(--muted); }
.toast-wrap { position: fixed; left: 0; right: 0; bottom: 20px; z-index: 60; display: flex; justify-content: center; padding: 0 16px; pointer-events: none; }
.toast { pointer-events: auto; display: flex; align-items: center; gap: 14px; max-width: 640px; padding: 6px 6px 6px 18px; min-height: 52px;
  box-sizing: border-box; border-radius: 16px; background: var(--toastBg); color: var(--toastText); box-shadow: 0 12px 30px rgba(0,0,0,.25);
  font-size: 14.5px; font-weight: 500; animation: hmUp .2s ease-out; }
.toast span { padding: 8px 0; }
.toast button { min-height: 44px; padding: 0 14px; border-radius: 12px; font-weight: 700; color: var(--toastAction); white-space: nowrap; }
canvas { position: fixed; inset: 0; width: 100%; height: 100%; pointer-events: none; z-index: 70; }
`;

// ------------------------------------------------------------------ Helfer

const esc = (value) =>
  String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

function glyph(path, { size = 20, stroke = 1.8, fill = "none", color = "currentColor", strokeColor = "currentColor" } = {}) {
  return `<svg viewBox="0 0 24 24" width="${size}" height="${size}" fill="${fill === "currentColor" ? color : fill}" stroke="${strokeColor}"
    stroke-width="${stroke}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${path}"></path></svg>`;
}

function rgb(hex) {
  const value = /^#[0-9a-f]{6}$/i.test(hex || "") ? hex : FAMILY_COLOR;
  const n = parseInt(value.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

function mix(a, b, t) {
  const x = rgb(a);
  const y = rgb(b);
  return "#" + x.map((v, i) => Math.round(v + (y[i] - v) * t).toString(16).padStart(2, "0")).join("");
}

function paint(color, dark) {
  return {
    color,
    tint: dark ? mix(color, "#1b1f24", 0.7) : mix(color, "#ffffff", 0.84),
    ink: dark ? mix(color, "#ffffff", 0.45) : mix(color, "#000000", 0.45),
  };
}

const laneStyle = (c) => `--color:${c.color};--tint:${c.tint};--ink:${c.ink}`;
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
const clock = (iso) => (iso && iso.length >= 16 ? iso.slice(11, 16) : "");
const pct = (value, total) => (total > 0 ? Math.max(0, Math.min(100, Math.round((value / total) * 100))) : 0) + "%";

function reducedMotion() {
  return !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
}

// ------------------------------------------------------------------ Pflege

// Aufgaben pflegen: Liste links, Bearbeiten rechts (schmal: nacheinander). Nur für Admins.
// Personen, Anteile und Kalender bleiben im Dialog „Konfigurieren“ der Integration.

const RHYTHMS = [
  ["daily", "Täglich"],
  ["weekly", "Wöchentlich"],
  ["biweekly", "Alle 2 Wochen"],
  ["monthly", "Monatlich"],
  ["quarterly", "Vierteljährlich"],
  ["half_yearly", "Halbjährlich"],
  ["yearly", "Jährlich"],
  ["on_demand", "Bei Bedarf"],
];
const RHYTHM_LABEL = Object.fromEntries(RHYTHMS);
const MONTHS_OF = { monthly: 1, quarterly: 3, half_yearly: 6, yearly: 12 };
// Wie oft eine Aufgabe pro Woche im Schnitt anfällt, für die Summe in der Kopfzeile
const PER_WEEK = { daily: 7, weekly: 1, biweekly: 0.5, monthly: 12 / 52, quarterly: 4 / 52, half_yearly: 2 / 52, yearly: 1 / 52 };
const WD_SHORT = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"];
const WD_LONG = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"];
const TOD_CHOICES = [["", "Egal"], ["morning", "Morgens"], ["afternoon", "Nachmittags"], ["evening", "Abends"]];
const PF_FILTERS = [["all", "Alle"], ["active", "Aktiv"], ["paused", "Pausiert"], ["on_demand", "Bei Bedarf"]];
const MAX_WAIT = 7 * 24 * 60;
const MAX_DURATION = 1440;
const MAX_POSTPONE = 365;
const MAX_DEADLINE = 60;
const WORKDAYS = [0, 1, 2, 3, 4];
const DEFAULT_CATEGORY = "Allgemein";
const ICON_FORMAT = /^[a-z0-9-]+:[a-z0-9-]+$/i;
// Eine Auswahl typischer Haushaltssymbole; dazu kommen die Symbole, die schon vergeben sind
const ICON_CHOICES = [
  "broom", "vacuum", "spray-bottle", "bucket-outline", "washing-machine", "tumble-dryer", "hanger", "iron-outline",
  "basket-outline", "dishwasher", "silverware-fork-knife", "pot-steam-outline", "fridge-outline", "stove",
  "trash-can-outline", "recycle", "bottle-wine-outline", "bed-outline", "shower", "toilet", "window-closed-variant",
  "sofa-outline", "toy-brick-outline", "flower-outline", "watering-can-outline", "leaf", "cart-outline", "paw",
  "wrench-outline", "stairs",
].map((name) => `mdi:${name}`);

Object.assign(GLYPHS, {
  pencil: "M4 20h4L19 9l-4-4L4 16zM13.5 6.5l4 4",
  trash: "M4.5 7h15M9.5 7V4.5h5V7M6.5 7l1 13h9l1-13M10 11v5.5M14 11v5.5",
  copy: "M8 8h11v12H8zM5 16V4h11",
  plus: "M12 5v14M5 12h14",
  search: "M10.5 4a6.5 6.5 0 1 0 0 13a6.5 6.5 0 1 0 0-13zM15.5 15.5L20 20",
  chain: "M10 14a3.5 3.5 0 0 0 5 0l3.5-3.5a3.5 3.5 0 0 0-5-5L12 7M14 10a3.5 3.5 0 0 0-5 0l-3.5 3.5a3.5 3.5 0 0 0 5 5L12 17",
  minus: "M5 12h14",
});

// Tage als JJJJ-MM-TT, gerechnet in UTC, damit die Zeitzone des Geräts keine Rolle spielt
const dayNum = (iso) => Date.UTC(+iso.slice(0, 4), +iso.slice(5, 7) - 1, +iso.slice(8, 10)) / 86400000;
const isoOf = (n) => new Date(n * 86400000).toISOString().slice(0, 10);
const weekdayOf = (iso) => (new Date(dayNum(iso) * 86400000).getUTCDay() + 6) % 7;

function isoWeek(iso) {
  const thursday = dayNum(iso) - weekdayOf(iso) + 3;
  const year = new Date(thursday * 86400000).getUTCFullYear();
  const jan4 = `${year}-01-04`;
  return 1 + Math.round((thursday - (dayNum(jan4) - weekdayOf(jan4) + 3)) / 7);
}

function addMonths(iso, months) {
  const m = +iso.slice(5, 7) - 1 + months;
  const year = +iso.slice(0, 4) + Math.floor(m / 12);
  const month = ((m % 12) + 12) % 12;
  const last = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
  return isoOf(Date.UTC(year, month, Math.min(+iso.slice(8, 10), last)) / 86400000);
}

// Wie die Integration: ob an diesem Tag ein neuer Termin entsteht
function isDue(t, iso) {
  if (!t.active || t.rhythm === "on_demand") return false;
  if (t.start && iso < t.start) return false;
  if (t.rhythm === "daily") return true;
  const wd = weekdayOf(iso);
  const chosen = t.weekdays || [];
  const days = chosen.length ? chosen : [0];
  if (t.rhythm === "weekly") return days.includes(wd);
  if (t.rhythm === "biweekly") return days.includes(wd) && (isoWeek(iso) % 2 === 0) === ((t.week_parity || "even") === "even");
  const months = MONTHS_OF[t.rhythm];
  if (!months) return false;
  if (chosen.length && !chosen.includes(wd)) return false;
  return !t.last_done || iso >= addMonths(t.last_done, months);
}

// Mit „nur an Tagen mit Termin“: Tage, die der Kalender kennt, zählen nur mit Termin; unbekannte Tage gelten
function dueOn(t, iso, cal) {
  if (!isDue(t, iso)) return false;
  if (!t.day_calendar || !cal) return true;
  const c = (cal.calendars || []).find((x) => x.id === t.day_calendar);
  const range = cal.calendar_range;
  if (!c || !c.days || !range || iso < range[0] || iso > range[1]) return true;
  return c.days.includes(iso);
}

// Erster Tag ab morgen, an dem ein Termin entsteht. Heute ist schon verteilt
function nextDue(t, today, cal = null) {
  const first = dayNum(today) + 1;
  for (let n = first; n < first + 400; n += 1) {
    if (dueOn(t, isoOf(n), cal)) return isoOf(n);
  }
  return null;
}

// Wochentage kurz: zusammenhängende ab drei Tagen als Spanne, z. B. „Mo–Fr“ oder „Mo, Mi“
function weekdaysText(days) {
  const list = [...new Set(days)].sort((a, b) => a - b);
  const parts = [];
  for (let i = 0; i < list.length; ) {
    let j = i;
    while (j + 1 < list.length && list[j + 1] === list[j] + 1) j += 1;
    if (j - i >= 2) parts.push(`${WD_SHORT[list[i]]}–${WD_SHORT[list[j]]}`);
    else for (let k = i; k <= j; k += 1) parts.push(WD_SHORT[list[k]]);
    i = j + 1;
  }
  return parts.join(", ");
}

function span(minutes) {
  const d = Math.floor(minutes / 1440);
  const h = Math.floor((minutes % 1440) / 60);
  const m = minutes % 60;
  return [d ? `${d} ${d === 1 ? "Tag" : "Tagen"}` : "", h ? `${h} h` : "", m ? `${m} min` : ""].filter(Boolean).join(" ");
}

const waitText = (w) => (w === null || w === undefined ? "auf Auslöser" : w === 0 ? "sofort" : `nach ${span(w)}`);
const pointsOf = (minutes) => Math.ceil(minutes / 5);
const longDate = (iso) =>
  new Intl.DateTimeFormat("de-DE", { weekday: "long", day: "numeric", month: "long" }).format(new Date(`${iso}T12:00:00`));
const shortDate = (iso) => `${+iso.slice(8, 10)}.${+iso.slice(5, 7)}.`;
const isInt = (n, min, max) => Number.isInteger(n) && n >= min && n <= max;

class PflegeView {
  constructor(card, slot) {
    this.card = card;
    this.slot = slot;
    this.st = null;
    this._unsub = null;
    slot.addEventListener("click", (e) => this._onClick(e));
    slot.addEventListener("input", (e) => this._onInput(e, false));
    slot.addEventListener("change", (e) => this._onInput(e, true));
    slot.addEventListener("keydown", (e) => this._onKey(e));
  }

  get isOpen() {
    return !!this.st;
  }

  async show() {
    if (this.st || !this.card._hass) return;
    this.st = {
      cat: null, error: "", filter: "all", query: "", sel: null, create: false, draft: null, base: "", seen: "",
      busy: false, err: "", confirm: null, icons: false,
    };
    this._skeleton();
    if (this.card._layer) this.card._layer.classList.add("pf-open");
    try {
      const unsub = await this.card._hass.connection.subscribeMessage((cat) => this._onCatalog(cat), {
        type: "hausmanager/catalog/subscribe",
      });
      if (this.st) this._unsub = unsub;
      else Promise.resolve(unsub()).catch(() => {});
    } catch (err) {
      if (!this.st) return;
      this.st.error = err && err.code === "unauthorized" ? "Aufgaben pflegen dürfen nur Admins." : this.card._errorText(err);
      this._renderList();
    }
  }

  hide() {
    if (this._unsub) {
      const unsub = this._unsub;
      this._unsub = null;
      Promise.resolve(unsub()).catch(() => {});
    }
    this.st = null;
    this.slot.innerHTML = "";
    if (this.card._layer) this.card._layer.classList.remove("pf-open");
  }

  // ----------------------------------------------------------- Daten

  _onCatalog(cat) {
    const st = this.st;
    if (!st) return;
    st.cat = cat;
    st.error = cat && cat.loaded ? "" : "Hausmanager ist gerade nicht geladen.";
    if (st.sel && !st.create && !this._dirty()) {
      const t = this._task(st.sel);
      if (!t) this._clear();
      else if (JSON.stringify(t) !== st.seen) {
        // Nur neu zeichnen, wenn sich die Aufgabe geändert hat: sonst ginge die Tastatur zu
        this._load(t);
        this._renderEdit(true);
      }
    }
    this._renderList();
    if (!st.draft) this._renderEdit();
  }

  _tasks() {
    return (this.st && this.st.cat && this.st.cat.tasks) || [];
  }

  _task(id) {
    return this._tasks().find((t) => t.id === id) || null;
  }

  _persons() {
    return (this.st && this.st.cat && this.st.cat.persons) || [];
  }

  _personName(id) {
    const p = this._persons().find((x) => x.id === id);
    return p ? p.name : id;
  }

  _today() {
    return (this.st && this.st.cat && this.st.cat.today) || new Date().toISOString().slice(0, 10);
  }

  // Was gespeichert wird: nur die Felder, die zum Rhythmus passen
  _payload(d) {
    const weekly = d.rhythm === "weekly" || d.rhythm === "biweekly";
    const monthly = d.rhythm in MONTHS_OF;
    const then = [...(d.then || [])];
    return {
      name: String(d.name || "").trim(),
      category: String(d.category || "").trim() || DEFAULT_CATEGORY,
      icon: String(d.icon || "").trim() || null,
      rhythm: d.rhythm,
      weekdays: weekly ? ((d.weekdays || []).length ? [...d.weekdays].sort((a, b) => a - b) : [0]) : monthly ? [...(d.weekdays || [])].sort((a, b) => a - b) : [],
      week_parity: d.rhythm === "biweekly" ? d.week_parity || "even" : null,
      time_of_day: d.time_of_day || null,
      start: d.rhythm === "on_demand" ? null : d.start || null,
      max_postpone_days: d.max_postpone_days,
      deadline_days: d.deadline_days ?? 0,
      day_calendar: d.rhythm === "on_demand" ? null : d.day_calendar || null,
      duration: d.duration,
      eligible: [...(d.eligible || [])],
      default_assignee: d.default_assignee || null,
      own_duty: !!(d.own_duty && d.default_assignee),
      then,
      then_wait: then.length ? (d.then_wait ?? null) : 0,
      area: d.area || null,
      trigger_hint: String(d.trigger_hint || "").trim() || null,
      active: !!d.active,
    };
  }

  _problem(p) {
    if (!p.name) return "Der Name fehlt.";
    if (!isInt(p.duration, 1, MAX_DURATION)) return `Die Dauer muss zwischen 1 und ${MAX_DURATION} Minuten liegen.`;
    if (!isInt(p.max_postpone_days, 0, MAX_POSTPONE)) return `Aufschieben geht zwischen 0 und ${MAX_POSTPONE} Tagen.`;
    if (!isInt(p.deadline_days, 0, MAX_DEADLINE)) return `„Zeit dafür“ geht zwischen 0 und ${MAX_DEADLINE} Tagen.`;
    if (p.then_wait !== null && !isInt(p.then_wait, 0, MAX_WAIT)) return "Die Wartezeit darf höchstens 7 Tage sein.";
    if (p.icon && !ICON_FORMAT.test(p.icon)) return "Das Symbol schreibt man z. B. so: mdi:broom";
    return "";
  }

  _dirty() {
    const st = this.st;
    return !!(st && st.draft && JSON.stringify(this._payload(st.draft)) !== st.base);
  }

  _load(t) {
    const st = this.st;
    st.draft = JSON.parse(JSON.stringify({ ...t }));
    st.base = JSON.stringify(this._payload(st.draft));
    st.seen = JSON.stringify(t);
    st.err = "";
  }

  _clear() {
    Object.assign(this.st, { sel: null, create: false, draft: null, base: "", seen: "", err: "", icons: false });
  }

  // ----------------------------------------------------------- Darstellung

  _skeleton() {
    const filters = PF_FILTERS.map(([k, label]) => `<button class="seg-btn" role="tab" data-pf="filter" data-v="${k}">${label}</button>`).join("");
    this.slot.innerHTML = `
      <div class="modal pf-modal">
        <div class="scrim" aria-hidden="true"></div>
        <div class="pf" role="dialog" aria-modal="true" aria-label="Aufgaben pflegen" tabindex="-1">
          <header class="pf-head">
            <div class="grow"><h2>Aufgaben pflegen</h2><div class="pf-sum" data-pf-sum></div></div>
            <button class="pill press pf-new" data-pf="new" aria-label="Neue Aufgabe">${glyph(GLYPHS.plus, { size: 18, stroke: 2.2 })}<span>Neue Aufgabe</span></button>
            <button class="round" data-pf="close" aria-label="Schließen">${glyph(GLYPHS.close, { size: 20, stroke: 2 })}</button>
          </header>
          <div class="pf-body" data-pf-body>
            <section class="pf-list-pane" aria-label="Alle Aufgaben">
              <div class="pf-tools">
                <label class="pf-searchbox">${glyph(GLYPHS.search, { size: 18 })}<span class="sr">Suchen</span>
                  <input class="pf-search" type="search" placeholder="Suchen" data-pf-in="query" autocomplete="off" enterkeyhint="search"></label>
                <div class="seg" role="tablist" aria-label="Zeigen">${filters}</div>
              </div>
              <div class="pf-list" data-pf-list></div>
            </section>
            <section class="pf-edit-pane" data-pf-edit aria-label="Bearbeiten"></section>
          </div>
          <div data-pf-confirm></div>
        </div>
      </div>`;
    this._renderList();
    this._renderEdit();
    const dialog = this.slot.querySelector(".pf");
    if (dialog) dialog.focus({ preventScroll: true });
  }

  _rhythmText(t) {
    let text = RHYTHM_LABEL[t.rhythm] || t.rhythm;
    const weekly = t.rhythm === "weekly" || t.rhythm === "biweekly";
    const days = t.weekdays || [];
    if (weekly || (t.rhythm in MONTHS_OF && days.length)) text += `, ${weekdaysText(days.length ? days : [0])}`;
    if (t.time_of_day && t.rhythm !== "on_demand") text += `, ${TIMES[t.time_of_day]}`;
    return text;
  }

  _whoText(t) {
    if (t.default_assignee) return this._personName(t.default_assignee);
    if ((t.eligible || []).length) return t.eligible.map((id) => this._personName(id)).join(", ");
    return "alle";
  }

  // Nach dem Neuzeichnen bleibt der Fokus in der Pflege, sonst ginge Escape ins Leere
  _keepFocus(draw) {
    const root = this.slot.getRootNode();
    const inside = () => !!(root.activeElement && this.slot.contains(root.activeElement));
    const had = inside();
    draw();
    const dialog = this.slot.querySelector(".pf");
    if (had && !inside() && dialog) dialog.focus({ preventScroll: true });
  }

  _renderList() {
    this._keepFocus(() => this._drawList());
  }

  _drawList() {
    const st = this.st;
    const list = this.slot.querySelector("[data-pf-list]");
    if (!st || !list) return;
    this.slot.querySelectorAll('[data-pf="filter"]').forEach((b) => {
      const on = b.dataset.v === st.filter;
      b.classList.toggle("on", on);
      b.setAttribute("aria-selected", String(on));
    });
    const sum = this.slot.querySelector("[data-pf-sum]");
    if (st.error || !st.cat) {
      list.innerHTML = `<div class="notice">${esc(st.error || "Lade …")}</div>`;
      if (sum) sum.textContent = "";
      return;
    }
    const all = this._tasks();
    const paused = all.filter((t) => !t.active).length;
    // Wöchentlich und alle 2 Wochen an mehreren Tagen zählt jeder Tag
    const times = (t) => (PER_WEEK[t.rhythm] || 0) * (t.rhythm === "weekly" || t.rhythm === "biweekly" ? Math.max(1, (t.weekdays || []).length) : 1);
    const minutes = all.filter((t) => t.active).reduce((n, t) => n + t.duration * times(t), 0);
    const hours = (Math.round(minutes / 30) / 2).toLocaleString("de-DE");
    if (sum) sum.textContent = `${plural(all.length, "Aufgabe", "Aufgaben")} · ${paused} pausiert · nach Plan ≈ ${hours} h pro Woche`;
    const q = st.query.trim().toLocaleLowerCase("de");
    const shown = all.filter((t) => {
      if (st.filter === "active" && !t.active) return false;
      if (st.filter === "paused" && t.active) return false;
      if (st.filter === "on_demand" && t.rhythm !== "on_demand") return false;
      return !q || `${t.name} ${t.category}`.toLocaleLowerCase("de").includes(q);
    });
    if (!shown.length) {
      list.innerHTML = `<div class="empty">${all.length ? "Keine Aufgabe passt." : "Noch keine Aufgaben. Leg die erste an!"}</div>`;
      return;
    }
    let html = "";
    let category = null;
    for (const t of shown) {
      if (t.category !== category) {
        category = t.category;
        const n = shown.filter((x) => x.category === category).length;
        html += `<div class="pf-cat">${esc(category)} <span>${n}</span></div>`;
      }
      html += this._row(t);
    }
    list.innerHTML = html;
  }

  _row(t) {
    const st = this.st;
    const sel = st.sel === t.id && !st.create;
    const tags = [];
    if (!t.active) tags.push(`<span class="pf-tag off">pausiert</span>`);
    else if (t.start && t.start > this._today()) tags.push(`<span class="pf-tag">ab ${shortDate(t.start)}</span>`);
    if (t.then.length) tags.push(`<span class="pf-tag">${glyph(GLYPHS.chain, { size: 13, stroke: 2 })}${t.then.length}</span>`);
    if (t.day_calendar) tags.push(`<span class="pf-tag" title="Nur an Tagen mit Termin">${glyph(GLYPHS.calendar, { size: 13, stroke: 2 })}</span>`);
    if (t.deadline_days) tags.push(`<span class="pf-tag">+${t.deadline_days} T</span>`);
    if (t.own_duty) tags.push(`<span class="pf-tag">eigene Pflicht</span>`);
    const meta = [this._rhythmText(t), `${t.duration} min`, this._whoText(t)];
    return `
      <div class="pf-row${sel ? " sel" : ""}${t.active ? "" : " off"}">
        <button class="pf-pick press" data-pf="pick" data-v="${esc(t.id)}" aria-current="${sel}">
          <span class="ticon" aria-hidden="true">${this.card._icon(t)}</span>
          <span class="chip-text"><span class="pf-name">${esc(t.name)}</span>
            <span class="meta">${esc(meta.join(" · "))}${tags.join("")}</span></span>
        </button>
        <button class="pf-switch" role="switch" aria-checked="${t.active}" data-pf="toggle" data-v="${esc(t.id)}"
          aria-label="${esc(`${t.name}: aktiv`)}"></button>
      </div>`;
  }

  _renderEdit(keepScroll = false) {
    this._keepFocus(() => this._drawEdit(keepScroll));
  }

  _drawEdit(keepScroll) {
    const st = this.st;
    const pane = this.slot.querySelector("[data-pf-edit]");
    const body = this.slot.querySelector("[data-pf-body]");
    if (!st || !pane) return;
    body.classList.toggle("editing", !!st.draft);
    const top = pane.scrollTop;
    st.err = "";
    pane.innerHTML = st.draft ? this._editor() : this._emptyPane();
    pane.scrollTop = keepScroll ? top : 0;
    this._renderFoot();
  }

  _emptyPane() {
    const st = this.st;
    if (!st.cat || st.error) return "";
    return `
      <div class="pf-empty">
        <span class="big-icon" style="background:var(--chip);color:var(--text)" aria-hidden="true">${glyph(GLYPHS.pencil, { size: 24 })}</span>
        <h3>Aufgabe antippen, um sie zu ändern</h3>
        <div class="sub">Oder eine neue anlegen. Änderungen gelten sofort. Neue Termine entstehen nach Plan ab morgen.</div>
        <button class="action press" data-pf="new" style="flex:none">${glyph(GLYPHS.plus, { size: 18, stroke: 2.2 })}Neue Aufgabe</button>
        <div class="note">Personen, Anteile und Kalender pflegst du weiter unter Einstellungen, Geräte & Dienste, Hausmanager, Konfigurieren.</div>
      </div>`;
  }

  _chip(on, act, value, label, extra = "") {
    return `<button class="pf-chip press${on ? " on" : ""}" aria-pressed="${on}" data-pf="${act}" data-v="${esc(value)}"${extra}>${label}</button>`;
  }

  _editor() {
    const st = this.st;
    const d = st.draft;
    const t = st.create ? null : this._task(st.sel);
    const p = this._payload(d);
    const weekly = d.rhythm === "weekly" || d.rhythm === "biweekly";
    const monthly = d.rhythm in MONTHS_OF;
    const onDemand = d.rhythm === "on_demand";
    const set = (k, v, label, on) => this._chip(on, "set", v, label, ` data-k="${k}"`);
    const today = this._today();

    const cats = [...new Set(this._tasks().map((x) => x.category))].map((c) => `<option value="${esc(c)}"></option>`).join("");
    const rhythms = RHYTHMS.map(([k, label]) => set("rhythm", k, label, d.rhythm === k)).join("");
    let when = "";
    if (weekly || monthly) {
      const shown = p.weekdays;
      const days = WD_SHORT.map((label, n) => this._chip(shown.includes(n), "wd", n, label)).join("");
      const work = shown.length === WORKDAYS.length && WORKDAYS.every((n) => shown.includes(n));
      when += `<div class="pf-label">${weekly ? "Wochentage" : "Nur an bestimmten Wochentagen?"}</div>
        <div class="pf-chips" role="group" aria-label="Wochentage">${monthly ? this._chip(!shown.length, "wd", "", "Egal") : ""}${days}<span class="pf-gap"></span>${this._chip(work, "wd", "work", "Mo–Fr")}</div>`;
    }
    if (d.rhythm === "biweekly") {
      const week = isoWeek(today);
      when += `<div class="pf-label">Kalenderwoche</div>
        <div class="pf-chips" role="group" aria-label="Kalenderwoche">${set("week_parity", "even", "Gerade", (d.week_parity || "even") === "even")}${set(
          "week_parity",
          "odd",
          "Ungerade",
          d.week_parity === "odd"
        )}<span class="note pf-inline">Diese Woche ist KW ${week} (${week % 2 ? "ungerade" : "gerade"}).</span></div>`;
    }
    if (!onDemand) {
      when += `<div class="pf-label">Tageszeit</div>
        <div class="pf-chips" role="group" aria-label="Tageszeit">${TOD_CHOICES.map(([k, label]) => set("time_of_day", k, label, (d.time_of_day || "") === k)).join("")}</div>
        <label class="pf-field"><span class="pf-label">Erstmals fällig ab</span>
          <span class="pf-inline-row"><input class="pf-input pf-date" type="date" data-pf-in="start" value="${esc(d.start || "")}" min="${today}">
          ${d.start ? `<button class="action press pf-small" data-pf="set" data-k="start" data-v="">Ohne</button>` : ""}</span></label>`;
      when += this._calendarField(d);
    }

    const persons = this._persons();
    const eligible = d.eligible || [];
    const elig = this._chip(!eligible.length, "elig", "", "Alle") +
      persons.map((x) => this._chip(eligible.includes(x.id), "elig", x.id, `<i style="background:${esc(x.color)}"></i>${esc(x.name)}`)).join("");
    const fixed = this._chip(!d.default_assignee, "set", "", "Niemand fest", ' data-k="default_assignee"') +
      persons.map((x) => this._chip(d.default_assignee === x.id, "set", x.id, `<i style="background:${esc(x.color)}"></i>${esc(x.name)}`, ' data-k="default_assignee"')).join("");
    const whoNote = d.default_assignee
      ? `Sie landet immer bei ${esc(this._personName(d.default_assignee))}.`
      : "Die Automatik verteilt sie an jemanden, der infrage kommt.";

    const byId = new Map(this._tasks().map((x) => [x.id, x]));
    const after = t ? t.after.map((id) => (byId.get(id) || { name: id }).name) : [];
    const thenRows = p.then
      .map((id) => {
        const x = byId.get(id) || { id, name: id };
        return `<div class="pf-then"><span class="ticon" aria-hidden="true">${this.card._icon(x)}</span>
          <span class="grow">${esc(x.name)}</span>
          <button class="round pf-x" data-pf="then-del" data-v="${esc(id)}" aria-label="${esc(`${x.name} entfernen`)}">${glyph(GLYPHS.close, { size: 16, stroke: 2 })}</button></div>`;
      })
      .join("");
    const options = this._tasks()
      .filter((x) => x.id !== (t && t.id) && !p.then.includes(x.id))
      .map((x) => `<option value="${esc(x.id)}">${esc(x.name)}</option>`)
      .join("");
    const w = p.then_wait;
    const timed = w !== null && w > 0;
    let wait = "";
    if (p.then.length) {
      wait = `<div class="pf-label">Wann sind sie dran?</div>
        <div class="pf-chips" role="group" aria-label="Wartezeit">${this._chip(w === 0, "wait", "now", "Sofort")}${this._chip(timed, "wait", "timed", "Nach Wartezeit")}${this._chip(
          w === null,
          "wait",
          "trigger",
          "Auf Auslöser"
        )}</div>
        ${
          timed
            ? `<div class="pf-two"><label class="pf-field"><span class="pf-label">Stunden</span><input class="pf-input" type="number" inputmode="numeric" min="0" max="168" data-pf-in="wait-h" value="${Math.floor(w / 60)}"></label>
              <label class="pf-field"><span class="pf-label">Minuten</span><input class="pf-input" type="number" inputmode="numeric" min="0" max="59" data-pf-in="wait-m" value="${w % 60}"></label></div>`
            : ""
        }
        <div class="note">${
          w === null
            ? "Sie warten unter „Als Nächstes“, bis jemand sie dort freigibt, ihr Knopf gedrückt wird oder eine Automation sie freigibt (Aktion hausmanager.release)."
            : w === 0
              ? "Sie sind fällig, sobald diese Aufgabe abgehakt ist."
              : "Bis dahin warten sie unter „Als Nächstes“ und kommen dann von selbst."
        }</div>`;
    }

    const areas = ((st.cat && st.cat.areas) || [])
      .map((a) => `<option value="${esc(a.id)}"${d.area === a.id ? " selected" : ""}>${esc(a.name)}</option>`)
      .join("");
    const stats = t
      ? [t.last_done ? `zuletzt erledigt ${shortDate(t.last_done)}` : "noch nie erledigt", t.open ? `${t.open} offen` : "", t.waiting ? `${t.waiting} wartet` : ""]
          .filter(Boolean)
          .join(" · ")
      : "";
    const title = st.create ? "Neue Aufgabe" : "Aufgabe bearbeiten";
    const icon = p.icon || DEFAULT_ICON;
    const used = [...new Set(this._tasks().map((x) => x.icon).filter(Boolean))];
    const icons = [...ICON_CHOICES, ...used.filter((i) => !ICON_CHOICES.includes(i))]
      .map((i) => `<button class="pf-icon press${i === p.icon ? " on" : ""}" data-pf="icon" data-v="${esc(i)}" aria-label="${esc(i)}"><ha-icon icon="${esc(i)}"></ha-icon></button>`)
      .join("");

    return `
      <div class="pf-ehead">
        <button class="pf-back press" data-pf="back">${glyph(GLYPHS.back, { size: 18, stroke: 2 })}Alle Aufgaben</button>
        <h2 class="grow">${title}</h2>
      </div>
      <div class="pf-sec">
        <div class="pf-top">
          <button class="pf-iconbtn press" data-pf="icons" aria-expanded="${st.icons}" aria-label="Symbol ändern"><ha-icon icon="${esc(icon)}" data-pf-iconprev></ha-icon></button>
          <label class="pf-field grow"><span class="pf-label">Name</span>
            <input class="pf-input pf-big" data-pf-in="name" value="${esc(d.name || "")}" maxlength="80" autocomplete="off" enterkeyhint="done"></label>
        </div>
        ${
          st.icons
            ? `<div class="pf-icons" role="group" aria-label="Symbol">${icons}</div>
              <label class="pf-field"><span class="pf-label">Anderes Symbol (Name aus Material Design Icons)</span>
                <input class="pf-input" data-pf-in="icon" value="${esc(d.icon || "")}" placeholder="mdi:broom" autocomplete="off" autocapitalize="off" spellcheck="false"></label>`
            : ""
        }
        <label class="pf-field"><span class="pf-label">Kategorie</span>
          <input class="pf-input" data-pf-in="category" list="pf-cats" value="${esc(d.category || "")}" placeholder="${DEFAULT_CATEGORY}" autocomplete="off"></label>
        <datalist id="pf-cats">${cats}</datalist>
      </div>
      <div class="pf-sec">
        <h3>Wann</h3>
        <div class="pf-label">Rhythmus</div>
        <div class="pf-chips" role="group" aria-label="Rhythmus">${rhythms}</div>
        ${when}
        <div class="pf-label">Aufschieben höchstens</div>
        <div class="pf-stepper">
          <button class="round press" data-pf="step" data-k="max_postpone_days" data-d="-1" aria-label="Einen Tag weniger">${glyph(GLYPHS.minus, { size: 18, stroke: 2.2 })}</button>
          <input class="pf-input" type="number" inputmode="numeric" min="0" max="${MAX_POSTPONE}" data-pf-in="max_postpone_days" value="${Number.isFinite(d.max_postpone_days) ? d.max_postpone_days : ""}" aria-label="Tage">
          <button class="round press" data-pf="step" data-k="max_postpone_days" data-d="1" aria-label="Einen Tag mehr">${glyph(GLYPHS.plus, { size: 18, stroke: 2.2 })}</button>
          <span class="sub">Tage</span>
        </div>
        <div class="pf-label">Zeit dafür</div>
        <div class="pf-stepper">
          <button class="round press" data-pf="step" data-k="deadline_days" data-d="-1" aria-label="Einen Tag weniger">${glyph(GLYPHS.minus, { size: 18, stroke: 2.2 })}</button>
          <input class="pf-input" type="number" inputmode="numeric" min="0" max="${MAX_DEADLINE}" data-pf-in="deadline_days" value="${Number.isFinite(d.deadline_days) ? d.deadline_days : ""}" aria-label="Tage Zeit">
          <button class="round press" data-pf="step" data-k="deadline_days" data-d="1" aria-label="Einen Tag mehr">${glyph(GLYPHS.plus, { size: 18, stroke: 2.2 })}</button>
          <span class="sub">Tage</span>
        </div>
        <div class="note" data-pf-deadline>${esc(this._deadlineText(p))}</div>
        <div class="pf-next" data-pf-next>${this._nextText(p, t)}</div>
      </div>
      <div class="pf-sec">
        <h3>Wer</h3>
        <div class="pf-label">Kommt infrage</div>
        <div class="pf-chips" role="group" aria-label="Kommt infrage">${elig}</div>
        <div class="pf-label">Fest zuständig</div>
        <div class="pf-chips" role="group" aria-label="Fest zuständig">${fixed}</div>
        <div class="note">${whoNote}</div>
        ${
          d.default_assignee
            ? `<div class="pf-switchrow">
              <span class="grow">Eigene Pflicht<small>${esc(this._ownText(p))}</small></span>
              <button class="pf-switch" role="switch" aria-checked="${p.own_duty}" data-pf="own" aria-label="Eigene Pflicht"></button>
            </div>`
            : ""
        }
      </div>
      <div class="pf-sec">
        <h3>Dauer</h3>
        <div class="pf-stepper">
          <button class="round press" data-pf="step" data-k="duration" data-d="-5" aria-label="5 Minuten weniger">${glyph(GLYPHS.minus, { size: 18, stroke: 2.2 })}</button>
          <input class="pf-input" type="number" inputmode="numeric" min="1" max="${MAX_DURATION}" data-pf-in="duration" value="${Number.isFinite(d.duration) ? d.duration : ""}" aria-label="Minuten">
          <button class="round press" data-pf="step" data-k="duration" data-d="5" aria-label="5 Minuten mehr">${glyph(GLYPHS.plus, { size: 18, stroke: 2.2 })}</button>
          <span class="sub" data-pf-points>${this._pointsText(p.duration)}</span>
        </div>
      </div>
      <div class="pf-sec">
        <h3>Danach</h3>
        ${after.length ? `<div class="note">Kommt selbst nach: ${esc(after.join(", "))}</div>` : ""}
        ${thenRows}
        <label class="pf-field"><span class="sr">Folgeaufgabe hinzufügen</span>
          <select class="pf-input" data-pf-in="then-add"><option value="">+ Folgeaufgabe hinzufügen …</option>${options}</select></label>
        ${p.then.length ? wait : `<div class="note">Folgeaufgaben werden fällig, wenn diese Aufgabe abgehakt ist, z. B. der nächste Arbeitsschritt.</div>`}
      </div>
      <div class="pf-sec">
        <h3>Mehr</h3>
        <label class="pf-field"><span class="pf-label">Raum</span>
          <select class="pf-input" data-pf-in="area"><option value="">Kein Raum</option>${areas}</select></label>
        <label class="pf-field"><span class="pf-label">Notiz, z. B. was sie auslöst</span>
          <input class="pf-input" data-pf-in="trigger_hint" value="${esc(d.trigger_hint || "")}" maxlength="200" autocomplete="off"></label>
        <div class="pf-switchrow">
          <span class="grow">Aktiv<small>Pausierte Aufgaben bekommen keine neuen Termine.</small></span>
          <button class="pf-switch" role="switch" aria-checked="${!!d.active}" data-pf="active" aria-label="Aktiv"></button>
        </div>
        ${t ? `<div class="note">${esc(stats)}. ID ${esc(t.id)}: bleibt beim Umbenennen, z. B. für Automationen.</div>` : ""}
      </div>
      <div class="pf-foot" data-pf-foot>${this._foot()}</div>`;
  }

  _calendarField(d) {
    const cals = (this.st.cat && this.st.cat.calendars) || [];
    const label = `<span class="pf-label">Nur an Tagen mit Termin im Kalender</span>`;
    if (!cals.length)
      return `<div class="pf-field">${label}<div class="note">Zum Beispiel nur an Arbeitstagen. Den Kalender wählst du einmal unter Konfigurieren (Aufgabe bearbeiten), danach steht er hier für alle Aufgaben zur Auswahl.</div></div>`;
    const options = cals.map((c) => `<option value="${esc(c.id)}"${d.day_calendar === c.id ? " selected" : ""}>${esc(c.name)}</option>`).join("");
    const note = d.day_calendar
      ? "An Tagen ohne Termin in diesem Kalender entsteht keine Aufgabe, z. B. im Urlaub."
      : "Weitere Kalender wählst du unter Konfigurieren (Aufgabe bearbeiten).";
    return `<label class="pf-field">${label}
        <select class="pf-input" data-pf-in="day_calendar"><option value="">Jeden Tag nach Rhythmus</option>${options}</select></label>
      <div class="note">${note}</div>`;
  }

  _deadlineText(p) {
    const n = p.deadline_days;
    if (!Number.isFinite(n) || n <= 0) return "Am Fälligkeitstag erledigen, ab dem nächsten Tag gilt sie als überfällig.";
    const weekly = p.rhythm === "weekly" || p.rhythm === "biweekly";
    const days = n === 1 ? "einen Tag" : `${n} Tage`;
    if (weekly && p.weekdays.length === 1 && n < 7) {
      const wd = p.weekdays[0];
      return `Fällig ${WD_LONG[wd]}, Zeit bis ${WD_LONG[(wd + n) % 7]}. Erst danach gilt sie als überfällig.`;
    }
    return `Nach dem Fälligkeitstag bleiben ${days} Zeit, erst danach gilt sie als überfällig.`;
  }

  _ownText(p) {
    const name = this._personName(p.default_assignee);
    return p.own_duty
      ? `Zählt nicht zur gemeinsamen Hausarbeit: Die Punkte kommen zusätzlich auf das Wochenziel von ${name}.`
      : `Für Pflichten, die nur ${name} betreffen. Dann zählt sie nicht zur gemeinsamen Hausarbeit.`;
  }

  _pointsText(duration) {
    return Number.isFinite(duration) && duration >= 1 ? `min · ${plural(pointsOf(duration), "Punkt", "Punkte")}` : "min";
  }

  _nextText(p, t) {
    const icon = glyph(GLYPHS.calendar, { size: 17 });
    const today = this._today();
    let text;
    if (!p.active) text = "Pausiert: Es entstehen keine neuen Termine.";
    else if (p.rhythm === "on_demand")
      text = t && t.after.length ? "Kommt als Folgeaufgabe, außerdem über den Knopf oder die Kachel." : "Bei Bedarf: über die Kachel auf der Karte, den Knopf oder eine Automation.";
    else {
      const next = nextDue({ ...p, last_done: t ? t.last_done : null }, today, this.st.cat);
      const when = next && (dayNum(next) - dayNum(today) === 1 ? "morgen" : longDate(next));
      if (!next) text = "Kein Termin im nächsten Jahr.";
      else if (p.rhythm in MONTHS_OF && !(t && t.last_done) && !p.start)
        text = `Nächster Termin nach Plan: ${when}, weil sie noch nie erledigt wurde. Später geht mit „Erstmals fällig ab“.`;
      else text = `Nächster Termin nach Plan: ${when}.`;
      if (p.day_calendar) {
        const cal = ((this.st.cat && this.st.cat.calendars) || []).find((c) => c.id === p.day_calendar);
        text += cal && cal.days ? " Nur an Tagen mit Termin im Kalender." : " Den Kalender kann Hausmanager gerade nicht lesen, bis dahin gilt jeder Tag.";
      }
      if (t && t.open) text += " Gerade steht noch einer offen.";
    }
    return `${icon}<span>${esc(text)}</span>`;
  }

  // Die Knöpfe bleiben stehen und werden nur umgestellt: Würden sie beim Verlassen eines Feldes
  // neu gezeichnet, ginge das Antippen von „Speichern“ ins Leere
  _foot() {
    const st = this.st;
    return `<div class="pf-err" role="alert" data-pf-errbox hidden></div>
      <div class="pf-btns">
        ${
          st.create
            ? ""
            : `<button class="action press pf-danger" data-pf="delete">${glyph(GLYPHS.trash, { size: 18 })}Löschen</button>
              <button class="action press" data-pf="dup">${glyph(GLYPHS.copy, { size: 18 })}Duplizieren</button>`
        }
        <span class="grow"></span>
        <button class="action press" data-pf="cancel">${st.create ? "Abbrechen" : "Verwerfen"}</button>
        <button class="action press pf-primary" data-pf="save">${st.create ? "Anlegen" : "Speichern"}</button>
      </div>`;
  }

  _renderFoot() {
    const st = this.st;
    const foot = this.slot.querySelector("[data-pf-foot]");
    if (!foot || !st || !st.draft) return;
    const problem = this._problem(this._payload(st.draft));
    const dirty = this._dirty();
    const msg = st.err || (dirty ? problem : "");
    const box = foot.querySelector("[data-pf-errbox]");
    box.textContent = msg;
    box.hidden = !msg;
    foot.querySelector('[data-pf="cancel"]').disabled = !(dirty || st.create);
    const save = foot.querySelector('[data-pf="save"]');
    save.disabled = !(dirty && !problem && !st.busy);
    save.textContent = st.busy ? "Speichere …" : st.create ? "Anlegen" : "Speichern";
  }

  _renderConfirm() {
    const st = this.st;
    const box = this.slot.querySelector("[data-pf-confirm]");
    if (!st || !box) return;
    const c = st.confirm;
    if (!c) {
      box.innerHTML = "";
      return;
    }
    let head;
    let text;
    let buttons;
    if (c.kind === "discard") {
      head = "Änderungen verwerfen?";
      text = "Was du hier geändert hast, ist noch nicht gespeichert.";
      buttons = `<button class="action press" data-pf="confirm-no">Weiter bearbeiten</button>
        <button class="action press pf-danger" data-pf="confirm-discard">Verwerfen</button>`;
    } else {
      const t = this._task(st.sel);
      if (!t) return;
      const by = t.after.map((id) => (this._task(id) || { name: id }).name);
      head = `„${t.name}“ löschen?`;
      text = `Offene Termine fallen weg. Erledigtes und Punkte bleiben.${
        by.length ? ` Sie fällt auch als Folgeaufgabe aus „${by.join("“, „")}“.` : ""
      }${t.rhythm === "on_demand" ? " Ihr Knopf verschwindet." : ""} Soll sie nur eine Zeit lang nicht anfallen, ist Pausieren besser.`;
      buttons = `<button class="action press" data-pf="confirm-no">Abbrechen</button>
        ${t.active ? `<button class="action press" data-pf="confirm-pause">Pausieren</button>` : ""}
        <button class="action press pf-danger" data-pf="confirm-delete">${glyph(GLYPHS.trash, { size: 18 })}Löschen</button>`;
    }
    box.innerHTML = `
      <div class="pf-confirm">
        <div class="scrim" aria-hidden="true"></div>
        <div class="dialog" role="alertdialog" aria-modal="true" aria-label="${esc(head)}" tabindex="-1">
          <h2>${esc(head)}</h2>
          <div class="done-text">${esc(text)}</div>
          <div class="actions">${buttons}</div>
        </div>
      </div>`;
    const dialog = box.querySelector(".dialog");
    if (dialog) dialog.focus({ preventScroll: true });
  }

  // ----------------------------------------------------------- Bedienung

  _onKey(e) {
    if (e.key !== "Escape" || !this.st) return;
    e.stopPropagation();
    const st = this.st;
    if (st.confirm) {
      st.confirm = null;
      this._renderConfirm();
    } else if (st.draft) this._leave(() => this._deselect());
    else this._leave(() => this.hide());
  }

  // Erst nachfragen, wenn ungespeicherte Änderungen verloren gingen
  _leave(next) {
    if (this._dirty()) {
      this.st.confirm = { kind: "discard", next };
      this._renderConfirm();
    } else next();
  }

  _onClick(e) {
    const el = e.target.closest("[data-pf]");
    const st = this.st;
    if (!el || !st) return;
    const v = el.dataset.v;
    const d = st.draft;
    switch (el.dataset.pf) {
      case "close":
        this._leave(() => this.hide());
        break;
      case "new":
        this._leave(() => this._new());
        break;
      case "pick":
        if (v !== st.sel || st.create) this._leave(() => this._pick(v));
        break;
      case "back":
        this._leave(() => this._deselect());
        break;
      case "filter":
        st.filter = v;
        this._renderList();
        break;
      case "toggle":
        this._toggle(v);
        break;
      case "set":
        this._set(el.dataset.k, v);
        break;
      case "wd":
        this._toggleWeekday(v);
        break;
      case "own":
        if (!d) return;
        d.own_duty = !d.own_duty;
        this._renderEdit(true);
        break;
      case "elig":
        if (!d) return;
        d.eligible = !v ? [] : d.eligible.includes(v) ? d.eligible.filter((x) => x !== v) : [...d.eligible, v];
        this._renderEdit(true);
        break;
      case "icons":
        st.icons = !st.icons;
        this._renderEdit(true);
        break;
      case "icon":
        if (!d) return;
        d.icon = v;
        this._renderEdit(true);
        break;
      case "step":
        this._step(el.dataset.k, Number(el.dataset.d));
        break;
      case "then-del":
        if (!d) return;
        d.then = d.then.filter((x) => x !== v);
        this._renderEdit(true);
        break;
      case "wait":
        if (!d) return;
        d.then_wait = v === "now" ? 0 : v === "trigger" ? null : d.then_wait > 0 ? d.then_wait : 60;
        this._renderEdit(true);
        break;
      case "active":
        if (!d) return;
        d.active = !d.active;
        this._renderEdit(true);
        break;
      case "save":
        this._save();
        break;
      case "cancel":
        if (st.create) this._deselect();
        else {
          const t = this._task(st.sel);
          if (t) this._load(t);
          this._renderEdit(true);
        }
        break;
      case "dup":
        this._leave(() => this._duplicate());
        break;
      case "delete":
        st.confirm = { kind: "delete" };
        this._renderConfirm();
        break;
      case "confirm-no":
        st.confirm = null;
        this._renderConfirm();
        break;
      case "confirm-discard": {
        const next = st.confirm && st.confirm.next;
        st.confirm = null;
        st.draft = null;
        this._renderConfirm();
        if (next) next();
        break;
      }
      case "confirm-pause":
        st.confirm = null;
        this._renderConfirm();
        this._toggle(st.sel, false);
        break;
      case "confirm-delete":
        this._remove();
        break;
      default:
        break;
    }
  }

  _onInput(e, changed) {
    const el = e.target.closest("[data-pf-in]");
    const st = this.st;
    if (!el || !st) return;
    const k = el.dataset.pfIn;
    if (k === "query") {
      st.query = el.value;
      this._renderList();
      return;
    }
    const d = st.draft;
    if (!d) return;
    st.err = "";
    const num = (value) => (value === "" ? NaN : Number(value));
    switch (k) {
      case "name":
      case "category":
      case "trigger_hint":
        d[k] = el.value;
        break;
      case "icon": {
        d.icon = el.value;
        const prev = this.slot.querySelector("[data-pf-iconprev]");
        const icon = el.value.trim();
        if (prev && (!icon || ICON_FORMAT.test(icon))) prev.setAttribute("icon", icon || DEFAULT_ICON);
        break;
      }
      case "duration":
        d.duration = num(el.value);
        this._updatePoints();
        break;
      case "max_postpone_days":
        d.max_postpone_days = num(el.value);
        break;
      case "deadline_days":
        d.deadline_days = num(el.value);
        this._updateDeadline();
        break;
      case "day_calendar":
        d.day_calendar = el.value || null;
        this._renderEdit(true);
        return;
      case "start":
        d.start = el.value || null;
        this._updateNext();
        break;
      case "area":
        d.area = el.value || null;
        break;
      case "then-add":
        if (!changed || !el.value) return;
        d.then = [...d.then, el.value];
        this._renderEdit(true);
        return;
      case "wait-h":
      case "wait-m": {
        const h = num((this.slot.querySelector('[data-pf-in="wait-h"]') || {}).value || "0");
        const m = num((this.slot.querySelector('[data-pf-in="wait-m"]') || {}).value || "0");
        d.then_wait = Math.round(h * 60 + m);
        break;
      }
      default:
        return;
    }
    this._renderFoot();
  }

  _updateDeadline() {
    const el = this.slot.querySelector("[data-pf-deadline]");
    if (el && this.st.draft) el.textContent = this._deadlineText(this._payload(this.st.draft));
  }

  _toggleWeekday(v) {
    const d = this.st.draft;
    if (!d) return;
    const weekly = d.rhythm === "weekly" || d.rhythm === "biweekly";
    let days = this._payload(d).weekdays;
    if (v === "") days = [];
    else if (v === "work") days = [...WORKDAYS];
    else {
      const n = Number(v);
      days = days.includes(n) ? days.filter((x) => x !== n) : [...days, n];
    }
    // Wöchentlich braucht mindestens einen Tag
    if (weekly && !days.length) return;
    d.weekdays = days.sort((a, b) => a - b);
    this._renderEdit(true);
  }

  _updatePoints() {
    const el = this.slot.querySelector("[data-pf-points]");
    if (el && this.st.draft) el.textContent = this._pointsText(this.st.draft.duration);
  }

  _updateNext() {
    const el = this.slot.querySelector("[data-pf-next]");
    const st = this.st;
    if (el && st.draft) el.innerHTML = this._nextText(this._payload(st.draft), st.create ? null : this._task(st.sel));
  }

  _set(k, v) {
    const d = this.st.draft;
    if (!d) return;
    if (k === "rhythm") {
      d.rhythm = v;
      if ((v === "weekly" || v === "biweekly") && !(d.weekdays || []).length) d.weekdays = [0];
    } else d[k] = v || null;
    this._renderEdit(true);
  }

  _step(k, delta) {
    const d = this.st.draft;
    if (!d) return;
    const [min, max] = k === "duration" ? [1, MAX_DURATION] : k === "deadline_days" ? [0, MAX_DEADLINE] : [0, MAX_POSTPONE];
    const now = Number.isFinite(d[k]) ? d[k] : min;
    d[k] = Math.max(min, Math.min(max, now + delta));
    const input = this.slot.querySelector(`[data-pf-in="${k}"]`);
    if (input) input.value = d[k];
    if (k === "duration") this._updatePoints();
    if (k === "deadline_days") this._updateDeadline();
    this._renderFoot();
  }

  _pick(id) {
    const t = this._task(id);
    if (!t) return;
    this._clear();
    this.st.sel = id;
    this._load(t);
    this._renderList();
    this._renderEdit();
  }

  _deselect() {
    this._clear();
    this._renderList();
    this._renderEdit();
  }

  _new(from = null) {
    const st = this.st;
    this._clear();
    st.create = true;
    const empty = {
      name: "", category: DEFAULT_CATEGORY, icon: null, rhythm: "weekly", weekdays: [0], week_parity: null, time_of_day: null,
      start: null, max_postpone_days: 3, deadline_days: 0, day_calendar: null, duration: 10, eligible: [], default_assignee: null,
      own_duty: false, then: [], then_wait: 0,
      area: null, trigger_hint: null, active: true,
    };
    st.draft = from ? { ...JSON.parse(JSON.stringify(from)), name: `${from.name} (Kopie)` } : empty;
    // Unverändert neu: ohne Rückfrage wieder weg. Eine Kopie gilt gleich als Änderung
    st.base = from ? "" : JSON.stringify(this._payload(empty));
    this._renderList();
    this._renderEdit();
    const name = this.slot.querySelector('[data-pf-in="name"]');
    if (name && !from) name.focus({ preventScroll: true });
  }

  // Kopie der gespeicherten Fassung; ungespeicherte Änderungen fragt _leave vorher ab
  _duplicate() {
    const t = this._task(this.st.sel);
    if (t) this._new(this._payload(t));
  }

  async _save() {
    const st = this.st;
    if (!st || !st.draft || st.busy) return;
    const p = this._payload(st.draft);
    if (this._problem(p) || !this._dirty()) return;
    const hass = this.card._hass;
    const before = st.create ? null : this._task(st.sel);
    st.busy = true;
    st.err = "";
    this._renderFoot();
    let res;
    try {
      res = await hass.callWS({ type: "hausmanager/task/save", ...(before ? { task_id: before.id } : {}), task: p });
    } catch (err) {
      if (!this.st) return;
      st.busy = false;
      st.err = this.card._errorText(err);
      this._renderFoot();
      return;
    }
    if (!this.st) return;
    Object.assign(st, { busy: false, create: false, sel: res.task_id, base: JSON.stringify(p), seen: "", icons: false });
    if (res.created) {
      this.card._toast(`„${p.name}“ angelegt`, () => hass.callWS({ type: "hausmanager/task/remove", task_id: res.task_id }));
    } else {
      const old = this._payload(before);
      this.card._toast(`„${p.name}“ gespeichert`, () => hass.callWS({ type: "hausmanager/task/save", task_id: res.task_id, task: old }));
    }
    const t = this._task(res.task_id);
    if (t && !res.created) st.seen = JSON.stringify(t);
    this._renderList();
    this._renderEdit(true);
  }

  async _toggle(id, value = null) {
    const t = this._task(id);
    if (!t) return;
    const next = value === null ? !t.active : value;
    const st = this.st;
    // Ist die Aufgabe gerade offen im Formular, zieht der Schalter dort mit
    if (st.draft && st.sel === id && !st.create) {
      const base = JSON.parse(st.base);
      base.active = next;
      st.base = JSON.stringify(base);
      st.draft.active = next;
      this._renderEdit(true);
    }
    const hass = this.card._hass;
    try {
      await hass.callWS({ type: "hausmanager/task/save", task_id: id, task: { active: next } });
    } catch (err) {
      this.card._toast(this.card._errorText(err));
      return;
    }
    this.card._toast(`„${t.name}“ ${next ? "ist wieder aktiv" : "pausiert"}`, () =>
      hass.callWS({ type: "hausmanager/task/save", task_id: id, task: { active: !next } })
    );
  }

  async _remove() {
    const st = this.st;
    const t = st && this._task(st.sel);
    st.confirm = null;
    this._renderConfirm();
    if (!t) return;
    try {
      await this.card._hass.callWS({ type: "hausmanager/task/remove", task_id: t.id });
    } catch (err) {
      this.card._toast(this.card._errorText(err));
      return;
    }
    if (!this.st) return;
    this.card._toast(`„${t.name}“ gelöscht`);
    this._deselect();
  }
}

// ------------------------------------------------------------------ Karte

class HausmanagerCard extends HTMLElement {
  constructor() {
    super();
    this._board = null;
    this._error = null;
    // day: 0 heute, 1 morgen, 2 übermorgen; pull: offenes „Heute vorziehen“ ({ date, task });
    // prefs: Bewertungsrunde ({ step: who | rate | list, person, queue, pos, data, shown })
    this._ui = { sheet: null, pull: null, next: null, day: 0, rules: false, prefs: null, toast: null, cele: null, fx: null };
    this._fxCount = 0;
    this._press = null;
    this._drag = null;
    this._suppressClick = false;
    this._parts = [];
    this._raf = null;
    this._retries = 0;
    this._onReady = () => this._resubscribe();
    this.attachShadow({ mode: "open" });
    this.shadowRoot.innerHTML = `<style>${STYLE}</style><div class="root" role="region" aria-label="Hausmanager"><div class="main"></div></div>`;
    this._root = this.shadowRoot.querySelector(".root");
    this._main = this.shadowRoot.querySelector(".main");
    this._root.addEventListener("click", (e) => this._onClick(e));
    this._root.addEventListener("pointerdown", (e) => this._onPointerDown(e));
    this._root.addEventListener("pointermove", (e) => this._onPointerMove(e));
    this._root.addEventListener("pointerup", (e) => this._onPointerUp(e));
    this._root.addEventListener("pointercancel", () => this._cancelPress());
    this._root.addEventListener("contextmenu", (e) => {
      if (e.target.closest("[data-chip]")) e.preventDefault();
    });
    this._root.addEventListener("touchmove", (e) => this._drag && e.preventDefault(), { passive: false });
  }

  static getStubConfig() {
    return {};
  }

  setConfig(config) {
    this._config = { title: "Haushalt", show_on_demand: true, ...(config || {}) };
    if (this._board) this._renderAll();
  }

  getCardSize() {
    return 12;
  }

  getGridOptions() {
    return { columns: "full", rows: "auto" };
  }

  // In einer Panel-Ansicht füllt die Karte die ganze Fläche
  set isPanel(value) {
    this.toggleAttribute("panel", !!value);
  }

  set layout(value) {
    if (value === "panel") this.toggleAttribute("panel", true);
  }

  set hass(hass) {
    const first = !this._hass;
    const dark = !!(hass && hass.themes && hass.themes.darkMode);
    const changed = this._dark !== dark;
    this._hass = hass;
    this._dark = dark;
    if (first || changed) this._applyTheme();
    // Nach einem Fehler übernimmt der Zeitgeber, nicht jede neue hass-Version
    if (this.isConnected && !this._unsub && !this._retryTimer) this._subscribe();
  }

  connectedCallback() {
    if (this._hass && !this._unsub) this._subscribe();
    this._ensureLayer();
  }

  disconnectedCallback() {
    this._unsubscribe();
    if (this._conn) this._conn.removeEventListener("ready", this._onReady);
    this._conn = null;
    clearTimeout(this._retryTimer);
    this._retryTimer = null;
    clearTimeout(this._toastTimer);
    clearTimeout(this._celeTimer);
    clearTimeout(this._fxTimer);
    clearTimeout(this._pressTimer);
    if (this._raf) cancelAnimationFrame(this._raf);
    this._raf = null;
    this._parts = [];
    if (this._pflege) this._pflege.hide();
    this._pflege = null;
    if (this._layerHost) this._layerHost.remove();
    this._layerHost = null;
    this._layer = null;
  }

  // ------------------------------------------------------------- Daten

  async _subscribe() {
    if (this._subscribing || !this._hass || !this._hass.connection) return;
    const conn = this._hass.connection;
    if (this._conn !== conn && typeof conn.addEventListener === "function") {
      // Nach einem Neustart von Home Assistant neu abonnieren
      if (this._conn) this._conn.removeEventListener("ready", this._onReady);
      this._conn = conn;
      conn.addEventListener("ready", this._onReady);
    }
    this._subscribing = true;
    clearTimeout(this._retryTimer);
    this._retryTimer = null;
    try {
      const unsub = await conn.subscribeMessage((board) => this._onBoard(board), { type: "hausmanager/board/subscribe" });
      if (this.isConnected) this._unsub = unsub;
      else Promise.resolve(unsub()).catch(() => {});
      this._error = null;
      this._retries = 0;
    } catch (err) {
      this._error = "Hausmanager antwortet nicht. Ist die Integration eingerichtet und geladen?";
      this._renderBoard();
      // Beim Start von Home Assistant ist die Integration evtl. noch nicht geladen
      this._retries += 1;
      this._retryTimer = setTimeout(() => {
        this._retryTimer = null;
        if (this.isConnected && !this._unsub) this._subscribe();
      }, Math.min(60000, this._retries * 10000));
    } finally {
      this._subscribing = false;
    }
  }

  _resubscribe() {
    if (!this.isConnected) return;
    this._unsubscribe();
    this._subscribe();
  }

  _unsubscribe() {
    if (this._unsub) {
      const unsub = this._unsub;
      this._unsub = null;
      Promise.resolve(unsub()).catch(() => {});
    }
  }

  _onBoard(board) {
    this._board = board;
    if (this._drag) {
      this._boardPending = true; // nach dem Ziehen zeichnen, sonst reißt die Geste ab
      return;
    }
    if (this._ui.sheet && !this._item(this._ui.sheet)) this._ui.sheet = null;
    if (this._ui.pull && !this._preview(this._ui.pull.date, this._ui.pull.task)) this._ui.pull = null;
    if (!(board.upcoming || []).length) this._ui.day = 0;
    this._renderAll();
    if (this._waiting) this._checkWaiting();
  }

  _persons() {
    return (this._board && this._board.persons) || [];
  }

  _person(id) {
    return this._persons().find((p) => p.id === id) || null;
  }

  _item(id) {
    return ((this._board && this._board.items) || []).find((i) => i.id === id) || null;
  }

  _days() {
    return (this._board && this._board.upcoming) || [];
  }

  _preview(date, taskId) {
    const day = this._days().find((d) => d.date === date);
    return (day && day.tasks.find((t) => t.task_id === taskId)) || null;
  }

  // Tage zwischen heute und einem ISO-Datum
  _offset(iso) {
    const [a, b] = [this._board.today, iso].map((d) => Date.UTC(+d.slice(0, 4), +d.slice(5, 7) - 1, +d.slice(8, 10)));
    return Math.round((b - a) / 86400000);
  }

  _weekday(iso) {
    return new Intl.DateTimeFormat("de-DE", { weekday: "long" }).format(new Date(`${iso}T12:00:00`));
  }

  // „morgen“, „übermorgen“ oder der Wochentag
  _dayWord(iso) {
    const n = this._offset(iso);
    return n === 1 ? "morgen" : n === 2 ? "übermorgen" : this._weekday(iso);
  }

  // Bis wann eine offene Aufgabe mit „Zeit dafür“ Zeit hat; leer ohne Frist oder wenn sie schon überfällig ist
  _until(item) {
    if (!item.until || item.status !== "open" || item.late > 0) return "";
    const n = this._offset(item.until);
    if (n <= 0) return "bis heute";
    if (n === 1) return "bis morgen";
    return n < 7 ? `bis ${this._weekday(item.until)}` : `bis ${shortDate(item.until)}`;
  }

  // Von welchem kommenden Tag eine offene Aufgabe vorgezogen ist; leer, wenn der Tag schon da ist
  _pulledFrom(item) {
    return item.pulled_from && item.status === "open" && this._offset(item.pulled_from) > 0 ? this._dayWord(item.pulled_from) : "";
  }

  _laneOf(item) {
    return item.assignee || FAMILY;
  }

  _nameOf(lane) {
    if (lane === FAMILY) return "Für alle";
    const p = this._person(lane);
    return p ? p.name : "";
  }

  _colors(lane) {
    const p = lane === FAMILY ? null : this._person(lane);
    return paint(p ? p.color : FAMILY_COLOR, this._dark);
  }

  _icon(item) {
    return `<ha-icon icon="${esc(item.icon || DEFAULT_ICON)}"></ha-icon>`;
  }

  _order(a, b) {
    const rank = (i) => (i.time_of_day ? TIME_RANK[i.time_of_day] ?? 1 : 1);
    return (b.late || 0) - (a.late || 0) || rank(a) - rank(b) || b.duration - a.duration || a.name.localeCompare(b.name, "de");
  }

  // ------------------------------------------------------------- Darstellung

  _applyTheme() {
    const theme = THEMES[this._dark ? "dark" : "light"];
    const vars = Object.entries(theme).map(([k, v]) => `--${k}:${v}`).join(";");
    this._root.setAttribute("style", vars);
    if (this._layer) this._layer.setAttribute("style", vars);
    if (this._board) this._renderAll();
  }

  _ensureLayer() {
    if (this._layerHost) return;
    // Dialoge, Hinweise und Effekte liegen direkt im Dokument, damit sie über allem liegen
    const host = document.createElement("div");
    host.setAttribute("data-hausmanager-layer", "");
    const shadow = host.attachShadow({ mode: "open" });
    shadow.innerHTML = `<style>${STYLE}</style><div class="layer"><div data-slot="ghost"></div><div data-slot="sheet"></div><div data-slot="rules"></div><div data-slot="prefs"></div><div data-slot="pflege"></div><div data-slot="cele"></div><div data-slot="toast"></div><canvas aria-hidden="true"></canvas></div>`;
    document.body.appendChild(host);
    this._layerHost = host;
    this._layer = shadow.querySelector(".layer");
    this._canvas = shadow.querySelector("canvas");
    this._slots = {};
    shadow.querySelectorAll("[data-slot]").forEach((el) => {
      this._slots[el.dataset.slot] = el;
    });
    this._pflege = new PflegeView(this, this._slots.pflege);
    this._layer.addEventListener("click", (e) => this._onClick(e));
    this._layer.addEventListener("keydown", (e) => {
      if (e.key === "Escape") this._closeOverlays();
    });
    this._applyTheme();
  }

  // Pflege nur für Admins; mit „pflege: false“ lässt sich der Knopf ausblenden, z. B. auf einem Familien-Tablet
  _canMaintain() {
    return this._config.pflege !== false && !!(this._hass && this._hass.user && this._hass.user.is_admin);
  }

  _renderAll() {
    this._renderBoard();
    this._renderSheet();
    this._renderRules();
    this._renderPrefs();
    this._renderToast();
    this._renderCele();
  }

  _renderBoard() {
    if (this._error) {
      this._main.innerHTML = `<div class="notice">${esc(this._error)}</div>`;
      return;
    }
    const b = this._board;
    if (!b) {
      this._main.innerHTML = `<div class="notice">Lade Hausmanager …</div>`;
      return;
    }
    if (!b.loaded) {
      this._main.innerHTML = `<div class="notice">Hausmanager ist gerade nicht geladen.</div>`;
      return;
    }
    const items = b.items || [];
    const doneCount = items.filter((i) => i.status === "done").length;
    const date = new Intl.DateTimeFormat("de-DE", { weekday: "long", day: "numeric", month: "long" }).format(
      new Date(`${b.today}T12:00:00`)
    );
    const t = THEMES[this._dark ? "dark" : "light"];
    const persons = this._persons();
    const day = this._ui.day > 0 ? this._days()[this._ui.day - 1] : null;
    const body = day
      ? this._previewLane(day)
      : `${this._familyLane(items)}
      ${this._nextUp(b)}
      <div class="cols">${persons.map((p) => this._personLane(p, items)).join("")}</div>
      ${this._config.show_on_demand && (b.on_demand || []).length ? this._needs(b) : ""}`;
    this._main.innerHTML = `
      <header class="head">
        <div>
          <div class="date">${esc(date)} · Saison ${b.season}, Woche ${b.season_week} von ${b.season_weeks}</div>
          <h1>${esc(this._config.title)}</h1>
        </div>
        <div class="progress">
          <span class="label">${doneCount} von ${items.length} erledigt</span>
          <div class="bar"><div style="width:${pct(doneCount, items.length)};background:${t.good}"></div></div>
          <div class="pills">
            <button class="pill press" data-act="prefs">Vorlieben</button>
            <button class="pill press" data-act="rules">Punkte-Regeln</button>
            ${this._canMaintain() ? `<button class="pill press" data-act="pflege">Pflege</button>` : ""}
          </div>
        </div>
      </header>
      ${this._dayBar(items)}
      ${body}`;
  }

  _dayBar(items) {
    const days = this._days();
    // Nur die Zahl, nie Namen: niemand soll vorgeführt werden
    const waiting = items.filter((i) => i.status === "open" && i.late >= LONG_WAIT_DAYS).length;
    const hint = waiting
      ? `<span class="waiting">${glyph(GLYPHS.hourglass, { size: 16, stroke: 2 })}${
          waiting === 1 ? "1 Aufgabe wartet schon länger" : `${waiting} Aufgaben warten schon länger`
        }</span>`
      : "";
    if (!days.length) return hint ? `<div class="daybar"><span></span>${hint}</div>` : "";
    const tabs = DAY_TABS.slice(0, days.length + 1)
      .map((label, n) => {
        const on = n === this._ui.day;
        const count = n > 0 ? days[n - 1].tasks.filter((x) => x.pullable).length : 0;
        const title = n > 0 ? `${label}, ${this._weekday(days[n - 1].date)}` : label;
        return `<button class="seg-btn${on ? " on" : ""}" role="tab" aria-selected="${on}" data-act="day" data-day="${n}"
          title="${esc(title)}">${label}${count ? `<span class="seg-count" aria-label="${esc(plural(count, "Aufgabe", "Aufgaben"))}">${count}</span>` : ""}</button>`;
      })
      .join("");
    return `<div class="daybar"><div class="seg" role="tablist" aria-label="Tag">${tabs}</div>${hint}</div>`;
  }

  _previewLane(day) {
    const c = this._colors(FAMILY);
    const word = this._dayWord(day.date);
    const date = new Intl.DateTimeFormat("de-DE", { weekday: "long", day: "numeric", month: "long" }).format(
      new Date(`${day.date}T12:00:00`)
    );
    const tasks = day.tasks.filter((x) => x.pullable).sort((a, b) => this._order(a, b));
    const daily = day.tasks.filter((x) => !x.pullable).sort((a, b) => a.name.localeCompare(b.name, "de"));
    const rest = this._board.auto_assign
      ? "Ohne Namen verteilt Hausmanager die Aufgabe am Tag selbst."
      : "Ohne Namen steht die Aufgabe dann für alle an.";
    const chips = tasks.map((x) => this._previewChip(x, day.date)).join("");
    return `
      <section class="lane preview" aria-label="${esc(`Vorschau ${word}`)}" style="${laneStyle(c)}">
        <div class="lane-head">
          <div class="avatar" aria-hidden="true">${glyph(GLYPHS.calendar, { size: 21 })}</div>
          <div class="grow">
            <h2>${esc(word.charAt(0).toUpperCase() + word.slice(1))}: ${esc(date)}</h2>
            <div class="sub">Antippen holt eine Aufgabe auf heute, mit den Punkten für heute. ${esc(rest)}</div>
          </div>
          <span class="count">${tasks.length ? plural(tasks.length, "Aufgabe", "Aufgaben") : ""}</span>
        </div>
        <div class="fam-items">
          ${chips || `<div class="fam-empty">Für ${esc(word)} steht nichts an, das sich vorziehen lässt.</div>`}
        </div>
        ${daily.length ? `<div class="daily-note">Dazu wie jeden Tag: ${esc(daily.map((x) => x.name).join(", "))}.</div>` : ""}
      </section>`;
  }

  _previewChip(x, date) {
    const tod = x.time_of_day ? TIMES[x.time_of_day] : "";
    const c = this._colors(x.assignee || FAMILY);
    const who = x.assignee ? this._nameOf(x.assignee) : "";
    const label = `${x.name}, ${x.duration} Minuten${who ? `, ${who}` : ""}${x.postponed ? ", aufgeschoben" : ""}. Antippen, um es heute zu machen.`;
    return `
      <div class="chip pv" style="${laneStyle(c)}">
        <button class="chip-main press" data-act="pull-open" data-date="${esc(date)}" data-task="${esc(x.task_id)}" aria-label="${esc(label)}">
          <span class="ticon" aria-hidden="true">${this._icon(x)}</span>
          <span class="chip-text">
            <span class="chip-name clamp">${esc(x.name)}</span>
            <span class="meta">
              <span>${x.duration} min · ${x.points} P</span>
              ${tod ? `<span class="tod">${glyph(x.time_of_day === "evening" ? GLYPHS.moon : GLYPHS.sun, { size: 13, stroke: 2 })}${tod}</span>` : ""}
              ${who ? `<span class="who"><i></i>${esc(who)}</span>` : ""}
              ${x.postponed ? `<span class="moved">aufgeschoben</span>` : ""}
            </span>
          </span>
          <span class="pv-go" aria-hidden="true">${glyph(GLYPHS.pull, { size: 18, stroke: 2 })}</span>
        </button>
      </div>`;
  }

  _familyLane(items) {
    const c = this._colors(FAMILY);
    const open = items.filter((i) => !i.assignee && i.status === "open").sort((a, b) => this._order(a, b));
    return `
      <section class="lane" data-lane="${FAMILY}" aria-label="Für alle" style="${laneStyle(c)}">
        <div class="lane-head">
          <div class="avatar" aria-hidden="true">${glyph(GLYPHS.house, { size: 22 })}</div>
          <div class="grow">
            <h2>Für alle</h2>
            <div class="sub">Wer Zeit hat, übernimmt. Erledigtes wandert mit den Punkten zur Person.</div>
          </div>
          <span class="count">${open.length ? `${open.length} offen` : ""}</span>
        </div>
        <div class="fam-items">
          ${open.map((i) => this._chip(i, FAMILY)).join("")}
          ${open.length ? "" : `<div class="fam-empty">Gerade nichts offen.</div>`}
        </div>
      </section>`;
  }

  // Folgeaufgaben, die noch warten: kommen von selbst, Antippen macht sie sofort fällig
  _nextUp(b) {
    const list = b.waiting || [];
    if (!list.length) return "";
    return `
      <section class="needs nexts" aria-label="Als Nächstes">
        <div class="needs-head"><h2>Als Nächstes</h2><span class="sub">Kommt von selbst, wenn es so weit ist. Antippen macht es gleich fällig.</span></div>
        <div class="fam-items">${list.map((w) => this._nextChip(w)).join("")}</div>
      </section>`;
  }

  _waitingFor(w) {
    if (!w.ready_at) return "wartet";
    // Ortszeit von Home Assistant, wie gespeichert
    const day = w.ready_at.slice(0, 10);
    const time = w.ready_at.slice(11, 16);
    const n = this._offset(day);
    if (n <= 0) return `ab ${time}`;
    return `${n === 1 ? "morgen" : this._dayWord(day)} ab ${time}`;
  }

  _nextChip(w) {
    const when = this._waitingFor(w);
    const label = `${w.name}, ${w.duration} Minuten, ${when}${w.after ? `, nach ${w.after}` : ""}. Antippen, um es gleich fällig zu machen.`;
    return `
      <div class="chip pv nx" style="${laneStyle(this._colors(FAMILY))}">
        <button class="chip-main press" data-act="next-open" data-id="${esc(w.id)}" aria-label="${esc(label)}">
          <span class="ticon" aria-hidden="true">${this._icon(w)}</span>
          <span class="chip-text">
            <span class="chip-name clamp">${esc(w.name)}</span>
            <span class="meta">
              <span>${w.duration} min · ${w.points} P</span>
              <span class="tod">${glyph(GLYPHS.clock, { size: 13, stroke: 2 })}${esc(when)}</span>
            </span>
            ${w.after ? `<span class="after">nach „${esc(w.after)}“</span>` : ""}
          </span>
        </button>
      </div>`;
  }

  _personLane(p, items) {
    const c = this._colors(p.id);
    const mine = items.filter((i) => i.assignee === p.id);
    const open = mine.filter((i) => i.status === "open").sort((a, b) => this._order(a, b));
    const done = mine.filter((i) => i.status === "done").sort((a, b) => String(a.done_at).localeCompare(String(b.done_at)));
    const total = open.length + done.length;
    const goal = p.week_goal || 0;
    const wk = p.week_points || 0;
    const fx = this._ui.fx && this._ui.fx.who === p.id ? this._ui.fx : null;
    const gem = p.gem;
    const gp = gem ? GEM_PAINT[gem] || STAR_PAINT : null;
    const bonusLabel = p.bonus_capped
      ? "Bonus diese Woche voll"
      : p.week_reached && wk <= p.week_full
        ? `Bonus zählt über ${p.week_full} P`
        : "Bonustopf";
    const week = goal
      ? `
        <div class="week">
          <div class="week-row"><span>${p.week_reached ? "Wochenziel erreicht" : "Wochenziel"}</span>
            <b class="${fx ? "bump" : ""}">${wk} / ${goal} P</b></div>
          <div class="bar"><div style="width:${pct(wk, goal)};background:var(--color)"></div></div>
          <div class="week-row" style="margin-top:3px">
            <span class="bonus-label">${glyph(GLYPHS.star, { size: 13, stroke: 2, strokeColor: "var(--goldInk)" })}<span>${bonusLabel}</span></span>
            <span class="gold">${p.bonus_pot} / ${goal} P</span></div>
          <div class="bar thin"><div style="width:${pct(p.bonus_pot, goal)};background:var(--gold)"></div></div>
        </div>`
      : `<div class="week"><div class="week-row"><span>Ohne Wochenziel</span><b class="${fx ? "bump" : ""}">${wk} P</b></div></div>`;
    return `
      <section class="lane col" data-lane="${esc(p.id)}" aria-label="${esc(p.name)}" style="${laneStyle(c)}">
        <div class="lane-head">
          <div class="avatar" aria-hidden="true">${esc(p.name.charAt(0))}</div>
          <div class="grow">
            <h2>${esc(p.name)}</h2>
            <div class="stats">
              <span class="stars">${glyph(GLYPHS.star, { size: 14, stroke: 1.2, fill: "currentColor" })}${p.stars}<span class="sr"> Sterne</span></span>
              <span>Level ${p.level}</span>
              ${gem ? `<span class="gemtag">${glyph(GLYPHS.gem, { size: 15, stroke: 1.4, fill: gp[0], strokeColor: gp[1] })}${esc(gem)}</span>` : ""}
            </div>
          </div>
          <span class="count">${total ? `${done.length}/${total}` : ""}</span>
          ${fx ? `<span class="float" aria-hidden="true">${esc(fx.text)}</span>` : ""}
        </div>
        ${week}
        ${open.map((i) => this._chip(i, p.id)).join("")}
        ${open.length ? "" : `<div class="empty">${glyph(GLYPHS.sparkle, { size: 22 })}<span>${total ? "Alles erledigt" : "Heute nichts zu tun"}</span></div>`}
        ${done.length ? `<div class="done-list"><div class="done-title">Erledigt</div>${done.map((i) => this._doneRow(i)).join("")}</div>` : ""}
      </section>`;
  }

  _chip(i, lane) {
    const tod = i.time_of_day ? TIMES[i.time_of_day] : "";
    const lifted = this._drag && this._drag.id === i.id ? " lifted" : "";
    const checkLabel = lane === FAMILY ? `${i.name} erledigt: Wer war es?` : `${i.name} erledigt (${this._nameOf(lane)})`;
    return `
      <div class="chip${lifted}" data-chip="${esc(i.id)}">
        <button class="chip-main press" data-act="open" data-id="${esc(i.id)}" data-drag="${esc(i.id)}"
          aria-label="${esc(`${i.name}, ${i.duration} Minuten. Antippen für Aktionen.`)}">
          <span class="ticon" aria-hidden="true">${this._icon(i)}</span>
          <span class="chip-text">
            <span class="chip-name clamp">${esc(i.name)}</span>
            <span class="meta">
              <span>${i.duration} min · ${i.points} P</span>
              ${tod ? `<span class="tod">${glyph(i.time_of_day === "evening" ? GLYPHS.moon : GLYPHS.sun, { size: 13, stroke: 2 })}${tod}</span>` : ""}
              ${i.late > 0 ? `<span class="late">${i.late >= LONG_WAIT_DAYS ? glyph(GLYPHS.hourglass, { size: 12, stroke: 2.2 }) : ""}${i.late === 1 ? "seit gestern" : `seit ${i.late} Tagen`}</span>` : ""}
              ${this._until(i) ? `<span>${esc(this._until(i))}</span>` : ""}
              ${this._pulledFrom(i) ? `<span class="pulled">${glyph(GLYPHS.pull, { size: 12, stroke: 2.2 })}von ${esc(this._pulledFrom(i))}</span>` : i.manual ? "<span>von Hand</span>" : ""}
            </span>
          </span>
        </button>
        <button class="check press" data-act="check" data-id="${esc(i.id)}" aria-label="${esc(checkLabel)}">
          <span class="ring" aria-hidden="true">${glyph(GLYPHS.check, { size: 16, stroke: 2.6 })}</span>
        </button>
      </div>`;
  }

  _doneRow(i) {
    const by = i.done_by;
    const c = this._colors(by || FAMILY);
    const time = clock(i.done_at);
    const when = by && by !== i.assignee ? `${this._nameOf(by)} · ${time}` : time;
    const label = `${i.name}, erledigt${by ? ` von ${this._nameOf(by)}` : ""} um ${time}${i.from_family ? ", aus Für alle übernommen" : ""}. Antippen zum Öffnen.`;
    return `
      <button class="done-row" data-act="open" data-id="${esc(i.id)}" aria-label="${esc(label)}" style="${laneStyle(c)}">
        <span class="done-dot" aria-hidden="true">${glyph(GLYPHS.check, { size: 13, stroke: 3 })}</span>
        <span class="done-name">${esc(i.name)}</span>
        ${i.from_family ? glyph(GLYPHS.house, { size: 14, stroke: 2 }) : ""}
        <span class="done-when">${esc(when)}</span>
      </button>`;
  }

  _needs(b) {
    const items = b.items || [];
    const hint = b.auto_assign ? "Antippen, wenn es ansteht. Die Aufgabe wird sofort verteilt." : "Antippen, wenn es ansteht. Die Aufgabe landet bei „Für alle“.";
    return `
      <section class="needs" aria-label="Bei Bedarf">
        <div class="needs-head"><h2>Bei Bedarf</h2><span class="sub">${hint}</span></div>
        <div class="needs-grid">
          ${(b.on_demand || [])
            .map((n) => {
              const open = items.find((i) => i.task_id === n.task_id && i.status === "open");
              const state = open ? (open.assignee ? `offen bei ${this._nameOf(open.assignee)}` : "offen für alle") : "";
              return `
                <button class="need press${open ? " open" : ""}" data-act="need" data-task="${esc(n.task_id)}">
                  <span class="nicon" aria-hidden="true">${this._icon(n)}</span>
                  <span class="nname">${esc(n.name)}</span>
                  ${state ? `<span class="nstate">${esc(state)}</span>` : ""}
                </button>`;
            })
            .join("")}
        </div>
      </section>`;
  }

  _renderSheet() {
    const slot = this._slots && this._slots.sheet;
    if (!slot) return;
    if (this._ui.pull) {
      this._renderPullSheet(slot);
      return;
    }
    if (this._ui.next) {
      this._renderNextSheet(slot);
      return;
    }
    const si = this._ui.sheet ? this._item(this._ui.sheet) : null;
    if (!si) {
      slot.innerHTML = "";
      return;
    }
    const lane = this._laneOf(si);
    const c = this._colors(lane);
    const meta = [si.category, `${si.duration} min`, plural(si.points, "Punkt", "Punkte")];
    if (si.time_of_day) meta.push(TIMES[si.time_of_day]);
    if (si.late > 0) meta.push(si.late === 1 ? "seit gestern" : `seit ${si.late} Tagen`);
    if (this._until(si)) meta.push(`Zeit ${this._until(si)}`);
    if (this._pulledFrom(si)) meta.push(`vorgezogen von ${this._pulledFrom(si)}`);
    meta.push(lane === FAMILY ? "für alle" : `bei ${this._nameOf(lane)}`);
    let body = "";
    if (si.status === "open") {
      const doers = this._persons()
        .map((p) => {
          const pc = this._colors(p.id);
          const mine = p.id === si.assignee;
          const ring = mine ? `box-shadow:0 0 0 3px var(--chip),0 0 0 5px ${pc.ink}` : "";
          return `
            <button class="person press" data-act="doer" data-id="${esc(si.id)}" data-person="${esc(p.id)}" aria-label="${esc(`Erledigt von ${p.name}`)}" style="${laneStyle(pc)}">
              <span class="avatar" aria-hidden="true" style="${ring}">${esc(p.name.charAt(0))}</span>
              <span class="pname">${esc(p.name)}</span>
              <span class="caption">${mine ? "zuständig" : ""}</span>
            </button>`;
        })
        .join("");
      const targets = [FAMILY, ...this._persons().map((p) => p.id)]
        .filter((l) => l !== lane)
        .map((l) => {
          const lc = this._colors(l);
          const name = this._nameOf(l);
          const label = l === FAMILY ? "Zurück an alle" : `An ${name} abgeben`;
          const face = l === FAMILY ? glyph(GLYPHS.house, { size: 22 }) : esc(name.charAt(0));
          return `
            <button class="person press" data-act="target" data-id="${esc(si.id)}" data-lane="${esc(l)}" aria-label="${esc(label)}" style="${laneStyle(lc)}">
              <span class="avatar" aria-hidden="true">${face}</span>
              <span class="pname">${esc(name)}</span>
            </button>`;
        })
        .join("");
      // Vorgezogenes geht zurück an seinen Tag statt auf morgen
      const back = this._pulledFrom(si);
      const note = back
        ? `Vorgezogen von ${back}. Wenn es heute doch nicht klappt: zurück auf ${back}, ohne Aufschieben.`
        : si.can_postpone
          ? ""
          : si.max_postpone_days === 0
            ? "Diese Aufgabe lässt sich nicht verschieben."
            : `Schon ${plural(si.postponed, "Tag", "Tage")} verschoben, mehr geht nicht.`;
      const later = back
        ? `<button class="action press" data-act="unpull" data-id="${esc(si.id)}">${glyph(GLYPHS.clock, { size: 19 })}Zurück auf ${esc(back)}</button>`
        : `<button class="action press" data-act="postpone" data-id="${esc(si.id)}" ${si.can_postpone ? "" : "disabled"}>${glyph(GLYPHS.clock, { size: 19 })}Auf morgen</button>`;
      body = `
        <div class="group"><h3>Wer hat es erledigt?</h3><div class="people">${doers}</div></div>
        <div class="group"><h3>Abgeben an</h3><div class="people">${targets}</div></div>
        <div class="group" style="gap:6px">
          <div class="actions">
            ${later}
            <button class="action press" data-act="skip" data-id="${esc(si.id)}">${glyph(GLYPHS.skip, { size: 19 })}Heute überspringen</button>
          </div>
          ${note ? `<div class="note">${note}</div>` : ""}
        </div>`;
    } else {
      const time = clock(si.done_at);
      const text =
        (si.done_by
          ? `Erledigt von ${this._nameOf(si.done_by)} um ${time} Uhr, ${plural(si.earned, "Punkt", "Punkte")}.`
          : `Erledigt um ${time} Uhr, aber ohne Namen. Dafür gab es keine Punkte.`) +
        (si.from_family ? " Aus „Für alle“ übernommen, „Wieder öffnen“ gibt es zurück an alle." : "");
      body = `
        <div class="done-text">${esc(text)}</div>
        <button class="action press" data-act="reopen" data-id="${esc(si.id)}" style="flex:none">${glyph(GLYPHS.undo, { size: 19 })}Wieder öffnen</button>`;
    }
    slot.innerHTML = `
      <div class="modal">
        <button class="scrim" data-act="close" aria-label="Schließen"></button>
        <div class="dialog" role="dialog" aria-modal="true" tabindex="-1" aria-label="${esc(si.name)}" style="${laneStyle(c)}">
          <div class="dialog-head">
            <span class="big-icon" aria-hidden="true">${this._icon(si)}</span>
            <div class="grow"><h2>${esc(si.name)}</h2><div class="dialog-meta">${esc(meta.join(" · "))}</div></div>
            <button class="round" data-act="close" aria-label="Schließen">${glyph(GLYPHS.close, { size: 20, stroke: 2 })}</button>
          </div>
          ${body}
        </div>
      </div>`;
  }

  _renderPullSheet(slot) {
    const { date, task } = this._ui.pull;
    const x = this._preview(date, task);
    if (!x) {
      slot.innerHTML = "";
      return;
    }
    const word = this._dayWord(date);
    const c = this._colors(x.assignee || FAMILY);
    const meta = [`steht ${this._offset(date) > 2 ? `am ${word}` : word} an`, x.category, `${x.duration} min`, plural(x.points, "Punkt", "Punkte")];
    if (x.time_of_day) meta.push(TIMES[x.time_of_day]);
    if (x.postponed) meta.push("war aufgeschoben");
    const ids = (x.candidates || []).length ? x.candidates : this._persons().map((p) => p.id);
    const people = ids
      .map((id) => this._person(id))
      .filter(Boolean)
      .map((p) => {
        const pc = this._colors(p.id);
        const mine = p.id === x.assignee;
        const ring = mine ? `box-shadow:0 0 0 3px var(--chip),0 0 0 5px ${pc.ink}` : "";
        return `
          <button class="person press" data-act="pull" data-date="${esc(date)}" data-task="${esc(x.task_id)}" data-person="${esc(p.id)}"
            aria-label="${esc(`${p.name} macht es heute`)}" style="${laneStyle(pc)}">
            <span class="avatar" aria-hidden="true" style="${ring}">${esc(p.name.charAt(0))}</span>
            <span class="pname">${esc(p.name)}</span>
            <span class="caption">${mine ? "zuständig" : ""}</span>
          </button>`;
      })
      .join("");
    slot.innerHTML = `
      <div class="modal">
        <button class="scrim" data-act="close" aria-label="Schließen"></button>
        <div class="dialog" role="dialog" aria-modal="true" tabindex="-1" aria-label="${esc(`${x.name} heute vorziehen`)}" style="${laneStyle(c)}">
          <div class="dialog-head">
            <span class="big-icon" aria-hidden="true">${this._icon(x)}</span>
            <div class="grow"><h2>${esc(x.name)}</h2><div class="dialog-meta">${esc(meta.join(" · "))}</div></div>
            <button class="round" data-act="close" aria-label="Schließen">${glyph(GLYPHS.close, { size: 20, stroke: 2 })}</button>
          </div>
          <div class="group"><h3>Heute vorziehen: Wer macht es?</h3><div class="people">${people}</div></div>
          <div class="note">Die Aufgabe kommt heute in die Spalte und zählt mit den Punkten für heute. ${esc(
            word.charAt(0).toUpperCase() + word.slice(1)
          )} kommt sie dann nicht noch einmal.</div>
        </div>
      </div>`;
  }

  _renderNextSheet(slot) {
    const w = ((this._board && this._board.waiting) || []).find((x) => x.id === this._ui.next);
    if (!w) {
      slot.innerHTML = "";
      return;
    }
    const c = this._colors(FAMILY);
    const meta = [w.category, `${w.duration} min`, plural(w.points, "Punkt", "Punkte"), this._waitingFor(w)];
    const ids = (w.candidates || []).length ? w.candidates : this._persons().map((p) => p.id);
    const people = ids
      .map((id) => this._person(id))
      .filter(Boolean)
      .map((p) => {
        const pc = this._colors(p.id);
        return `
          <button class="person press" data-act="release" data-id="${esc(w.id)}" data-person="${esc(p.id)}"
            aria-label="${esc(`${p.name} macht es jetzt`)}" style="${laneStyle(pc)}">
            <span class="avatar" aria-hidden="true">${esc(p.name.charAt(0))}</span>
            <span class="pname">${esc(p.name)}</span>
            <span class="caption"></span>
          </button>`;
      })
      .join("");
    const auto = this._board.auto_assign;
    slot.innerHTML = `
      <div class="modal">
        <button class="scrim" data-act="close" aria-label="Schließen"></button>
        <div class="dialog" role="dialog" aria-modal="true" tabindex="-1" aria-label="${esc(`${w.name} jetzt fällig machen`)}" style="${laneStyle(c)}">
          <div class="dialog-head">
            <span class="big-icon" aria-hidden="true">${this._icon(w)}</span>
            <div class="grow"><h2>${esc(w.name)}</h2><div class="dialog-meta">${esc(meta.join(" · "))}</div></div>
            <button class="round" data-act="close" aria-label="Schließen">${glyph(GLYPHS.close, { size: 20, stroke: 2 })}</button>
          </div>
          <div class="group"><h3>Jetzt fällig: Wer macht es?</h3><div class="people">${people}</div></div>
          <div class="actions">
            <button class="action press" data-act="release" data-id="${esc(w.id)}" data-person="">
              ${glyph(auto ? GLYPHS.sparkle : GLYPHS.house, { size: 20, stroke: 2 })}<span>${auto ? "Automatisch verteilen" : "Für alle"}</span>
            </button>
          </div>
          <div class="note">${
            w.after ? `Kommt nach „${esc(w.after)}“. ` : ""
          }Sonst wird die Aufgabe von selbst fällig${w.ready_at ? ` (${esc(this._waitingFor(w))})` : ", sobald ihr Auslöser kommt"}.</div>
        </div>
      </div>`;
  }

  _renderRules() {
    const slot = this._slots && this._slots.rules;
    if (!slot) return;
    if (!this._ui.rules) {
      slot.innerHTML = "";
      return;
    }
    const t = THEMES[this._dark ? "dark" : "light"];
    const ps = this._persons().filter((p) => p.week_goal > 0);
    const goals = ps.map((p) => `${p.name} ${p.week_goal}`).join(", ");
    const fulls = ps.map((p) => `${p.name} ${p.week_full}`).join(", ");
    const sorted = [...ps].sort((a, b) => a.week_goal - b.week_goal);
    const small = sorted[0];
    const big = sorted[sorted.length - 1];
    const rules = [
      [GLYPHS.check, "none", t.good, "Jede erledigte Aufgabe gibt Konfetti und 1 Punkt je angefangene 5 Minuten."],
      [GLYPHS.target, "none", t.text, `Jede Person hat ein Wochenziel nach ihrem Anteil${goals ? `: ${goals} Punkte` : ""}. Montags geht es von vorn los.`],
      [GLYPHS.star, STAR_PAINT[0], STAR_PAINT[1], "Ziel geschafft heißt: ein Stern und ein Feuerwerk."],
      [GLYPHS.star, "none", t.goldInk, `Wer mehr als seinen ganzen Anteil schafft${fulls ? ` (${fulls} Punkte)` : ""}, füllt den Bonustopf, pro Woche bis zu einem halben Wochenziel. Ist ein ganzes Wochenziel drin, gibt es einen Bonusstern.`],
      [GLYPHS.levelUp, "none", t.text, "Level steigen mit allen Sternen und bleiben über die Saison hinaus: Level 2 bei 2 Sternen, 3 bei 5, 4 bei 9."],
      [GLYPHS.sparkle, "none", t.text, "Wer alle eigenen Aufgaben des Tages erledigt hat, bekommt ein Feuerwerk."],
    ];
    if (this._board.own_duties)
      rules.splice(2, 0, [GLYPHS.target, "none", t.text, "Eigene Pflichten zählen nur für die Person, der sie gehören: Ihre Punkte kommen zusätzlich auf deren Wochenziel, an der gemeinsamen Hausarbeit ändern sie nichts."]);
    const ladder = GEMS.map((name, k) => {
      const [fill, stroke] = GEM_PAINT[name];
      const standard = name === "Amethyst";
      const tag = standard ? "Standard" : k >= 4 ? "mit Bonus" : "";
      return `
        <div class="rung" role="listitem" style="${standard ? `box-shadow:inset 0 0 0 2px ${fill}` : ""}">
          ${glyph(GLYPHS.gem, { size: 30, stroke: 1.2, fill, strokeColor: stroke })}
          <span class="rname">${name}</span><span class="rat">${(k + 1) * 6} Sterne</span>
          <span class="rtag" style="color:${standard ? t.good : t.goldInk}">${tag}</span>
        </div>`;
    }).join("");
    const note =
      (small && big && small !== big
        ? `Alles misst sich am eigenen Anteil: Ein Bonusstern kostet so viele Extra-Punkte wie das eigene Wochenziel, bei ${small.name} also ${small.week_goal}, bei ${big.name} ${big.week_goal}. `
        : "Alles misst sich am eigenen Anteil: Ein Bonusstern kostet so viele Extra-Punkte wie das eigene Wochenziel. ") +
      "Abgezogen wird nie etwas. Die Ziele rechnet Hausmanager jeden Montag aus den Aufgaben der Woche.";
    slot.innerHTML = `
      <div class="modal">
        <button class="scrim" data-act="close" aria-label="Schließen"></button>
        <div class="dialog wide" role="dialog" aria-modal="true" tabindex="-1" aria-label="So gibt es Punkte">
          <div class="dialog-head" style="align-items:center">
            <h2 class="grow">So gibt es Punkte</h2>
            <button class="round" data-act="close" aria-label="Schließen">${glyph(GLYPHS.close, { size: 20, stroke: 2 })}</button>
          </div>
          ${rules
            .map(
              ([icon, fill, ink, text]) => `
            <div class="rule"><span class="rule-icon" aria-hidden="true" style="color:${ink}">${glyph(icon, { size: 20, fill, strokeColor: ink })}</span>
              <div class="rule-text">${esc(text)}</div></div>`
            )
            .join("")}
          <div class="group" style="padding-top:4px">
            <h3 style="font-size:15px;font-weight:700">Edelsteine einer Saison</h3>
            <div class="ladder" role="list" aria-label="Edelsteine einer Saison">${ladder}</div>
            <div class="rule-text" style="padding-top:0">Eine Saison dauert ein halbes Jahr, 26 Wochen. Alle 6 Sterne gibt es einen Edelstein. Wer jede Woche sein Ziel schafft, hat nach 24 Wochen den Amethyst, zwei Wochen dürfen also danebengehen. Topas und Diamant gibt es nur mit Bonussternen. Nach der Saison kommen die Steine in die Schatzkiste, und es geht wieder beim Rubin los.</div>
          </div>
          <div class="note" style="font-size:13px;line-height:1.45">${esc(note)}</div>
        </div>
      </div>`;
  }

  // ------------------------------------------------------------- Vorlieben

  async _openPrefs() {
    clearTimeout(this._toastTimer);
    Object.assign(this._ui, { toast: null, sheet: null, pull: null, rules: false });
    this._ui.prefs = { step: "who", data: null, shown: false };
    this._renderToast();
    this._renderSheet();
    this._renderRules();
    this._renderPrefs();
    this._focusDialog("prefs");
    try {
      const res = await this._hass.callWS({ type: "hausmanager/preferences" });
      if (!this._ui.prefs) return;
      this._ui.prefs.data = (res && res.persons) || [];
    } catch (err) {
      if (!this._ui.prefs) return;
      this._ui.prefs.error = this._errorText(err);
    }
    this._renderPrefs();
    this._focusDialog("prefs");
  }

  _prefsOf(id) {
    const st = this._ui.prefs;
    return (st && st.data && st.data.find((p) => p.id === id)) || null;
  }

  _prefsPerson(id) {
    const st = this._ui.prefs;
    const p = this._prefsOf(id);
    if (!st || !p) return;
    // Erst was noch offen ist, danach die Liste zum Ändern
    const queue = p.tasks.filter((t) => !t.preference).map((t) => t.task_id);
    Object.assign(st, { person: id, queue, pos: 0, finished: false, step: queue.length ? "rate" : "list" });
    this._renderPrefs();
    this._focusDialog("prefs");
  }

  _prefsStep(step) {
    const st = this._ui.prefs;
    if (!st) return;
    st.step = step;
    if (step === "who") st.person = null;
    this._renderPrefs();
    this._focusDialog("prefs");
  }

  _prefsBack() {
    const st = this._ui.prefs;
    if (!st || st.step !== "rate" || st.pos === 0) return;
    st.pos -= 1;
    this._renderPrefs();
  }

  async _prefsSet(taskId, pref) {
    const st = this._ui.prefs;
    const p = st && this._prefsOf(st.person);
    const task = p && p.tasks.find((t) => t.task_id === taskId);
    if (!task || !PREFS.some((x) => x.key === pref)) return;
    const before = task.preference;
    task.preference = pref;
    if (st.step === "rate") {
      st.pos += 1;
      if (st.pos >= st.queue.length) {
        st.step = "list";
        st.finished = true;
      }
    }
    this._renderPrefs();
    this._focusDialog("prefs");
    try {
      await this._service("set_preference", { person: p.id, task_id: taskId, preference: pref });
    } catch (err) {
      task.preference = before;
      this._renderPrefs();
      this._toast(this._errorText(err));
    }
  }

  _prefsFaces(task) {
    const t = THEMES[this._dark ? "dark" : "light"];
    return PREFS.map((x) => {
      const on = task.preference === x.key;
      return `<button class="face press${on ? " on" : ""}" data-act="prefs-set" data-task="${esc(task.task_id)}" data-pref="${x.key}"
        aria-label="${esc(`${task.name}: ${x.label}`)}" aria-pressed="${on}" style="--fc:${t[x.color]}">${glyph(GLYPHS[x.key], { size: 24, stroke: 1.9 })}</button>`;
    }).join("");
  }

  _renderPrefs() {
    const slot = this._slots && this._slots.prefs;
    if (!slot) return;
    const st = this._ui.prefs;
    if (!st) {
      slot.innerHTML = "";
      return;
    }
    const t = THEMES[this._dark ? "dark" : "light"];
    const old = slot.querySelector(".dialog");
    const scroll = old ? old.scrollTop : 0;
    // Neue Daten zeichnen den Dialog neu: der Fokus bleibt drin, sonst geht Escape ins Leere
    const active = this._layer && this._layer.getRootNode().activeElement;
    const hadFocus = !!(active && slot.contains(active));
    const p = st.person ? this._prefsOf(st.person) : null;
    const c = this._colors(p ? p.id : FAMILY);
    const close = `<button class="round" data-act="close" aria-label="Schließen">${glyph(GLYPHS.close, { size: 20, stroke: 2 })}</button>`;
    const who = p
      ? `<div class="prefs-who grow"><span class="avatar" aria-hidden="true">${esc(p.name.charAt(0))}</span><h2>${esc(p.name)}</h2></div>`
      : `<h2 class="grow">Vorlieben</h2>`;
    let body = "";
    if (st.error) {
      body = `<div class="note">${esc(st.error)}</div>`;
    } else if (!st.data) {
      body = `<div class="note">Lade …</div>`;
    } else if (st.step === "who" || !p) {
      const people = st.data
        .map((x) => {
          const pc = this._colors(x.id);
          const open = x.tasks.filter((y) => !y.preference).length;
          const caption = !x.tasks.length ? "nichts zu bewerten" : open ? `${open} offen` : "fertig";
          return `
            <button class="person press" data-act="prefs-person" data-person="${esc(x.id)}" ${x.tasks.length ? "" : "disabled"}
              aria-label="${esc(`${x.name}, ${caption}`)}" style="${laneStyle(pc)}">
              <span class="avatar" aria-hidden="true">${esc(x.name.charAt(0))}</span>
              <span class="pname">${esc(x.name)}</span>
              <span class="caption">${esc(caption)}</span>
            </button>`;
        })
        .join("");
      body = `
        <div class="rule-text" style="padding-top:0">Für jede Aufgabe: mag ich, egal oder lieber nicht. Wer etwas mag, bekommt es etwas eher.
          Das ändert nur, welche Aufgaben jemand bekommt, nicht wie viele.</div>
        <div class="group"><h3>Wer bewertet?</h3><div class="people">${people}</div></div>`;
    } else if (st.step === "rate") {
      const task = p.tasks.find((y) => y.task_id === st.queue[st.pos]);
      const n = st.queue.length;
      const meta = [task.category, `${task.duration} min`];
      if (!task.active) meta.push("gerade pausiert");
      const choices = PREFS.map(
        (x) => `
          <button class="choice press${task.preference === x.key ? " on" : ""}" data-act="prefs-set" data-task="${esc(task.task_id)}"
            data-pref="${x.key}" style="--fc:${t[x.color]}">${glyph(GLYPHS[x.key], { size: 44, stroke: 1.7 })}${x.label}</button>`
      ).join("");
      body = `
        <div class="steps"><span>${st.pos + 1} von ${n}</span><div class="bar"><div style="width:${pct(st.pos, n)};background:var(--color)"></div></div></div>
        <div class="rate">
          <span class="big-icon" aria-hidden="true">${this._icon(task)}</span>
          <span class="rname">${esc(task.name)}</span>
          <span class="rmeta">${esc(meta.join(" · "))}</span>
        </div>
        <div class="choices">${choices}</div>
        <div class="prefs-foot">
          <button class="action press" data-act="prefs-back" ${st.pos ? "" : "disabled"}>${glyph(GLYPHS.back, { size: 19 })}Zurück</button>
          <button class="action press" data-act="prefs-list">Alle ansehen</button>
        </div>`;
    } else {
      const count = (k) => p.tasks.filter((y) => y.preference === k).length;
      const rows = p.tasks
        .map(
          (y) => `
            <div class="prow">
              <span class="ticon" aria-hidden="true">${this._icon(y)}</span>
              <span class="pname-row">${esc(y.name)}<small>${esc([y.category, y.active ? "" : "gerade pausiert"].filter(Boolean).join(" · "))}</small></span>
              <span class="faces" role="group" aria-label="${esc(y.name)}">${this._prefsFaces(y)}</span>
            </div>`
        )
        .join("");
      body = `
        ${st.finished ? `<div class="done-text">Geschafft, alle bewertet! Hier lässt sich jederzeit etwas ändern.</div>` : ""}
        <div class="ptally">${count("like")} mag ich · ${count("neutral")} egal · ${count("dislike")} lieber nicht</div>
        <div>${rows}</div>
        <div class="prefs-foot">
          <button class="action press" data-act="prefs-who">${glyph(GLYPHS.back, { size: 19 })}Andere Person</button>
          <button class="action press" data-act="close">${glyph(GLYPHS.check, { size: 19 })}Fertig</button>
        </div>`;
    }
    const still = st.shown ? " still" : "";
    st.shown = true;
    slot.innerHTML = `
      <div class="modal${still}">
        <button class="scrim" data-act="close" aria-label="Schließen"></button>
        <div class="dialog prefs-dialog" role="dialog" aria-modal="true" tabindex="-1" aria-label="Vorlieben" style="${laneStyle(c)}">
          <div class="dialog-head" style="align-items:center">${who}${close}</div>
          ${body}
        </div>
      </div>`;
    const dialog = slot.querySelector(".dialog");
    if (dialog && st.step === "list") dialog.scrollTop = scroll;
    if (dialog && hadFocus) dialog.focus({ preventScroll: true });
  }

  _renderToast() {
    const slot = this._slots && this._slots.toast;
    if (!slot) return;
    const toast = this._ui.toast;
    slot.innerHTML = toast
      ? `<div class="toast-wrap"><div class="toast" role="status"><span>${esc(toast.text)}</span>${
          toast.undo ? `<button data-act="toast-undo">Rückgängig</button>` : ""
        }</div></div>`
      : "";
  }

  _renderCele() {
    const slot = this._slots && this._slots.cele;
    if (!slot) return;
    const c = this._ui.cele;
    slot.innerHTML = c
      ? `<div class="cele-wrap"><button class="cele" data-act="close-cele">
          ${glyph(c.icon, { size: 84, stroke: 1.1, fill: c.fill, strokeColor: c.stroke })}
          <span class="ctitle">${esc(c.title)}</span><span class="csub">${esc(c.sub)}</span></button></div>`
      : "";
  }

  // ------------------------------------------------------------- Bedienung

  _onClick(e) {
    const el = e.target.closest("[data-act]");
    if (!el) return;
    const act = el.dataset.act;
    const id = el.dataset.id;
    if (this._suppressClick && (act === "open" || act === "check")) return;
    switch (act) {
      case "open":
        this._openSheet(id);
        break;
      case "check": {
        const item = this._item(id);
        if (!item) return;
        if (!item.assignee) this._openSheet(id);
        else this._complete(id, item.assignee, el.getBoundingClientRect());
        break;
      }
      case "doer":
        this._complete(id, el.dataset.person, el.getBoundingClientRect());
        break;
      case "target":
        this._move(id, el.dataset.lane);
        break;
      case "postpone":
        this._postpone(id);
        break;
      case "skip":
        this._skip(id);
        break;
      case "reopen":
        this._reopen(id);
        break;
      case "need":
        this._trigger(el.dataset.task);
        break;
      case "day":
        this._showDay(Number(el.dataset.day) || 0);
        break;
      case "pull-open":
        this._openPull(el.dataset.date, el.dataset.task);
        break;
      case "next-open":
        this._openNext(id);
        break;
      case "release":
        this._release(id, el.dataset.person || null);
        break;
      case "pull":
        this._pull(el.dataset.date, el.dataset.task, el.dataset.person);
        break;
      case "unpull":
        this._unpull(id);
        break;
      case "rules":
        clearTimeout(this._toastTimer);
        this._ui.toast = null;
        this._ui.rules = true;
        this._ui.sheet = null;
        this._ui.pull = null;
        this._renderToast();
        this._renderSheet();
        this._renderRules();
        this._focusDialog("rules");
        break;
      case "prefs":
        this._openPrefs();
        break;
      case "pflege":
        if (!this._canMaintain() || !this._pflege) return;
        clearTimeout(this._toastTimer);
        this._ui.toast = null;
        this._renderToast();
        this._closeOverlays();
        this._pflege.show();
        break;
      case "prefs-person":
        this._prefsPerson(el.dataset.person);
        break;
      case "prefs-set":
        this._prefsSet(el.dataset.task, el.dataset.pref);
        break;
      case "prefs-back":
        this._prefsBack();
        break;
      case "prefs-list":
        this._prefsStep("list");
        break;
      case "prefs-who":
        this._prefsStep("who");
        break;
      case "close":
        this._closeOverlays();
        break;
      case "close-cele":
        this._ui.cele = null;
        this._renderCele();
        break;
      case "toast-undo":
        this._undoToast();
        break;
      default:
        break;
    }
  }

  _showDay(n) {
    if (n === this._ui.day || n > this._days().length) return;
    this._ui.day = n;
    this._renderBoard();
  }

  _openPull(date, task) {
    const x = this._preview(date, task);
    if (!x || !x.pullable) return;
    clearTimeout(this._toastTimer);
    this._ui.toast = null;
    this._ui.sheet = null;
    this._ui.next = null;
    this._ui.pull = { date, task };
    this._renderToast();
    this._renderSheet();
    this._focusDialog("sheet");
  }

  _openNext(id) {
    clearTimeout(this._toastTimer);
    this._ui.toast = null;
    this._ui.sheet = null;
    this._ui.pull = null;
    this._ui.next = id;
    this._renderToast();
    this._renderSheet();
    this._focusDialog("sheet");
  }

  _openSheet(id) {
    clearTimeout(this._toastTimer);
    this._ui.toast = null;
    this._ui.pull = null;
    this._ui.next = null;
    this._ui.sheet = id;
    this._renderToast();
    this._renderSheet();
    this._focusDialog("sheet");
  }

  _focusDialog(slot) {
    // Fokus in den Dialog, damit Escape und Bildschirmleser dort ankommen
    const dialog = this._slots && this._slots[slot] && this._slots[slot].querySelector(".dialog");
    if (dialog) dialog.focus({ preventScroll: true });
  }

  _closeOverlays() {
    this._ui.sheet = null;
    this._ui.pull = null;
    this._ui.next = null;
    this._ui.rules = false;
    this._ui.prefs = null;
    this._renderSheet();
    this._renderRules();
    this._renderPrefs();
  }

  _toast(text, undo = null, ms = 5000) {
    clearTimeout(this._toastTimer);
    this._ui.toast = { text, undo };
    this._renderToast();
    this._toastTimer = setTimeout(() => {
      this._ui.toast = null;
      this._renderToast();
    }, ms);
  }

  async _undoToast() {
    const toast = this._ui.toast;
    if (!toast || !toast.undo) return;
    this._ui.toast = null;
    this._renderToast();
    try {
      await toast.undo();
      this._toast("Rückgängig gemacht", null, 1800);
    } catch (err) {
      this._toast(this._errorText(err));
    }
  }

  _errorText(err) {
    return (err && (err.message || err.error || (err.body && err.body.message))) || "Das hat nicht geklappt.";
  }

  _service(service, data) {
    return this._hass.callService("hausmanager", service, data);
  }

  async _complete(id, person, rect) {
    const item = this._item(id);
    if (!item || item.status !== "open" || !person) return;
    this._ui.sheet = null;
    this._renderSheet();
    let res;
    try {
      res = await this._hass.callWS({ type: "hausmanager/complete", occurrence_id: id, person });
    } catch (err) {
      this._toast(this._errorText(err));
      return;
    }
    if (!res || res.already_done) return;
    const p = this._person(person) || { name: "", color: FAMILY_COLOR };
    this._effects(res, p, rect);
    this._toast(this._completeText(res, p) + this._followText(res), () => this._service("undo", { occurrence_id: id }));
  }

  // Was danach kommt, z. B. „ · danach: Brot schneiden bei Kim“
  _followText(res) {
    const list = res.follow_ups || [];
    if (!list.length) return "";
    const parts = list.map((f) =>
      f.status === "open" ? (f.assignee ? `${f.name} bei ${this._nameOf(f.assignee)}` : `${f.name} für alle`) : f.name
    );
    return ` · danach: ${parts.join(", ")}`;
  }

  _completeText(res, p) {
    const parts = [`+${res.points} P für ${p.name}`];
    if (res.reached && res.bonus_star) parts.push("Wochenziel und Bonusstern!");
    else if (res.reached) parts.push("Wochenziel geschafft!");
    else if (res.bonus_star) parts.push("Bonusstern!");
    else if (res.day_done) parts.push("heute alles geschafft!");
    if (!res.bonus_star && res.goal > 0) {
      const wk = res.week_points;
      if (wk < res.goal) parts.push(`noch ${res.goal - wk} P bis zum Stern`);
      else if (wk < res.full) parts.push(`noch ${res.full - wk} P, dann zählt der Bonus`);
      else if (wk === res.full) parts.push("ab jetzt zählt der Bonus");
      else if (res.was_capped) parts.push("Bonus für diese Woche schon voll");
      else if (res.capped) parts.push("Bonus für diese Woche voll");
      else parts.push(`Bonustopf ${res.bonus_pot} / ${res.goal} P`);
    }
    return parts.join(" · ");
  }

  _effects(res, p, rect) {
    const n = ++this._fxCount;
    this._ui.fx = { who: res.person, text: `+${res.points}`, n };
    this._renderBoard();
    clearTimeout(this._fxTimer);
    this._fxTimer = setTimeout(() => {
      if (this._ui.fx && this._ui.fx.n === n) {
        this._ui.fx = null;
        if (!this._drag) this._renderBoard();
      }
    }, 1250);
    const colors = [p.color, "#ffca28", "#29b6f6", "#66bb6a", "#ec407a", "#ab47bc"];
    const x = rect ? rect.left + rect.width / 2 : window.innerWidth / 2;
    const y = rect ? rect.top + rect.height / 2 : window.innerHeight / 2;
    this._confetti(x, y, colors);
    const gained = res.gained || 0;
    if (gained > 0 || res.day_done) setTimeout(() => this._fireworks(colors), 350);
    if (gained > 0) {
      const gem = res.gems && res.gems.length ? res.gems[res.gems.length - 1] : null;
      const stars = res.stars;
      let sub = `${gained > 1 ? `Stern ${stars - 1} und ${stars}` : `Stern Nummer ${stars}`} für ${p.name}`;
      if (gem && res.level_up) sub += `, dazu ein ${gem} und Level ${res.level}.`;
      else if (gem) sub += `, dazu ein ${gem}.`;
      else if (res.level_up) sub += `, das bringt Level ${res.level}.`;
      else sub += ".";
      const [fill, stroke] = gem ? GEM_PAINT[gem] || STAR_PAINT : STAR_PAINT;
      const title = gained > 1 ? "Zwei Sterne auf einmal!" : res.reached ? "Wochenziel geschafft!" : "Bonusstern!";
      setTimeout(() => this._celebrate({ title, sub, icon: gem ? GLYPHS.gem : GLYPHS.star, fill, stroke }), 500);
    }
  }

  _celebrate(cele) {
    clearTimeout(this._celeTimer);
    this._ui.cele = cele;
    this._renderCele();
    this._celeTimer = setTimeout(() => {
      this._ui.cele = null;
      this._renderCele();
    }, 3400);
  }

  async _move(id, lane) {
    const item = this._item(id);
    if (!item || item.status !== "open") return;
    const from = item.assignee;
    if ((from || FAMILY) === lane) return;
    const manual = item.manual;
    this._ui.sheet = null;
    this._renderSheet();
    try {
      await this._service("assign", lane === FAMILY ? { occurrence_id: id } : { occurrence_id: id, person: lane });
    } catch (err) {
      this._toast(this._errorText(err));
      return;
    }
    const text = lane === FAMILY ? `„${item.name}“ ist wieder für alle` : `„${item.name}“ geht an ${this._nameOf(lane)}`;
    this._toast(text, () => this._service("assign", { occurrence_id: id, ...(from ? { person: from } : {}), manual }));
  }

  async _postpone(id) {
    const item = this._item(id);
    if (!item || !item.can_postpone) return;
    this._ui.sheet = null;
    this._renderSheet();
    try {
      await this._service("postpone", { occurrence_id: id, days: 1 });
    } catch (err) {
      this._toast(this._errorText(err));
      return;
    }
    this._toast(`„${item.name}“ ist auf morgen verschoben`, () => this._service("undo", { occurrence_id: id }));
  }

  async _pull(date, taskId, person) {
    const x = this._preview(date, taskId);
    if (!x || !person) return;
    this._ui.pull = null;
    this._renderSheet();
    let occId;
    try {
      const res = await this._hass.callWS({
        type: "call_service",
        domain: "hausmanager",
        service: "pull",
        service_data: { task_id: taskId, day: date, person },
        return_response: true,
      });
      occId = res && res.response && res.response.occurrence_id;
    } catch (err) {
      this._toast(this._errorText(err));
      return;
    }
    this._toast(
      `„${x.name}“ ist jetzt heute bei ${this._nameOf(person)}`,
      occId ? () => this._service("undo", { occurrence_id: occId }) : null
    );
  }

  async _release(id, person) {
    const w = ((this._board && this._board.waiting) || []).find((x) => x.id === id);
    if (!w) return;
    this._ui.next = null;
    this._renderSheet();
    try {
      await this._service("release", { occurrence_id: id, ...(person ? { person } : {}) });
    } catch (err) {
      this._toast(this._errorText(err));
      return;
    }
    const announce = (item) => {
      const who = item ? item.assignee : person;
      this._toast(who ? `„${w.name}“ ist jetzt fällig bei ${this._nameOf(who)}` : `„${w.name}“ steht jetzt für alle an`, null, 3500);
    };
    const item = this._item(id);
    if (item || person) announce(item);
    else {
      this._waiting = { id, announce, until: Date.now() + 3000 };
      setTimeout(() => this._checkWaiting(true), 3000);
    }
  }

  async _unpull(id) {
    const item = this._item(id);
    if (!item || !this._pulledFrom(item)) return;
    this._ui.sheet = null;
    this._renderSheet();
    try {
      await this._service("undo", { occurrence_id: id });
    } catch (err) {
      this._toast(this._errorText(err));
      return;
    }
    const back = this._dayWord(item.pulled_from);
    const person = item.assignee;
    const redo = person
      ? () =>
          this._hass.callWS({
            type: "call_service",
            domain: "hausmanager",
            service: "pull",
            service_data: { task_id: item.task_id, day: item.pulled_from, person },
            return_response: true,
          })
      : null;
    this._toast(`„${item.name}“ steht wieder ${this._offset(item.pulled_from) > 2 ? `am ${back}` : back} an`, redo);
  }

  async _skip(id) {
    const item = this._item(id);
    if (!item) return;
    this._ui.sheet = null;
    this._renderSheet();
    try {
      await this._service("skip", { occurrence_id: id });
    } catch (err) {
      this._toast(this._errorText(err));
      return;
    }
    this._toast(`„${item.name}“ für heute übersprungen`, () => this._service("undo", { occurrence_id: id }));
  }

  async _reopen(id) {
    const item = this._item(id);
    if (!item || item.status !== "done") return;
    this._ui.sheet = null;
    this._renderSheet();
    try {
      await this._service("undo", { occurrence_id: id });
    } catch (err) {
      this._toast(this._errorText(err));
      return;
    }
    const by = item.done_by;
    const redo = by ? () => this._hass.callWS({ type: "hausmanager/complete", occurrence_id: id, person: by }) : null;
    this._toast(item.from_family ? `„${item.name}“ steht wieder für alle an` : `„${item.name}“ ist wieder offen`, redo);
  }

  async _trigger(taskId) {
    const b = this._board;
    const task = ((b && b.on_demand) || []).find((n) => n.task_id === taskId);
    if (!task) return;
    const open = (b.items || []).find((i) => i.task_id === taskId && i.status === "open");
    if (open) {
      const where = open.assignee ? `bei ${this._nameOf(open.assignee)}` : "für alle";
      this._toast(`„${task.name}“ ist schon offen (${where})`, null, 3000);
      return;
    }
    let occId;
    try {
      const res = await this._hass.callWS({
        type: "call_service",
        domain: "hausmanager",
        service: "trigger",
        service_data: { task_id: taskId },
        return_response: true,
      });
      occId = res && res.response && res.response.occurrence_id;
    } catch (err) {
      this._toast(this._errorText(err));
      return;
    }
    const announce = (item) => {
      const text = item && item.assignee ? `„${task.name}“ geht an ${this._nameOf(item.assignee)}` : `„${task.name}“ steht jetzt für alle an`;
      this._toast(text, occId ? () => this._service("skip", { occurrence_id: occId }) : null);
    };
    const item = occId ? this._item(occId) : null;
    if (item || !occId) announce(item);
    else {
      this._waiting = { id: occId, announce, until: Date.now() + 3000 };
      setTimeout(() => this._checkWaiting(true), 3000);
    }
  }

  _checkWaiting(timeout = false) {
    const w = this._waiting;
    if (!w) return;
    const item = this._item(w.id);
    if (item || timeout || Date.now() > w.until) {
      this._waiting = null;
      w.announce(item);
    }
  }

  // ------------------------------------------------------- Ziehen und Ablegen

  _onPointerDown(e) {
    const handle = e.target.closest("[data-drag]");
    if (!handle || (e.pointerType === "mouse" && e.button !== 0)) return;
    const chip = handle.closest("[data-chip]") || handle;
    const lane = handle.closest("[data-lane]");
    this._press = {
      id: handle.dataset.drag,
      lane: lane ? lane.dataset.lane : FAMILY,
      pid: e.pointerId,
      type: e.pointerType,
      x0: e.clientX,
      y0: e.clientY,
      rect: chip.getBoundingClientRect(),
      started: false,
      handle,
    };
    if (e.pointerType === "mouse") {
      try {
        handle.setPointerCapture(e.pointerId);
      } catch (err) {
        /* ohne Capture weiter */
      }
    }
    clearTimeout(this._pressTimer);
    if (e.pointerType !== "mouse") this._pressTimer = setTimeout(() => this._startDrag(), LONG_PRESS_MS);
  }

  _startDrag() {
    const p = this._press;
    if (!p || p.started) return;
    const item = this._item(p.id);
    if (!item) return;
    p.started = true;
    this._drag = { id: p.id, from: p.lane, over: p.lane, offX: p.x0 - p.rect.left, offY: p.y0 - p.rect.top, w: p.rect.width, item };
    const chip = this._root.querySelector(`[data-chip="${CSS.escape(p.id)}"]`);
    if (chip) chip.classList.add("lifted");
    if (navigator.vibrate) {
      try {
        navigator.vibrate(10);
      } catch (err) {
        /* egal */
      }
    }
    this._renderGhost(p.x0, p.y0);
  }

  _onPointerMove(e) {
    const p = this._press;
    if (!p || e.pointerId !== p.pid) return;
    if (!p.started) {
      const dist = Math.hypot(e.clientX - p.x0, e.clientY - p.y0);
      if (p.type === "mouse") {
        if (dist > 6) this._startDrag();
        return;
      }
      if (dist > 10) {
        clearTimeout(this._pressTimer);
        this._press = null; // war Wischen zum Blättern
      }
      return;
    }
    const over = this._laneAt(e.clientX, e.clientY);
    if (over !== this._drag.over) {
      this._drag.over = over;
      this._root.querySelectorAll("[data-lane].over").forEach((el) => el.classList.remove("over"));
      if (over && over !== this._drag.from) {
        const el = this._root.querySelector(`section[data-lane="${CSS.escape(over)}"]`);
        if (el) el.classList.add("over");
      }
    }
    this._renderGhost(e.clientX, e.clientY);
  }

  _onPointerUp(e) {
    clearTimeout(this._pressTimer);
    const p = this._press;
    this._press = null;
    if (!p || !p.started) return;
    const d = this._drag;
    const over = this._laneAt(e.clientX, e.clientY);
    this._endDrag();
    this._suppressClick = true;
    setTimeout(() => {
      this._suppressClick = false;
    }, 350);
    if (d && over && over !== d.from) this._move(d.id, over);
  }

  _cancelPress() {
    clearTimeout(this._pressTimer);
    const p = this._press;
    this._press = null;
    if (p && p.started) this._endDrag();
  }

  _endDrag() {
    this._drag = null;
    if (this._slots) this._slots.ghost.innerHTML = "";
    this._root.querySelectorAll("[data-lane].over").forEach((el) => el.classList.remove("over"));
    this._root.querySelectorAll(".chip.lifted").forEach((el) => el.classList.remove("lifted"));
    if (this._boardPending) {
      this._boardPending = false;
      this._onBoard(this._board);
    }
  }

  _laneAt(x, y) {
    const el = this.shadowRoot.elementFromPoint(x, y);
    const lane = el && el.closest ? el.closest("section[data-lane]") : null;
    return lane ? lane.dataset.lane : null;
  }

  _renderGhost(x, y) {
    const d = this._drag;
    const slot = this._slots && this._slots.ghost;
    if (!d || !slot) return;
    const target = d.over && d.over !== d.from ? d.over : null;
    const c = this._colors(target || d.from);
    const hint = target ? (target === FAMILY ? "an alle" : `an ${this._nameOf(target)}`) : "";
    const style = `${laneStyle(c)};left:${x - d.offX}px;top:${y - d.offY}px;width:${d.w}px`;
    let ghost = slot.firstElementChild;
    if (!ghost) {
      slot.innerHTML = `<div class="ghost" aria-hidden="true"><span class="ticon">${this._icon(d.item)}</span><span class="gname">${esc(d.item.name)}</span><span class="ghint"></span></div>`;
      ghost = slot.firstElementChild;
    }
    ghost.setAttribute("style", style);
    ghost.querySelector(".ghint").textContent = hint;
  }

  // ---------------------------------------------------------------- Effekte

  _confetti(x, y, colors) {
    const n = reducedMotion() ? 14 : 70;
    for (let i = 0; i < n; i++) {
      const a = -Math.PI / 2 + (Math.random() - 0.5) * 2.2;
      const v = 5 + Math.random() * 7;
      this._parts.push({
        kind: "paper", x, y, vx: Math.cos(a) * v, vy: Math.sin(a) * v, g: 0.25, drag: 0.985,
        w: 6 + Math.random() * 5, h: 9 + Math.random() * 6, rot: Math.random() * 6.28, vr: (Math.random() - 0.5) * 0.35,
        color: colors[i % colors.length], life: 0, max: 80 + Math.random() * 50,
      });
    }
    this._kick();
  }

  _fireworks(colors) {
    const bursts = reducedMotion() ? 1 : 4;
    for (let b = 0; b < bursts; b++) {
      setTimeout(() => {
        const x = window.innerWidth * (0.2 + Math.random() * 0.6);
        const y = window.innerHeight * (0.15 + Math.random() * 0.3);
        const c = colors[b % colors.length];
        for (let i = 0; i < 64; i++) {
          const a = (i / 64) * Math.PI * 2;
          const v = 2.5 + Math.random() * 3.5;
          this._parts.push({
            kind: "spark", x, y, vx: Math.cos(a) * v, vy: Math.sin(a) * v, g: 0.05, drag: 0.975, r: 2 + Math.random() * 1.5,
            color: Math.random() < 0.25 ? "#ffe082" : c, life: 0, max: 60 + Math.random() * 30,
          });
        }
        this._kick();
      }, b * 280);
    }
  }

  _kick() {
    if (!this._raf) this._raf = requestAnimationFrame(() => this._tick());
  }

  _tick() {
    const cv = this._canvas;
    if (!cv) {
      this._raf = null;
      this._parts = [];
      return;
    }
    const ctx = cv.getContext("2d");
    const dpr = window.devicePixelRatio || 1;
    const W = window.innerWidth;
    const H = window.innerHeight;
    if (cv.width !== Math.round(W * dpr) || cv.height !== Math.round(H * dpr)) {
      cv.width = Math.round(W * dpr);
      cv.height = Math.round(H * dpr);
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);
    this._parts = this._parts.filter((p) => p.life < p.max);
    for (const p of this._parts) {
      p.life += 1;
      p.vx *= p.drag;
      p.vy = p.vy * p.drag + p.g;
      p.x += p.vx;
      p.y += p.vy;
      const a = Math.max(0, 1 - p.life / p.max);
      ctx.fillStyle = p.color;
      if (p.kind === "spark") {
        ctx.globalAlpha = a;
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
        ctx.fill();
      } else {
        p.rot += p.vr;
        ctx.globalAlpha = Math.min(1, a * 1.6);
        ctx.save();
        ctx.translate(p.x, p.y);
        ctx.rotate(p.rot);
        ctx.fillRect(-p.w / 2, -p.h / 2, p.w, p.h * Math.abs(Math.cos(p.life * 0.15 + p.rot)));
        ctx.restore();
      }
    }
    ctx.globalAlpha = 1;
    if (this._parts.length) this._raf = requestAnimationFrame(() => this._tick());
    else {
      this._raf = null;
      ctx.clearRect(0, 0, W, H);
    }
  }
}

if (!customElements.get("hausmanager-card")) {
  customElements.define("hausmanager-card", HausmanagerCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "hausmanager-card",
    name: "Hausmanager",
    description: "Heute-Brett: Für alle, eine Spalte pro Person mit Wochenziel, Aufgaben bei Bedarf.",
    preview: false,
  });
  console.info(`%c HAUSMANAGER-CARD %c ${CARD_VERSION} `, "background:#2e7d32;color:#fff;font-weight:700", "");
}
