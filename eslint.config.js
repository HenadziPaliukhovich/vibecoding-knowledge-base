import { createRequire } from "node:module";
import process from "node:process";

// npx installs the plugin next to the eslint binary, where a plain import cannot see it.
const html = createRequire(process.argv[1])("eslint-plugin-html");

export default [
  { ignores: ["vendor/"] },
  {
    files: ["**/*.html"],
    plugins: { html },
    languageOptions: {
      ecmaVersion: 2022,
      sourceType: "script",
      globals: {
        window: "readonly",
        document: "readonly",
        localStorage: "readonly",
        navigator: "readonly",
        console: "readonly",
        setTimeout: "readonly",
        IntersectionObserver: "readonly",
        Blob: "readonly",
        URL: "readonly",
      },
    },
    rules: {
      "no-undef": "error",
      "no-unused-vars": "warn",
      "no-redeclare": "error",
      "no-var": "error",
      eqeqeq: "error",
    },
  },
  {
    files: ["**/*.js"],
    languageOptions: { ecmaVersion: 2022, sourceType: "module" },
    rules: {
      "no-undef": "error",
      "no-unused-vars": "warn",
      "no-redeclare": "error",
      "no-var": "error",
      eqeqeq: "error",
    },
  },
];
