# Copies the mods into the game, and the restore tool into the save history folder.
$ErrorActionPreference = 'Stop'
# The game's folder (the one with OakGame in it) goes in game-path.txt, which isn't in the repo.
$pathFile = Join-Path $PSScriptRoot 'game-path.txt'
if (-not (Test-Path $pathFile)) { throw "Put your Borderlands 3 folder in $pathFile, for example: C:\Games\Borderlands3" }
$mods = Join-Path (Get-Content $pathFile -TotalCount 1).Trim() 'sdk_mods'
$history = Join-Path $env:USERPROFILE 'Documents\My Games\Borderlands 3 Save History'

# The game reads mods only when it starts, so copying while it runs is safe.
if (Get-Process Borderlands3 -ErrorAction SilentlyContinue) { 'Game is running: restart it to load this version.' }
if (-not (Test-Path $mods)) { throw "SDK not found at $mods" }

foreach ($name in 'map_reveal', 'save_history', 'driving_zoom', 'mission_markers', 'quick_travel', 'unlimited_boost', 'skip_dialogue', 'unlimited_eridium', 'unlimited_keys', 'lucky_slots', 'unlimited_money', 'dps_tracker', 'chest_ammo', 'tougher_enemies', 'critical_text') {
    $target = Join-Path $mods $name
    New-Item -ItemType Directory -Force $target | Out-Null
    Copy-Item "$PSScriptRoot\$name\*.py", "$PSScriptRoot\$name\pyproject.toml" $target -Force
    if (Test-Path "$PSScriptRoot\$name\icons") { Copy-Item "$PSScriptRoot\$name\icons" $target -Recurse -Force }

    # Turn the mod on the first time. Later, keep whatever was chosen in the Mods menu.
    $settings = Join-Path $mods "settings\$name.json"
    if (-not (Test-Path $settings)) { [IO.File]::WriteAllText($settings, '{"enabled": true}') }
    "Deployed $name"
}

New-Item -ItemType Directory -Force $history | Out-Null
Copy-Item "$PSScriptRoot\restore\*" $history -Force
"Restore tool is in $history"
