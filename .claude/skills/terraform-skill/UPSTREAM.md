# Upstream

Vendored, unmodified, from [antonbabenko/terraform-skill](https://github.com/antonbabenko/terraform-skill).

| | |
|---|---|
| Version | 1.18.2 |
| Commit | `f5a195992d84c8fb075b0176d666967cd07d2081` |
| Path | `skills/terraform-skill/` |
| Licence | Apache-2.0 (see `LICENSE` in this folder) |

Not vendored: the plugin's `mcp.json` (it runs `hashicorp/terraform-mcp-server:latest`).
Set the MCP server up yourself with a pinned tag; see
`infra-as-code/terraform/AI-ASSISTED-TERRAFORM.md`.

DIGIT-specific rules live in `infra-as-code/terraform/CLAUDE.md`, not here.
Keep this folder identical to upstream so updates are a clean copy.

## Updating

```bash
SHA=<new commit>   # review the upstream diff and CHANGELOG first
tmp=$(mktemp -d)
gh api repos/antonbabenko/terraform-skill/tarball/$SHA | tar -xz -C "$tmp"
rm -rf .claude/skills/terraform-skill/SKILL.md .claude/skills/terraform-skill/references
cp -R "$tmp"/*/skills/terraform-skill/. .claude/skills/terraform-skill/
cp "$tmp"/*/LICENSE .claude/skills/terraform-skill/LICENSE
# then update Version / Commit above and open a PR on its own
```
