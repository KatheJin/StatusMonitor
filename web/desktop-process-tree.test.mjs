import assert from "node:assert/strict";
import test from "node:test";
import { processTree } from "./desktop-process-tree.mjs";

const time = 639326256000000000n;
const row = (pid, parent, offset) => ({
  ProcessId: pid, ParentProcessId: parent, Born: String(time + BigInt(offset)),
});
const ids = rows => processTree(42, rows).map(r => r.ProcessId);

test("a reused creator PID cannot bring a pre-existing branch into the app tree", () => {
  // Neither process names nor the order returned by CIM establish ancestry.
  const rows = [row(5, 4, 10), row(4, 42, -1), row(42, 3, 0), row(6, 42, 1)];
  assert.equal(Number(rows[1].Born), Number(rows[2].Born));
  assert.deepEqual(ids(rows), [42, 6]);
});

test("check each parent and keep equal-time children and their descendants", () => {
  const rows = [row(8, 7, 4), row(7, 6, 3), row(6, 42, 3), row(42, 3, 0),
    row(9, 6, 2), row(10, 9, 8)];
  assert.deepEqual(ids(rows), [42, 6, 7, 8]);
});

test("missing root or creation time fails the inventory", () => {
  assert.throws(() => ids([]), /missing/);
  assert.throws(() => ids([row(42, 3, 0), { ProcessId: 7, ParentProcessId: 42 }]), /creation time/);
});
