import { types, origin } from "./graph.js";

const groups = [
  [
    "Subagente",
    "Subagentes",
    "bot",
    "Roles definidos en tu perfil. Las coincidencias se calculan sobre el perfil actual. La versión histórica del archivo puede haber cambiado.",
  ],
  [
    "Skill",
    "Skills",
    "sparkles",
    "Manifiestos personales y de sistema. Se cuentan hilos con lectura o ejecución detectada. Consulta Capacidades para distinguir cada señal.",
  ],
  [
    "Método",
    "Metodologías",
    "route",
    "Secciones de harness/methodologies.md. Su presencia no acredita que se aplicaran.",
  ],
  [
    "Guía",
    "Guías y reglas",
    "shield",
    "Instrucciones, reglas de ejecución y documentos de referencia del perfil.",
  ],
  [
    "Evaluador",
    "Evaluadores",
    "circle-check",
    "Scripts de harness/evals. La revisión del resultado se registra desde Sesiones.",
  ],
  [
    "MCP",
    "Servidores MCP",
    "network",
    "Servidores habilitados en la configuración local. No se realizan conexiones para probarlos. Las referencias en código pueden no haberse ejecutado.",
  ],
  [
    "Tools",
    "Herramientas",
    "square-terminal",
    "Herramientas con llamada directa en la selección. Los comandos dentro de bloques y las referencias indirectas se desglosan en Capacidades.",
  ],
  [
    "Hook",
    "Hooks",
    "zap",
    "Eventos configurados. La ejecución requiere evidencia en la traza.",
  ],
  [
    "Terminal",
    "Terminal",
    "terminal",
    "Selección de ejecutables detectados en el PATH del servidor de Windows, sin ejecutarlos.",
  ],
  [
    "Extensión",
    "Plugins",
    "box",
    "Plugins habilitados en config.toml. Las skills encontradas en caché se muestran por separado.",
  ],
];
let active = "Models";
export function architecture(inventory, rows, esc, icon) {
  const list = (key) =>
    inventory
      .filter((k) => k.startsWith(key + "/"))
      .map((k) => k.split("/")[1]);
  const children = rows.filter((r) => r.role === "subagente");
  const names = new Map(groups.map(([key]) => [key, list(key)]));
  names
    .get("Subagente")
    .push(...list("Agente-Claude").map((n) => "Claude · " + n));
  names.set(
    "Tools",
    [
      ...new Set(
        rows.flatMap((r) =>
          Object.keys(r.tools).filter(
            (n) => r.tools[n].calls && !n.startsWith("hook."),
          ),
        ),
      ),
    ].sort(),
  );
  const volume = new Map();
  for (const r of rows)
    for (const [m, v] of Object.entries(r.models))
      volume.set(m, (volume.get(m) || 0) + v[4]);
  const engines = [...volume.keys()].sort(
    (a, b) => volume.get(b) - volume.get(a),
  );
  const primary = engines[0] || "Sin datos";
  const layer = (indices) =>
    indices
      .map((i) => {
        const [key, title, symbol] = groups[i];
        return `<button data-group="${key}" aria-pressed="${active === key}">${icon(symbol)} ${title}<b>${names.get(key).length}</b></button>`;
      })
      .join("");
  const design = `<div class="layers">
 <div class="orbit outer"><span>01 · Instrucciones y método</span><div>${layer([3, 2, 4])}</div>
 <div class="orbit middle"><span>02 · Capacidades y conexiones</span><div>${layer([1, 5, 9])}</div>
 <div class="orbit inner"><span>03 · Ejecución</span><div>${layer([0, 6])}</div>
 <button class="processor" data-group="Models" aria-pressed="${active === "Models"}">${icon("cpu")}<span>Modelo con más tokens</span><strong>${esc(primary)}</strong><small>${engines.length} modelos en la selección</small></button>
 <div>${layer([7, 8])}</div></div></div></div></div>`;
  function entry(name, caption, samples = [], hint = "") {
    return (
      '<div class="component"><div><b>' +
      esc(name) +
      "</b><small>" +
      esc(caption) +
      "</small></div>" +
      (samples.length
        ? '<a class="treeOpen" href="#5" data-tree="' +
          samples[0].id +
          '" title="Abrir el último hilo de este rol">' +
          samples.length +
          " " +
          icon("network") +
          "</a>"
        : hint
          ? "<code>" + esc(hint) + "</code>"
          : "") +
      "</div>"
    );
  }
  function component(name) {
    if (active === "Subagente") {
      const claude = name.startsWith("Claude · ");
      const raw = claude ? name.slice(9) : name;
      const matches = children.filter(
        (r) =>
          r.origin === "profile" &&
          r.agent === (claude ? "Claude Code" : "Codex") &&
          (r.agentRole || r.requested) === raw,
      );
      return entry(name, types[raw] || "Rol del perfil", matches, "0");
    }
    if (active === "Skill") {
      const refs = rows.filter((r) =>
        r.skills[name]?.some((x) => x === "load" || x === "used"),
      );
      return entry(name, "Lectura o uso", refs, "0");
    }
    if (["MCP", "Tools", "Hook"].includes(active)) {
      const matches = rows.flatMap((r) =>
        Object.entries(r.tools).filter(([n]) =>
          active === "MCP"
            ? n.startsWith("mcp__" + name + "__")
            : n === (active === "Hook" ? "hook." : "") + name,
        ),
      );
      const total = (k) => matches.reduce((v, [, t]) => v + (t[k] || 0), 0);
      return entry(
        name,
        (total("calls")+total("observed")) + " con evidencia · " + Math.max(0,total("inferred")-total("observed")) + " sin confirmar",
      );
    }
    return entry(active === "Método" ? name.replaceAll("_", " ") : name, "");
  }
  function inspector() {
    if (active === "Models") {
      return (
        "<h2>" +
        icon("cpu") +
        ' Modelos observados</h2><p>El centro refleja el consumo de la selección. Los niveles agrupan lo que puede usar cada agente. Cada chat puede usar varios modelos.</p><div class="componentList">' +
        (engines
          .map((m) =>
            entry(
              m,
              volume.get(m).toLocaleString("es-ES") + " tokens",
              rows.filter((r) => Object.hasOwn(r.models, m)),
            ),
          )
          .join("") || "<p>Sin modelos observados.</p>") +
        "<h3>Cómo leer el diagrama</h3><p>Las guías orientan el trabajo. Las skills y los MCP aportan capacidades. Los agentes usan herramientas y el modelo genera las respuestas.</p><p>Pulsa una categoría para ver su inventario. El número junto a cada modelo abre su chat más reciente.</p></div>"
      );
    }
    const [, title, symbol, explainer] = groups.find((g) => g[0] === active);
    let listHTML =
      names.get(active).map(component).join("") ||
      "<p>Sin elementos detectados.</p>";
    if (active === "Subagente") {
      listHTML =
        "<h3>Tu perfil · hilos por rol</h3>" +
        listHTML +
        "<h3>Otros lanzamientos</h3>";
      for (const kind of ["default", "other", "unknown", "conflict"]) {
        const sample = children.filter((r) => r.origin === kind);
        if (sample.length)
          listHTML += entry(
            origin(sample[0]),
            kind === "default" ? "Sin rol personalizado" : "Revisar en el mapa",
            sample,
          );
      }
    }
    if (active === "Extensión")
      listHTML +=
        "<h3>Skills de plugins en caché</h3>" +
        list("Plugin")
          .map((n) => entry(n, "En caché"))
          .join("");
    return (
      "<h2>" +
      icon(symbol) +
      " " +
      title +
      "</h2><p>" +
      explainer +
      '</p><label class="find">' +
      icon("search") +
      '<input type="search" aria-label="Buscar en la categoría" placeholder="Buscar en ' +
      title.toLowerCase() +
      '"></label><div class="componentList">' +
      listHTML +
      '<p class="noMatches" hidden>Sin coincidencias.</p></div>'
    );
  }
  requestAnimationFrame(() => {
    const board = document.getElementById("architecture");
    if (!board) return;
    const side = board.querySelector("article");
    board.onclick = (e) => {
      const btn = e.target.closest("[data-group]");
      if (!btn) return;
      active = btn.dataset.group;
      board
        .querySelectorAll("[data-group]")
        .forEach((b) => b.setAttribute("aria-pressed", b === btn));
      board
        .querySelectorAll(".wire")
        .forEach((w) => w.classList.toggle("on", w.dataset.key === active));
      side.innerHTML = inspector();
      if (window.innerWidth <= 1050) side.scrollIntoView({ block: "start" });
    };
    board.oninput = (e) => {
      const q = e.target.value.trim().toLowerCase();
      let count = 0;
      side.querySelectorAll(".component").forEach((c) => {
        c.hidden = !c.textContent.toLowerCase().includes(q);
        if (!c.hidden) count++;
      });
      side.querySelectorAll("h3").forEach((h) => (h.hidden = !!q));
      side.querySelector(".noMatches").hidden = !q || !!count;
    };
  });
  const profile = children.filter((r) => r.origin === "profile").length;
  const defaults = children.filter((r) => r.origin === "default").length;
  return (
    '<section id="architecture"><div class="topology">' +
    design +
    '<div class="breakdown"><span><b>' +
    profile +
    "</b> de tu perfil</span><span><b>" +
    defaults +
    "</b> por defecto</span><span><b>" +
    (children.length - profile - defaults) +
    "</b> otros o sin identificar</span></div></div><article>" +
    inspector() +
    "</article></section><p>El mapa agrupa las capacidades actuales. Los filtros acotan los hilos y las llamadas observadas. Pulsa una categoría para explorarla y el número de hilos para abrir el ejemplo más reciente.</p>"
  );
}
