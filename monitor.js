import { origin, role } from "./graph.js";

export const label = (r) =>
  r.role === "principal"
    ? r.title || r.project + " · " + r.id.slice(0, 6)
    : (r.task || r.nickname || role(r) + " " + r.id.slice(0, 6)).replaceAll(
        "_",
        " ",
      );
export const model = (r, t = Infinity) => {
  const current = r.modelHistory?.findLast((e) => e[0] <= t)?.[1];
  if (current) return current;
  if (t < r.start || r.modelHistory?.length) return "Modelo sin registrar";
  const available = Object.keys(r.models).filter((k) => k !== "desconocido");
  return available.length === 1 ? available[0] : "Modelo sin registrar";
};
export function state(r, t = Date.now() / 1000) {
  if (r.start > t) return "Pendiente";
  const ev = r.timeline.findLast((e) => e[0] <= t);
  if (ev?.[1] === "Turno finalizado") return "Turno cerrado";
  if (ev?.[1] === "Interrumpido") return "Interrumpido";
  const last = r.end <= t ? r.end : (ev?.[0] ?? r.start);
  return t - last < 120 ? "Reciente" : "Sin señal reciente";
}
export const recent = (r, t) => state(r, t) === "Reciente";
export function networks(rows) {
  const pool = new Map(rows.map((n) => [n.id, n])),
    trees = new Map();
  for (const n of rows) {
    let root = n;
    const seen = new Set();
    while (pool.has(root.parent) && !seen.has(root.id)) {
      seen.add(root.id);
      root = pool.get(root.parent);
    }
    if (!trees.has(root.id)) trees.set(root.id, [root]);
    if (root !== n) trees.get(root.id).push(n);
  }
  const latest = (nodes) => Math.max(...nodes.map((n) => n.end));
  return [...trees.values()].sort(
    (a, b) =>
      Number(b.some((n) => recent(n))) - Number(a.some((n) => recent(n))) ||
      latest(b) - latest(a),
  );
}
export function includeContext(all, filtered) {
  const included = new Set(filtered.map((r) => r.id));
  return networks(all)
    .filter((group) => group.some((r) => included.has(r.id)))
    .flatMap((group) =>
      group.map((r) => (included.has(r.id) ? r : { ...r, context: true })),
    );
}
const open = new Set();
let q = "",
  live = false;
export function chats(rows, esc, icon, link, local, compact, result) {
  const groups = networks(rows);
  const listed = groups
    .map((nodes) => {
      const root = nodes[0],
        active = nodes.filter((n) => recent(n)).length;
      const words = nodes
        .map((n) =>
          [
            label(n),
            n.project,
            n.agent,
            n.nickname,
            n.agentRole,
            n.id,
            role(n),
            ...Object.keys(n.models),
          ].join(" "),
        )
        .join(" ")
        .toLowerCase();
      const lines = [];
      const seen = new Set();
      function row(r, level) {
        if (seen.has(r.id)) return;
        seen.add(r.id);
        const title = esc(label(r));
        const sub = r.role !== "principal";
        const issues = Object.values(r.tools).reduce(
          (a, t) => a + (t.errors || 0),
          0,
        );
        const text = !level && active ? active + " con actividad" : state(r);
        lines.push(`<tr class="${level ? "child" : "mainRow"}"><td><div class="sessionTitle" style="--level:${Math.min(level, 5)}">
      ${!level && nodes.length > 1 ? `<button class="disclose" aria-label="Desplegar tareas de ${title}" aria-expanded="${open.has(root.id)}">${icon("chevron-right")}</button>` : icon(level ? "git-branch" : "messages-square")}
      <span><a data-tree="${r.id}" href="#5">${title}</a>
      <small>${r.context ? "Fuera del filtro · " : ""}${esc(r.project)} · ${sub ? esc(role(r)) + " · " + origin(r) : "Tu chat · " + esc(r.agent)}${!level && nodes.length > 1 ? " · " + (nodes.length - 1) + (nodes.length === 2 ? " tarea delegada" : " tareas delegadas") : ""}</small></span></div></td>
      <td><span class="liveState ${recent(r) || (!level && active) ? "fresh" : ""}">${text}</span><small>${local(r.end)}</small></td>
      <td>${esc(model(r))}<small>${local(r.start)}</small></td><td>${compact(r.totals[4])}</td><td>${sub ? "—" : r.counts.human}</td><td>${issues}</td>
      <td>${link(r, result(r))}<small>${r.id.slice(0, 6)}</small></td></tr>`);
        for (const c of nodes.filter((n) => n.parent === r.id))
          row(c, level + 1);
      }
      row(root, 0);
      return `<tbody data-groupid="${root.id}" data-recent="${active}" data-words="${esc(words)}">${lines.join("")}</tbody>`;
    })
    .join("");
  requestAnimationFrame(() => {
    const view = document.querySelector("#chats");
    if (!view) return;
    const input = view.querySelector("input"),
      filter = view.querySelector("#liveChats");
    function apply() {
      let total = 0;
      for (const body of view.querySelectorAll("tbody")) {
        body.hidden =
          (live && !Number(body.dataset.recent)) ||
          !body.dataset.words.includes(q.trim().toLowerCase());
        if (!body.hidden) total++;
        const expanded = open.has(body.dataset.groupid) || !!q;
        body.classList.toggle("expanded", expanded);
        body
          .querySelector(".disclose")
          ?.setAttribute("aria-expanded", String(expanded));
      }
      view.querySelector("output").textContent =
        total + " de " + groups.length + " grupos";
      view.querySelector(".noResults").hidden = !!total;
      filter.setAttribute("aria-pressed", String(live));
    }
    input.oninput = () => {
      q = input.value;
      apply();
    };
    filter.onclick = () => {
      live = !live;
      apply();
    };
    view.onclick = (e) => {
      const btn = e.target.closest(".disclose");
      if (!btn) return;
      const id = btn.closest("tbody").dataset.groupid;
      if (q) {
        input.value = q = "";
        open.delete(id);
      } else if (open.has(id)) open.delete(id);
      else open.add(id);
      apply();
    };
    apply();
  });
  return `<article id="chats"><div class="chatBar"><label class="find">${icon("search")}<input type="search" aria-label="Buscar chat o tarea" placeholder="Buscar por chat, tarea, proyecto o modelo" value="${esc(q)}"></label><button id="liveChats">${icon("radio")} Con actividad</button><output></output></div>
 <p>Abre el nombre para ver el mapa. Despliega la flecha para ver qué tareas encargó el chat a otros agentes. Las cifras corresponden a cada fila.</p>
 <div class="scroll"><table><thead><tr><th>Chat y tareas</th><th>Estado · última señal</th><th>Modelo · inicio</th><th>Tokens</th><th>Mensajes tuyos</th><th>Fallos</th><th>Detalle y evaluación</th></tr></thead>${listed}</table></div><p class="noResults" hidden>Sin coincidencias. Revisa la búsqueda o el filtro de actividad.</p></article>`;
}
