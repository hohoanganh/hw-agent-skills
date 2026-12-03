# Run ddr_audit.py with KiCad's bundled Python, with a time limit, and kill only the process it started.
# Usage: .\run_ddr_audit.ps1 -Board board.kicad_pcb [-Profile ..\profiles\x.json] [-Out D:\out\ddr] [-Extra '--net-filter','DDR']
param(
  [Parameter(Mandatory)] [string]$Board,
  [string]$Profile,
  [string]$Out = (Join-Path $env:TEMP 'ddr_audit'),
  [string]$KiCadBin,
  [int]$TimeoutSec = 600,
  [string[]]$Extra = @()
)
if (-not $KiCadBin) {
  $KiCadBin = Get-ChildItem "$env:LOCALAPPDATA\Programs\KiCad", 'C:\Program Files\KiCad' -Directory -ErrorAction SilentlyContinue |
    Sort-Object Name -Descending | ForEach-Object { Join-Path $_.FullName 'bin' } | Where-Object { Test-Path "$_\python.exe" } | Select-Object -First 1
}
if (-not $KiCadBin) { throw 'KiCad bin folder not found: pass -KiCadBin' }
New-Item -ItemType Directory -Force $Out | Out-Null
$name = [IO.Path]::GetFileNameWithoutExtension($Board)
$args = @('-u', "`"$PSScriptRoot\ddr_audit.py`"", "`"$Board`"", '--md', "`"$Out\$name.ddr.md`"", '--json', "`"$Out\$name.ddr.json`"") + $Extra
if ($Profile) { $args += @('--profile', "`"$Profile`"") }
$p = Start-Process -FilePath "$KiCadBin\python.exe" -ArgumentList $args -NoNewWindow -PassThru `
  -RedirectStandardOutput "$Out\$name.stdout.txt" -RedirectStandardError "$Out\$name.stderr.txt"
$null = $p.Handle  # without touching Handle first, ExitCode stays empty in Windows PowerShell 5.1
if (-not $p.WaitForExit($TimeoutSec * 1000)) { Stop-Process -Id $p.Id -Force; Write-Warning "timeout: killed PID $($p.Id)"; exit 2 }
Get-Content "$Out\$name.stderr.txt" | Where-Object { $_ -notmatch 'assert' } | Select-Object -Last 20
if (Test-Path "$Out\$name.ddr.md") { Get-Content "$Out\$name.ddr.md" }
exit $p.ExitCode
