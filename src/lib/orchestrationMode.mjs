export function isEngineOrchestrationEnabled(value) {
  return value === "true";
}

export const ENGINE_ORCHESTRATION_ENABLED = isEngineOrchestrationEnabled(
  process.env.NEXT_PUBLIC_USE_ENGINE_ORCHESTRATION,
);
