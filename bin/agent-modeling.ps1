# agent-modeling: low-friction consumer setup for the agent-modeling tool.
# Requires PowerShell 5.1+ and Python 3.9+, Node.js 20.9+.
$ErrorActionPreference = "Stop"

$ToolRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Version = if (Test-Path (Join-Path $ToolRoot "VERSION")) {
    (Get-Content (Join-Path $ToolRoot "VERSION") -Raw).Trim()
} else { "0.0.0" }
$Ref = try {
    (git -C $ToolRoot describe --tags --always --dirty 2>$null)
} catch { $Version }
if (-not $Ref) { $Ref = $Version }

function Write-Info([string]$Message) { Write-Host "  $Message" }
function Write-Warn([string]$Message) { Write-Host "warning: $Message" -ForegroundColor Yellow }
function Die([string]$Message) { throw $Message }

function Get-Python {
    $py = Get-Command python -ErrorAction SilentlyContinue
    if (-not $py) { $py = Get-Command python3 -ErrorAction SilentlyContinue }
    if (-not $py) { Die "Python 3.9+ is required (python not found)" }
    & $py.Source -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)" | Out-Null
    if ($LASTEXITCODE -ne 0) { Die "Python 3.9+ is required (found $(& $py.Source --version 2>&1))" }
    return $py.Source
}

function Check-Node {
    $node = Get-Command node -ErrorAction SilentlyContinue
    if (-not $node) { Die "Node.js 20.9+ is required: https://nodejs.org" }
    & $node.Source -e "const [a,b]=process.versions.node.split('.').map(Number); process.exit(a>20||(a===20&&b>=9)?0:1)" | Out-Null
    if ($LASTEXITCODE -ne 0) { Die "Node.js 20.9+ is required (found $(& $node.Source --version))" }
}

function Ensure-Pnpm {
    if (Get-Command pnpm -ErrorAction SilentlyContinue) { return }
    if (Get-Command corepack -ErrorAction SilentlyContinue) {
        try { corepack enable | Out-Null } catch {}
        try { corepack prepare pnpm@12 --activate | Out-Null } catch {}
    }
    if (-not (Get-Command pnpm -ErrorAction SilentlyContinue)) {
        Die "pnpm is required: npm install -g pnpm (or enable corepack)"
    }
}

function Get-BlenderPath([string]$Python) {
    try {
        $out = & $Python (Join-Path $ToolRoot ".agents/skills/blender-core/scripts/run_in_blender.py") --which 2>$null
        if ($LASTEXITCODE -eq 0) { return ($out | Select-Object -Last 1) }
    } catch {}
    return $null
}

function Link-Dir([string]$Target, [string]$Link) {
    if (Test-Path $Link) {
        $item = Get-Item $Link -Force
        if ($item.LinkType -or $item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) {
            $current = $item.Target
            if ($current -and ((Resolve-Path $current).Path -eq (Resolve-Path $Target).Path)) {
                Write-Info "already linked $Link"
                return
            }
            Remove-Item $Link -Force -Recurse
        } else {
            Die "$Link already exists and is not a link; move it aside and re-run init"
        }
    }
    $parent = Split-Path -Parent $Link
    if (-not (Test-Path $parent)) { New-Item -ItemType Directory -Path $parent | Out-Null }
    New-Item -ItemType Junction -Path $Link -Target $Target | Out-Null
    Write-Info "linked $Link -> $Target"
}

function Write-Utf8([string]$Path, [string]$Text) {
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($Path, $Text, $utf8)
}

function Write-Block([string]$Path, [string]$Block) {
    $start = "<!-- agent-modeling:start -->"
    $end = "<!-- agent-modeling:end -->"
    $text = if (Test-Path $Path) { Get-Content $Path -Raw } else { "" }
    if ($text -and $text.Contains($start) -and $text.Contains($end)) {
        $pre = $text.Substring(0, $text.IndexOf($start))
        $post = $text.Substring($text.IndexOf($end) + $end.Length)
        $text = $pre + $Block + $post
    } else {
        if ($text.Trim().Length -gt 0) { $text = $text.TrimEnd() + "`n`n" }
        $text = $text + $Block + "`n"
    }
    Write-Utf8 $Path $text
}

function Write-ProjectFiles([string]$Project, [string]$Block) {
    $pin = [ordered]@{ schema_version = 1; ref = $Ref; version = $Version } | ConvertTo-Json
    $local = [ordered]@{ tool_root = $ToolRoot } | ConvertTo-Json
    Write-Utf8 (Join-Path $Project ".agent-modeling.json") ($pin + "`n")
    Write-Utf8 (Join-Path $Project ".agent-modeling.local.json") ($local + "`n")
    # Keep the machine-local tool path out of git without editing tracked files.
    $infoDir = Join-Path $Project ".git/info"
    if (Test-Path $infoDir -PathType Container) {
        $exclude = Join-Path $infoDir "exclude"
        $lines = if (Test-Path $exclude) { @(Get-Content $exclude) } else { @() }
        if ($lines -notcontains ".agent-modeling.local.json") {
            $text = if ($lines.Count -gt 0) { ($lines -join "`n") + "`n.agent-modeling.local.json`n" } else { ".agent-modeling.local.json`n" }
            Write-Utf8 $exclude $text
        }
    }
    Write-Block (Join-Path $Project "AGENTS.md") $Block
    Write-Block (Join-Path $Project "CLAUDE.md") $Block
}

function Show-Usage {
    @"
agent-modeling $Version ($Ref)

Usage:
  agent-modeling init [--project DIR] [--no-deps] [--claude|--no-claude]
  agent-modeling doctor [--project DIR]
  agent-modeling env [--project DIR]
  agent-modeling version
  agent-modeling help

init links pipeline/ and .agents/skills/ into a project, records the pinned ref,
writes an AGENTS.md/CLAUDE.md block, installs the Node tools, and verifies skills.
"@ | Write-Host
}

function Invoke-Init {
    $project = (Get-Location).Path
    $noDeps = $false
    $claude = "auto"
    for ($i = 0; $i -lt $Rest.Count; $i++) {
        switch ($Rest[$i]) {
            "--project" { $i++; if ($i -ge $Rest.Count) { Die "--project needs a value" }; $project = $Rest[$i] }
            "--no-deps" { $noDeps = $true }
            "--claude" { $claude = "yes" }
            "--no-claude" { $claude = "no" }
            "-h" { Show-Usage; return }
            "--help" { Show-Usage; return }
            default { Die "unknown option: $($Rest[$i])" }
        }
    }

    $py = Get-Python
    Check-Node
    $project = (Resolve-Path $project).Path
    if ($noDeps -eq $false) { Ensure-Pnpm }

    Write-Info "tool:    $ToolRoot ($Ref)"
    Write-Info "project: $project"

    $assets = Join-Path $project "assets"
    if (-not (Test-Path $assets)) { New-Item -ItemType Directory -Path $assets | Out-Null }
    $readme = Join-Path $ToolRoot "assets/README.md"
    if ((Test-Path $readme) -and -not (Test-Path (Join-Path $assets "README.md"))) {
        Copy-Item $readme (Join-Path $assets "README.md")
        Write-Info "created assets/README.md"
    }

    $claudeNote = ""
    if ($project -eq $ToolRoot) {
        Write-Warn "project is the tool checkout; skipping pipeline/.agents links"
    } else {
        Link-Dir (Join-Path $ToolRoot "pipeline") (Join-Path $project "pipeline")
        Link-Dir (Join-Path $ToolRoot ".agents/skills") (Join-Path $project ".agents/skills")
        $wantClaude = ($claude -eq "yes") -or (($claude -eq "auto") -and (Test-Path (Join-Path $project ".claude")))
        if ($wantClaude) {
            $claudeSkills = Join-Path $project ".claude/skills"
            if ((Test-Path $claudeSkills) -and -not (Get-Item $claudeSkills -Force).LinkType) {
                Write-Warn "$claudeSkills exists and is not a link; leaving it alone"
            } else {
                Link-Dir (Join-Path $ToolRoot ".agents/skills") $claudeSkills
                $claudeNote = " (and .claude/skills/)"
            }
        }
    }

    $block = @"
<!-- agent-modeling:start -->
## agent-modeling

- Tool checkout: $ToolRoot
- Version: $Version (ref $Ref)
- Skills: .agents/skills/$claudeNote
- Pipeline: pipeline/
- Generated work: assets/<name>/
- Start with .agents/skills/asset-from-reference/SKILL.md.

Work from this project root. The pipeline/ and .agents/skills/ paths link to the tool
checkout: do not edit through them. Update the tool checkout and pin a tag instead.
<!-- agent-modeling:end -->
"@
    Write-ProjectFiles $project $block

    if ($noDeps -eq $false) {
        Write-Info "installing pipeline dependencies (pnpm)"
        Push-Location (Join-Path $ToolRoot "pipeline")
        try { pnpm install --frozen-lockfile } finally { Pop-Location }
    }

    Write-Info "verifying skills"
    Push-Location $project
    try { & $py -I (Join-Path $ToolRoot "pipeline/scripts/check_skills.py") } finally { Pop-Location }

    $blender = Get-BlenderPath $py
    if ($blender) { Write-Info "Blender: $blender" }
    else { Write-Warn "Blender not found; install Blender >= 5.0 or set BLENDER_EXE (see README)" }

    Write-Host ""
    Write-Host "Done. Next:"
    Write-Host "  cd `"$project`""
    Write-Host "  # optional, for agents that use the env vars:"
    Write-Host "  & `"$ToolRoot/bin/agent-modeling.ps1`" env | Invoke-Expression"
    Write-Host "  # then ask your agent for a model from a reference image"
}

function Invoke-Doctor {
    $project = (Get-Location).Path
    for ($i = 0; $i -lt $Rest.Count; $i++) {
        switch ($Rest[$i]) {
            "--project" { $i++; if ($i -ge $Rest.Count) { Die "--project needs a value" }; $project = $Rest[$i] }
            default { Die "unknown option: $($Rest[$i])" }
        }
    }
    $project = (Resolve-Path $project).Path
    Write-Host "agent-modeling $Version ($Ref)"
    Write-Host "tool root: $ToolRoot"
    Write-Host "project:   $project"
    $py = Get-Python
    Write-Host "python:    $(& $py --version 2>&1)"
    if (Get-Command node -ErrorAction SilentlyContinue) { Write-Host "node:      $(& node --version)" }
    else { Write-Host "node:      MISSING (need >= 20.9)" }
    if (Get-Command pnpm -ErrorAction SilentlyContinue) { Write-Host "pnpm:      $(& pnpm --version)" }
    else { Write-Host "pnpm:      MISSING (need >= 9)" }
    $blender = Get-BlenderPath $py
    if ($blender) { Write-Host "blender:   $blender" }
    else { Write-Host "blender:   MISSING (need >= 5.0; set BLENDER_EXE)" }
    if (Test-Path (Join-Path $ToolRoot "pipeline/node_modules/@gltf-transform")) {
        Write-Host "node tools: installed"
    } else {
        Write-Host "node tools: MISSING (run: cd `"$ToolRoot/pipeline`" ; pnpm install)"
    }
    $pl = Join-Path $project "pipeline"
    if (Test-Path $pl) { Write-Host "pipeline:  $((Get-Item $pl -Force).Target)" }
    else { Write-Host "pipeline:  not linked in $project" }
    $sk = Join-Path $project ".agents/skills"
    if (Test-Path $sk) { Write-Host "skills:    $((Get-Item $sk -Force).Target)" }
    else { Write-Host "skills:    not linked in $project" }
    $pin = Join-Path $project ".agent-modeling.json"
    if (Test-Path $pin) { Write-Host "pin:       $(Get-Content $pin -Raw)" }
}

function Invoke-Env {
    $project = (Get-Location).Path
    for ($i = 0; $i -lt $Rest.Count; $i++) {
        switch ($Rest[$i]) {
            "--project" { $i++; if ($i -ge $Rest.Count) { Die "--project needs a value" }; $project = $Rest[$i] }
            default { Die "unknown option: $($Rest[$i])" }
        }
    }
    $project = (Resolve-Path $project).Path
    Write-Output "`$env:AGENT_MODELING_ROOT = `"$ToolRoot`""
    Write-Output "`$env:AGENT_MODELING_WORKSPACE = `"$project`""
    Write-Output "`$env:PATH = `"$ToolRoot/bin;`$env:PATH`""
}

$Command = if ($args.Count -gt 0) { $args[0] } else { "help" }
$Rest = if ($args.Count -gt 1) { @($args[1..($args.Count - 1)]) } else { @() }
switch ($Command) {
    "init"    { Invoke-Init }
    "doctor"  { Invoke-Doctor }
    "env"     { Invoke-Env }
    "version" { Write-Host "agent-modeling $Version ($Ref)" }
    { $_ -in @("help", "-h", "--help") } { Show-Usage }
    default   { Die "unknown command: $Command (try: agent-modeling help)" }
}
