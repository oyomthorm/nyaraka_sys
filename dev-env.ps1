# Dot-source this at the start of every PowerShell session:
#     . .\dev-env.ps1
#
# Provides: docker on PATH, .env loaded, FLASK_APP=nyaraka, Set-NyrDoc helper.

$dockerBin = "C:\Program Files\Docker\Docker\resources\bin"
if ((Test-Path $dockerBin) -and ($env:Path -notlike "*$dockerBin*")) {
    $env:Path = "$dockerBin;$env:Path"
}

if (Test-Path .env) {
    Get-Content .env | ForEach-Object {
        if ($_ -match "^([A-Z_][A-Z0-9_]*)=(.*)$") {
            [Environment]::SetEnvironmentVariable($matches[1], $matches[2], "Process")
        }
    }
}

$env:FLASK_APP = "nyaraka"
$env:FLASK_RUN_PORT = "5050"

function Set-NyrDoc {
    param(
        [Parameter(Mandatory)][string]$Path,
        [Parameter(Mandatory)][AllowEmptyString()][AllowEmptyCollection()][string[]]$Lines
    )
    $full = Join-Path (Get-Location) $Path
    $dir  = Split-Path $full -Parent
    if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
    $text = ($Lines -join "`r`n") + "`r`n"
    [System.IO.File]::WriteAllText($full, $text, (New-Object System.Text.UTF8Encoding $false))
    Write-Host ("Wrote {0}  ({1} lines)" -f $Path, $Lines.Count) -ForegroundColor Green
}

Write-Host "[dev-env] loaded" -ForegroundColor Green
Write-Host ("  docker:       " + $(if (Get-Command docker -ErrorAction SilentlyContinue) { (docker --version).Split(" ")[2] } else { "NOT FOUND" }))
Write-Host ("  FLASK_APP:    " + $env:FLASK_APP)
Write-Host ("  DATABASE_URL: " + $(if ($env:DATABASE_URL) { "<set>" } else { "<unset>" }))
Write-Host ("  Set-NyrDoc:   " + $(if (Get-Command Set-NyrDoc -ErrorAction SilentlyContinue) { "defined" } else { "MISSING" }))
