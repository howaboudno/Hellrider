# Stops any running Hellrider instance before a fresh start (run.bat failsafe).
# Only touches python processes that are (a) running app.main from THIS
# folder, or (b) squatting on the app's port. Nothing else on the machine.
# When (b) is a Hellrider from another folder (a test version), its windows go
# too: one left behind looks like Hellrider, and only comes to the front when
# its taskbar button is clicked, with nothing running behind it.
# -PortOnly: (b) alone, for a Hellrider that is itself starting (app/single.py).
param([int]$Port = 8787, [switch]$DryRun, [string]$Root = '', [switch]$Window, [switch]$PortOnly)

if (-not $Root) { $Root = Join-Path $PSScriptRoot '..' }
$root = (Resolve-Path -LiteralPath $Root).Path.TrimEnd('\').ToLower()
# the folder itself: C:\Hellrider must not match C:\Hellrider-Lite
$inRoot = [regex]::Escape($root) + '(\\|"|\s*$)'
$stopped = 0

# pass 1: python processes running app.main from this folder ...
$procs = @(Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'")
$ours = @{}
foreach ($pr in $procs) {
    if ($PortOnly) { break }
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

function Stop-Windows([string]$folder) {      # the window programs that run from this folder
    $at = '^' + [regex]::Escape($folder.TrimEnd('\').ToLower()) + '\\'
    foreach ($pr in @(Get-CimInstance Win32_Process -Filter "Name='HellriderWindow.exe'")) {
        if ("$($pr.ExecutablePath)".ToLower() -match $at) {
            if ($DryRun) { Write-Host "[dry-run] would stop PID $($pr.ProcessId): a window of $folder"; continue }
            try { Stop-Process -Id $pr.ProcessId -Force -ErrorAction Stop; $script:stopped++ } catch {}
        }
    }
}

function Get-Folder($pr) {                    # where the Hellrider in this process lives, or ''
    if ("$($pr.ExecutablePath)" -match '^(.+)\\runtime\\[^\\]+\\pythonw?\.exe$') { return $Matches[1] }     # installed
    if ("$($pr.CommandLine)" -match '\s--root\s+(?:"([^"]+)"|(\S+))') { return "$($Matches[1])$($Matches[2])" }
    return ''
}

if ($Window) { Stop-Windows $root }           # Hellrider-Setup.exe: the files are about to go

try {
    Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction Stop | ForEach-Object {
        $p = Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue
        if ($p -and $p.ProcessName -match '^python') {
            $there = Get-Folder (Get-CimInstance Win32_Process -Filter "ProcessId=$($p.Id)")
            if ($DryRun) { Write-Host "[dry-run] would stop PID $($p.Id) (owns port $Port)" }
            else { try { Stop-Process -Id $p.Id -Force -ErrorAction Stop; $script:stopped++ } catch {} }
            if ($there -and $there.TrimEnd('\').ToLower() -ne $root) { Stop-Windows $there }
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
