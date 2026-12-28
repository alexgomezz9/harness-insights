import assert from "node:assert/strict";
import test from "node:test";
import { isSingleMessageSession, periodBounds, sessionInPeriod } from "./period.js";

globalThis.document = { addEventListener() {} };
const { networks, includeContext, state, model } = await import("./monitor.js");
test("El nodo usa el modelo del instante reproducido y nunca el título", () => {
  const r = {
    title: "Chat",
    start: 1,
    modelHistory: [
      [3, "first"],
      [9, "last"],
    ],
  };
  assert.equal(model(r, 1), "Modelo sin registrar");
  assert.equal(model(r, 6), "first");
  assert.equal(model(r), "last");
});
const { exchanges, messageTimeline, publicNotes } = await import("./graph.js");

const root = {
  id: "chat",
  start: 1,
  end: 60,
  timeline: [[1, "Inicio de turno"]],
  messages: [],
};
const sub = {
  ...root,
  id: "first",
  parent: "chat",
  address: "/root/first",
  messages: [
    [16, "send_message", "/root/first/second", "", "returned", 18, "opaque"],
  ],
};
const leaf = {
  ...root,
  id: "second",
  parent: "first",
  address: "/root/first/second",
};
const rows = [leaf, root, sub, { ...root, id: "unrelated" }];

test("Filtrar por un nieto conserva dos niveles y separa los otros chats", () => {
  const family = includeContext(rows, [leaf]);
  assert.deepEqual(
    family.map((n) => [n.id, !!n.context]),
    [
      ["chat", true],
      ["second", false],
      ["first", true],
    ],
  );
  assert.equal(networks(family).length, 1);
  assert.equal(leaf.parent, sub.id);
  assert.equal(sub.parent, root.id);
});
test("La reproducción respeta el instante de solicitud y de respuesta", () => {
  assert.equal(exchanges(rows, 15).length, 0);
  const [m] = exchanges(rows, 17);
  assert.equal(m.from.id, "first");
  assert.equal(m.to.id, "second");
  assert.equal(m.outcome, "pending");
  assert.equal(exchanges(rows, 18)[0].outcome, "returned");
});
test("Sin resolución única no se inventa el destinatario", () => {
  const duplicate = { ...leaf, id: "another" };
  assert.equal(exchanges([...rows, duplicate], 18)[0].to, null);
});
test("Las notas visibles mantienen autor y destinatario sin imitar intercambios", () => {
  const publisher = { ...root, publicNotes: [[2, "Encargo", "review", "note"]] };
  const child = { ...sub, task: "review", start: 5 };
  assert.deepEqual(publicNotes([publisher, child], 1), []);
  assert.equal(publicNotes([publisher, child], 4)[0].target, null);
  const [note] = publicNotes([publisher, child], 5);
  assert.equal(note.source, publisher);
  assert.equal(note.target, child);
  assert.equal(note.key, "chat/first");
  assert.equal(note.call, "note");
  assert.equal(exchanges([publisher, child], 5).length, 0);
  assert.equal(publicNotes([publisher, child, { ...child, id: "another" }], 5)[0].target, null);
});

test("Mensajes muestra primero lo más reciente de la relación seleccionada", () => {
  const parent = {
    ...root,
    messages: [
      [3, "spawn_agent", sub.address, sub.id, "returned", 4, "spawn", "opaque"],
      [12, "followup_task", sub.address, sub.id, "returned", 13, "followup", "opaque"],
    ],
    publicNotes: [[2, "Encargo", "review", "note"]],
  };
  const child = {
    ...sub,
    start: 4,
    task: "review",
    messages: [],
    subagentReplies: [[7, "initial-reply"], [16, "followup-reply"]],
  };
  const unrelated = { ...leaf, subagentReplies: [[8, "nested-reply"]] };
  const nodes = [parent, unrelated, child];
  const calls = exchanges(nodes, 20);
  const visible = messageTimeline(nodes, calls, parent, "chat/first", 20);
  assert.deepEqual(visible.map(({ kind, time, call }) => [kind, time, call]), [
    ["reply", 16, "followup-reply"],
    ["exchange", 12, "followup"],
    ["reply", 7, "initial-reply"],
    ["exchange", 3, "spawn"],
    ["note", 2, "note"],
  ]);
  assert.equal(visible[2].source, child);
  assert.deepEqual(messageTimeline(nodes, calls, parent, "", 20), visible);
  assert.deepEqual(messageTimeline(nodes, exchanges(nodes, 11), parent, "", 11), visible.slice(2));
});
test("Un extracto del hook se asocia a la llamada exacta y conserva el estado nativo", () => {
  const original = [16, "send_message", leaf.address, "", "returned", 18, "fixture-call", "opaque"];
  const other = [17, "send_message", leaf.address, "", "returned", 19, "other-call", "opaque"];
  const child = { ...sub, messages: [original, other], hookCalls: ["fixture-call"] };
  const [withoutHook, withHook] = exchanges([root, child, leaf], 19);
  assert.equal(withoutHook.hookExcerpt, false);
  assert.equal(withHook.hookExcerpt, true);
  assert.equal(withHook.textStatus, "opaque");
});
test("El encargo inicial se enlaza aunque el hijo arranque después", () => {
  const [stamp, result] = [3, 5];
  const parent = {
    ...root,
    messages: [[stamp, "spawn_agent", sub.address, "", "returned", result, "call", "readable"]],
  };
  const child = { ...sub, start: 4, messages: [] };
  assert.equal(exchanges([parent, child], stamp)[0].to, null);
  const [assignment] = exchanges([parent, child], result);
  assert.equal(assignment.to, child);
  assert.equal(assignment.textStatus, "readable");
});
test("El cierre explícito prevalece y la actividad reciente caduca", () => {
  const r = {
    ...root,
    timeline: [
      [1, "Inicio de turno"],
      [30, "Turno finalizado"],
    ],
  };
  assert.equal(state(r, 0), "Pendiente");
  assert.equal(state(r, 25), "Reciente");
  assert.equal(state(r, 31), "Turno cerrado");
  assert.equal(state(root, 182), "Sin señal reciente");
});

test("Los períodos usan días locales y la semana empieza el lunes", () => {
  const sunday = new Date(2026, 1, 8, 23, 55);
  assert.deepEqual(periodBounds("today", sunday), ["2026-02-08", "2026-02-08"]);
  assert.deepEqual(periodBounds("yesterday", new Date(2026, 1, 1)), ["2026-01-31", "2026-01-31"]);
  assert.deepEqual(periodBounds("week", sunday), ["2026-02-02", "2026-02-08"]);
  assert.deepEqual(periodBounds("week", new Date(2026, 1, 9)), ["2026-02-09", "2026-02-09"]);
  assert.deepEqual(periodBounds("all", sunday), ["", ""]);
});

test("El período y el modelo limitan los tokens y las señales del hilo", () => {
  const one = [6, 1, 2, 0, 8, 0], two = [6, 3, 4, 0, 10, 0];
  const day = (model, usage, skills, followups) => ({
    models: { [model]: usage }, totals: usage, cost: null, counts: { human: 1 },
    tools: { exec: { calls: 1 } }, steps: 1, skills, followups,
  });
  const row = {
    day: "2026-02-07", models: { one, two }, totals: [12, 4, 6, 0, 18, 0],
    counts: { human: 2 },
    daily: {
      "2026-02-07": day("one", one, { "feature-workflow": ["mention"] }, 0),
      "2026-02-08": day("two", two, { "feature-workflow": ["load"] }, 1),
    },
  };
  const today = sessionInPeriod(row, "2026-02-08", "2026-02-08");
  assert.equal(today.totals[4], 10);
  assert.equal(today.counts.human, 1);
  assert.equal(today.followups, 1);
  assert.equal(isSingleMessageSession(today), false);
  const firstDay = sessionInPeriod(row, "2026-02-07", "2026-02-07");
  assert.equal(firstDay.counts.human, 1);
  assert.equal(firstDay.followups, 0);
  assert.equal(isSingleMessageSession(firstDay), false);
  assert.equal(today.tools.exec.calls, 1);
  assert.deepEqual(today.skills["feature-workflow"], ["load"]);
  assert.equal(sessionInPeriod(row, "2026-02-08", "", "one"), null);
  const week = sessionInPeriod(row, "2026-02-02", "2026-02-08");
  assert.equal(week.totals[4], 18);
  assert.deepEqual(week.skills["feature-workflow"], ["mention", "load"]);
  assert.equal(week.tools.exec.calls, 2);
  assert.equal(sessionInPeriod(row, "", ""), row);
});

test("Un hilo con un solo mensaje conserva su clasificación", () => {
  const zero = [0, 0, 0, 0, 0, 0];
  const activity = {
    models: {}, totals: zero, cost: null, counts: { human: 1 },
    tools: {}, steps: 0, skills: {}, followups: 0,
  };
  const row = {
    ...activity, models: { observed: zero }, lastModel: "observed",
    daily: { "2026-02-08": activity },
  };
  assert.equal(isSingleMessageSession(row), true);
  assert.equal(isSingleMessageSession(sessionInPeriod(row, "2026-02-08", "", "observed")), true);
});

test("El filtro conserva hilos sin consumo para su modelo observado", () => {
  const zero = [0, 0, 0, 0, 0, 0];
  const day = (followups) => ({
    models: {}, totals: zero, cost: null, counts: { human: 1 },
    tools: { exec: { calls: 1 } }, steps: 0, skills: {}, followups,
  });
  const row = {
    models: { observed: zero }, lastModel: "observed", totals: zero,
    counts: { human: 2 },
    daily: { "2026-02-07": day(0), "2026-02-08": day(1) },
  };
  const all = sessionInPeriod(row, "", "", "observed");
  assert.equal(all.counts.human, 2);
  assert.deepEqual(all.models.observed, zero);
  const today = sessionInPeriod(row, "2026-02-08", "2026-02-08", "observed");
  assert.deepEqual(Object.keys(today.daily), ["2026-02-08"]);
  assert.equal(today.tools.exec.calls, 1);
  assert.deepEqual(today.totals, zero);
  assert.equal(sessionInPeriod(row, "", "", "other"), null);
  assert.equal(sessionInPeriod(row, "2026-02-09", "", "observed"), null);

  const recorded = [1, 0, 1, 0, 2, 0];
  const metered = {
    ...row, models: { observed: recorded }, totals: recorded,
    daily: {
      ...row.daily,
      "2026-02-07": { ...day(0), models: { observed: recorded }, totals: recorded },
    },
  };
  assert.equal(sessionInPeriod(metered, "2026-02-08", "", "observed"), null);
});
