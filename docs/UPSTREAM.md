# Inspect and stage upstream changes

ADDAX tracks the original project at
`https://github.com/ethanplusai/codex-on-crack` as remote `upstream`, branch `main`.
The helper never merges, resets, changes configuration, checks out a branch or
pushes. Run it from the repository root with Node.js 24.15 or newer:

```sh
node scripts/upstream.mjs check
node scripts/upstream.mjs check --repo /path/to/ADDAX
```

These commands inspect local objects only. They do not tell you whether GitHub
has newer commits. JSON includes HEAD and upstream source commits, merge base,
ahead/behind counts, checked-out branch, dirty status and `relationship`:
`current`, `ahead`, `behind`, `diverged`, `unrelated` or `missing`. Missing local
history requires an explicit fetch, not an automatic network fallback. Shallow
and partial histories are rejected rather than reporting misleading counts.
Dirty work is reported and preserved; an inspection result is not acceptance.

To request network access and update only `refs/remotes/upstream/main`:

```sh
node scripts/upstream.mjs check --fetch
```

The single registered URL must match the official HTTPS source (an optional
`.git` suffix is accepted), and local URL rewrites must resolve to that source.
The fetch uses a literal official URL and explicit refspec, without force,
tag updates, `FETCH_HEAD`, submodule recursion or automatic maintenance. It may
add Git objects and update that tracking ref. It preserves the checked-out
branch, worktree, index and configuration. A failed/interrupted fetch requires
fresh inspection; it is never an instruction to reset custom work. Git commands
use argv with bounded execution, disable hooks/monitors and interactive
credential helpers, and ignore inherited Git redirection and global/system Git
configuration. Repositories with clean/process filter configurations are refused
before worktree-content inspection because Git status can execute those filters.
Private repository authentication is not supported by this public
upstream helper. Concurrent external Git changes require a new check.

## Isolated intake and review

1. Inspect first. If HEAD equals upstream, there is nothing to integrate. For
   ahead/diverged results, identify the custom commits before proposing changes.
   Record the exact source, base and local commit IDs; do not rely on a truncated
   hosting-service file list as the complete source tree.
2. Preserve uncommitted work. The existing worktree helper deliberately refuses
   a dirty baseline. Arrange a reviewed checkpoint or defer intake; never discard
   user changes to satisfy that guard.
3. Create a dedicated intake worktree at the reviewed clean HEAD:

   ```sh
   node plugins/codex-on-crack/skills/crack/scripts/worktree.mjs add --repo "$PWD" --task upstream-intake --base HEAD
   ```

4. In the returned worktree, review `git diff HEAD...upstream/main` and the complete
   source history. A maintainer may deliberately stage a three-way merge there
   using `git merge --no-commit --no-ff upstream/main`. Resolve conflicts in that
   isolated worktree, retaining custom permissions, routing and evidence guards.
   The upstream helper never performs this step. Do not execute unfamiliar
   upstream scripts before reviewing dependencies, licenses and security impact.
5. Review the resulting patch and run focused regressions plus the applicable
   baseline/packaging checks. Record source IDs, patch hash and real outcomes.
   Missing dependencies or SDK-caused skips are not full release qualification.
   New research/innovation proposals use the same staged review path with source,
   license, hypothesis and evaluator provenance; discovery is not adoption.
6. Preview integration with the existing `worktree.mjs integrate --task
   upstream-intake --repo <root> --allowed <reviewed-path>` options (repeat
   `--allowed` for each scope). It rejects changes outside scope. Only after lead
   acceptance use its explicit `--apply`; it applies a patch without committing.
   Preserve conflicted/failed evidence. Removal must pass the helper's existing
   cleanup guards; never force away unintegrated or ignored data.

The check describes commit ancestry, not release readiness, engine compatibility
or permission to publish. Release and installation remain separately reviewed.
