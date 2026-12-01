# Rocket Exit Check

> 先检查合法拿到的项目 ZIP，再决定要不要开始迁主机。扫描全程离线：不解压、不安装、不跑项目脚本。

An offline, read-only preflight for Node web projects you already own or are authorized to inspect. Rocket.new web export is the motivating use case; the scanner inspects common Node project files, not a proprietary export schema.

## Quick start

Requires Python 3.10+ and no third-party packages. Use this on a local copy you are authorized to handle:

    python rocket_exit_check.py /path/to/project.zip

Try synthetic fixtures, without a Rocket account:

    python examples/create_demo.py ./demo
    python rocket_exit_check.py ./demo/demo-clean.zip
    python rocket_exit_check.py ./demo/demo-review.zip
    python -m unittest discover -s tests -v

| Exit | Meaning |
| --- | --- |
| 0 | These static checks found no warnings. Deployment is **not** proven. |
| 3 | Review needed: e.g. no recognized Node project, lock conflict, uncovered environment references or incomplete scan. |
| 2 | Input rejected (invalid ZIP, unsafe path, ambiguous JSON or an input budget exceeded). |

## What it checks

- Common npm/pnpm/Yarn/Bun lock files, inconsistent manager declarations, install lifecycle hooks and presence of a conventional build/run script.
- Common environment template filenames and static JavaScript/TypeScript dot-access patterns. Reports missing references and dynamic access separately.
- Presence of possible private configuration files. Does not read those files. Outputs fixed finding codes and counts, not archive paths, environment names/values, or script bodies.
- Bounded reads: 32 MiB compressed archive, 2,500 entries, declared 96 MiB total uncompressed, 512 KiB per scanned text file, 10 MiB source scan. Does not treat skip/unsupported input as a clean pass.

This is an inventory, not a secret scanner, migration runner or dependency audit. Regex matches can include comments and can miss aliases, computed accesses and framework-specific conventions; keys across nested files are pooled, not resolved per service. Non-Node and mobile exports are not supported. Demo ZIPs use self-authored synthetic inputs, not official Rocket exports. This repo has not been tested on a Rocket customer export or on a real DNS cutover.

## A migration is done only after independent verification

1. Use the [official ZIP/GitHub export options](https://docs.rocket.new/build/editor/code) when your account qualifies. Do not circumvent plan restrictions. Never push the raw archive or live environment files to a public repository.
2. Resolve the report. In a fresh trusted build environment, review installation and run/build commands, recreate environment variables and third-party integrations on the destination, and verify critical user flows there.
3. Check DNS/domain, TLS and callbacks on the destination. Document rollback and only retire the old deployment after your own acceptance.

[Rocket's notice as reported by TechCrunch](https://techcrunch.com/2026/11/29/rocket-an-indian-rival-to-lovable-and-replit-is-shutting-down/) gives December 31, 2026 as the platform closure. Check the current official account notice for your project and availability of export. No affiliation with Rocket.

MIT · walker512
