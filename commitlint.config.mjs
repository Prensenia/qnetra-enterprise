// Conventional Commits, enforced by .githooks/commit-msg without needing Node at
// commit time. This file is the reference for the allowed types and scopes.
export default {
  extends: ['@commitlint/config-conventional'],
  rules: {
    'type-enum': [2, 'always', ['feat', 'fix', 'docs', 'test', 'chore', 'refactor', 'perf', 'build', 'ci', 'revert']],
    'scope-enum': [2, 'always', ['backend', 'frontend', 'evidence', 'deploy', 'docs', 'deps', 'ci']],
    'subject-case': [2, 'never', ['sentence-case', 'start-case', 'pascal-case', 'upper-case']],
    'header-max-length': [2, 'always', 100],
    'body-max-line-length': [0, 'always'],
  },
}
