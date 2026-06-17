# AGENTS.md

## Cursor Cloud specific instructions

This repository (`Zhanglinfu2022/zhlf`) is **not a runnable application or project**. It is a
personal scratchpad / file backup. Both the `main` and `master` branches contain the same flat
set of files.

What is here:

- `index.vue` — a single Vue 2 (Element UI) "Form Generator" component fragment. It imports from
  `@/components/FormGenerator/*` paths that do **not** exist in this repo, so it **cannot run,
  build, or be linted standalone**.
- `2021092001.sql`, `2021092101.sql` — standalone MySQL query snippets (no schema/migrations).
- `activiti学习记要.txt`, `KeyMap.txt`, `装修效果图参考.txt`, `2021年度总结报告.docx` — personal notes/docs.
- `error-log.txt` — a Spring Boot/Flowable startup log copied from a different project
  (`hnrcsc-hro-java`); that project's source is not in this repo.
- `微信截图_*.png`, `mytemp.zip` (contains only screenshots), `新建 RTF 文件.rtf`, `desktop.ini`.

What is **not** here (so do not look for or expect them):

- No `package.json` / `pom.xml` / `build.gradle` / `requirements.txt` or any dependency manifest.
- No lockfile, no `Dockerfile`/`docker-compose`, no `.devcontainer`, no `.cursor/environment.json`.
- No README, setup scripts, CI workflows, tests, or application entry point.

Consequences for environment setup and testing:

- There are **no dependencies to install** and **no services to run**. There is nothing to
  `build`, `lint`, `test`, or `run` for this repository as-is.
- Do not attempt to scaffold a project around `index.vue` (e.g. a Vue CLI app) as a "setup" step —
  the required `FormGenerator` source files are missing, so it would never run as-is, and that would
  be fabricating a project rather than setting up the existing one.
- If a runnable product is expected, the actual project (the parent Vue app for the Form Generator,
  or the `hnrcsc-hro-java` Java/Flowable platform referenced in `error-log.txt`) lives in a
  different repository that must be checked out separately.
