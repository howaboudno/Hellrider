# Hellrider-Setup.exe asks: where is the Hellrider in use now? Writes the folder
# to -Out (nothing when there is none). Looks at what runs, then at the logon
# task, then at the desktop shortcut. Only reads.
param([string]$Out, [string]$Not = '')
$found = @()
foreach ($p in @(Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'")) {
    if ("$($p.CommandLine)" -match 'app\.main' -and "$($p.CommandLine)" -notmatch '\s--data\s' -and
        "$($p.CommandLine)" -match '--root\s+"?([^"]+?)"?(\s+--|\s*$)') { $found += $Matches[1] }
}
foreach ($a in @((Get-ScheduledTask -TaskPath '\' -TaskName 'Hellrider' -ErrorAction SilentlyContinue).Actions)) {
    if ("$($a.Arguments)" -match '"?([^"]+?)\\tools\\boot\.pyw') { $found += $Matches[1] }
    elseif ("$($a.Execute)" -match '^"?(.*)\\Hellrider\.exe"?$') { $found += $Matches[1] }
}
$link = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Hellrider.lnk'
if (Test-Path -LiteralPath $link) {
    $t = (New-Object -ComObject WScript.Shell).CreateShortcut($link).TargetPath
    if ($t -match '^(.*)\\(run\.bat|Hellrider\.exe)$') { $found += $Matches[1] }
}
$answer = ''
foreach ($f in $found) {
    try { $f = [IO.Path]::GetFullPath($f).TrimEnd('\') } catch { continue }
    if ($f -match '^(.*)\\versions\\[^\\]+$') { $f = $Matches[1] }
    if ($Not -and $f -ieq $Not.TrimEnd('\')) { continue }
    if (Test-Path -LiteralPath (Join-Path $f 'data\settings.json')) { $answer = $f; break }
}
[IO.File]::WriteAllText($Out, $answer, (New-Object Text.UTF8Encoding($false)))
