import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";

const eslintConfig = defineConfig([
  ...nextVitals,
  globalIgnores([
    // Default ignores of eslint-config-next.
    ".next/**",
    "out/**",
    "build/**",
    "next-env.d.ts",
    // Python / local tooling directories (contain vendored JS).
    "backend/**",
    ".venv/**",
    "node_modules/**",
  ]),
]);

export default eslintConfig;
