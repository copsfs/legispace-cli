# LegiSpace plugin for CODEXIS AI

A CODEXIS AI marketplace with one plugin, `legispace`: a skill plus `legispace-cli`, a command-line
client for LegiSpace.

```
.claude-plugin/marketplace.json     the marketplace
plugins/legispace/
  .claude-plugin/plugin.json        plugin manifest
  bin/legispace-cli                 the CLI: one Python file, standard library only
  hooks/                            put the CLI on PATH / remove it
  skills/legispace/SKILL.md         tells the AI when and how to use the CLI
tests/                              python -m unittest discover tests
```

## How it works

The CLI calls the LegiSpace MCP endpoint, `https://<host>/t/<tenant>/mcp`, with the user's permanent
token. That endpoint is the only one that accepts permanent tokens, and it applies the user's
LegiSpace permissions. Users supply the full endpoint address, which is used exactly as given, and a token.

A new MCP tool in the backend is available straight away through `legispace-cli call`. Give it its own
command when it is used often.

### Why not mcp2cli

[mcp2cli](https://mcp2cli.dev) was considered. It would need its binary shipped in this repository, has
telemetry on by default, does not document Windows support, and generates its commands from the tool
schemas, so it could not add the checks here: approval before writes, no blind retry after a lost
connection, and the token tied to its address.

### Python instead of a binary

The CODEXIS manual asks for programs to be shipped as precompiled static Linux binaries. `legispace-cli` is
a Python script instead, so it **deviates from the manual** and needs `python3` in the CODEXIS sandbox.
Official ATLAS GROUP plugins do the same (for example `insolvence-cli` in
[codexis-marketplace](https://github.com/atlasgroupcz/codexis-marketplace)), but the manual does not promise
that Python is available. Before offering the plugin to clients, try it in CODEXIS and ask ATLAS GROUP to
confirm Python support. If they do not, port the CLI to a compiled language such as Go, with amd64 and
arm64 builds.

## Settings

| Variable | Meaning |
|---|---|
| `CODEXIS_PLUGIN_LEGISPACE_URL` | full MCP address, `https://<host>/t/<tenant>/mcp` |
| `CODEXIS_PLUGIN_LEGISPACE_TOKEN` | permanent token, `lspt_...` |

Environment variables win over `~/.cdx/apps/legispace/.env`, which `legispace-cli settings set` writes
through `cdxctl appenv`. For local development, set the variables; `cdxctl` exists only in CODEXIS.

## Publishing

CODEXIS installs from a **public** git repository; the user adds its URL as a marketplace. To release,
raise the version in `plugin.json`, `SKILL.md` and `VERSION` in `legispace-cli` (a test checks they match),
then push.

The CODEXIS manual says plugins run no code on installation and are not put on PATH. The official
plugins do both, through `postInstall`. This plugin uses `postInstall` too, and the skill falls back to
running the CLI from the plugin folder, so it works either way.
