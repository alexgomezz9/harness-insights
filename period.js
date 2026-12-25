import { dateKey } from "./vendor/date-key.mjs";

export function periodBounds(preset, now = new Date()) {
  if (preset === "all") return ["", ""];
  const start = new Date(now);
  if (preset === "yesterday") {
    start.setDate(start.getDate() - 1);
    return [dateKey(start), dateKey(start)];
  }
  if (preset === "week") start.setDate(start.getDate() - (start.getDay() + 6) % 7);
  return [dateKey(start), dateKey(now)];
}

export function activityDays(row) {
  return Object.entries(row.daily || { [row.day]: row });
}

export function isSingleMessageSession(row) {
  return (row.threadHumanMessages ?? row.counts.human) === 1;
}

function addCounters(target, source) {
  for (const [name, value] of Object.entries(source))
    target[name] = (target[name] || 0) + value;
}

export function sessionInPeriod(row, from, to, model) {
  if (!from && !to && !model) return row;
  const fallbackUsage = model && !row.totals[4] && Object.hasOwn(row.models, model)
    ? row.models[model]
    : null;
  const selected = activityDays(row).filter(
    ([day, activity]) =>
      (!from || day >= from) && (!to || day <= to) &&
      (!model || Object.hasOwn(activity.models, model) ||
        (fallbackUsage && !Object.keys(activity.models).length)),
  );
  if (!selected.length) return null;

  const daily = Object.create(null),
    models = Object.create(null),
    tools = Object.create(null),
    skills = Object.create(null),
    counts = Object.assign(Object.create(null), { human: 0, compact: 0 });
  const totals = [0, 0, 0, 0, 0, 0];
  let cost = 0, priced = true, steps = 0, followups = 0;
  for (const [day, activity] of selected) {
    const modelUsage = Object.hasOwn(activity.models, model) ? activity.models[model] : fallbackUsage;
    const scoped = model
      ? {
          ...activity,
          models: { [model]: modelUsage },
          totals: modelUsage,
          cost: Object.keys(activity.models).length === 1 ? activity.cost : null,
        }
      : activity;
    daily[day] = scoped;
    if (scoped.totals[4]) {
      priced &&= Number.isFinite(scoped.cost);
      cost += scoped.cost ?? 0;
    }
    steps += scoped.steps;
    followups += scoped.followups ?? Math.max(0, scoped.counts.human - 1);
    scoped.totals.forEach((value, i) => { totals[i] += value; });
    for (const [name, amounts] of Object.entries(scoped.models)) {
      const usage = models[name] ??= [0, 0, 0, 0, 0, 0];
      amounts.forEach((value, i) => { usage[i] += value; });
    }
    addCounters(counts, scoped.counts);
    for (const [name, values] of Object.entries(scoped.tools))
      addCounters(tools[name] ??= Object.create(null), values);
    for (const [name, stages] of Object.entries(scoped.skills))
      skills[name] = [...new Set([...(skills[name] ?? []), ...stages])];
  }
  if (!Object.keys(models).length && !row.totals[4]) models[row.lastModel] = totals;
  return {
    ...row, daily, models, tools, skills, totals, counts, steps, followups,
    threadHumanMessages: row.threadHumanMessages ?? row.counts.human,
    cost: priced && totals[4] ? cost : null,
    mixed: Object.keys(row.models).length > 1,
  };
}
