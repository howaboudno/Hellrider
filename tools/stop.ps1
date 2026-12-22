# Stops any running Hellrider instance before a fresh start (run.bat failsafe).
# Only touches python processes that are (a) running app.main from THIS
# folder, or (b) squatting on the app's port. Nothing else on the machine.
param([int]$Port = 8787, [switch]$DryRun, [string]$Root = '', [switch]$Window)

if (-not $Root) { $Root = Join-Path $PSScriptRoot '..' }
$root = (Resolve-Path -LiteralPath $Root).Path.TrimEnd('\').ToLower()
# the folder itself: C:\Hellrider must not match C:\Hellrider-Lite
$inRoot = [regex]::Escape($root) + '(\\|"|\s*$)'
$stopped = 0

# pass 1: python processes running app.main from this folder ...
$procs = @(Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'")
$ours = @{}
foreach ($pr in $procs) {
    $cl  = "$($pr.CommandLine)"
    $exe = "$($pr.ExecutablePath)"
    if (($cl -match 'app\.main') -and ($exe.ToLower() -match $inRoot -or $cl.ToLower() -match $inRoot)) {
        $ours[$pr.ProcessId] = $cl
    }
}
# ... pass 2: and their children (the venv python.exe is a launcher that
# spawns the real interpreter, which is the one holding the devices)
foreach ($pr in $procs) {
    if ($ours.ContainsKey($pr.ParentProcessId) -and -not $ours.ContainsKey($pr.ProcessId)) {
        $ours[$pr.ProcessId] = "child of $($pr.ParentProcessId): $($pr.CommandLine)"
    }
}
foreach ($id in $ours.Keys) {
    if ($DryRun) { Write-Host "[dry-run] would stop PID $id`: $($ours[$id])"; continue }
    try { Stop-Process -Id $id -Force -ErrorAction Stop; $stopped++ } catch {}
}

if ($Window) {      # and its window program (Hellrider-Setup.exe: the files are about to go)
    foreach ($pr in @(Get-CimInstance Win32_Process -Filter "Name='HellriderWindow.exe'")) {
        if ("$($pr.ExecutablePath)".ToLower() -match ('^' + $inRoot) -and -not $DryRun) {
            try { Stop-Process -Id $pr.ProcessId -Force -ErrorAction Stop; $stopped++ } catch {}
        }
    }
}

try {
    Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction Stop | ForEach-Object {
        $p = Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue
        if ($p -and $p.ProcessName -match '^python') {
            if ($DryRun) { Write-Host "[dry-run] would stop PID $($p.Id) (owns port $Port)"; return }
            try { Stop-Process -Id $p.Id -Force -ErrorAction Stop; $stopped++ } catch {}
        }
    }
} catch {}

if ($stopped -gt 0) {
    Write-Host "[failsafe] stopped $stopped earlier Hellrider process(es)"
    # wait for the port to free up, then give WASAPI a moment to release the devices
    $deadline = (Get-Date).AddSeconds(6)
    while ((Get-Date) -lt $deadline) {
        $busy = $false
        try { $busy = [bool](Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction Stop) } catch {}
        if (-not $busy) { break }
        Start-Sleep -Milliseconds 250
    }
    Start-Sleep -Milliseconds 800
}
exit 0
