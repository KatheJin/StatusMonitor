// Win32_Process retains a creator PID after exit. A later process can reuse
// that PID. Only join an edge when the child could belong to this parent.
// https://learn.microsoft.com/windows/win32/cimwin32prov/win32-process
export function processTree(pid, rows) {
  const root = rows.find(row => row.ProcessId === pid);
  if (!root) throw Error("Window process missing from inventory");
  const children = new Map();
  for (const row of rows) {
    const key = row.ParentProcessId;
    if (!children.has(key)) children.set(key, []);
    children.get(key).push(row);
  }
  function born(row) {
    if (typeof row.Born !== "string" || !/^[1-9][0-9]*$/.test(row.Born)) {
      throw Error("Missing creation time for a candidate process");
    }
    return BigInt(row.Born);
  }
  const tree = [root];
  const seen = new Set([pid]);
  for (const parent of tree) {
    const start = born(parent);
    for (const child of children.get(parent.ProcessId) ?? []) {
      if (seen.has(child.ProcessId) || born(child) < start) continue;
      seen.add(child.ProcessId);
      tree.push(child);
    }
  }
  return tree;
}
