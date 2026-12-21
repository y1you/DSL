[CmdletBinding()]
param(
    [string]$Python = "python",
    [string]$BridgeUrl = "http://127.0.0.1:18766",
    [string]$Token = $env:DSL_MCP_TOKEN
)

$ErrorActionPreference = "Stop"
if ([string]::IsNullOrWhiteSpace($Token)) {
    throw "请通过 -Token 或 DSL_MCP_TOKEN 提供 Designer 控制台输出的访问令牌。"
}

$env:DSL_MCP_URL = $BridgeUrl
$env:DSL_MCP_TOKEN = $Token
& $Python -m designer_dsl_mcp.server
exit $LASTEXITCODE
