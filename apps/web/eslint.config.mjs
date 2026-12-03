import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";

const config = [
  ...nextVitals,
  ...nextTs,
  {
    // Login and logout reload the page on purpose, to drop every cached query.
    rules: { "@next/next/no-location-assign-relative-destination": "off" },
  },
  { ignores: [".next/**", "next-env.d.ts"] },
];

export default config;
