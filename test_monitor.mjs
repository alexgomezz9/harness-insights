import assert from "node:assert/strict";
import test from "node:test";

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
const { exchanges } = await import("./graph.js");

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
