import { chats, label, networks, recent, includeContext } from "./monitor.js";
import {
  remember,
  graph,
  stopPlayback,
  openTree,
  isLive,
  role,
  origin,
  provenance,
} from "./graph.js";
import { architecture } from "./architecture.js";
import {
  activityDays,
  isSingleMessageSession,
  periodBounds,
  sessionInPeriod,
} from "./period.js";
import { detectDailyAnomalies } from "./vendor/anomaly.mjs";
const $ = (selector) => document.querySelector(selector);
const esc = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const num = (n) =>
  Number(n).toLocaleString("es-ES", {
    maximumFractionDigits: 1,
    useGrouping: "always",
  });
const compact = (n) =>
  n >= 1e6 ? num(n / 1e6) + " M" : n >= 1e3 ? num(n / 1e3) + " mil" : num(n);
const sum = (rows, fn) => rows.reduce((a, r) => a + (fn(r) || 0), 0);
const pct = (n, total) => (total ? num((100 * n) / total) + " %" : "—");
const shortDate = (d) => d.slice(8) + "/" + d.slice(5, 7);
const local = (t) =>
  new Date(t * 1000).toLocaleString("es-ES", {
    dateStyle: "short",
    timeStyle: "short",
  });
const count = (rows, k) => sum(rows, (r) => r.counts[k]);
const token = (rows, i = 4) => sum(rows, (r) => r.totals[i]);
const duration = (s) =>
  s < 60
    ? num(s) + " s"
    : s < 3600
      ? num(Math.round(s / 60)) + " min"
      : num(s / 3600) + " h";
const unique = (values) => [...new Set(values)].sort();
const options = (choices) =>
  choices.map((c) => "<option>" + esc(c) + "</option>").join("");
const table = (heads, lines) =>
  '<div class="scroll"><table><thead><tr>' +
  heads.map((h) => "<th>" + h + "</th>").join("") +
  "</tr></thead><tbody>" +
  lines
    .map(
      (line) =>
        "<tr>" + line.map((cell) => "<td>" + cell + "</td>").join("") + "</tr>",
    )
    .join("") +
  "</tbody></table></div>";
const article = (title, body, extra = "") =>
  '<article><div class="between"><h2>' +
  title +
  "</h2>" +
  extra +
  "</div>" +
  body +
  "</article>";
const stat = (title, n, detail) =>
  '<div class="stat"><span>' +
  title +
  "</span><strong>" +
  n +
  "</strong><small>" +
  detail +
  "</small></div>";
const link = (r, text) =>
  '<button class="link" data-id="' +
  r.id +
  '">' +
  esc(text || r.id.slice(0, 8)) +
  "</button>";
const result = (r) =>
  ({ pass: "Aceptada", fail: "Rechazada" })[r.review?.result] || "Sin evaluar";
const tabs = [
  "Resumen",
  "Sesiones",
  "Capacidades",
  "Consumo",
  "Evaluación",
  "Agentes",
  "Arquitectura",
];
const filterKeys = ["project", "agent", "model", "kind"];
const liveTabs = [0, 1, 2, 3, 5];
const periodNames = { today: "Hoy", yesterday: "Ayer", week: "Esta semana", all: "Todo el historial" };
let data,
  rows = [],
  tab = 0,
  metric = "Tokens",
  period = "today",
  loading = false;

const icon = (name) =>
  '<svg class="icon" aria-hidden="true"><use href="/vendor/icons.svg#' +
  name +
  '"/></svg>';
const symbols = [
  "layout-dashboard",
  "panels-top-left",
  "layers",
  "chart-no-axes-combined",
  "shield-check",
  "network",
  "workflow",
];
$("nav").innerHTML = [0, 1, 5, 6, 2, 3, 4]
  .map((i) => '<a href="#' + i + '">' + icon(symbols[i]) + tabs[i] + "</a>")
  .join("");
function theme(mode) {
  document.documentElement.dataset.theme = mode;
  $("#theme").innerHTML = icon(mode === "dark" ? "sun" : "moon");
  localStorage.setItem("appearance", mode);
}
theme(localStorage.getItem("appearance") || "dark");
$("#theme").onclick = () =>
  theme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
$("#export").innerHTML = icon("download") + " Exportar CSV";
$("#reload").innerHTML = icon("refresh-cw");
const widgetButton = $("#widget");
const widgetStatus = $("#widget-status");
widgetButton.innerHTML = icon("activity") + " Abrir flotante";
widgetButton.onclick = async () => {
  widgetStatus.textContent = "";
  try {
    const response = await fetch("/widget", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{}",
    });
    if (!response.ok) throw Error();
  } catch {
    widgetStatus.textContent = "Abre Harness Insights desde el lanzador de escritorio para activar el flotante.";
  }
};
$("#toggle").innerHTML = icon("sliders-horizontal") + " Filtros";
$("#toggle").onclick = () => {
  const open = $("#filters").classList.toggle("open");
  $("#toggle").setAttribute("aria-expanded", String(open));
};

function syncPeriod() {
  if (!period) return false;
  const [from, to] = periodBounds(period);
  const changed = $("#from").value !== from || $("#to").value !== to;
  $("#from").value = from;
  $("#to").value = to;
  return changed;
}

syncPeriod();

$(".periods").onclick = (e) => {
  const button = e.target.closest("[data-period]");
  if (!button) return;
  period = button.dataset.period;
  syncPeriod();
  render();
};

function dateHint() {
  const from = $("#from").value, to = $("#to").value;
  const current = filterKeys.filter((k) => $("#" + k).value);
  const dateFilter = period === "today" || period === "all" ? 0 : Number(!!(from || to));
  const count = current.length + dateFilter;
  const dates = from === to ? from : [from, to].filter(Boolean).join(" — ");
  const active = [periodNames[period], dates, ...current.map((k) => $("#" + k).value)].filter(Boolean);
  $("#toggle").innerHTML =
    icon("sliders-horizontal") +
    " Filtros" +
    (count ? " · " + count : "");
  document.querySelectorAll("[data-period]").forEach((button) =>
    button.setAttribute("aria-pressed", String(button.dataset.period === period))
  );
  $("#sync").innerHTML =
    "<i></i> Local · " +
    new Date(data.refreshed * 1000).toLocaleTimeString("es-ES", {
      hour: "2-digit",
      minute: "2-digit",
    }) +
    (data.warnings ? " · " + data.warnings + " avisos" : "") +
    (active.length ? " · " + active.map(esc).join(" · ") : "");
}

function groups(list, fn) {
  const map = new Map();
  for (const item of list) {
    const k = fn(item);
    if (!map.has(k)) map.set(k, []);
    map.get(k).push(item);
  }
  return [...map];
}
function byActivityDay(list) {
  return groups(
    list.flatMap((r) => activityDays(r).map(([day, activity]) => ({
      ...activity, day, id: r.id, role: r.role,
    }))),
    (activity) => activity.day,
  ).sort(([a], [b]) => a.localeCompare(b));
}
function toolRows(list) {
  const totals = new Map();
  for (const r of list) {
    for (const [name, v] of Object.entries(r.tools)) {
      if (!totals.has(name))
        totals.set(name, {
          name,
          calls: 0,
          inferred: 0,
          errors: 0,
          results: 0,
          seconds: 0,
          refs: [],
        });
      const t = totals.get(name);
      t.refs.push(r);
      for (const k of ["calls", "inferred", "errors", "results", "seconds"])
        t[k] += v[k] || 0;
    }
  }
  return [...totals.values()].sort(
    (a, b) => b.calls - a.calls || b.inferred - a.inferred,
  );
}
function summarise(list) {
  const mains = list.filter((r) => r.role === "principal" && r.counts.human);
  const reviewed = mains.filter((r) =>
    ["pass", "fail"].includes(r.review?.result),
  );
  return {
    mains,
    reviewed,
    accepted: reviewed.filter((r) => r.review.result === "pass").length,
    extra: sum(mains, (r) => r.followups ?? r.counts.human - 1),
    single: mains.filter(isSingleMessageSession).length,
    checked: mains.filter((r) => r.counts.passed).length,
  };
}
function trend() {
  const days = byActivityDay(rows)
    .map(([day, list]) => {
      const total = (items) =>
        metric === "Tokens"
          ? token(items)
          : metric === "Sesiones"
            ? items.length
            : summarise(items).extra;
      return {
        day,
        main: total(list.filter((r) => r.role === "principal")),
        sub: total(list.filter((r) => r.role !== "principal")),
      };
    });
  const peak = Math.max(1, ...days.flatMap((d) => [d.main, d.sub]));
  const x = (i) =>
    days.length === 1 ? 305 : 20 + (610 * i) / (days.length - 1);
  const y = (n) => 198 - (158 * n) / peak;
  const guide = days
    .map(
      (d, i) =>
        '<line x1="' +
        x(i) +
        '" y1="24" x2="' +
        x(i) +
        '" y2="200" stroke="#ffffff0e"/>',
    )
    .join("");
  let svg =
    '<svg class="chart" viewBox="0 0 655 238" role="group" aria-label="Actividad por día"><defs><linearGradient id="wash" x1="0" x2="0" y1="0" y2="1"><stop stop-color="#a88aff" stop-opacity=".68"/><stop offset="1" stop-color="#8156ff" stop-opacity=".03"/></linearGradient><pattern id="texture" patternUnits="userSpaceOnUse" width="4" height="4"><path d="M0 4L4 0" stroke="#b09bff" stroke-width=".55"/></pattern></defs>' +
    guide;
  for (let i = 0; i < 5; i++)
    svg +=
      '<path d="M20 ' +
      y((peak * i) / 4) +
      'H630" stroke="#ffffff25" stroke-dasharray="3 5"/>';
  for (const [field, color] of [
    ["main", "#b39aff"],
    ["sub", "#65e8c1"],
  ]) {
    let path = "M" + x(0) + " " + y(days[0][field]);
    for (let i = 1; i < days.length; i++) {
      const dx = (x(i) - x(i - 1)) * 0.42;
      path +=
        " C" +
        (x(i - 1) + dx) +
        " " +
        y(days[i - 1][field]) +
        "," +
        (x(i) - dx) +
        " " +
        y(days[i][field]) +
        "," +
        x(i) +
        " " +
        y(days[i][field]);
    }
    if (field === "main")
      for (const fill of ["wash", "texture"])
        svg +=
          '<path d="' +
          path +
          " L" +
          x(days.length - 1) +
          " 198 L" +
          x(0) +
          ' 198Z" fill="url(#' +
          fill +
          ')" opacity="' +
          (fill === "wash" ? 1 : 0.27) +
          '"/>';
    svg +=
      '<path class="series" d="' +
      path +
      '" stroke="' +
      color +
      '" stroke-width="' +
      (field === "main" ? 3 : 2) +
      '" fill="none" ' +
      (field === "sub" ? 'stroke-dasharray="5 3"' : "") +
      "/>";
  }
  const best = days.reduce((a, b) => (a.main + a.sub > b.main + b.sub ? a : b));
  days.forEach((d, i) => {
    const desc =
      shortDate(d.day) +
      " · " +
      compact(d.main) +
      " principales · " +
      compact(d.sub) +
      " subagentes";
    const w = Math.min(56, 610 / (days.length || 1));
    svg +=
      '<g class="point ' +
      (d === best ? "peak" : "") +
      '" role="button" tabindex="0" data-date="' +
      d.day +
      '" data-label="' +
      desc +
      '" aria-label="' +
      desc +
      '"><path d="M' +
      x(i) +
      ' 12V198" stroke="#ede9ff99" stroke-dasharray="4 4"/><circle cx="' +
      x(i) +
      '" cy="' +
      y(d.main) +
      '" r="5" stroke="#171725" stroke-width="2" fill="#ddd1ff"/><circle cx="' +
      x(i) +
      '" cy="' +
      y(d.sub) +
      '" r="4" fill="#8bffda"/><rect x="' +
      (x(i) - w / 2) +
      '" y="5" width="' +
      w +
      '" height="200" fill="transparent"/></g>';
    if (i % Math.ceil(days.length / 7) === 0)
      svg +=
        '<text x="' +
        x(i) +
        '" y="225" text-anchor="middle">' +
        shortDate(d.day) +
        "</text>";
  });
  const number =
    metric === "Tokens"
      ? token(rows)
      : metric === "Sesiones"
        ? rows.length
        : summarise(rows).extra;
  const seriesTotal = (list) =>
    metric === "Tokens" ? compact(token(list))
      : num(metric === "Sesiones" ? list.length : summarise(list).extra);
  const main = seriesTotal(rows.filter((r) => r.role === "principal"));
  const sub = seriesTotal(rows.filter((r) => r.role !== "principal"));
  return (
    '<section class="hero"><div class="summary"><div class="eyebrow">' +
    icon("activity") +
    ' Actividad por día</div><div class="big">' +
    (number > 1e6
      ? num(number / 1e6) + "<em>M</em>"
      : compact(number)) +
    '</div><div class="metricCaption">' +
    metric +
    " en el período" +
    (metric === "Tokens" && number >= 1000 ? " · " + num(number) : "") +
    '</div><div class="legend"><span>Principales <b>' +
    main +
    "</b></span><span>Subagentes <b>" +
    sub +
    '</b></span></div></div><div class="graph"><div class="between"><span id="tooltip">' +
    shortDate(best.day) +
    " · " +
    compact(best.main) +
    " principales · " +
    compact(best.sub) +
    ' subagentes</span><select id="metric" aria-label="Métrica temporal">' +
    options([
      metric,
      ...["Tokens", "Sesiones", "Seguimientos"].filter((m) => m !== metric),
    ]) +
    '</select></div><div class="plot">' +
    (days.length===1 ? `<div class="dayBars">${[["Principales",best.main,main],["Subagentes",best.sub,sub]].map(([label,v,txt])=>`<div>${label}<b>${txt}</b><progress value="${v}" max="${Math.max(best.main,best.sub,1)}"></progress></div>`).join("")}</div>`:svg+'</svg>')+
    '</div></div></section><details class="daily"><summary>Datos diarios</summary>' +
    table(
      ["Fecha", "Principal", "Subagente"],
      days.map((d) => [
        '<button class="link" data-date="' + d.day + '">' + d.day + "</button>",
        num(d.main),
        num(d.sub),
      ]),
    ) +
    "</details>"
  );
}

function recommendations() {
  const list = [];
  const tools = toolRows(rows).sort((a, b) => b.errors - a.errors);
  const biggest = tools[0];
  if (biggest?.errors)
    list.push([
      "Revisar " + esc(biggest.name),
      num(biggest.errors) +
        " resultados con fallo en " +
        num(biggest.results) +
        " respuestas. Inspecciona la secuencia antes de reintentar.",
      biggest.refs.find((r) => r.tools[biggest.name].errors),
    ]);
  const misses = rows.filter((r) => r.counts.after);
  if (misses.length)
    list.push([
      "Comprobar el cierre",
      misses.length +
        " sesiones con indicios de corrección tras un cierre. Contrasta los criterios de aceptación.",
      misses[0],
    ]);
  const days = byActivityDay(rows);
  const map = Object.fromEntries(
    days.map(([d, list]) => [
      d,
      { tokens: token(list), cost: 0 },
    ]),
  );
  const spike = detectDailyAnomalies(map, Object.keys(map).sort())[0];
  if (spike)
    list.push([
      "Investigar el " + shortDate(spike.date),
      num(spike.tokenRatio) +
        " veces la media anterior de hasta siete días activos. Revisa el hilo con mayor consumo.",
      days.find(([date]) => date === spike.date)[1]
        .sort((a, b) => b.totals[4] - a.totals[4])[0],
    ]);
  const repeats = rows
    .filter((r) => r.counts.repeat)
    .sort((a, b) => b.counts.repeat - a.counts.repeat);
  if (repeats.length)
    list.push([
      "Revisar repeticiones",
      repeats[0].counts.repeat +
        " llamadas idénticas en una sesión. Comprueba si hubo reintentos o verificaciones necesarias.",
      repeats[0],
    ]);
  if (!list.length && rows.length)
    list.push([
      "Evaluar el resultado",
      "Registra la aceptación del caso y revisa sus verificaciones.",
      rows[0],
    ]);

  return article(
    icon("crosshair") + " Prioridades",
    list
      .slice(0, 3)
      .map(
        ([title, desc, r], i) =>
          '<button data-id="' +
          r.id +
          '" class="signal"><span class="mark">' +
          icon(["triangle-alert", "messages-square", "activity"][i]) +
          "</span><span><b>" +
          title +
          "</b><small>" +
          desc +
          "</small></span>" +
          icon("arrow-up-right") +
          "</button>",
      )
      .join(""),
  );
}

function sessions(list = rows) {
  return article(
    icon("panels-top-left") + " Sesiones · " + list.length,
    table(
      [
        "Proyecto y sesión",
        "Inicio",
        "Agente",
        "Tipo",
        "Tokens",
        "Mensajes humanos",
        "Fallos",
        "Aceptación",
      ],
      list.map((r) => [
        link(r, label(r) + " · " + r.id.slice(0, 6)) +
          '<a class="treeOpen" title="Abrir mapa" data-tree="' +
          r.id +
          '" href="#5">' +
          icon("network") +
          "</a>",
        local(r.start),
        esc(r.agent),
        esc(role(r)) + (r.role === "subagente" ? " · " + origin(r) : ""),
        compact(r.totals[4]),
        r.role === "principal" ? r.counts.human : "—",
        sum(toolRows([r]), (t) => t.errors),
        result(r),
      ]),
    ),
  );
}

let category="Skills", order="activity", evidence="all", query=""
const skillGroups = new Set(["Skills", "Skills de plugins"]);
const inCategory = (group, selected) =>
  selected === "Todas" || group === selected ||
  (selected === "Todas las skills" && skillGroups.has(group));
function rankingData(){
 const items=new Map()
 function item(group,name){
   const key=group+'/'+name
   if(!items.has(key))items.set(key,{group,name,used:0,loaded:0,refs:0,impact:0,sessions:new Set()})
   return items.get(key)
 }
 function add(g,n,r,u,l,v,a=0){
   const x=item(g,n)
   x.used+=u;x.loaded+=l;x.refs+=v;x.impact+=a
   if(u||l||v)x.sessions.add(r.id)
   if(u||l)x.sample=r
   if(v)x.ref=r
 }
 const groups={Skill:'Skills',Plugin:'Skills de plugins',MCP:'MCP',Subagente:'Subagentes',Hook:'Hooks',Terminal:'Terminal'}
 const skills=new Map()
 for(const entry of data.inventory){
    const [key,name]=entry.split('/')
    const g=groups[key];if(!g)continue
    item(g,name)
    if(key==='Skill'||key==='Plugin')skills.set(name,g)
 }
 for(const r of rows){
   for(const [name,stages] of Object.entries(r.skills)){
     add(skills.get(name)||'Skills',name,r,+stages.includes("used"),+stages.includes("load"),+stages.includes("mention"),+(r.review?.result==='pass'&&r.review.skill===name))
   }
   if(r.role==="subagente")add('Subagentes',r.origin==="default"?"Sin rol específico":r.agentRole||r.requested||"Sin identificar",r,1,0,0)
   for(const [name,s] of Object.entries(r.tools)){
     const used=(s.calls||0)+(s.observed||0),refs=Math.max(0,(s.inferred||0)-(s.observed||0))
     const track=(g,n)=>add(g,n,r,used,0,refs)
     if(name.startsWith("hook."))track('Hooks',name.slice(5))
     else track("Herramientas",name)
     if(name.startsWith("mcp__"))track("MCP",name.split("__")[1])
     if(name==="rtk")track("Terminal","rtk")
   }
 }
 for(const x of items.values())x.activity=x.used+x.loaded
 return [...items.values()]
}
function leaders(){
 const all=rankingData()
 const panel=(name,title,unit,metric,filter=()=>true)=>{
   const list=all.filter(x=>inCategory(x.group,name)&&filter(x)&&x[metric]).sort((a,b)=>b[metric]-a[metric]).slice(0,4)
   return `<a class="leader" href="#2" data-ranking="${name}" data-sort="${metric}">
   <h3>${title} ${icon("arrow-up-right")}</h3><small>${unit}</small>
   ${list.map(x=>`<div><span title="${esc(x.name)}">${esc(x.name)}</span><b>${num(x[metric])}</b><progress value="${x[metric]}" max="${list[0][metric]}"></progress></div>`).join("")||'<p>Sin evidencia en este período</p>'}</a>`
 }
 const rtk=all.find(x=>x.group==="Terminal"&&x.name==="rtk")
 const signals=all.filter(x=>x.group==="MCP"&&["serena","context7","playwright"].includes(x.name))
 if(rtk)signals.push(rtk)
 const failures=Object.fromEntries(byActivityDay(rows).map(([d,list])=>[d,{tokens:sum(toolRows(list),t=>t.errors),cost:0}]))
 const peak=detectDailyAnomalies(failures,Object.keys(failures).sort(),{tokenFloor:5})[0]
 return `<div class="leaders">${panel("Todas las skills","Skills ejecutadas","Hilos con ejecución identificada","used")}
 ${panel("Todas las skills","Skills leídas","Hilos con lectura comprobada","loaded")}
 ${panel("Herramientas","Herramientas","Llamadas directas o con evidencia","used")}
 ${panel("Subagentes","Delegaciones","Tareas por rol","used")}</div>
 <div class="pinned">${signals.map(x=>`<a href="#2" data-ranking="${x.group}" data-find="${esc(x.name)}">${esc(x.name)} <b>${x.used}</b> con evidencia · ${x.refs} sin confirmar</a>`).join('')}</div>
 ${peak?`<button class="link spike" data-date="${peak.date}">${icon("triangle-alert")} ${shortDate(peak.date)} · ${peak.tokens} fallos registrados ese día, ${num(peak.tokenRatio)} veces la media anterior. Ver día ↗</button>`:''}`
}
function explorer(){
 const all=rankingData()
 const opts=(choices,val)=>Object.entries(choices).map(([k,v])=>`<option value="${k}" ${k===val?'selected':''}>${v}</option>`).join('')
 const groupNames=["Todas","Todas las skills","Skills","Skills de plugins","Herramientas","MCP","Terminal","Subagentes","Hooks"]
 function list(){
   const selected=all.filter(x=>inCategory(x.group,category)&&x.name.toLowerCase().includes(query.toLowerCase().trim())&&
   ({all:true,yes:x.used>0,no:!x.used,read:x.loaded>0,none:!x.used&&!x.loaded&&!x.refs,only:x.refs&&!x.activity})[evidence])
   const value=x=>order==="activity"?x.used:order==="sessions"?x.sessions.size:x[order]
   selected.sort((a,b)=>order==="name"?a.name.localeCompare(b.name):order==='low'?a.used-b.used:value(b)-value(a)||b.loaded-a.loaded||b.refs-a.refs)
   const top=Math.max(1,...selected.map(x=>x.used))
   return '<p>'+selected.length+' componentes · '+selected.filter(x=>x.used).length+' con ejecución identificada</p>'+table(
    ['Componente','Categoría','Ejecuciones¹','Lecturas','Referencias²','Hilos con señales','Aporte validado','Ejemplo'],
    selected.map(x=>[esc(x.name),x.group,`<div class="meter"><progress value="${x.used}" max="${top}"></progress>${num(x.used)}</div>`,
    x.group.startsWith('Skills')?x.loaded:'—',x.refs,x.sessions.size,x.group.startsWith("Skills")?x.impact:"—",x.sample||x.ref?link(x.sample||x.ref):'—']))
 }
 requestAnimationFrame(()=>{
    const box=$('#ranks');if(!box)return
    box.oninput=e=>{
      query=$('#findTool').value;category=$('#rankGroup').value;order=$('#sortBy').value;evidence=$('#proof').value
      $('#rankRows').innerHTML=list()
    }
 })
 return `<article id="ranks"><h2>Uso del harness</h2><div class="rankFilter">
 <label>Categoría<select id="rankGroup">${opts(Object.fromEntries(groupNames.map(x=>[x,x])),category)}</select></label>
 <label>Buscar<input type="search" id="findTool" placeholder="Serena, RTK, skill…" value="${esc(query)}"></label>
 <label>Evidencia<select id="proof">${opts({all:"Todas",yes:"Con ejecución",no:"Sin ejecución registrada",read:"Con lectura",only:"Solo referencias",none:"Sin señales"},evidence)}</select></label>
 <label>Ordenar<select id="sortBy">${opts({activity:"Más ejecutadas",low:"Menos ejecutadas",loaded:"Más leídas",refs:"Más referencias",impact:"Aporte validado",sessions:"Más hilos",name:"Nombre"},order==="used"?"activity":order)}</select></label></div>
 <p>¹ En skills se cuentan hilos con ejecución de script o llamada Skill. En herramientas se cuentan llamadas, incluidas las anidadas con evidencia. Una lectura no acredita aplicación ni calidad.</p>
 <p>² Menciones de skills o referencias de herramientas sin confirmar. Cero indica falta de evidencia en las trazas. Una herramienta MCP también figura bajo su servidor.</p>
 <div id="rankRows">${list()}</div></article>`
}
document.addEventListener("click",e=>{
 const target=e.target.closest("[data-ranking]")
 if(target){category=target.dataset.ranking;query=target.dataset.find||"";order=target.dataset.sort||"activity";evidence="all"}
})

function liveSummary() {
  const trees = networks(rows),
    active = trees.filter((t) => t.some((n) => recent(n)));
  const root = trees[0][0];
  return `<a class="nowBanner" data-tree="${root.id}" href="#5">${icon("radio")}<div><small>${active.length ? active.length + (active.length === 1 ? " chat con actividad" : " chats con actividad") : "Último chat"} · ${esc(root.project)}</small><b>${esc(label(root))}</b></div><span>Ver delegación ${icon("arrow-right")}</span></a>`;
}
function overview() {
  const s = summarise(rows),
    sub = rows.filter((r) => r.role === "subagente");
  const projects = groups(rows, (r) => r.project).sort(
    (a, b) => token(b[1]) - token(a[1]),
  );
  const total = token(rows) || 1;
  const volume = projects.map(([name, list], i) => {
    const detail = summarise(list);
    const value = token(list);
    return [
      '<button class="link project" data-project="' +
        esc(name) +
        '"><span class="folder">' +
        icon("folder") +
        "</span>" +
        esc(name) +
        "</button>",
      list.length,
      '<div class="meter"><progress max="' +
        total +
        '" value="' +
        value +
        '"></progress>' +
        compact(value) +
        "</div>",
      detail.extra,
      count(list, "corrections"),
      pct(detail.checked, detail.mains.length),
    ];
  });
  const stats = [
    [
      "git-branch",
      "Sesiones",
      rows.length,
      rows.length - sub.length + " principales · " + sub.length + " subagentes",
      1,
    ],
    [
      "database",
      "Entrada en caché",
      pct(token(rows, 1), token(rows, 0)),
      compact(token(rows, 1)) + " tokens leídos",
      3,
    ],
    [
      "messages-square",
      "Un solo mensaje",
      pct(s.single, s.mains.length),
      s.single + " de " + s.mains.length + " principales con usuario",
      4,
    ],
    [
      "shield-check",
      "Aceptación",
      pct(s.accepted, s.reviewed.length),
      s.reviewed.length + " sesiones evaluadas",
      4,
    ],
  ];
  return (
    leaders() + liveSummary() +
    trend() +
    '<div class="stats">' +
    stats
      .map(
        ([symbol, title, n, note, route]) =>
          '<a href="#' +
          route +
          '" class="kpi"><div class="kpi-title">' +
          icon(symbol) +
          title +
          "</div><strong>" +
          n +
          "</strong><small>" +
          note +
          "</small></a>",
      )
      .join("") +
    '</div><div class="split">' +
    article(
      icon("layers") + " Proyectos",
      table(
        [
          "Proyecto",
          "Sesiones",
          "Tokens",
          "Seguimientos",
          "Correcciones¹",
          "Prueba OK",
        ],
        volume,
      ),
      '<a class="link" href="#1">Sesiones ' + icon("arrow-right") + "</a>",
    ) +
    recommendations() +
    "</div><p>¹ Indicios de corrección. Un solo mensaje es una señal de autonomía. La aceptación requiere revisión.</p>"
  );
}

function toolsTable(list) {
  return table(
    [
      "Herramienta",
      "Llamadas",
      "En código¹",
      "Fallos",
      "Duración media",
      "Ejemplo",
    ],
    toolRows(list).map((t) => [
      esc(t.name),
      t.calls,
      t.inferred,
      t.errors,
      t.results ? duration(t.seconds / t.results) : "—",
      link(t.refs[0]),
    ]),
  );
}
function capabilities() {
  const inventory = data.inventory.map((x) => x.split("/"));
  const skills = new Map(
    inventory
      .filter(([k]) => ["Skill", "Plugin"].includes(k))
      .map(([k, n]) => [n, k]),
  );
  for (const r of rows)
    for (const n of Object.keys(r.skills))
      if (!skills.has(n)) skills.set(n, "Traza");
  const lines = [...skills]
    .map(([n, k]) => {
      const refs = rows.filter((r) => r.skills[n]);
      const stage = (x) => refs.filter((r) => r.skills[n].includes(x)).length;
      const validated = refs.filter(
        (r) => r.review?.skill === n && r.review?.result === "pass",
      ).length;
      return [
        esc(n),
        k,
        stage("mention"),
        stage("explicit"),
        stage("load"),
        stage("used"),
        validated,
        refs.length ? link(refs[0]) : "—",
      ];
    })
    .sort((a, b) => b[5] - a[5] || b[4] - a[4] || b[2] - a[2]);
  const tools = toolRows(rows);
  const other = inventory
    .filter(([k]) => !["Skill", "Plugin"].includes(k))
    .map(([k, name]) => {
      const matches = tools.filter((t) =>
        k === "MCP"
          ? t.name.startsWith("mcp__" + name + "__")
          : k === "Hook"
            ? t.name === "hook." + name
            : false,
      );
      const refs = rows.filter(
        (r) => r.role === "subagente" && r.agentRole === name,
      );
      return [
        esc(name),
        k,
        k === "Subagente"
          ? refs.length
          : matches.length
            ? sum(matches, (t) => t.calls)
            : "—",
        matches.length ? sum(matches, (t) => t.inferred) : "—",
      ];
    });
  const pairs = new Map();
  const unused = lines.filter(
    (line) => line[1] === "Skill" && !line[4] && !line[5],
  );
  const missing = inventory.filter(
    ([k, n]) =>
      k === "MCP" && !tools.some((t) => t.name.startsWith("mcp__" + n + "__")),
  );
  const overlap = [];
  for (const [name] of skills) {
    const words = new Set(name.split("-").filter((w) => w.length > 3));
    for (const [other] of skills) {
      if (
        name < other &&
        other.split("-").filter((w) => words.has(w)).length >= 2
      )
        overlap.push(esc(name) + " / " + esc(other));
    }
  }
  for (const r of rows) {
    const names = Object.keys(r.tools).sort();
    names.forEach((n, i) =>
      names.slice(i + 1).forEach((m) => {
        const pair = n + " + " + m;
        pairs.set(pair, (pairs.get(pair) || 0) + 1);
      }),
    );
  }
  return (
    explorer() + article(
      "Cobertura del inventario",
      "<p>" +
        unused.length +
        " skills sin lectura ni ejecución detectada. " +
        missing.length +
        " servidores MCP sin llamadas ni referencias en el período.</p><details><summary>Revisar cobertura y posibles solapamientos</summary><p>" +
        unused.map((line) => line[0]).join(" · ") +
        "</p><p>MCP · " +
        missing.map((x) => esc(x[1])).join(" · ") +
        "</p><p>Coincidencias de nombre, solo como hipótesis · " +
        (overlap.slice(0, 8).join(" · ") || "Sin coincidencias claras") +
        "</p></details>",
    ) +
    article(
      "Skills por sesión",
      "<p>Skill indica presencia en disco. Plugin indica caché local. Traza indica una referencia histórica. Uso exige una ejecución identificable. Aporte recoge la valoración explícita del revisor.</p><br>" +
        table(
          [
            "Skill",
            "Origen",
            "Mención",
            "Explícita",
            "Lectura",
            "Uso",
            "Aporte",
            "Ejemplo",
          ],
          lines,
        ),
    ) +
    article(
      "Herramientas y MCP",
      toolsTable(rows) +
        "<p>¹ Referencias en código anidado, con ejecución sin confirmar. Duración entre llamada y respuesta. Un fallo del bloque no identifica la herramienta interna.</p>",
    ) +
    article(
      "Configuración detectada",
      table(["Componente", "Tipo", "Ejecuciones", "En código"], other) +
        "<p>La presencia de un hook o guía no demuestra que se aplicara. Un guion indica falta de evidencia.</p>",
    ) +
    article(
      "Coincidencias en sesiones",
      table(
        ["Pareja de herramientas o referencias", "Sesiones"],
        [...pairs]
          .sort((a, b) => b[1] - a[1])
          .slice(0, 12)
          .map(([p, n]) => [esc(p), n]),
      ),
    )
  );
}
function usage() {
  const models = unique(rows.flatMap((r) => Object.keys(r.models)));
  const priced = rows.filter((r) => r.cost != null);
  return (
    '<div class="stats">' +
    stat(
      "Entrada",
      compact(token(rows, 0)),
      compact(token(rows, 1)) + " en caché",
    ) +
    stat(
      "Salida",
      compact(token(rows, 2)),
      compact(token(rows, 3)) + " de razonamiento",
    ) +
    stat(
      "Subagentes",
      compact(token(rows.filter((r) => r.role === "subagente"))),
      "Incluidos en el total",
    ) +
    stat(
      "Estimación API",
      priced.length ? "$" + num(sum(priced, (r) => r.cost)) : "Sin tarifa",
      priced.length + " de " + rows.length + " con precio conocido",
    ) +
    "</div>" +
    article(
      "Consumo por modelo",
      table(
        [
          "Modelo",
          "Sesiones",
          "Entrada",
          "Caché",
          "Salida",
          "Razonamiento",
          "Total",
        ],
        models.map((name) => {
          const matches = rows.filter((r) => r.models[name]);
          return [
            esc(name),
            matches.length,
            ...[0, 1, 2, 3, 4].map((i) =>
              num(sum(matches, (r) => r.models[name][i])),
            ),
          ];
        }),
      ),
    ) +
    liveSummary() +
    trend() +
    sessions([...rows].sort((a, b) => b.totals[4] - a.totals[4]))
  );
}
function score(list) {
  const s = summarise(list);
  return [
    s.mains.length,
    s.extra,
    pct(s.single, s.mains.length),
    count(s.mains, "corrections"),
    pct(s.checked, s.mains.length),
    s.accepted + " / " + s.reviewed.length,
    s.mains.length ? compact(token(s.mains) / s.mains.length) : "—",
  ];
}
function evaluation() {
  const heads = [
    "Principales¹",
    "Seguimientos",
    "Un mensaje",
    "Correcciones²",
    "Prueba OK",
    "Aceptadas",
    "Tokens / principal",
  ];
  const date =
    $("#cut")?.value ||
    data.dates.find(
      (d) => rows.some((r) => r.day < d) && rows.some((r) => r.day >= d),
    ) ||
    rows[0]?.day;
  const cases = groups(
    rows.filter((r) => r.review?.case),
    (r) => r.review.case + " · " + r.review.variant + " · " + r.agent,
  );
  const models = unique(rows.flatMap((r) => Object.keys(r.models)));
  return (
    article(
      "Comparar agentes",
      table(
        ["Agente", ...heads],
        unique(rows.map((r) => r.agent)).map((a) => [
          esc(a),
          ...score(rows.filter((r) => r.agent === a)),
        ]),
      ) +
        "<p>¹ Principales con mensajes de usuario. ² Indicios por lenguaje, sujetos a revisión. Prueba OK indica al menos una salida correcta identificada. Aceptadas muestra casos aceptados sobre evaluados.</p>",
    ) +
    article(
      "Sesiones de un solo modelo",
      table(
        ["Modelo", ...heads],
        models.map((m) => [
          esc(m),
          ...score(
            rows.filter(
              (r) =>
                !r.mixed &&
                Object.keys(r.models).length === 1 &&
                Object.hasOwn(r.models, m),
            ),
          ),
        ]),
      ),
    ) +
    article(
      "Antes y después",
      table(
        ["Inicio", ...heads],
        [
          ["Antes", ...score(rows.filter((r) => r.day < date))],
          ["Desde el corte", ...score(rows.filter((r) => r.day >= date))],
        ],
      ) +
        '<p>El corte divide sesiones por fecha de inicio. Compara el mismo proyecto y tarea. Las diferencias pueden depender de la dificultad o el modelo.</p><div class="row">' +
        data.dates
          .slice(0, 5)
          .map(
            (d) =>
              '<button class="link" data-cut="' +
              d +
              '">' +
              shortDate(d) +
              "</button>",
          )
          .join("") +
        "</div>",
      '<label>Fecha de cambio<input type="date" id="cut" value="' +
        esc(date) +
        '"></label>',
    ) +
    article(
      "Evaluaciones comparables",
      "<p>Desde Sesiones, registra el mismo caso y cambia una sola variable entre A y B. Usa la batería local T1–T4 o R1–R4 y comprueba el resultado de forma independiente.</p><br>" +
        (cases.length
          ? table(
              ["Caso · variante · agente", ...heads],
              cases.map(([k, l]) => [esc(k), ...score(l)]),
            )
          : "Sin casos identificados en el filtro."),
    ) +
    article(
      "Cambios detectados al actualizar",
      table(
        ["Fecha", "Componentes"],
        data.history.map((h) => [
          local(h.time),
          esc(h.changes.join(" · ") || "Inventario inicial"),
        ]),
      ),
    )
  );
}
function render() {
  if (!data) return;
  syncPeriod();
  tab = Number(location.hash.slice(1)) || 0;
  if (!tabs[tab]) tab = 0;
  document.body.dataset.view = tab;
  $("h1").textContent = tabs[tab];
  document
    .querySelectorAll("nav a")
    .forEach((a, i) =>
      a.hash === "#" + tab
        ? a.setAttribute("aria-current", "page")
        : a.removeAttribute("aria-current"),
    );
  const from = $("#from").value, to = $("#to").value, model = $("#model").value;
  rows = data.rows
    .filter((r) => ["project", "agent", "kind"].every((k) =>
      !$("#" + k).value || r[k] === $("#" + k).value,
    ))
    .map((r) => sessionInPeriod(r, from, to, model))
    .filter(Boolean);
  stopPlayback();
  dateHint();
  const treeView = tab === 1 || tab === 5;
  const family = treeView ? includeContext(data.rows, rows) : [];
  const dailyOpen = $("#page details.daily")?.open;
  $("#page").innerHTML =
    (treeView && family.length !== rows.length
      ? "<p>Las tareas fuera del filtro se incluyen como contexto. El mapa muestra hilos completos y el CSV respeta la selección.</p>"
      : "") +
    (model && !treeView
      ? "<p>Tokens del modelo seleccionado. Actividad y evaluación de las sesiones que lo utilizaron.</p>"
      : "") +
    (rows.length || tab === 2 || tab === 6
      ? [
          overview,
          () => {
            const scoped = new Map(rows.map((r) => [r.id, r]));
            return chats(family.map((r) => scoped.get(r.id) ?? r), esc, icon, link, local, compact, result);
          },
          capabilities,
          usage,
          evaluation,
          () => graph(family, esc, compact),
          () => architecture(data.inventory, rows, esc, icon),
        ][tab]()
      : "<article>Sin sesiones para estos filtros. Prueba a limpiar la selección.</article>");
  if (dailyOpen && $("#page details.daily")) $("#page details.daily").open = true;
  $("#export").disabled = !rows.length;
}
async function refresh(review, automatic = false) {
  if (loading) return;
  loading = true;
  $("#reload").disabled = true;
  try {
    const res = await fetch(
      review ? "/review" : "/data",
      review
        ? {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(review),
          }
        : {},
    );
    if (!res.ok) throw Error();
    const next = await res.json();
    if (automatic && (busy() || !liveTabs.includes(tab))) return;
    if (tab === 5) remember();
    next.rows.sort((a, b) => b.start - a.start);
    data = next;
    for (const k of filterKeys) {
      const el = $("#" + k),
        value = el.value;
      const values = unique(
        data.rows.flatMap((r) =>
          k === "model" ? Object.keys(r.models) : [r[k]],
        ),
      );
      el.innerHTML = '<option value="">Todos</option>' + options(values);
      if (values.includes(value)) el.value = value;
    }
    $("#sync").textContent =
      "Local · " +
      local(data.refreshed) +
      (data.warnings ? " · " + data.warnings + " avisos" : "");
    $("#coverage").textContent =
      data.files +
      " archivos · " +
      data.excluded +
      " excluidos · " +
      data.duplicates +
      " duplicados · " +
      data.changed +
      " releídos";
    render();
    if (review) $("dialog").close();
  } catch {
    offline();
    if (review)
      $("#saveStatus").textContent =
        "No se guardó. Comprueba el caso y reintenta.";
  } finally {
    loading = false;
    $("#reload").disabled = false;
  }
}
function detail(id) {
  const r = data.rows.find((x) => x.id === id);
  if (!r) return;
  const c = r.counts;
  $("#detail").innerHTML =
    "<h2>" +
    esc(label(r)) +
    " · " +
    esc(r.project) +
    " · " +
    r.id.slice(0, 8) +
    "</h2><p>" +
    local(r.start) +
    " · " +
    esc(r.agent) +
    " · " +
    r.role +
    " · " +
    duration(r.end - r.start) +
    " transcurridos</p>" +
    "<h3>" +
    num(r.totals[4]) +
    " tokens · " +
    r.steps +
    " pasos por " +
    r.method +
    "</h3><p>" +
    esc(Object.keys(r.models).join(", ")) +
    " · " +
    num(r.totals[1]) +
    " en caché</p>" +
    "<p>" +
    esc(provenance(r)) +
    (r.counts.grouped ? " · Tiempos agrupados en origen. " : "") +
    " " +
    (r.parent ? "Hilo de origen · " + r.parent.slice(0, 8) : "") +
    " · " +
    esc(r.kind) +
    " (estimación) · " +
    (c.completed || 0) +
    " cierres · " +
    (c.turn_aborted || 0) +
    " interrupciones</p>" +
    "<p>" +
    c.human +
    " mensajes humanos · " +
    (c.corrections || 0) +
    " posibles correcciones · " +
    (c.repeat || 0) +
    " repeticiones · " +
    c.compact +
    " compactaciones · " +
    (c.passed || 0) +
    " pruebas con salida correcta · " +
    (c.invalid || 0) +
    " registros omitidos</p>" +
    '<h3>Revisión de criterios de aceptación</h3><form id="review"><div class="row"><label>Resultado<select name="result"><option value="pending">Sin evaluar</option><option value="pass">Aceptada</option><option value="fail">Rechazada</option></select></label>' +
    '<label>Caso o código<input name="case" maxlength="40" pattern="[a-zA-Z0-9._\\-]*" placeholder="R1"></label><label>Variante<select name="variant"><option value="">Sin variante</option><option>A</option><option>B</option></select></label></div>' +
    '<div class="row"><label>Contribución verificada por ti<select name="skill"><option value="">Sin atribución</option>' +
    options(Object.keys(r.skills)) +
    '</select></label><button class="primary">Guardar</button></div><small id="saveStatus">Usa un código sin datos privados. Atribuye solo con evidencia independiente.</small></form>' +
    "<h3>Skills</h3><p>" +
    Object.entries(r.skills)
      .map(
        ([n, v]) =>
          esc(n) +
          " · " +
          v
            .map(
              (k) =>
                ({
                  mention: "mención",
                  explicit: "explícita",
                  load: "lectura",
                  used: "uso",
                })[k],
            )
            .join(", "),
      )
      .join(" / ") +
    "</p><h3>Herramientas</h3>" +
    toolsTable([r]) +
    "<h3>Secuencia registrada</h3>" +
    table(
      ["Hora", "Evento"],
      r.timeline.map(([t, n]) => [local(t), esc(n)]),
    );
  const form = $("#review");
  for (const [k, v] of Object.entries(r.review || {}))
    form.elements.namedItem(k).value = v;
  form.onsubmit = (e) => {
    e.preventDefault();
    refresh({ id, ...Object.fromEntries(new FormData(form)) });
  };
  if (!$("dialog").open) $("dialog").showModal();
  $("dialog").scrollTop = 0;
}
document.addEventListener("click", (e) => {
  const d =
    e.target.closest(
      "[data-node],[data-id],[data-project],[data-date],[data-cut]",
    )?.dataset || {};
  const tree = e.target.closest("[data-tree]");
  if (tree) openTree(data.rows, tree.dataset.tree);
  if (d.id) detail(d.id);
  if (d.project) {
    $("#project").value = d.project;
    location.hash = "1";
    render();
  }
  if (d.date) {
    period = "";
    $("#from").value = $("#to").value = d.date;
    render();
  }
  if (d.cut) {
    $("#cut").value = d.cut;
    render();
  }
});

function preview(e) {
  const point = e.target.closest(".point");
  if (point) {
    $("#tooltip").textContent = point.dataset.label;
    document
      .querySelectorAll(".point")
      .forEach((p) => p.classList.toggle("peak", point === p));
  }
}
$("#page").addEventListener("pointerover", preview);
$("#page").addEventListener("focusin", preview);
$("#page").addEventListener("keydown", (e) => {
  if (e.target.matches(".point") && ["Enter", " "].includes(e.key)) {
    e.preventDefault();
    e.target.dispatchEvent(new MouseEvent("click", { bubbles: true }));
  }
});
$("#filters").onchange = (e) => {
  if (e.target.matches('input[type="date"]')) period = "";
  render();
};
$("#filters").onreset = () => {
  period = "all";
  setTimeout(render);
};
$("#page").onchange = (e) => {
  if (e.target.closest("#map,#architecture,#chats,#ranks")) return;
  if (e.target.id === "metric") metric = e.target.value;
  render();
};
$("#reload").onclick = () => refresh();
$("#close").onclick = () => $("dialog").close();
$("#export").onclick = () => {
  const cells = [
    [
      "sesion",
      "fecha",
      "agente",
      "proyecto",
      "rol",
      "modelos",
      "entrada",
      "cache",
      "salida",
      "razonamiento",
      "total",
      "mensajes",
      "aceptacion",
    ],
    ...rows.map((r) => [
      r.id,
      r.day,
      r.agent,
      r.project,
      r.role,
      Object.keys(r.models).join(" "),
      ...r.totals.slice(0, 5),
      r.counts.human,
      result(r),
    ]),
  ];
  const csv = cells
    .map((row) =>
      row
        .map(
          (v) =>
            '"' +
            String(v)
              .replace(/^[=+@-]/, "'$&")
              .replaceAll('"', '""') +
            '"',
        )
        .join(";"),
    )
    .join("\r\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob(["\ufeff" + csv], { type: "text/csv" }),
  );
  a.download = "harness-insights.csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
};
window.onhashchange = render;
refresh();

function offline() {
  $("#sync").textContent = "Sin conexión · se conservan los últimos datos";
  if ($("#pulse")) $("#pulse").textContent = "Sin conexión · reintentando";
  if ($("#live")) $("#live").textContent = "Desconectado";
}
function busy() {
  return (
    document.hidden ||
    $("dialog").open ||
    document.activeElement.matches("#filters input,#chats input,#ranks input,textarea,.find input") ||
    (tab === 5 && !isLive()) ||
    !!document.querySelector(
      "#stage:active,input:active,select:open,.excerpt[open]",
    ) ||
    !window.getSelection().isCollapsed
  );
}
let polling = false;
async function poll() {
  if (loading || polling || busy() || !liveTabs.includes(tab)) return;
  if (!data) return refresh();
  if (syncPeriod()) render();
  polling = true;
  try {
    const res = await fetch("/pulse", { signal: AbortSignal.timeout(6000) });
    if (!res.ok) throw Error();
    const version = await res.text();
    if (busy() || !liveTabs.includes(tab)) return;
    if (
      version !== data.revision ||
      Date.now() / 1000 - data.refreshed > 60 ||
      $("#sync").textContent.startsWith("Sin conexión")
    )
      await refresh(null, true);
    else if ($("#pulse"))
      $("#pulse").textContent =
        "Última consulta · " +
        new Date().toLocaleTimeString("es-ES") +
        " · cada 4 s";
  } catch {
    offline();
  } finally {
    polling = false;
  }
}
setInterval(poll, 4000);
document.addEventListener("visibilitychange", poll);
setInterval(() => {
  if (
    !busy() &&
    !liveTabs.includes(tab) &&
    !document.activeElement.matches("button")
  )
    refresh();
}, 120000);
