const icon = (name) =>
  '<svg class="icon" aria-hidden="true"><use href="/vendor/icons.svg#' +
  name +
  '"/></svg>';
const clock = (t) => new Date(t * 1000).toLocaleTimeString("es-ES");
const day = (t) =>
  new Date(t * 1000).toLocaleDateString("es-ES", {
    day: "numeric",
    month: "short",
  });
export const types = {
  worker: "Implementación",
  reviewer: "Revisión",
  explorer: "Exploración",
  evaluator: "Evaluación",
  architect: "Arquitectura",
  adversarial: "Pruebas límite",
};
let selected = "",
  focus = "",
  frame = null,
  playback = null,
  zoom = 1;
const id = (r) => r.id.slice(0, 6);
export const origin = (r) =>
  ({
    profile: "Rol en tu perfil",
    default: "Predeterminado",
    other: "Rol fuera del perfil",
    unknown: "Sin evidencia",
    conflict: "Discrepancia",
  })[r.origin] || "Principal";
export function provenance(r) {
  if (r.role === "principal") return r.agent + " · hilo principal";
  const name = r.agentRole || r.requested;
  const evidence =
    r.requested === "default"
      ? "Lanzamiento sin rol personalizado o con default."
      : r.requested
        ? "Rol solicitado en spawn_agent · " + r.requested + "."
        : "Sin lanzamiento inequívoco.";
  return (
    {
      profile: "El nombre del rol " + name + " coincide con una definición de tu perfil actual. ",
      default: "Lanzamiento con el rol predeterminado de " + r.agent + ". ",
      other: "El rol " + name + " no figura en tu perfil actual. ",
      conflict: "El rol registrado " + name + " difiere del solicitado. ",
      unknown: "Origen sin confirmar. ",
    }[r.origin] + evidence
  );
}
export const role = (r) =>
  r.role === "principal"
    ? "Principal"
    : r.origin === "default"
      ? "Sin rol"
      : types[r.agentRole || r.requested] ||
        r.agentRole ||
        r.requested ||
        "Subagente";
import { networks, label, state, recent, model } from "./monitor.js";
let pair = "",
  expanded = false,
  folded = new Set(),
  restore = null,
  timer = null,
  mode = "activity";
const keyFor = (a, b) => [a.id, b.id].sort().join("/");
const typesOfCall = {
  spawn_agent: "Encargo inicial",
  send_message: "Mensaje",
  followup_task: "Nuevo encargo",
  interrupt_agent: "Interrupción",
};
const action = (e) =>
  typesOfCall[e] ||
  {
    exec: "Ejecutar herramientas",
    wait: "Esperar resultado",
    wait_agent: "Esperar agente",
    apply_patch: "Editar archivos",
    list_agents: "Consultar equipo",
  }[e] ||
  e;
export function exchanges(nodes, t) {
  const list = [];
  for (const from of nodes)
    for (const m of from.messages) {
      if (m[0] > t) continue;
      const spawned = m[1] === "spawn_agent";
      const candidates = nodes.filter(
        (n) => n !== from && (spawned ? n.parent === from.id && n.start <= t : n.start <= m[0]),
      );
      const matches = candidates.filter((n) => n.address === m[2]);
      const to = candidates.find((n) => n.id === m[3]) ||
        (matches.length === 1 ? matches[0] : null);
      list.push({
        from,
        to,
        time: m[0],
        name: m[1],
        outcome: m[5] != null && m[5] <= t ? m[4] : "pending",
        call: m[6],
        textStatus: m[7],
        hookExcerpt: from.hookCalls?.includes(m[6]) ?? false,
        key: to ? keyFor(from, to) : "",
      });
    }
  return list.sort((a, b) => b.time - a.time);
}
export function publicNotes(nodes, t) {
  const list = [];
  for (const source of nodes) {
    for (const [time, stage, task, call] of source.publicNotes || []) {
      if (time > t) continue;
      const candidates = nodes.filter((n) => n.parent === source.id && n.task === task && n.start <= t);
      const target = candidates.length === 1 ? candidates[0] : null;
      list.push({ source, target, time, stage, task, call, key: target ? keyFor(source, target) : "" });
    }
  }
  return list.sort((a, b) => b.time - a.time);
}
export function messageTimeline(nodes, all, node, pair, t) {
  const entries = all
    .filter((entry) => pair ? entry.key === pair : entry.from === node || entry.to === node)
    .map((entry) => ({ ...entry, kind: "exchange" }));
  for (const note of publicNotes(nodes, t)) {
    if (pair ? note.key === pair : note.source === node || note.target === node) {
      entries.push({ ...note, kind: "note" });
    }
  }
  const byId = new Map(nodes.map((n) => [n.id, n]));
  for (const source of nodes) {
    const parent = byId.get(source.parent);
    if (pair ? !parent || keyFor(source, parent) !== pair : source !== node && parent !== node) {
      continue;
    }
    for (const [time, call] of source.subagentReplies || []) {
      if (time <= t) entries.push({ kind: "reply", source, time, call });
    }
  }
  return entries.sort((a, b) => b.time - a.time);
}
export function stopPlayback() {
  clearInterval(playback);
  playback = null;
  clearInterval(timer);
  timer = null;
}
export function isLive() {
  return frame === null && !playback;
}
function clear() {
  stopPlayback();
  zoom = 1;
  pair = "";
  mode = "activity";
  frame = null;
  restore = null;
  autoFit=true;folded.clear();
}
export function openTree(rows, identity) {
  const tree = networks(rows).find((ns) => ns.some((n) => n.id === identity));
  if (!tree) return;
  clear();
  selected = tree[0].id;
  focus = identity;
}
export function remember() {
  const area = document.querySelector("#stage");
  if (area)
    restore = {
      x: area.scrollLeft,
      y: area.scrollTop,
      info: document.querySelector("#agentDetail").scrollTop,
    };
}
let autoFit=true, solo=false
function spec(r,t) {
 const m=model(r,t)
 const effort=r.efforts?.findLast(e=>e[0]<=t)
 return m+(effort?.[1]===m&&effort[2]?' · '+effort[2]:'')
}
const rawRole=r=>r.agentRole||r.requested||(r.origin==="default"?"default":"Sin rol")

function layout(nodes, stageWidth, overview = false) {
  const root = nodes[0],
    positions = new Map(),
    edges = [],
    depths = new Map([[root.id, 0]]);
  const dense = overview && nodes.length > 7;
  const columns = dense
    ? Math.ceil(Math.sqrt((nodes.length - 1) * (stageWidth < 560 ? .38 : 1.6)))
    : Math.max(1, Math.min(6, Math.floor((stageWidth + 12) / 266)));
  let y = 22,
    level = [root],
    depth = 0;
  const width = Math.max(
    390,
    Math.min(columns, Math.max(nodes.length - 1, 1)) * 266 + 30,
  );
  const seen = new Set();
  while (level.length) {
    const w = depth ? 232 : 338,
      h = depth ? (dense ? 94 : 138) : 144;
    let row = 0;
    for (let i = 0; i < level.length; i++) {
      const n = level[i];
      if (seen.has(n.id)) continue;
      seen.add(n.id);
      depths.set(n.id, depth);
      row = Math.floor(i / columns);
      const size = Math.min(columns, level.length);
      const x = width / 2 + ((i % columns) - (size - 1) / 2) * 266;
      const p = { x, y: y + row * (h + 54), w, h, depth, n };
      positions.set(n.id, p);
      if (depth) edges.push({ from: positions.get(n.parent), to: p, row });
    }
    y += h + row * (h + 54) + 78;
    level = level.flatMap((n) =>
      folded.has(n.id)
        ? []
        : nodes.filter((c) => c.parent === n.id && !seen.has(c.id)),
    );
    depth++;
  }
  return { positions, width, height: y - 34, edges, dense };
}
export function graph(rows, esc, compact) {
  stopPlayback();
  const trees = networks(rows);
  const nodes = trees.find((a) => a[0].id === selected) || trees[0];
  if (!nodes) return "<article>Sin sesiones.</article>";
  const root = nodes[0];
  if (root.id !== selected) {
    clear();
    selected = focus = root.id;
  }
  if (!nodes.some((n) => n.id === focus)) {
    focus = selected;
    pair = "";
  }
  const now = () => Date.now() / 1000;
  const times = [
    ...new Set(
      nodes.flatMap((n) => [
        n.start,
        ...n.timeline.map((e) => e[0]),
        ...(n.modelHistory || []).map((e) => e[0]),
        ...n.messages.flatMap((m) => [m[0], m[5]]).filter(Boolean),
        ...(n.publicNotes || []).map(([time]) => time),
        ...(n.subagentReplies || []).map(([time]) => time),
        n.end,
      ]),
    ),
  ].sort((a, b) => a - b);
  const get = (id) => document.getElementById(id);
  const active = trees.filter((list) => list.some((n) => recent(n)));
  const liveLabel = "Lectura automática · cada 4 s";
  const options = trees
    .map((ns) => {
      const n = ns[0],
        title = label(n);
      return `<option value="${n.id}" ${n === root ? "selected" : ""}>${ns.some((x) => recent(x)) ? "● " : ""}${esc(title)} · ${esc(n.project)} · ${day(n.start)} · ${ns.length - 1} ${ns.length === 2 ? "tarea" : "tareas"} · ${id(n)}</option>`;
    })
    .join("");
  let shape, viewport, lastSelection;
  const stamp = (t) => day(t) + " · " + clock(t);
  const short = (n) =>
    n === root && n.role === "principal" ? "Tu chat" : label(n);
  const go = (n) =>
    n
      ? `<button class="link" data-jump="${n.id}">${esc(short(n))}</button>`
      : "Fuera del mapa";
  function fit() {
    const stage = get("stage");
    autoFit=true;shape = layout(nodes, stage.clientWidth, true);
    update();
    zoom = Math.min(
      .88,
      (stage.clientWidth - 12) / shape.width,
      (stage.clientHeight - 12) / shape.height,
    );
    scale();
  }
  function center() {
    const stage = get("stage"),
      p = shape.positions.get(focus) || shape.positions.get(selected);
    stage.scrollTo(
      p.x * zoom - stage.clientWidth / 2,
      (p.y + p.h / 2) * zoom - stage.clientHeight / 2,
    );
  }
  function scale(anchor) {
    const stage = get("stage"),
      canvas = get("canvas");
    const w = shape.width * zoom,
      h = shape.height * zoom;
    get("bound").style.cssText = `width:${w}px;height:${h}px`;
    canvas.style.cssText = `width:${shape.width}px;height:${shape.height}px;left:${Math.max(0, (stage.clientWidth - w) / 2)}px;top:${Math.max(0, (stage.clientHeight - h) / 2)}px;transform:scale(${zoom})`;
    get("scale").textContent = Math.round(zoom * 100) + " %";
    if(anchor){
      const rect=canvas.getBoundingClientRect()
      stage.scrollBy(rect.left+anchor.u*zoom-anchor.x,rect.top+anchor.v*zoom-anchor.y)
    }else center()
  }
  function inspector(n, all, t) {
    const parent = nodes.find((x) => x.id === n.parent);
    const entries = messageTimeline(nodes, all, n, pair, t);
    const msgs = entries.filter((entry) => entry.kind === "exchange");
    const recentEvents = n.timeline.filter((e) => e[0] <= t).reverse();
    const peers = pair
      ? pair.split("/").map((k) => nodes.find((x) => x.id === k))
      : [];
    const summary =
      pair && peers.every(Boolean)
        ? `<div class="pairTitle">${go(peers[0])} ↔ ${go(peers[1])}</div><p>${msgs.length} intercambios · ${msgs.filter((m) => m.from === peers[0]).length} de ida · ${msgs.filter((m) => m.from === peers[1]).length} de vuelta</p>`
        : "";
    const details = `<div class="between"><b class="eyeline">${n.role === "principal" ? "CHAT PRINCIPAL" : esc(rawRole(n)) + " · " + origin(n)}</b><button class="link" data-id="${n.id}">Detalle ↗</button></div>
    <h2>${esc(n.role === "principal" ? model(n, t) : label(n))}</h2><code>${esc(n.role==="principal" ? spec(n,t).split(" · ")[1]||"" : spec(n,t))+" · "}${compact(n.totals[4])} tokens totales</code>
    ${parent ? `<div class="parent">Delegado por ${go(parent)}${n.nickname ? " · " + esc(n.nickname) : ""}</div>` : ""}
    <p>${n.role === "principal" ? "Es el agente al que escribes. Cada rama es una tarea que ha delegado." : esc(provenance(n))}</p>`;
    const tabs = `<div class="modes"><button data-mode="activity" aria-pressed="${mode === "activity"}">Actividad</button><button data-mode="messages" aria-pressed="${mode === "messages"}">Mensajes · ${entries.length}</button></div>`;
    const activity =
      recentEvents
        .slice(0, 70)
        .map(
          ([time, name]) =>
            `<div class="trace"><code title="${stamp(time)}">${clock(time)}</code><span>${esc(action(name))}${action(name) !== name ? "<small>" + esc(name) + "</small>" : ""}</span></div>`,
        )
        .join("") || "<p>Sin acciones en este instante.</p>";
    const excerptButton = (thread, call, text) =>
      `<details class="excerpt" data-thread="${thread}" data-call="${call}"><summary>${text}</summary><div></div></details>`;
    const preview = (m) => {
      const verb = m.name === "spawn_agent" ? "Leer encargo" : "Leer mensaje";
      if (m.textStatus === "readable") return excerptButton(m.from.id, m.call, verb);
      if (m.hookExcerpt) return "<small>Texto proporcionado por el hook de Codex</small>" +
        excerptButton(m.from.id, m.call, verb);
      if (m.textStatus === "opaque") return "<small>Texto no disponible en la traza de Codex.</small>";
      return "";
    };
    const messages = entries.map((entry) => {
      const time = stamp(entry.time);
      if (entry.kind === "reply") {
        return `<div class="exchange"><div>${go(entry.source)}</div><b>Respuesta en el hilo del subagente</b><small>${time}</small>${excerptButton(entry.source.id, entry.call, "Leer respuesta")}</div>`;
      }
      if (entry.kind === "note") {
        const heading = entry.stage + (entry.stage === "Resultado" ? " de " : " para ") + entry.task;
        return `<div class="exchange"><div>${go(entry.source)}</div><b>${esc(heading)}</b><small>${time} · Publicado en el chat</small>${excerptButton(entry.source.id, entry.call, "Leer nota del chat")}</div>`;
      }
      const status = entry.outcome === "error" ? "Fallo" :
        entry.outcome === "returned" ? "Herramienta completada" : "Sin resultado de la herramienta";
      return `<div class="exchange"><div>${go(entry.from)} → ${go(entry.to)}</div><b>${typesOfCall[entry.name]}</b> · ${status}<small>${time} · Intercambio de Codex</small>${preview(entry)}</div>`;
    }).join("");
    const side = get("agentDetail"),
      old = side.scrollTop;
    const selection = focus + pair + mode;
    side.innerHTML =
      (pair
        ? `<button class="link" data-jump="${focus}">← Volver a la tarea</button>${summary}`
        : details + tabs) +
      (n.counts.grouped || msgs.some((m) => m.from.counts.grouped)
        ? '<p class="note">Algunas horas están agrupadas en el registro original.</p>'
        : "") +
      (mode === "messages" ? messages || "<p>Sin comunicaciones en este instante.</p>" : activity);
    side.scrollTop = selection === lastSelection ? old : 0;
    lastSelection = selection;
  }
  function update() {
    if (!get("stage")) return;
    const t = frame === null ? now() : times[Math.min(frame, times.length - 1)];
    const all = exchanges(nodes, t),
      pairs = new Map();
    for (const m of all)
      if (m.to) pairs.set(m.key, (pairs.get(m.key) || 0) + 1);
    const n = nodes.find((x) => x.id === focus) || root;
    get("clock").textContent = frame === null ? "Ahora" : stamp(t);
    get("scrub").value = frame ?? times.length;
    get("live").setAttribute("aria-pressed", String(frame === null));
    get("live").textContent =
      frame === null ? "En directo" : "Volver al directo";
    get("pulse").textContent =
      frame === null ? liveLabel : "Reproducción histórica · lectura en pausa";
    const count = nodes.filter((x) => recent(x, t)).length;
    const delegated = nodes.filter((x) => x !== root && x.start <= t).length;
    get("graphcount").textContent =
      count +
      " con actividad · " +
      delegated +
      (delegated === 1 ? " tarea delegada" : " tareas delegadas") +
      " · " +
      all.length +
      " mensajes y órdenes";
    const svg = [],
      badges = [];
    const badge = (key, x, y) => {
      if (!pairs.has(key)) return;
      const [a, b] = key.split("/").map((k) => nodes.find((x) => x.id === k));
      const title = esc(short(a) + " ↔ " + short(b));
      badges.push(
        `<button class="edgeCount ${pair === key ? "picked" : ""}" data-pair="${key}" title="Ver intercambios · ${title}" aria-label="Abrir ${pairs.get(key)} intercambios · ${title}" style="left:${x}px;top:${y}px">${icon("messages-square")}${pairs.get(key)}</button>`,
      );
    };
    function animate(path,from,to,delegation){
       const event=all.find(m=>m.key===keyFor(from,to))
       const when=event?.time??(delegation?to.start:null)
       if(!when||t<when||t-when>(frame===null?12:3)||window.matchMedia('(prefers-reduced-motion: reduce)').matches)return
       const backwards=event?.from===to
       svg.push(`<path d="${path}" class="flow ${backwards?'reverse':''}"/><circle r="5" fill="var(--teal)"><animateMotion path="${path}" dur="1.1s" repeatCount="3" keyPoints="${backwards?'1;0':'0;1'}" keyTimes="0;1" calcMode="linear"/><set attributeName="visibility" to="hidden" begin="3.3s" fill="freeze"/></circle>`)
    }
    for (const { from: a, to: b, row } of shape.edges) {
      const key = keyFor(a.n, b.n),
        start = a.y + a.h,
        bend = start + 30;
      const path =
        row === 0
          ? `M${a.x} ${start} V${bend} H${b.x} V${b.y}`
          : `M${a.x} ${start} V${bend} H${b.x - 130} V${b.y - 28} H${b.x} V${b.y}`;
      svg.push(
        `<path d="${path}" class="branchWire ${focus === b.n.id || pair === key ? "on" : ""}"/><path d="M${b.x - 4} ${b.y - 7}l4 5 4-5" class="branchWire on"/>`,
      );
      animate(path,a.n,b.n,true);
      badge(key, b.x, b.y - 26);
    }
    for (const [key] of pairs) {
      const [a, b] = key.split("/").map((k) => shape.positions.get(k));
      if (!a || !b || a === b || a.n.parent === b.n.id || b.n.parent === a.n.id)
        continue;
      const y = Math.max(a.y + a.h, b.y + b.h) + 21;
      const path =
        a.y === b.y
          ? `M${a.x} ${a.y + a.h} V${y} H${b.x} V${b.y + b.h}`
          : `M${a.x} ${a.y + a.h} V${a.y + a.h + 17} H${b.x + 125} V${y} H${b.x} V${b.y + b.h}`;
      svg.push(`<path d="${path}" class="peerLine"/>`);
      animate(path,a.n,b.n,false);
      badge(key, a.y === b.y ? (a.x + b.x) / 2 : b.x + 64, y);
    }
    const cards = [...shape.positions.values()]
      .map(({ n: r, x, y, w, h, depth }) => {
        const isRoot = r.role === "principal",
          name = isRoot ? model(r, t) : label(r);
        const children = nodes.filter((c) => c.parent === r.id).length;
        const latest = r.timeline.findLast((e) => e[0] <= t);
        const caption = isRoot
          ? "Tu chat · " + r.agent
          : r.origin === "default"
            ? origin(r) + " · " + r.agent
            : rawRole(r)+" · "+origin(r);
        return `<div class="unit ${r.context ? "context" : ""} ${shape.dense && depth ? "dense" : ""} ${isRoot ? "captain" : ""} ${focus === r.id ? "picked" : ""} ${recent(r, t) ? "working" : ""} ${r.start > t ? "future" : ""}" style="left:${x - w / 2}px;top:${y}px;width:${w}px;height:${h}px">
       <button class="unitBody" data-node="${r.id}" title="${esc(name)} · ${esc(spec(r,t))}${r.context?" · Fuera del filtro":""}">
       <span class="unitHeading">${icon(isRoot ? "messages-square" : r.origin === "profile" ? "shield-check" : "bot")}${esc(caption)}</span>
       <strong>${esc(name)}</strong>
       <span class="configLine">${esc(isRoot?spec(r,t).split(' · ')[1]||'':spec(r,t))}${r.context?' · Contexto':''}</span>
       <small><i></i>${state(r, t)}${latest ? " · " + clock(latest[0]) : ""}</small>
       <code>${isRoot?'':esc(role(r))+' · '}${esc(latest ? action(latest[1]) : "Sin eventos")}</code></button>
       ${children ? `<button class="fold" data-fold="${r.id}" aria-expanded="${!folded.has(r.id)}" aria-label="${folded.has(r.id) ? "Desplegar" : "Plegar"} ${children} tareas">${folded.has(r.id) ? "+" : "−"} ${children}</button>` : ""}</div>`;
      })
      .join("");
    get("canvas").innerHTML =
      `<svg width="${shape.width}" height="${shape.height}" class="connections">${svg.join("")}</svg>${cards}${badges.join("")}`;
    inspector(n, all, t);
  }
  function redraw(rescale = true) {
    const stage = get("stage");
    if (!stage) return;
    if(rescale)autoFit=true
    shape = layout(nodes, stage.clientWidth,true);
    viewport = stage.clientWidth + "x" + stage.clientHeight;
    update();
    if(autoFit)zoom = Math.min(.88,(stage.clientWidth-12)/shape.width,(stage.clientHeight-12)/shape.height)
    scale();
  }
  function pause() {
    clearInterval(playback);
    playback = null;
    get("play").innerHTML = icon("play");
  }
  function visit(id) {
    pair = "";
    mode = "activity";
    focus = id;
    folded.clear();
    redraw(false);
  }
  requestAnimationFrame(() => {
    const map = get("map"),
      stage = get("stage");
    if (!map || !stage) return;
    redraw(!restore);
    if (restore) {
      stage.scrollTo(restore.x, restore.y);
      get("agentDetail").scrollTop = restore.info;
      restore = null;
    }
    timer = setInterval(() => {
      if (!get("stage")) return;
      if (viewport !== stage.clientWidth + "x" + stage.clientHeight) redraw(autoFit);
    }, 350);
    function magnify(x,y,factor){
      const rect=get('canvas').getBoundingClientRect()
      const anchor={x,y,u:(x-rect.left)/zoom,v:(y-rect.top)/zoom}
      autoFit=false
      zoom=Math.min(4,Math.max(.1,zoom*factor))
      scale(anchor)
      viewport=stage.clientWidth+"x"+stage.clientHeight
    }
    stage.addEventListener("wheel",e=>{
       e.preventDefault()
       magnify(e.clientX,e.clientY,Math.exp(Math.max(-.55,Math.min(.55,-e.deltaY*(e.ctrlKey?.012:.0025)))))
    },{passive:false})
    const touches=new Map()
    const spread=()=>{
      const [a,b]=[...touches.values()]
      return Math.hypot(a.x-b.x,a.y-b.y)||1
    }
    let drag=false
    stage.onpointerdown=e=>{
       if(e.button!==0)return
       if(!touches.size)drag=false
       touches.set(e.pointerId,{x:e.clientX,y:e.clientY})
       e.target.setPointerCapture(e.pointerId)
    }
    stage.onpointermove=e=>{
       const old=touches.get(e.pointerId)
       if(!old)return
       const before=touches.size===2?spread():0
       const dx=old.x-e.clientX,dy=old.y-e.clientY
       if(!before&&!drag&&Math.abs(dx)+Math.abs(dy)<4)return
       drag=true
       touches.set(e.pointerId,{x:e.clientX,y:e.clientY})
       if(before){
         const [a,b]=[...touches.values()]
         magnify((a.x+b.x)/2,(a.y+b.y)/2,spread()/before)
       }else stage.scrollBy(dx,dy)
    }
    stage.onpointerup=stage.onpointercancel=stage.onlostpointercapture=e=>touches.delete(e.pointerId)
    stage.addEventListener("click",e=>{if(drag&&e.detail)e.stopPropagation()},true)
    function sidebar(hide){
       solo=hide
       map.classList.toggle("solo",solo)
       get("sidebar").textContent=solo?"Ver detalle":"Solo mapa"
       get("sidebar").setAttribute("aria-pressed",String(solo))
       redraw()
    }
    map.addEventListener(
      "toggle",
      async (e) => {
        const panel = e.target;
        if (!map.isConnected || !panel.matches(".excerpt")) return;
        const reading = !!map.querySelector(".excerpt[open]");
        get("pulse").textContent = reading
          ? "Lectura en pausa · cierra el extracto para reanudar"
          : frame === null
            ? liveLabel
            : "Reproducción histórica";
        get("live").textContent = reading
          ? "Reanudar"
          : frame === null
            ? "En directo"
            : "Volver al directo";
        const content = panel.querySelector("div");
        content.textContent = panel.open ? "Leyendo…" : "";
        if (!panel.open) return;
        pause();
        try {
          const res = await fetch("/excerpt", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              id: panel.dataset.thread,
              call: panel.dataset.call,
            }),
          });
          if (!res.ok && res.status !== 400) throw Error();
          const text = res.ok ? await res.text() : "";
          if (panel.open) content.textContent = text || "Sin texto disponible.";
        } catch {
          if (panel.open) content.textContent =
            "Extracto no disponible. Cierra y vuelve a abrir para reintentar.";
        }
      },
      true,
    );
    map.onclick = (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      const d = b.dataset;
      if(b.id==="sidebar")sidebar(!solo)
      if (d.node) {
        focus = d.node;
        pair = "";
        mode = "activity";
        update();
      }
      if (d.jump) visit(d.jump);
      if (d.pair) {
        if(solo)sidebar(false)
        pair = d.pair;
        mode = "messages";
        update();
      }
      if (d.mode) {
        pair = "";
        mode = d.mode;
        update();
      }
      if (d.fold) {
        if (folded.has(d.fold)) folded.delete(d.fold);
        else folded.add(d.fold);
        focus = d.fold;
        pair = "";
        mode = "activity";
        redraw();
      }
      if (d.zoom) {
        const rect=stage.getBoundingClientRect()
        magnify(rect.left+rect.width/2,rect.top+rect.height/2,Number(d.zoom)>0?1.32:1/1.32)
      }
      if (b.id === "fit") fit();
      if (b.id === "homeNode") {
        visit(root.id);
        redraw();
      }
      if (b.id === "expand") {
        expanded = !expanded;
        map.classList.toggle("cinema", expanded);sidebar(expanded);
        b.setAttribute("aria-pressed", String(expanded));
        b.innerHTML =
          icon(expanded ? "minus" : "maximize-2") +
          (expanded ? " Salir" : " Ampliar");
        redraw();
      }
      if (b.id === "live") {
        pause();
        frame = null;
        update();
      }
      if (b.id === "play") {
        if (playback) {
          pause();
          return;
        }
        if (frame === null || frame >= times.length - 1) frame = 0;
        b.innerHTML = icon("pause");
        playback = setInterval(() => {
          frame = Math.min(
            times.length - 1,
            frame + Math.max(1, Math.floor(times.length / 200)),
          );
          update();
          if (frame >= times.length - 1) pause();
        }, 230);
      }
      if (d.step) {
        pause();
        frame = Math.max(
          0,
          Math.min(times.length - 1, (frame ?? times.length) + Number(d.step)),
        );
        update();
      }
      if (!solo && (d.pair || d.node) && innerWidth <= 850)
        get("agentDetail").scrollIntoView({ block: "start" });
      if ((d.node || d.fold || d.pair || d.mode) && e.detail === 0) {
        const prop = ["node", "fold", "pair", "mode"].find((k) => d[k]);
        map.querySelector("[data-" + prop + '="' + d[prop] + '"]')?.focus();
      }
    };
    get("scrub").oninput = (e) => {
      pause();
      frame = +e.target.value === times.length ? null : +e.target.value;
      update();
    };
    get("rootThread").onchange = (e) => {
      e.stopPropagation();
      openTree(rows, e.target.value);
      map.outerHTML = graph(rows, esc, compact);
    };
  });
  return `<section id="map" class="${expanded ? "cinema" : ""} ${solo?"solo":""}">
 <div class="controlRoom">
 <label class="picker">${icon("messages-square")}<select id="rootThread" aria-label="Selecciona un chat">${options}</select></label>
 <div id="graphcount"></div><button id="sidebar" aria-pressed="${solo}">${solo?"Ver detalle":"Solo mapa"}</button><button id="expand" aria-pressed="${expanded}">${icon(expanded ? "minus" : "maximize-2")}${expanded ? " Salir" : " Ampliar"}</button>
 </div>
 <div class="net"><div class="board"><div id="stage"><div id="bound"><div id="canvas"></div></div></div>
 <div class="zooms"><button data-zoom="-.2" aria-label="Alejar">${icon("minus")}</button><button id="fit" title="Encajar todo el árbol"><span id="scale"></span></button><button data-zoom=".2" aria-label="Acercar">${icon("plus")}</button><button id="homeNode" title="Volver a tu chat" aria-label="Volver a tu chat">${icon("crosshair")}</button></div>
 <div class="mapKey">${icon("git-branch")} Delegación ↓ · Pulso verde = interacción reciente <span>····</span> Entre agentes · Pulsa las cifras para ver los intercambios</div>
 <div class="replay">
 <button id="play" aria-label="Reproducir o pausar historial" title="Reproducir el historial de este chat">${icon("play")}</button>
 <button data-step="-1" aria-label="Evento anterior">‹</button><input id="scrub" aria-label="Instante" type="range" min="0" max="${times.length}" value="${times.length}"><button data-step="1" aria-label="Evento siguiente">›</button>
 <code id="clock"></code><button id="live"></button></div></div>
 <article id="agentDetail"></article></div>
 <div class="telemetry"><span id="pulse">Lectura automática · cada 4 s</span> · ${active.length} ${active.length === 1 ? "chat" : "chats"} con actividad en los últimos 120 s sin cierre · ▶ reproduce el historial</div></section>`;
}
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && expanded && !document.querySelector("dialog[open]"))
    document.querySelector("#expand")?.click();
});
