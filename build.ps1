# Windows PowerShell 5.1 / PowerShell 7, Windows x64.
[CmdletBinding()]
param([switch] $SelfTest)
$ErrorActionPreference = 'Stop'
$Version = 'v2.2.0'
$Commit = '056a1ea2e72a1586bfa11b4cb0e196c7296587de'
$Build = Join-Path $PSScriptRoot '.build'
$Upstream = Join-Path $Build 'ezbookkeeping'
$Desktop = Join-Path $PSScriptRoot 'desktop'
$Importer = Join-Path $Desktop 'ezimport.exe'
New-Item -ItemType Directory -Force -Path $Build | Out-Null
if (-not (Test-Path -LiteralPath $Upstream)) {
    git clone --depth 1 --single-branch --branch $Version https://github.com/mayswind/ezbookkeeping.git $Upstream
    if ($LASTEXITCODE -ne 0) { throw 'Cannot clone ezBookkeeping.' }
}
$Head = git -C $Upstream rev-parse HEAD
if ($LASTEXITCODE -ne 0 -or $Head -ne $Commit) { throw 'Unexpected ezBookkeeping revision.' }
$Changes = git -C $Upstream status --porcelain --untracked-files=all
if ($LASTEXITCODE -ne 0 -or $Changes) { throw 'Expected a clean ezBookkeeping checkout.' }
$OldCgo = $env:CGO_ENABLED
$OldWork = $env:GOWORK
Push-Location -LiteralPath $Upstream
try {
    $env:CGO_ENABLED = '0'
    $env:GOWORK = 'off'
    go build -mod=readonly -trimpath -ldflags '-s -w' -o $Importer (Join-Path $Desktop 'bridge.go')
    if ($LASTEXITCODE -ne 0) { throw 'Cannot build ezimport.' }
} finally {
    Pop-Location
    $env:CGO_ENABLED = $OldCgo
    $env:GOWORK = $OldWork
}
if ($SelfTest) {
    $OldPlatform = $env:QT_QPA_PLATFORM
    $OldTool = $env:EZ_TOOL
    try {
        $env:QT_QPA_PLATFORM = 'offscreen'
        $env:EZ_TOOL = $Importer
        python (Join-Path $Desktop 'desk.py') --self-test
        $Result = $LASTEXITCODE
        $Log = Get-Content -LiteralPath (Join-Path $Desktop 'test.log') -Raw -Encoding UTF8
        Write-Output $Log
        if ($Result -ne 0 -or $Log -notmatch '^OK') { throw 'Self-test failed.' }
    } finally {
        $env:QT_QPA_PLATFORM = $OldPlatform
        $env:EZ_TOOL = $OldTool
    }
}
