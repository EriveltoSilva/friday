const spfxProfile = require('@microsoft/eslint-config-spfx/lib/flat-profiles/react');

module.exports = [
  ...spfxProfile,
  {
    files: ['**/*.ts', '**/*.tsx'],
    languageOptions: {
      parserOptions: {
        tsconfigRootDir: __dirname,
        project: './tsconfig.json'
      }
    },
    rules: {
      // the screens and services say "absent" with null, as the web app and its types do
      '@rushstack/no-new-null': 'off',
      // `void promise` marks a promise left to run on its own on purpose (onClick={() => void save()})
      'no-void': 'off',
      // a run's state belongs to that run alone: the rule's warnings here are false positives
      'require-atomic-updates': 'off'
    }
  },
  {
    // React components: their JSX is their return type
    files: ['**/*.tsx'],
    rules: { '@typescript-eslint/explicit-function-return-type': 'off' }
  },
  {
    // the shadcn components, copied from the web app as they are
    files: ['src/app/components/ui/**'],
    rules: { '@typescript-eslint/explicit-module-boundary-types': 'off' }
  }
];
