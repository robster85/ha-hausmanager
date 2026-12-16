/*
 * Hausmanager-Karte: das Heute-Brett für Home Assistant.
 *
 * Oben „Für alle“, darunter eine Spalte pro Person mit Wochenziel und Bonustopf,
 * unten die Kacheln für Aufgaben „bei Bedarf“. Antippen öffnet die Aktionen,
 * der Kreis hakt ab, gedrückt halten und ziehen gibt eine Aufgabe ab.
 * „Morgen“ und „Übermorgen“ zeigen eine Vorschau, aus der man Aufgaben auf
 * heute vorziehen kann. „Vorlieben“ öffnet eine Bewertungsrunde: mag ich,
 * egal oder lieber nicht, Aufgabe für Aufgabe.
 *
 * Die Karte bekommt nur Anzeigedaten (Websocket hausmanager/board/subscribe)
 * und braucht keine weiteren Dateien. Sie wird von der Integration ausgeliefert.
 */

const CARD_VERSION = "0.7.0";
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
    shadow.innerHTML = `<style>${STYLE}</style><div class="layer"><div data-slot="ghost"></div><div data-slot="sheet"></div><div data-slot="rules"></div><div data-slot="prefs"></div><div data-slot="cele"></div><div data-slot="toast"></div><canvas aria-hidden="true"></canvas></div>`;
    document.body.appendChild(host);
    this._layerHost = host;
    this._layer = shadow.querySelector(".layer");
    this._canvas = shadow.querySelector("canvas");
    this._slots = {};
    shadow.querySelectorAll("[data-slot]").forEach((el) => {
      this._slots[el.dataset.slot] = el;
    });
    this._layer.addEventListener("click", (e) => this._onClick(e));
    this._layer.addEventListener("keydown", (e) => {
      if (e.key === "Escape") this._closeOverlays();
    });
    this._applyTheme();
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
