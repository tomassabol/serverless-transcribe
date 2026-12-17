import { Construct } from 'constructs';

function setting(scope: Construct, name: string, fallback: number, min: number, max: number) {
  const value = Number(scope.node.tryGetContext(name) ?? fallback);
  if (!Number.isInteger(value) || value < min || value > max) {
    throw new Error(`${name} must be an integer from ${min} to ${max}`);
  }
  return value;
}

export function workerSettings(scope: Construct) {
  const memory = setting(scope, 'memory', 3072, 128, 10240);
  // Preserve the CPU-based estimate for custom sizes unless explicitly overridden.
  const suggested = Math.max(1, Math.min(6, Math.round(memory / 1769)));
  const threads = setting(scope, 'threads', suggested, 1, 6);
  return { memory, threads };
}
