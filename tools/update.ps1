# Moves Hellrider to a new version: your voices, sounds and settings come along.
#   update.bat                    in an unzipped new version: stops the Hellrider that is running
#                                 (or that the desktop shortcut starts), copies its data\ and
#                                 samples\ here and starts this one in its place
#   (a new zip dragged on it)     in the installed folder: the zip is unpacked beside it first
#   update.bat in the installed folder itself only restarts Hellrider.
# The old version's folder is not changed. When the new one does not start, the old one is
# started again; once the new one works, the old folder can be deleted. The desktop shortcut
# and what starts Hellrider with Windows move to the new folder.
# Hellrider Lite is no more: settings move out of a Lite install the same way, and then that
# Lite is removed - its program, its shortcuts and what starts it with Windows. Any other Lite
# on this PC goes too; what was made in it (voices, sounds, settings) is kept in a zip first.
#   -LookIn <folder>   tests: look for Lite, shortcuts and the Startup folder only in there
param([string]$From = '', [string]$To = '', [switch]$NoPause, [switch]$DryRun, [string]$LookIn = '')

$ErrorActionPreference = 'Stop'
$here = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path.TrimEnd('\')
$script:temp = ''
$old = ''; $new = ''

function Finish([int]$code) {
    if ($script:temp -and (Test-Path -LiteralPath $script:temp)) {
        Remove-Item -LiteralPath $script:temp -Recurse -Force -ErrorAction SilentlyContinue
    }
    if (-not $NoPause) {
        Write-Host ''
        if ($code) { [void](Read-Host 'Press Enter to close') } else { Start-Sleep -Seconds 4 }
    }
    exit $code
}
function Fail([string]$text) { Write-Host ''; Write-Host " $text" -ForegroundColor Red; Finish 1 }
function Has($dir, $rel) { Test-Path -LiteralPath (Join-Path $dir $rel) }
function Is-Hellrider($dir) { $dir -and (Has $dir 'app\main.py') -and (Has $dir 'run.bat') }
function Is-Installed($dir) { (Is-Hellrider $dir) -and (Has $dir '.venv\Scripts\python.exe') }
function Same($a, $b) { $a.TrimEnd('\') -ieq $b.TrimEnd('\') }
function Inside($a, $b) {               # $a is $b or a folder in it
    $a -and $b -and ($a.TrimEnd('\') + '\').StartsWith($b.TrimEnd('\') + '\', [StringComparison]::OrdinalIgnoreCase)
}
function Full($p) { try { [IO.Path]::GetFullPath($p).TrimEnd('\') } catch { '' } }
function Is-Lite($dir) {                # a Lite program folder (never a developer's checkout)
    $dir -and [IO.File]::Exists((Join-Path $dir 'lite.flag')) -and (Is-Hellrider $dir) -and
        (Has $dir 'app\__init__.py') -and -not (Has $dir '.git')
}
function Is-Special($dir) {             # a drive, the user folder, Desktop, Documents, Downloads ...
    if (-not (Split-Path $dir)) { return $true }
    $places = @('UserProfile', 'Desktop', 'MyDocuments', 'Windows', 'ProgramFiles' | ForEach-Object { [Environment]::GetFolderPath($_) })
    $places += (Join-Path $env:USERPROFILE 'Downloads'), (Split-Path $env:USERPROFILE), $env:OneDrive
    foreach ($x in $places) { if ($x -and (Same $dir $x)) { return $true } }
    $false
}
function Place($name) {                 # Desktop, Startup, Programs
    if ($LookIn) { Join-Path $LookIn $name } else { [Environment]::GetFolderPath($name) }
}
function Get-HellriderVersion($dir) {
    $m = [regex]::Match([IO.File]::ReadAllText((Join-Path $dir 'app\__init__.py')), 'VERSION\s*=\s*"([\d.]+)"')
    if (-not $m.Success) { return [version]'0.0' }
    $v = $m.Groups[1].Value; if ($v -notmatch '\.') { $v += '.0' }
    [version]$v
}

function Find-Running {
    foreach ($p in @(Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'")) {
        $cl = "$($p.CommandLine)"
        if ($cl -notmatch '-m\s+"?app\.main' -or $cl -match '\s--data\s') { continue }
        $dir = ''
        if ($cl -match '--root\s+"([^"]+)"' -or $cl -match '--root\s+(\S+)') { $dir = $Matches[1] }
        elseif ("$($p.ExecutablePath)" -match '^(.*)\\\.venv\\Scripts\\') { $dir = $Matches[1] }
        if ($dir) { try { [IO.Path]::GetFullPath($dir).TrimEnd('\') } catch {} }
    }
}
function Find-Shortcuts {
    $shell = New-Object -ComObject WScript.Shell
    foreach ($place in 'Desktop', 'Startup') {
        $link = Join-Path (Place $place) 'Hellrider.lnk'
        if (-not (Test-Path -LiteralPath $link)) { continue }
        $l = $shell.CreateShortcut($link)
        if ($l.TargetPath -match '^(.*)\\run\.bat$') { $Matches[1] }
        elseif ($l.Arguments -match '"?([^"]+)\\tools\\boot\.pyw') { $Matches[1] }
    }
}

# ---- Hellrider Lite ------------------------------------------------------------------------
function Find-StartEntries {             # what starts a Hellrider: shortcuts, Startup files, the logon task
    $shell = New-Object -ComObject WScript.Shell
    foreach ($place in 'Desktop', 'Startup', 'Programs') {
        $folder = Place $place
        if (-not $folder -or -not (Test-Path -LiteralPath $folder)) { continue }
        foreach ($f in @(Get-ChildItem -LiteralPath $folder -File -Force -ErrorAction SilentlyContinue)) {
            $dir = ''
            try {
                if ($f.Extension -ieq '.lnk') {
                    $l = $shell.CreateShortcut($f.FullName)
                    if ($l.TargetPath -match '^(.*)\\(run\.bat|bin\\HellriderWindow\.exe)$') { $dir = $Matches[1] }
                    elseif ($l.Arguments -match '"?([^"]+?)\\tools\\boot\.pyw') { $dir = $Matches[1] }
                } elseif ($f.Extension -ieq '.bat' -and $place -eq 'Startup') {
                    if ([IO.File]::ReadAllText($f.FullName) -match '"?([^"\r\n]+?)\\run\.bat') { $dir = $Matches[1] }
                }
            } catch {}
            if ($dir) { [pscustomobject]@{ Dir = (Full $dir); Kind = $place; Item = $f.FullName } }
        }
    }
    if ($LookIn) { return }
    foreach ($t in @(Get-ScheduledTask -TaskPath '\' -ErrorAction SilentlyContinue | Where-Object { $_.TaskName -like 'Hellrider*' })) {
        foreach ($a in @($t.Actions)) {
            $dir = ''
            if ("$($a.Arguments)" -match '"?([^"]+?)\\tools\\boot\.pyw') { $dir = $Matches[1] }
            elseif ("$($a.Execute)" -match '^"?(.*)\\run\.bat"?$') { $dir = $Matches[1] }
            if ($dir) { [pscustomobject]@{ Dir = (Full $dir); Kind = 'Task'; Item = $t.TaskName } }
        }
    }
}
function Get-Folders($dir, [int]$depth) {       # $dir and the folders below it, $depth deep
    $dir
    if ($depth -le 0) { return }
    try { $subs = [IO.Directory]::GetDirectories($dir) } catch { return }
    foreach ($s in $subs) {
        try { $a = [IO.File]::GetAttributes($s) } catch { continue }
        if ($a -band ([IO.FileAttributes]::ReparsePoint -bor [IO.FileAttributes]::System -bor [IO.FileAttributes]::Hidden)) { continue }
        if ((Split-Path $s -Leaf) -match '^(Windows|Program Files( \(x86\))?|ProgramData|AppData|\$Recycle\.Bin|previous-version|node_modules|site-packages|__pycache__|\..*)$') { continue }
        Get-Folders $s ($depth - 1)
    }
}
function Find-Lite {                    # where Hellrider Lite is: running, started from, or lying about
    $places = @()
    if ($LookIn) { $places += , @($LookIn, 1) }
    else {
        foreach ($d in @(Find-Running) + @($entries | ForEach-Object { $_.Dir })) { $places += , @($d, 0) }
        foreach ($d in $here, $old) { $places += , @((Split-Path $d), 1) }
        foreach ($f in 'Desktop', 'MyDocuments') { $places += , @([Environment]::GetFolderPath($f), 2) }
        $places += , @((Join-Path $env:USERPROFILE 'Downloads'), 2)
        $places += , @($env:USERPROFILE, 3)
        foreach ($drive in [IO.DriveInfo]::GetDrives()) {
            if ($drive.DriveType -eq 'Fixed' -and $drive.IsReady) { $places += , @($drive.RootDirectory.FullName, 2) }
        }
    }
    $seen = @{}
    foreach ($pl in $places) {
        if (-not $pl[0] -or -not [IO.Directory]::Exists($pl[0])) { continue }
        foreach ($d in @(Get-Folders $pl[0] $pl[1])) {
            $d = Full $d
            if (-not $d -or $seen.ContainsKey($d.ToLower())) { continue }
            $seen[$d.ToLower()] = 1
            if (-not (Is-Lite $d)) { continue }
            if (Is-Special $d) { Write-Host " Hellrider Lite lies loose in $d. That folder is left alone." -ForegroundColor Yellow; continue }
            $mine = $false                  # never the one being updated, nor what holds or is held by it
            foreach ($x in $old, $here, $new) { if ((Inside $d $x) -or (Inside $x $d)) { $mine = $true } }
            if (-not $mine) { $d }
        }
    }
}
function Stop-Lite($lite) {             # its python, its window and that window's browser parts
    $in = [regex]::Escape($lite.ToLower()) + '(\\|"|\s|$)'
    $all = @(Get-CimInstance Win32_Process)
    $ours = @{}
    foreach ($p in $all) {
        if ($p.ProcessId -eq $PID) { continue }
        $exe = "$($p.ExecutablePath)".ToLower(); $cl = "$($p.CommandLine)".ToLower()
        if ($exe -match ('^' + $in) -or ($p.Name -match '^(pythonw?|msedgewebview2|HellriderWindow)\.exe$' -and $cl -match $in)) {
            $ours[$p.ProcessId] = 1
        }
    }
    foreach ($round in 1, 2) {           # and what they started (the venv python starts the real one)
        foreach ($p in $all) {
            if ($ours.ContainsKey($p.ParentProcessId) -and $p.ProcessId -ne $PID -and
                $p.Name -match '^(pythonw?|msedgewebview2|HellriderWindow)\.exe$') { $ours[$p.ProcessId] = 1 }
        }
    }
    if (-not $ours.Count) { return }
    foreach ($id in @($ours.Keys)) { Stop-Process -Id $id -Force -ErrorAction SilentlyContinue }
    $until = (Get-Date).AddSeconds(8)
    while ((Get-Date) -lt $until -and @(Get-Process -Id @($ours.Keys) -ErrorAction SilentlyContinue).Count) {
        Start-Sleep -Milliseconds 250
    }
    Start-Sleep -Milliseconds 500        # Windows lets go of the files a moment later
}
function Save-LiteData($lite) {         # -> $false when there is something to keep and it could not be kept
    $data = Join-Path $lite 'data'
    if (-not (Test-Path -LiteralPath $data)) { return $true }
    $own = @(Get-ChildItem -LiteralPath $data -Recurse -File -Force -ErrorAction SilentlyContinue | Where-Object {
        $_.FullName.Substring($data.Length + 1) -notmatch '^(presets_builtin\.json|qr\.png|window\.state|webview\\.*)$' })
    if (-not $own.Count) { return $true }
    $keep = $new
    if (Has $new '.git') { $keep = Join-Path $new 'data' }           # never beside the code of a checkout
    $zip = Join-Path $keep 'Hellrider Lite - saved data.zip'
    $n = 2
    while (Test-Path -LiteralPath $zip) { $zip = Join-Path $keep "Hellrider Lite - saved data ($n).zip"; $n++ }
    try {
        Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem
        $z = [IO.Compression.ZipFile]::Open($zip, [IO.Compression.ZipArchiveMode]::Create)
        try {
            foreach ($f in $own) {
                $name = 'data/' + $f.FullName.Substring($data.Length + 1).Replace('\', '/')
                [void][IO.Compression.ZipFileExtensions]::CreateEntryFromFile($z, $f.FullName, $name)
            }
        } finally { $z.Dispose() }
        Write-Host "   What you made in it is kept in $zip"
        return $true
    } catch {
        Remove-Item -LiteralPath $zip -Force -ErrorAction SilentlyContinue
        Write-Host "   Its voices, sounds and settings could not be put in a zip ($($_.Exception.Message))," -ForegroundColor Yellow
        Write-Host '   so the folder is left where it is.' -ForegroundColor Yellow
        return $false
    }
}

function Remove-Lite($lite, [switch]$Copied) {
    if (-not (Is-Lite $lite)) { return }
    Write-Host " Removing Hellrider Lite from $lite ..."
    Stop-Lite $lite
    if (-not $Copied -and -not (Save-LiteData $lite)) { return }
    foreach ($e in @(Find-StartEntries | Where-Object { Inside $_.Dir $lite })) {
        try {
            if ($e.Kind -eq 'Task') { Unregister-ScheduledTask -TaskName $e.Item -Confirm:$false -ErrorAction Stop }
            elseif (Test-Path -LiteralPath $e.Item) { Remove-Item -LiteralPath $e.Item -Force -ErrorAction Stop }
        } catch { Write-Host "   Could not remove $($e.Item): $($_.Exception.Message)" -ForegroundColor Yellow }
    }
    # only what Lite brought or made there; anything else in the folder stays
    $known = '^(app|static|data|docs|logs|samples|tools|bin|\.venv|previous-version|__pycache__|install\.bat|run\.bat|' +
             'update\.bat|lite\.flag|README\.md|START HERE\.txt|requirements\.txt|LICENSES\.txt|CHANGELOG\.md)$'
    $left = @(); $stuck = ''
    foreach ($i in @(Get-ChildItem -LiteralPath $lite -Force)) {
        if ($i.Name -notmatch $known) { $left += $i.Name; continue }
        try { Remove-Item -LiteralPath $i.FullName -Recurse -Force -ErrorAction Stop } catch { $stuck = $_.Exception.Message }
    }
    if ($stuck) {
        Write-Host "   Not all of it could be removed ($stuck)." -ForegroundColor Yellow
        Write-Host '   Close what is open in that folder and delete it yourself.' -ForegroundColor Yellow
    } elseif ($left.Count) {
        Write-Host "   Removed. Left in the folder, as they are not Hellrider's: $($left -join ', ')"
    } else {
        Remove-Item -LiteralPath $lite -Force -ErrorAction SilentlyContinue
        if (Test-Path -LiteralPath $lite) { Write-Host "   Removed. The empty folder $lite can go once this window is closed." }
        else { Write-Host '   Removed.' }
    }
}

# ---- moving --------------------------------------------------------------------------------
function Install-New($dir) {             # its own .venv with the parts it needs
    $bat = Join-Path $dir 'install.bat'
    if (-not (Test-Path -LiteralPath $bat)) { return $false }
    & $bat -y | Out-Host
    ($LASTEXITCODE -eq 0) -and (Is-Installed $dir)
}
$notMoved = '^(presets_builtin\.json|qr\.png|webview(\\.*)?|.*\.tmp|.*\.corrupt-.*)$'    # the new version's own, or made anew
function Copy-Settings($from, $to) {    # data\ and samples\: what you made
    foreach ($part in 'data', 'samples') {
        $src = Join-Path $from $part
        if (-not (Test-Path -LiteralPath $src)) { continue }
        foreach ($f in @(Get-ChildItem -LiteralPath $src -Recurse -File -Force)) {
            $rel = $f.FullName.Substring($src.Length + 1)
            if ($part -eq 'data' -and $rel -match $notMoved) { continue }
            $dst = Join-Path (Join-Path $to $part) $rel
            [void][IO.Directory]::CreateDirectory((Split-Path $dst))
            Copy-Item -LiteralPath $f.FullName -Destination $dst -Force
        }
    }
}
function Swap([string]$text, $from, $to) {     # the old folder's path -> the new one's
    if (-not $text) { return $text }
    [regex]::Replace($text, [regex]::Escape($from) + '(?=\\|"|,|\s|$)', $to.Replace('$', '$$'), 'IgnoreCase')
}
function Move-StartEntries($from, $to) {        # what started the old one starts the new one
    $shell = New-Object -ComObject WScript.Shell
    $desk = $false
    foreach ($e in @(Find-StartEntries)) {
        if ($e.Kind -eq 'Desktop' -and (Same $e.Dir $to)) { $desk = $true; continue }
        if (-not (Same $e.Dir $from)) { continue }
        try {
            if ($e.Kind -eq 'Task') {
                $t = Get-ScheduledTask -TaskPath '\' -TaskName $e.Item -ErrorAction Stop
                $acts = foreach ($a in @($t.Actions)) {
                    $how = @{ Execute = (Swap $a.Execute $from $to) }
                    if ($a.Arguments) { $how.Argument = Swap $a.Arguments $from $to }
                    if ($a.WorkingDirectory) { $how.WorkingDirectory = Swap $a.WorkingDirectory $from $to }
                    New-ScheduledTaskAction @how
                }
                [void](Set-ScheduledTask -TaskPath '\' -TaskName $e.Item -Action $acts -ErrorAction Stop)
            } elseif ($e.Item -match '\.lnk$') {
                $l = $shell.CreateShortcut($e.Item)
                $l.TargetPath = Swap $l.TargetPath $from $to
                $l.Arguments = Swap $l.Arguments $from $to
                $l.WorkingDirectory = Swap $l.WorkingDirectory $from $to
                $l.IconLocation = Swap $l.IconLocation $from $to
                $l.Save()
                if ($e.Kind -eq 'Desktop') { $desk = $true }
            } else {
                [IO.File]::WriteAllText($e.Item, (Swap ([IO.File]::ReadAllText($e.Item)) $from $to), [Text.Encoding]::Default)
            }
        } catch {
            Write-Host "   Could not move $($e.Item) to the new version: $($_.Exception.Message)" -ForegroundColor Yellow
            if ($e.Kind -in 'Task', 'Startup') { Write-Host '   To start Hellrider with Windows: Settings, Start with Windows (off and on).' -ForegroundColor Yellow }
        }
    }
    if (-not $desk) {                   # the new folder needs a way in
        try {
            $folder = Place 'Desktop'
            [void][IO.Directory]::CreateDirectory($folder)
            $link = Join-Path $folder 'Hellrider.lnk'; $n = 2
            while (Test-Path -LiteralPath $link) { $link = Join-Path $folder "Hellrider $n.lnk"; $n++ }
            $l = $shell.CreateShortcut($link)
            $l.TargetPath = Join-Path $to 'run.bat'; $l.WorkingDirectory = $to; $l.WindowStyle = 7
            if (Has $to 'static\icon.ico') { $l.IconLocation = Join-Path $to 'static\icon.ico' }
            $l.Save()
            Write-Host "   A shortcut on the desktop starts it: $(Split-Path $link -Leaf)"
        } catch { Write-Host "   No desktop shortcut ($($_.Exception.Message)). Start it with run.bat in $to." -ForegroundColor Yellow }
    }
}
function Start-Hellrider($dir) {
    $bat = Join-Path $dir 'run.bat'
    if ($admin) {       # Hellrider itself must not run as administrator: Explorer starts it as you
        Start-Process explorer.exe -ArgumentList "`"$bat`""
        return $true
    }
    & $bat | Out-Host
    return ($LASTEXITCODE -eq 0)
}
function Stop-Hellrider($dir, [int]$port) {     # -> whether it is stopped
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $here 'tools\stop.ps1') -Port $port -Root $dir | Out-Host
    -not @(Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue).Count
}

$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator) -and -not $LookIn

try {
    Write-Host ''
    Write-Host ' Hellrider - update'
    Write-Host ''

    # ---- the new version: this folder, or the zip / folder dragged on update.bat
    $new = $here
    $zipped = $false
    if ($From) {
        if (-not (Test-Path -LiteralPath $From)) { Fail "There is nothing at $From" }
        $new = (Resolve-Path -LiteralPath $From).Path.TrimEnd('\')
        if (Test-Path -LiteralPath $new -PathType Leaf) {
            if ($new -notmatch '\.zip$') { Fail 'That is not a Hellrider zip.' }
            $script:temp = Join-Path $env:TEMP ('hellrider-update-' + [guid]::NewGuid().ToString('N'))
            # not Expand-Archive: with PowerShell 7 on the PC, this one can get that one's module, which fails here
            Add-Type -AssemblyName System.IO.Compression.FileSystem
            [IO.Compression.ZipFile]::ExtractToDirectory($new, $script:temp)
            $new = $script:temp
            $zipped = $true
        }
        if (-not (Is-Hellrider $new)) {  # one folder down, as in our zips
            $new = @(Get-ChildItem -LiteralPath $new -Directory | Where-Object { Is-Hellrider $_.FullName } |
                     Select-Object -First 1 | ForEach-Object { $_.FullName })[0]
        }
        if (-not $new) { Fail 'There is no Hellrider in there.' }
        $new = (Get-Item -LiteralPath $new -Force).FullName.TrimEnd('\')
    }
    if (Has $new 'lite.flag') {
        Fail 'This is Hellrider Lite, which is no more. Use update.bat from the full Hellrider zip: it takes over from Lite. Nothing was changed.'
    }

    # ---- the installed one
    if ($To) { $old = $To }
    elseif ((Is-Installed $here) -and ($From -or (Has $here 'data\settings.json'))) { $old = $here }
    else {                               # the full Hellrider first; else a Lite
        $found = @(@(Find-Running) + @(Find-Shortcuts) | Where-Object { (Is-Installed $_) -and -not (Same $_ $new) })
        $old = @(@($found | Where-Object { -not (Has $_ 'lite.flag') }) + $found)[0]
    }
    if (-not $old -and -not $NoPause) {
        Write-Host ' Hellrider is not running and has no shortcut on the desktop.'
        $old = (Read-Host ' Drag the folder it is installed in onto this window and press Enter').Trim().Trim('"')
    }
    if (-not $old) { Fail 'No installed Hellrider found to take the settings from. Start it, then run update.bat again. For a first install, run install.bat.' }
    if (-not (Is-Installed $old)) { Fail "There is no installed Hellrider in $old. For a first install, run install.bat." }
    $old = (Get-Item -LiteralPath $old -Force).FullName.TrimEnd('\')

    $lite = Has $old 'lite.flag'
    $oldVer = Get-HellriderVersion $old
    $ver = Get-HellriderVersion $new
    $port = 8787
    try { $n = [int]([IO.File]::ReadAllText((Join-Path $old 'data\settings.json')) | ConvertFrom-Json).port; if ($n) { $port = $n } } catch {}
    $restartOnly = Same $new $old
    $dest = $new
    if ($zipped) {                       # unpacked beside the installed one, to stay
        $dest = Join-Path (Split-Path $old) "Hellrider $ver"; $n = 2
        while (Test-Path -LiteralPath $dest) { $dest = Join-Path (Split-Path $old) "Hellrider $ver ($n)"; $n++ }
    }
    if (-not $restartOnly -and (Inside $old $dest)) { Fail 'The new version is in a folder inside the old one. Unzip it somewhere else.' }

    Write-Host " Installed:  $oldVer  in $old"
    if ($restartOnly) { Write-Host ' This only restarts Hellrider. For a new version: unzip it and run update.bat in there.' }
    else {
        Write-Host " New:        $ver  in $dest"
        Write-Host ' Your voices, sounds and settings come along. The old folder is not changed.'
    }
    if ($lite) { Write-Host ' That is Hellrider Lite: once the new one runs, Lite is removed.' }
    Write-Host ' Looking for Hellrider Lite elsewhere on this PC ...'
    $entries = @(Find-StartEntries)
    $others = @(Find-Lite | Select-Object -Unique | Where-Object { -not (Same $_ $old) })
    foreach ($l in $others) { Write-Host " Hellrider Lite in $l goes." }
    if (-not $others.Count) { Write-Host ' None.' }
    Write-Host ''
    if ($DryRun) { Finish 0 }

    if (-not $restartOnly -and $ver -lt $oldVer) {
        if ($NoPause) { Fail 'That is an older version. Nothing was changed.' }
        if ((Read-Host " $ver is OLDER than what you have. Type yes to go back to it") -ne 'yes') { Fail 'Nothing was changed.' }
    }
    if (-not $restartOnly) {             # all of this while the old one still plays
        if ($zipped) {
            Copy-Item -LiteralPath $new -Destination $dest -Recurse
            $new = $dest
        }
        Get-ChildItem -LiteralPath $new -Recurse -File -Force | Unblock-File -ErrorAction SilentlyContinue   # or Windows asks about run.bat at every start
        Write-Host ' Installing the new version (this can take a few minutes) ...'
        if (-not (Install-New $new)) { Fail "The new version could not be installed (see above). Hellrider $oldVer is as it was." }
        Write-Host ''
    }

    foreach ($l in $others) { Remove-Lite $l }
    if ($others.Count) { Write-Host '' }

    Write-Host ' Stopping Hellrider. Your voice in Discord is gone until it is back.'
    if (-not (Stop-Hellrider $old $port)) {
        Fail "Hellrider would not stop. Right-click update.bat and choose Run as administrator. Hellrider $oldVer is as it was."
    }
    if ($restartOnly) {
        if (-not (Start-Hellrider $old)) { Fail 'Hellrider did not start.' }
        Write-Host ' Done.' -ForegroundColor Green
        Finish 0
    }

    $trouble = ''
    try {
        Write-Host ' Bringing your voices, sounds and settings along ...'
        Copy-Settings $old $new
    } catch { $trouble = "$($_.Exception.Message)" }
    if (-not $trouble -and -not (Start-Hellrider $new)) {
        $trouble = "Version $ver did not start."
        [void](Stop-Hellrider $new $port)
    }
    if ($trouble) {
        Write-Host ''
        Write-Host " $trouble" -ForegroundColor Red
        Write-Host " Starting $oldVer again ..."
        if (Start-Hellrider $old) { Fail "The update did not work; $oldVer is running again." }
        Fail "The update did not work, and $oldVer did not start either. See logs\hellrider.log in $old."
    }
    Move-StartEntries $old $new
    if ($lite) { Remove-Lite $old -Copied }
    Write-Host ''
    Write-Host " Hellrider $ver is running from $new, with your voices, sounds and settings." -ForegroundColor Green
    if (-not $lite) { Write-Host " The old version is still in $old. Once the new one works, you can delete that folder." }
    Finish 0
} catch {
    Fail "Something went wrong: $($_.Exception.Message)"
}
