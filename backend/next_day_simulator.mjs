// Drive the same simulator used in Inventory and Live comparison.
import { createHash } from "node:crypto";
import { createInterface } from "node:readline";

import { makeWorld, simulate } from "../frontend/src/simulation.js";
import { defaults, orderDecision } from "../frontend/src/settings.js";
const input = createInterface({input: process.stdin})[Symbol.asyncIterator]();
async function receive() {
  const line = await input.next();
  if (line.done) throw Error("Evaluation runner closed the input");
  return JSON.parse(line.value);
}
const send = message => process.stdout.write(JSON.stringify(message) + "\n");
const { config, seed, arms = ["deterministic", "oracle"] } = await receive();
const world = makeWorld(config, seed);
const worldId = createHash("sha256").update(JSON.stringify(world)).digest("hex");
send({world, worldId});
const plan = await receive();
const orders = new Map(plan.map(row => [row.date + "/" + row.sku, row.orderQty]));
for (const arm of arms) {
  const trace = await simulate(config, world, {create: () => ({
    async decide(obs) {
      if (arm === "oracle") return orders.get(obs.date + "/" + obs.sku);
      if (obs.inTransit !== 0) throw Error("Outstanding inbound after next-day receipts");
      const today = obs.history.at(-1);
      if (arm === "control" || arm === "context") {
        send({arm, sku: obs.sku, date: obs.date, opening: today.available, sold: today.sold,
              paused: today.paused, authorized: defaults.maxUnits});
        let reply = await receive();
        while (typeof reply === "object") {
          send(orderDecision(reply.submit, defaults, obs.orderLimits).quantity);
          reply = await receive();
        }
        return reply;
      }
      send({sku: obs.sku, date: obs.date, opening: today.available, paused: today.paused,
            previous: obs.history.at(-2)});
      return await receive();
    }
  })});
  send({arm, trace});
}
process.stdin.destroy();
