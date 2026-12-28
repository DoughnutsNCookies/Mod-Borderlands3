# Go back to an earlier Borderlands 3 save, using the copies the Save History mod made.
# Double-click "Restore Borderlands 3 Save.cmd" next to this file, pick a copy and click OK.
# Your current save is copied first ("before restore"), so a restore can always be undone.
# Only the character is put back. The bank, settings and other shared things stay as they are now.
param(
    [string]$Pick,      # optional: a copy's file name, to skip the picker window
    [string]$SaveRoot,  # optional: another save folder, used for testing
    [switch]$SkipGameCheck
)

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem, System.Windows.Forms
$history = $PSScriptRoot
if (-not $SaveRoot) { $SaveRoot = Join-Path (Split-Path $history -Parent) 'Borderlands 3\Saved\SaveGames' }

function Show-Box($text, $buttons = 'OK', $icon = 'Information') {
    [System.Windows.Forms.MessageBox]::Show($text, 'Restore Borderlands 3 save', $buttons, $icon)
}

function Read-Note($zipPath) {
    $note = @{}
    $zip = [IO.Compression.ZipFile]::OpenRead($zipPath)
    try {
        $entry = $zip.GetEntry('_snapshot.txt')
        if ($entry) {
            $reader = New-Object IO.StreamReader($entry.Open(), [Text.Encoding]::UTF8)
            try {
                while ($null -ne ($line = $reader.ReadLine())) {
                    $key, $value = $line -split '=', 2
                    $note[$key] = $value
                }
            } finally { $reader.Dispose() }
        }
    } finally { $zip.Dispose() }
    $note
}

# The first version of the mod stored some copies as quick.sav. Those belong to the character file
# that starts with the same (scrambled) character ID.
function Get-CharacterKey($bytes) {
    $text = [Text.Encoding]::GetEncoding(28591).GetString($bytes, 0, [Math]::Min(8192, $bytes.Length))
    $start = $text.IndexOf("OakSaveGame`0") + 16
    "$($bytes[$start]) $($bytes[$start + 1])"
}
function Get-TargetFile($zipPath, $file) {
    if ([IO.Path]::GetFileName($file) -ne 'quick.sav') { return $file }
    $zip = [IO.Compression.ZipFile]::OpenRead($zipPath)
    try {
        $memory = New-Object IO.MemoryStream
        $stream = $zip.GetEntry($file).Open()
        try { $stream.CopyTo($memory) } finally { $stream.Dispose() }
    } finally { $zip.Dispose() }
    $key = Get-CharacterKey $memory.ToArray()
    $folder = $file.Substring(0, $file.LastIndexOf('/'))
    foreach ($save in Get-ChildItem -LiteralPath (Join-Path $SaveRoot $folder) -Filter *.sav) {
        if ($save.BaseName -match '^[0-9a-f]+$' -and (Get-CharacterKey ([IO.File]::ReadAllBytes($save.FullName))) -eq $key) {
            return "$folder/$($save.Name)"
        }
    }
    throw 'No character matches this copy.'
}

if (-not $SkipGameCheck -and (Get-Process -Name Borderlands3 -ErrorAction SilentlyContinue)) {
    Show-Box 'Borderlands 3 is still running. Quit to desktop first, then run this again.' 'OK' 'Warning' | Out-Null
    exit 1
}

$rows = foreach ($file in Get-ChildItem -LiteralPath $history -Filter *.zip | Sort-Object Name -Descending) {
    try { $note = Read-Note $file.FullName } catch { continue }   # skip a damaged copy
    if (-not $note.file) { continue }
    [pscustomobject]@{
        When      = $note.time
        Level     = $note.level
        Map       = $note.map
        Mission   = $note.mission
        Why       = $note.reason
        Character = 'slot ' + [IO.Path]::GetFileNameWithoutExtension($note.file)
        File      = $file.Name
    }
}
if (-not $rows) {
    Show-Box "There are no save copies yet in:`n$history" | Out-Null
    exit 0
}

if ($Pick) { $choice = $rows | Where-Object File -eq $Pick | Select-Object -First 1 }
else { $choice = $rows | Out-GridView -Title 'Pick the save to go back to (newest first), then click OK' -OutputMode Single }
if (-not $choice) { exit 0 }

if (-not $Pick) {
    $answer = Show-Box ("Go back to this save?`n`n$($choice.When)`nLevel $($choice.Level)   $($choice.Map)`n$($choice.Mission)`n`n" +
        'Your current save is copied first, so you can undo this.') 'OKCancel' 'Question'
    if ($answer -ne 'OK') { exit 0 }
}

$chosen = Join-Path $history $choice.File
$note = Read-Note $chosen
$targetFile = Get-TargetFile $chosen $note.file
$target = Join-Path $SaveRoot $targetFile.Replace('/', '\')

# 1. Keep the current save.
if (Test-Path -LiteralPath $target) {
    $now = Get-Date
    $slot = [IO.Path]::GetFileNameWithoutExtension($target)
    $safety = Join-Path $history "$($now.ToString('yyyy-MM-dd_HH-mm-ss')) - slot $slot - before restore.zip"
    $zip = [IO.Compression.ZipFile]::Open($safety, 'Create')
    try {
        [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, $target, $targetFile) | Out-Null
        $shared = Join-Path (Split-Path $target) 'profile.sav'
        if (Test-Path -LiteralPath $shared) {
            [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, $shared, ((Split-Path $targetFile).Replace('\', '/') + '/profile.sav')) | Out-Null
        }
        $writer = New-Object IO.StreamWriter($zip.CreateEntry('_snapshot.txt').Open())
        try {
            $writer.WriteLine('reason=before restore')
            $writer.WriteLine("time=$($now.ToString('yyyy-MM-dd HH:mm:ss'))")
            $writer.WriteLine("file=$targetFile")
            $writer.WriteLine("sha256=$((Get-FileHash -LiteralPath $target).Hash.ToLower())")
        } finally { $writer.Dispose() }
    } finally { $zip.Dispose() }
}

# 2. Unpack next to the save, check it, then swap it in.
$incoming = "$target.restoring"
New-Item -ItemType Directory -Force (Split-Path $target) | Out-Null
$zip = [IO.Compression.ZipFile]::OpenRead($chosen)
try { [IO.Compression.ZipFileExtensions]::ExtractToFile($zip.GetEntry($note.file), $incoming, $true) } finally { $zip.Dispose() }
if ((Get-FileHash -LiteralPath $incoming).Hash -ne $note.sha256) {
    Remove-Item -LiteralPath $incoming
    if (-not $Pick) { Show-Box 'That copy is damaged, so nothing was changed. Pick another one.' 'OK' 'Error' | Out-Null }
    Write-Output 'Damaged copy, nothing changed'
    exit 1
}
Move-Item -LiteralPath $incoming -Destination $target -Force

if (-not $Pick) { Show-Box "Done. You're back to $($choice.When).`n`nStart the game and continue as usual." | Out-Null }
Write-Output "Restored $($choice.File)"
