# OpenHAB MCP Server

A Model Context Protocol (MCP) server that provides AI assistants with comprehensive access to an openHAB smart home system.

## Overview

This project implements an MCP server that connects to an openHAB instance via its REST API, enabling AI assistants to interact with and manage your smart home system using natural language.

### Key Features

#### Items Management
- List, view, create, and delete items
- Batch update labels, categories, metadata and group memberships (`update_items`)
- Get and update item states, send commands
- Manage item metadata and tags
- Handle item persistence data
- Support for group items and members

#### Things Management
- List all things with pagination
- View detailed information about specific things
- Full structural context of a thing including linked items and semantic position (`get_thing_context`)
- Migrate all channel links when replacing hardware (`replace_thing`)
- Manage thing channels and links
- Handle inbox items (approve, ignore, delete)

#### Admin & Diagnostics
- In-memory inventory with rich cross-item filtering (`query_inventory`)
- Impact analysis for a single item across rules, sitemaps and groups (`diagnose_item`)
- Safe atomic item rename with reference updates (`rename_item`)
- High-level home overview: item counts, thing status, offline devices (`get_home_overview`)
- Adjust openHAB logger levels at runtime (`manage_logs`)
- Maintain shared JavaScript libraries for JS Scripting rules (`manage_js_libraries`)
- Create and edit Main UI pages and personal widgets as YAML (`manage_ui_components`)
- Screenshot pages and widgets as the browser shows them (`render_ui`)

#### Model Health Analysis
- Statistical analysis of the semantic item model (`analyze_model_health`)
  - TF-IDF group anomaly detection
  - Equipment completeness checks
  - Majority-vote type/name/label consistency
  - Leave-one-out outlier scoring

#### Rules & Scripts
- Full CRUD operations for rules
- Update rule script actions
- Run rules on demand
- Enable/disable rules
- Script management (specialized rules with no triggers)

#### Semantic Model
- Manage semantic tags and categories
- Assign semantic and non-semantic tags to items
- Hierarchical tag structure support

## Requirements

- Python 3.9+
- Docker (for containerized deployment)
- OpenHAB 3.4+ instance

## Quick Start with Docker Compose

The easiest way to get started is using the pre-built image from GHCR:

1. Download the compose file and example environment:
   ```bash
   curl -O https://raw.githubusercontent.com/DrRSatzteil/openhab-mcp/main/docker/docker-compose.prod.yml
   curl -O https://raw.githubusercontent.com/DrRSatzteil/openhab-mcp/main/docker/.env.example
   mv .env.example .env
   # Edit .env with your settings
   ```

2. Start the service:
   ```bash
   docker compose -f docker-compose.prod.yml up -d
   ```

## Manual Installation

### Prerequisites
- Python 3.9+
- pip
- virtualenv (recommended)

### Installation Steps

1. Create and activate a virtual environment:
   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```

2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   pip install -e .
   ```

3. Configure environment variables (see Configuration section below)

4. Run the server:
   ```bash
   python -m openhab_mcp.openhab_mcp_server
   ```

## Configuration

The server can be configured using environment variables or a `.env` file in the `docker` directory.

### Required Variables
- `OPENHAB_URL`: URL of your openHAB instance (e.g., `http://openhab:8080`)

### Authentication (choose one method)
- `OPENHAB_API_TOKEN`: API token for authentication (recommended)
- `OPENHAB_USERNAME` and `OPENHAB_PASSWORD`: Basic auth credentials

### Server Configuration
- `MCP_HOST`: Host to bind the server to (default: `0.0.0.0`)
- `MCP_PORT`: Port to run the server on (default: `8000`)
- `LOG_LEVEL`: Logging level (default: `INFO`)
- `OPENHAB_MCP_TRANSPORT`: Transport mode (`stdio`, `streamable-http`, or `sse`) (default: `stdio`)

### Secret Masking
Thing configurations often contain credentials (controller passwords, API tokens, cloud keys).
Everything a tool returns ends up in the model's context, so these values are masked as
`***REDACTED***` in `get_thing`, `list_things`, `get_thing_context` and the properties of
`list_inbox_things` (e.g. discovered device tokens) by default. A parameter
counts as secret if its thing type declares it with `context: password`, or if its name looks
like one (`password`, `token`, `apiKey`, `secret`, `pin`, ...). Values that only reference a
variable (`${...}`) stay visible. Sending the placeholder back through `update_thing` keeps the
stored value, so a read-modify-write never overwrites a credential.

- `OPENHAB_MCP_REDACT_SECRETS`: `true` (default) or `false` to switch masking off
- `OPENHAB_MCP_SECRET_PARAMS`: comma-separated extra parameter names to always mask
- `OPENHAB_MCP_NON_SECRET_PARAMS`: comma-separated parameter names never to mask (false positives)

Masking only covers thing configurations. Secrets inside rule scripts, item states or
transformations are returned as stored.

## Integration with AI Assistants

The OpenHAB MCP Server can be used with various AI assistants that support the MCP protocol, including Claude and Cline.

### Prerequisites

- For Claude: [Claude Desktop app](https://claude.ai/desktop) or compatible client
- For Cline: [Cline VSCode extension](https://marketplace.visualstudio.com/items?itemName=Anthropic.cline)

### Configuration

#### Docker Compose (Recommended)

1. Update the `docker-compose.yml` with your configuration
2. Start the service:
   ```bash
   docker-compose -f docker/docker-compose.yml up -d
   ```

#### Manual Configuration

For manual configuration with Claude Desktop, create a configuration file at:

- **macOS**: `~/Library/Application Support/Claude/claude_desktop_config.json`
- **Windows**: `%APPDATA%\Claude\claude_desktop_config.json`
- **Linux**: `~/.config/Claude/claude_desktop_config.json`

Example configuration:

```json
{
  "mcp_servers": [
    {
      "name": "openhab-mcp",
      "command": "docker",
      "args": [
        "run",
        "--rm",
        "-p", "8000:8000",
        "-e", "OPENHAB_URL=http://openhab:8080",
        "-e", "OPENHAB_API_TOKEN=your-api-token",
        "-e", "MCP_HOST=0.0.0.0",
        "-e", "MCP_PORT=8000",
        "-e", "LOG_LEVEL=INFO",
        "openhab-mcp"
      ]
    }
  ]
}
```

### Configuration for Cline in VSCode

1. Build and run the Docker container as described in the "Running the MCP with Docker" section.
2. Create a configuration file for Cline:

Save the following as `mcp.json` in your Cline configuration directory:

- macOS/Linux: `~/.cursor/mcp.json`
- Windows: `%USERPROFILE%\.cursor\mcp.json`

```json
{
  "mcp_servers": [
    {
      "name": "openhab-mcp",
      "command": "docker",
      "args": [
        "run",
        "-d",
        "-p",
        "8081:8080",
        "-e",
        "OPENHAB_URL=http://your-openhab-host:8080",
        "-e",
        "OPENHAB_API_TOKEN=your-api-token",
        "--name",
        "openhab-mcp",
        "openhab-mcp"
      ]
    }
  ]
}
```

### Restart and Verify

1. After creating the configuration file, restart Claude Desktop or VSCode
2. Open a new conversation with Claude or Cline
3. You should now be able to interact with your OpenHAB instance through the AI assistant

Example prompt to test the connection:
```
Can you list all the items in my OpenHAB system?
```

If configured correctly, Claude/Cline will use the MCP server to fetch and display your OpenHAB items.

## Available Tools

The MCP server provides a comprehensive set of tools for managing your openHAB system. Here's a categorized list of available tools:

### Items Management
- `list_items` - List items with pagination and filtering
- `get_item` - Get detailed information about a specific item
- `create_item` - Create a new item
- `update_items` - Batch update labels, categories, metadata and group memberships
- `delete_item` - Remove an item
- `get_item_state` - Get current state of an item
- `update_item_state` - Write state directly (virtual items, sensor injection)
- `send_command` - Send a command via the event bus (actuators, triggers rules)
- `get_item_persistence` - Retrieve historical state data

### Item Metadata & Tags
- `get_item_metadata_namespaces` - List metadata namespaces
- `get_item_metadata` - Get metadata for an item
- `add_or_update_item_metadata` - Manage item metadata
- `remove_item_metadata` - Remove metadata
- `list_semantic_tags` - Browse semantic tags
- `get_semantic_tag` - Get tag details
- `create_semantic_tag` - Create new semantic tags
- `delete_semantic_tag` - Remove semantic tags
- `add_item_semantic_tag` - Tag items semantically
- `remove_item_semantic_tag` - Remove semantic tags
- `add_item_non_semantic_tag` - Add regular tags
- `remove_item_non_semantic_tag` - Remove regular tags

### Things & Links
- `list_things` - Browse things with pagination
- `get_thing` - Get thing details
- `create_thing` - Add new things
- `update_thing` - Modify existing things
- `delete_thing` - Remove things
- `get_thing_channels` - List thing channels
- `get_thing_context` - Full structural context: channels, linked items, semantic position
- `replace_thing` - Migrate all channel links to a new thing (hardware replacement)
- `list_links` - View item-thing links
- `get_link` - Get link details
- `create_or_update_link` - Manage links
- `delete_link` - Remove links

### Rules & Scripts
- `list_rules` - Browse rules
- `get_rule` - Get rule details
- `create_rule` - Create new rules
- `update_rule` - Modify rules
- `delete_rule` - Remove rules
- `update_rule_script_action` - Update rule scripts
- `run_rule_now` - Execute rules immediately
- `set_rule_enabled` - Toggle rule state
- `list_scripts` - List available scripts
- `get_script` - Get script details
- `create_script` - Create new scripts
- `update_script` - Modify scripts
- `delete_script` - Remove scripts

### Inbox & Discovery
- `list_inbox_things` - View discovered devices
- `approve_inbox_thing` - Approve new devices
- `ignore_inbox_thing` - Ignore devices
- `unignore_inbox_thing` - Reconsider ignored devices
- `delete_inbox_thing` - Remove from inbox

### Admin & Diagnostics
- `refresh_inventory` - Build in-memory item index (required before query/diagnose/health)
- `query_inventory` - Rich cross-item filtering by type, location, tag, semantic presence, and more
- `diagnose_item` - Impact analysis: rules, sitemaps, groups and links for a single item
- `rename_item` - Atomic rename with reference updates across rules, UI pages and groups
- `get_home_overview` - High-level home snapshot: counts, thing status, offline devices
- `manage_logs` - View and adjust openHAB logger levels
- `manage_ui_components` - List, read (YAML/JSON + sha256), write, delete and restore Main UI pages (`ui:page`) and
  personal widgets (`ui:widget`). Validates the structure, warns about unknown Items/widgets, supports `dry_run`,
  and keeps a backup of every replaced or deleted version (`UI_HISTORY_PATH`, default next to the admin changelog).
- `render_ui` - Screenshot of a Main UI page or personal widget (phone/tablet/desktop width, light/dark theme),
  returned as an image. Widgets are rendered on a temporary hidden page. With `click` (visible text, `css:` selector
  or `key:`) popups, popovers and sheets can be opened first; while rendering the browser may only read, so clicks
  on controls never send commands. Needs a headless Chrome reachable over
  the DevTools protocol, e.g.:
  ```yaml
  chrome:
    # chromedp/headless-shell with Roboto, so text widths are close to phones (see docker/chrome);
    # plain chromedp/headless-shell:latest works too, but its DejaVu font runs wider
    image: ghcr.io/drrsatzteil/openhab-mcp-chrome:latest
    restart: unless-stopped
    shm_size: 256m
  # openhab-mcp environment:
  #   OPENHAB_RENDER_CDP_URL=http://chrome:9222
  #   OPENHAB_RENDER_UI_URL=http://<openhab host>:8080   # Main UI as the browser reaches it (default: OPENHAB_URL)
  #   OPENHAB_RENDER_USERNAME / OPENHAB_RENDER_PASSWORD  # only if viewing pages requires a login
  ```
- `manage_js_libraries` - List, read, write and delete files of shared JS libraries in `automation/js/node_modules`
  (optimistic locking via sha256, backup of every previous version, restore; protected npm packages stay untouched).
  openHAB reloads rules that `require()` a changed library automatically. Needs a writable mount:
  ```yaml
  volumes:
    - /etc/openhab/automation/js/node_modules:/app/js-lib
  environment:
    - OPENHAB_JS_LIB_PATH=/app/js-lib
  ```
- `analyze_model_health` - Statistical model health analysis (anomalies, completeness, outliers)

## Teleport Integration

The OpenHAB MCP server can be securely exposed via [Teleport](https://goteleport.com/) without requiring a VPN or direct network access from your AI assistant client. Teleport supports registering it as a **native MCP application** (via the `mcp+http://` URI scheme), which gives you a full audit trail of individual MCP tool calls — not just raw HTTP requests.

### Architecture

```
Claude Code / AI Client
  → tbot application-tunnel (local port)
  → Teleport Proxy
  → Teleport App Service
  → openhab-mcp container (HTTP mode)
```

> **Important:** Teleport's `application-tunnel` only works with HTTP apps. The container must run in `streamable-http` mode, not `stdio`. This is not a limitation — registering the app with the `mcp+http://` scheme (see below) makes it a real Teleport MCP app with full tool-call auditing, so there is no reason to reach for stdio.

### 1. Container Configuration

Run the container with HTTP transport enabled:

```yaml
services:
  openhab-mcp:
    image: ghcr.io/drrsatzteil/openhab-mcp:latest
    restart: unless-stopped
    ports:
      - "127.0.0.1:8082:8000"
    environment:
      - OPENHAB_URL=https://your-openhab-instance
      - OPENHAB_API_TOKEN=your-api-token
      - OPENHAB_MCP_TRANSPORT=streamable-http
```

The MCP endpoint will be available at `http://localhost:8082/mcp`.

### 2. Teleport App Service Configuration

Register the container as a native Teleport **MCP application** using the `mcp+http://` URI scheme — not as a generic HTTP app and not as a stdio MCP app. This makes Teleport parse the underlying MCP traffic and log individual tool calls in the audit log, instead of just opaque HTTP requests:

```yaml
app_service:
  enabled: true
  apps:
    - name: openhab-mcp
      labels:
        role: mcp
      uri: "mcp+http://localhost:8082"
```

### 3. tbot Application Tunnel (Client Side)

On the machine running your AI assistant, configure `tbot` to create a local tunnel in `/etc/tbot.yaml`:

```yaml
services:
  - type: application-tunnel
    name: openhab-mcp-tunnel
    listen: tcp://127.0.0.1:8989
    app_name: openhab-mcp
```

tbot maintains the tunnel and automatically renews credentials, making the MCP server available locally at `http://127.0.0.1:8989`.

### 4. Claude Code Configuration

In `~/.claude.json`, configure the MCP server as an HTTP endpoint:

```json
{
  "mcpServers": {
    "openhab-mcp": {
      "type": "http",
      "url": "http://127.0.0.1:8989/mcp"
    }
  }
}
```

### Why Not stdio Mode?

Teleport's `tbot application-tunnel` requires an HTTP app, and the alternative `tsh mcp connect` uses stdio transport but requires certificate reissuance, which bot credentials disallow (`disallow-reissue=true`). Running the container in `streamable-http` mode and registering it as a native `mcp+http://` app avoids both limitations — and comes with the added benefit of a full MCP tool-call audit trail, which a plain stdio setup wouldn't give you either.

## Development

### Running Tests

```bash
# Install test dependencies
pip install -r tests/requirements.txt

# Run tests
pytest tests/
```

### Building the Docker Image

```bash
docker build -t openhab-mcp . # Run in docker folder
```

## License

MIT

## Contributing

Contributions are welcome! Please feel free to submit a Pull Request.
