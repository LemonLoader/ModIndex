# LemonLoader mod index

Tells the [LemonLoader installer](https://github.com/LemonLoader/MelonLoaderInstaller) where each game's mods come from.
There is one file per game in [`games`](games). Every push to `main`, and a schedule every six hours, looks up the
latest version of every mod and publishes the result to GitHub Pages, which is what the installer reads.

## Changing something

Edit the game's file and open a pull request. VS Code completes and checks the fields as you type.

```json
{
  "$schema": "../schema/game.schema.json",
  "name": "Some Game",
  "packages": ["com.company.somegame"],
  "sources": [
    { "id": "ts", "type": "thunderstore", "community": "some-game", "excludeCategories": ["PC Only"] },
    { "id": "coolmod", "type": "github", "repo": "someone/CoolMod", "asset": "Android.*\\.zip$" }
  ],
  "lemonVersion": "nightly",
  "patchWarnings": ["Online play doesn't work after patching."],
  "plugins": [
    { "repo": "someone/SomeGamePatch", "name": "Controller fix", "description": "Makes controllers work in menus." }
  ],
  "ignoreDependencies": ["LavaGang-MelonLoader"],
  "mods": {
    "coolmod:someone/CoolMod": {
      "featured": true,
      "dependsOn": ["ts:Author-SomeLibrary"],
      "warnings": [
        { "text": "Crashes when opening the shop.", "gameVersions": ">=1.4" },
        { "level": "block", "text": "Doesn't work on phones.", "platforms": ["phone"] }
      ]
    }
  }
}
```

- **Mod IDs** are the source's `id`, a colon, and `Author-Name` (Thunderstore) or `owner/repo` (GitHub). Don't change a
  source's `id` later: installed mods are remembered by it.
- **`mods`** is only for extras. Everything in a source is listed without it.
- **Versions** are always the latest, including for dependencies.
- **`lemonVersion`** is the LemonLoader version the installer patches in by default: a release tag (`"0.6.5.1"`),
  `"nightly"` for the latest nightly, or `"nightly:some-branch"` for the latest one of a branch. Leave it out for the
  latest release. Users can still pick another version.
- **One specific nightly** is `"nightly:#12"` (the number of its Actions run) or `"nightly:ad14b70"` (its commit, at least
  7 characters). GitHub deletes nightlies after 90 days, and patching fails after that until this is changed. The build
  warns about it.
- **`patchWarnings`** are shown when the game is selected for patching. Use a mod's `warnings` for problems with that mod.
- **`plugins`** are GitHub repositories with an installer plugin (a custom patch) as a `.dll` in their latest release.
  They're recommended under Advanced options in the Patcher tab, and only downloaded when the user adds them. They run code
  inside the installer, so only list ones you trust. `asset` picks the file if a release has several.
- **`sources`** can be left out if a game only needs `lemonVersion`, `patchWarnings` or `plugins`.
- **`replacedBy`** is for mods that moved: anything depending on the old one gets the new one.
- **`warnings`** have a `level`: `info` is only shown, `warning` (the default) asks before installing, `block` prevents it.
- **`root`** picks the folder to install from when a download has versions for several games and the installer can't tell.

All fields are described in [`schema/game.schema.json`](schema/game.schema.json).

## Trying it locally

```
pip install -r requirements.txt
python build.py
```

This writes `_site`. In the installer, open a game's mod sources, add that folder under **Mod indexes** and turn
LemonLoader's own index off, so only your copy is used.

## Running your own index

The installer can use more indexes next to this one. Fork this repository, replace the files in `games`, set up Pages as
below, and add its address (`https://you.github.io/ModIndex/`) under **Mod indexes**.

- An index can add sources to a game that's already here, or warnings and dependencies to its mods.
- Where indexes disagree, LemonLoader's wins, then the ones added first. Warnings and dependencies add up.
- `lemonVersion` comes from the first index that sets one. `patchWarnings` and `plugins` from all of them are used.
- A source that several indexes have is only used once, even if its `id` differs.

## Setting up the repository

In Settings > Pages, set the source to **GitHub Actions**. GitHub turns the schedule off after 60 days without a commit;
the installer then asks the sources directly until it is turned back on in the Actions tab.
