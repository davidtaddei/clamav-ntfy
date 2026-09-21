import tseslint from "typescript-eslint"

export default tseslint.config(
  {
    ignores: [".nuxt/**", ".output/**", "node_modules/**", "dist/**", "**/*.vue"],
  },
  ...tseslint.configs.recommended,
  {
    files: ["**/*.{js,mjs,cjs,ts}"],
    rules: {
      "@typescript-eslint/no-unused-vars": [
        "warn",
        {
          argsIgnorePattern: "^_",
          varsIgnorePattern: "^_",
        },
      ],
      "@typescript-eslint/no-explicit-any": "off",
    },
  },
)
