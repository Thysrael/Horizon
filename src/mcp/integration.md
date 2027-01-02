# Horizon MCP Integration

## Recommended Command

Start the built-in MCP server from the Horizon repository root:

```bash
uv run horizon-mcp
```

If you need a Python module fallback:

```bash
uv run python -m src.mcp.server
```

## Two Setup Modes

### Option A: Client Config With Explicit `cwd`

Some MCP clients need a fixed working directory in their config. In that case, the absolute path is only used in the client-side `cwd` field, not in Horizon's code.

Example:

```json
{
  "mcpServers": {
    "horizon": {
      "command": "uv",
      "args": ["run", "horizon-mcp"],
      "cwd": "/absolute/path/to/Horizon"
    }
  }
}
```

Restart the client after saving the config.

### Option B: Local Start Without Any Path In Config

If your workflow allows you to start the MCP server manually, no absolute path is needed at all:

```bash
cd /absolute/path/to/Horizon
uv run horizon-mcp
```

This is the cleanest way to avoid path values in client configuration.

## Workspace and config

By default the server uses `data/config.json` under its startup working directory.
To use another location, set the following in the MCP server's launch environment,
not in a tool call or the workspace `.env`:

```json
{
  "env": {
    "HORIZON_PATH": "/absolute/path/to/workspace",
    "HORIZON_MCP_CONFIG_PATH": "data/custom.json"
  }
}
```

The config path may also be absolute. Use the real file path, not a symlink.
Restart after changing either path. Separate server entries let you switch
between workspaces. Only use workspaces and configuration files you control.
The server reads run artifacts from `<workspace>/data/mcp-runs/`.

These restrictions apply to the built-in MCP server. Trusted Python applications
can still pass different paths to `HorizonPipelineService` directly. Applications
exposing it to external callers should bind a `ServerWorkspace` at startup
instead of forwarding arbitrary paths.

## Secret Files

Horizon reads settings separately for each MCP call, including concurrent calls.
Process environment variables take precedence over `<horizon_path>/.env`, then
the first matching JSON file below. Leave workspace-specific keys out of the
server environment. A missing key is not inherited from a previous call.

- `<horizon_path>/.cursor/mcp.secrets.json`
- `<horizon_path>/.cursor/mcp.secrets.local.json`
- `<horizon_path>/config/mcp.secrets.json`
- `<horizon_path>/config/mcp.secrets.local.json`
- `<horizon_path>/data/mcp.secrets.json`
- `<horizon_path>/data/mcp-secrets.json`

These paths now follow the selected workspace, not the server's working
directory. To share a server-level file explicitly, set `HORIZON_MCP_SECRETS_PATH`
in the server environment. Workspace settings are not exported to `os.environ`.
For SDKs that read credentials directly from the process (e.g. LiteLLM without
`api_key_env`), configure `api_key_env` explicitly or use separate processes.

Supported formats:

```json
{
  "OPENAI_API_KEY": "sk-xxxx",
  "ANTHROPIC_API_KEY": "sk-ant-xxxx",
  "GOOGLE_API_KEY": "xxxx",
  "GITHUB_TOKEN": ""
}
```

```json
{
  "env": {
    "OPENAI_API_KEY": "sk-xxxx",
    "ANTHROPIC_API_KEY": "sk-ant-xxxx",
    "GOOGLE_API_KEY": "xxxx",
    "GITHUB_TOKEN": ""
  }
}
```

To use a secrets file elsewhere, set `HORIZON_MCP_SECRETS_PATH` in the MCP
server process environment. For a client config that supports per-server
environment variables, add it to the Horizon server entry:

```json
{
  "mcpServers": {
    "horizon": {
      "command": "uv",
      "args": ["run", "horizon-mcp"],
      "cwd": "/absolute/path/to/Horizon",
      "env": {
        "HORIZON_MCP_SECRETS_PATH": "/absolute/path/to/mcp.secrets.json"
      }
    }
  }
}
```

## Smoke Check

Run the local smoke check from the repository root:

```bash
uv run python scripts/check_mcp.py
```

It verifies module import, path resolution, config loading, and metrics access.
