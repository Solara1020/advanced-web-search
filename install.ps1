# Install advanced-web-search into every AI agent found on this machine.
# Scans the known skill directories, installs only where the agent itself exists.
# ASCII-only on purpose: Windows PowerShell 5.1 misreads BOM-less UTF-8 scripts.
param(
    [switch]$DryRun,              # show what would happen, copy nothing
    [switch]$Project,             # install into ./.agents/skills of the current directory
    [string[]]$Only = @()         # limit to these agent keys, e.g. -Only claude,zcode
)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$skillName = 'advanced-web-search'

# name -> skill dir. The parent directory existing means the agent is installed here.
$targets = [ordered]@{
    'agents'        = Join-Path $env:USERPROFILE '.agents\skills'              # Cline/Codex/Zed/Warp/Gemini/Copilot/Cursor/OpenCode...
    'claude'        = Join-Path $env:USERPROFILE '.claude\skills'
    'zcode'         = Join-Path $env:USERPROFILE '.zcode\skills'
    'trae'          = Join-Path $env:USERPROFILE '.trae\skills'
    'trae-cn'       = Join-Path $env:USERPROFILE '.trae-cn\skills'
    'qoder'         = Join-Path $env:USERPROFILE '.qoder\skills'
    'qoder-cn'      = Join-Path $env:USERPROFILE '.qoder-cn\skills'
    'cursor'        = Join-Path $env:USERPROFILE '.cursor\skills'
    'copilot'       = Join-Path $env:USERPROFILE '.copilot\skills'
    'gemini'        = Join-Path $env:USERPROFILE '.gemini\skills'
    'codex'         = Join-Path $env:USERPROFILE '.codex\skills'
    'roo'           = Join-Path $env:USERPROFILE '.roo\skills'
    'opencode'      = Join-Path $env:USERPROFILE '.config\opencode\skills'
    'openclaw'      = Join-Path $env:USERPROFILE '.openclaw\skills'
    'windsurf'      = Join-Path $env:USERPROFILE '.codeium\windsurf\skills'
}
if ($Project) {
    $targets = [ordered]@{ 'project' = (Join-Path (Get-Location) '.agents\skills') }
}

# Files that make up the runtime skill. README/HISTORY stay in the repo.
$items = 'SKILL.md', 'scripts', 'references', 'evals', 'config.example.json', 'LICENSE'

$installed = 0; $skipped = 0
foreach ($key in $targets.Keys) {
    if ($Only.Count -gt 0 -and $Only -notcontains $key) { continue }

    $parent = Split-Path -Parent $targets[$key]
    $dst = Join-Path $targets[$key] $skillName
    $parentExists = Test-Path -LiteralPath $parent

    # ~/.agents/skills is the shared location: create it even when empty.
    if (-not $parentExists -and $key -ne 'agents') {
        Write-Host ("skip    {0,-11} (agent not installed)" -f $key)
        $skipped++
        continue
    }

    if ($DryRun) {
        Write-Host ("dry-run {0,-11} -> {1}" -f $key, $dst)
        $installed++
        continue
    }

    New-Item -ItemType Directory -Path $dst -Force | Out-Null
    foreach ($it in $items) {
        $src = Join-Path $root $it
        if (-not (Test-Path -LiteralPath $src)) { continue }
        if (Test-Path -LiteralPath $src -PathType Container) {
            robocopy $src (Join-Path $dst $it) /MIR /NFL /NDL /NJH /NJS /NP /XF *.pyc /XD __pycache__ | Out-Null
            if ($LASTEXITCODE -ge 8) { throw "robocopy failed for $it ($LASTEXITCODE)" }
        }
        else {
            Copy-Item -LiteralPath $src -Destination (Join-Path $dst $it) -Force
        }
    }
    # Agent Skills spec: no README inside the skill dir, whatever the language.
    Get-ChildItem -LiteralPath $dst -Filter 'README*.md' -ErrorAction SilentlyContinue |
        Remove-Item -Force -ErrorAction SilentlyContinue
    Write-Host ("install {0,-11} -> {1}" -f $key, $dst)
    $installed++
}

if ($DryRun) {
    Write-Host ("`ndry-run: {0} target(s) would be installed, {1} skipped." -f $installed, $skipped)
} else {
    Write-Host ("`n{0} target(s) installed, {1} skipped." -f $installed, $skipped)
    Write-Host "Next: pip install requests beautifulsoup4 jieba"
    Write-Host "Check: python `"$((Join-Path $env:USERPROFILE '.agents\skills\advanced-web-search\scripts\check_docs.py'))`""
}
