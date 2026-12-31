# Mod-Borderlands3

Sean's personal Borderlands 3 mods, for playing the story without the chores. They're Python mods that run on the [bl-sdk Oak Mod Manager](https://github.com/bl-sdk/oak-mod-manager) (made with v1.11).

| Mod | What it does |
|---|---|
| **Map Reveal** | Clears the map fog, shows crew challenges and Eridian writings, and unlocks the fast travel stations when you load into a map. The big map opens zoomed out. F7 runs it again. |
| **Mission Markers** | Shows the markers for all your active missions at once, on the big map, the minimap and in the world. Each mission has its own colour. |
| **Save History** | Saves every 5 minutes, when you enter a map and when your mission changes, and keeps a copy of every save so you can go back and redo something. F6 saves a copy now. |
| **Driving Zoom** | Zooms the minimap out while you're in a vehicle. On foot, hold Left Alt and scroll to zoom it yourself. |
| **Quick Travel** | Skips the 6.5-second purple tunnel when you fast travel. Loading screens between maps are not affected. |
| **Unlimited Boost** | Boost never runs out in the vehicle you're in. |
| **Skip Dialogue** | Press Y while someone is talking to jump to the next subtitle. |
| **Unlimited Eridium** | Gives you 100,000 Eridium, and tops it back up when you have less than half of that. It stays with your character, even if you turn the mod off. |
| **Unlimited Keys** | Gives you 999 golden keys and 999 diamond keys, and tops them back up when you have less than half. The game shares keys between all your characters. |
| **Unlimited Money** | Gives you $100,000,000, and tops it back up when you have less than half of that. It stays with your character, even if you turn the mod off. |
| **Lucky Slots** | Every spin on a slot machine wins the prize you chose for that machine in the Mods menu. It starts on legendaries. The Claptrap machine can also give only Seein' Dead, Zane's class mod from the Handsome Jackpot DLC, with random or the best rolls. Or pick one of 45 weapons, grenades, shields and artifacts (a type, then the item), and every machine gives that, with the best rolls and anointment for Zane. |
| **DPS Tracker** | Shows your damage per second above the XP bar. After a fight it dims and shows that fight's average. |
| **Chest Ammo** | Chests and other containers are more likely to have ammo for the weapon you're holding when you open them, or the ammo you're lowest on when that's full. |
| **Tougher Enemies** | Gives enemies and bosses 10 times their normal health, or 2 to 30 times. Your own health and Zane's clone are unaffected. |
| **Critical Text** | Makes the word CRITICAL on critical hits half its size, or any size down to hidden. RESIST and IMMUNE share its size, so they change with it. The damage numbers stay as they are. |

Each one can be turned on and off on its own in the game's Mods menu, which also has their settings.

## Installing

1. Install the [Oak Mod Manager](https://github.com/bl-sdk/oak-mod-manager) into the game's folder (the one with `OakGame` in it).
2. Copy the folders of the mods you want into the game's `sdk_mods` folder.
3. Start the game, open **Mods** in the menu and turn them on.

Or let the script do steps 2 and 3: put the path of the game's folder in a file called `game-path.txt` next to `deploy.ps1`, then run

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File deploy.ps1
```

It also puts Save History's restore tool in place. Back up your saves before trying any mod.

## Mission Markers

The main mission is an orange diamond. Side missions are pink, lime, purple and yellow diamonds, then the same colours as circles, squares and triangles, so 16 side missions all look different on the big map and the minimap. The tracked mission's icon is bigger, with a white edge.

- Missions that continue on another map are marked at the exit that leads there. Several at one exit are placed side by side.
- On the minimap, the closest marker is the biggest. "Size by distance" turns that off.
- "Show in the world" turns off the markers you see while walking around.
- The markers for starting a DLC are hidden. "Hide DLC mission offers" brings them back.
- The markers for repeating a mission you've finished are hidden, and "Hide repeatable missions" brings them back. Arenas and raids are marked until you've finished them once.
- Your own arrow is bigger on both maps. "Your arrow's size" sets how much.
- The game's missions are only read, never changed.

`logic.py` decides what to show and has no game code in it, so it can be tested on its own. `make_icons.py` redraws the icons (needs Pillow).

## Skip Dialogue

- A long line is shown as several subtitles, and each press moves the voice to the next one. On the last one it goes to the next person's line.
- Conversations are never cancelled, so missions that wait for them still continue.
- Y is also the game's text chat key. The mod only takes it while someone is talking or their subtitle is still up. It can be changed in the Mods menu.
- Cinematics are not affected: they use their own sound.

## Going back to an earlier save

The copies are zips in `Documents\My Games\Borderlands 3 Save History`. The mod never deletes any. To go back:

1. Quit the game.
2. Double-click `Restore Borderlands 3 Save.cmd` in that folder and pick a copy.

Your current save is copied first, so a restore can be undone. Only the character is put back: the bank and settings stay as they are.

## Tests

They run the mods against a small pretend game, so Borderlands 3 isn't needed:

```powershell
Get-ChildItem tests\test_*.py | ForEach-Object { python $_.FullName }
```

`test_save_history.py` also runs the restore script, so it needs Windows.

## Good to know

- Tougher Enemies also makes allies with an enemy-style health bar, such as Lilith, tougher.
- Only played in single player. Co-op is untested.
- Not tried with every map, vehicle or DLC.

## Credits

- The [bl-sdk](https://github.com/bl-sdk) team, for the SDK and mod manager.
- Map Reveal's fog values come from Novenic's "Map Defogger", and its challenge icons follow Apocalyptech's "Always Visible Challenge Icons", both in [bl3mods](https://github.com/BLCM/bl3mods) (CC BY-SA 4.0).

Not affiliated with Gearbox or 2K.
