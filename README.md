# Yamlist GUI

A desktop app for converting Super Smash Bros. Ultimate `motion_list` files between **BIN** and **YML**.

This is a GUI wrapper around the original [`yamlist`](https://github.com/ultimate-research/motion_lib) command-line tool.

![BIN to YML](docs/bin-to-yml.png)

## Download

Grab the latest `Yamlist.exe` from the [Releases](../../releases) page. No Python install is required.

The exe already includes `yamlist.exe` and `Labels.txt`.

## Features

- Convert **BIN → YML** (disassemble) and **YML → BIN** (assemble)
- Separate input/output paths for each mode, so BIN and YML files stay independent
- Bundled labels list with a built-in editor (save or reset to default)
- When assembling YML → BIN, new motion/script/animation names are added to the labels list automatically
- Auto-suggested output filenames
- Status log with success and error output

## Screenshots

**BIN → YML**

![BIN to YML conversion](docs/bin-to-yml.png)

**YML → BIN**

![YML to BIN conversion](docs/yml-to-bin.png)

**Labels editor**

![Labels editor](docs/labels-editor.png)

## Usage

1. Open `Yamlist.exe`
2. Choose a conversion mode:
   - **BIN → YML** to decompile a `motion_list.bin`
   - **YML → BIN** to compile a `motion_list.yml`
3. Browse for the input file. The output path is filled in automatically, and you can change it.
4. For BIN → YML, edit labels if you need custom names.
5. Click **Convert**

## Run from source

Requires Python 3.6+ with tkinter (included with most Windows Python installs).

```
python yamlist_gui.py
```

`yamlist.exe` and `Labels.txt` must sit next to the script.

To rebuild the exe:

```
.\build.ps1
```

## Credits

This GUI would not exist without the original **yamlist** tool.

- **[yamlist](https://github.com/ultimate-research/motion_lib)** by [benhall-7](https://github.com/benhall-7) and [ultimate-research](https://github.com/ultimate-research) — the CLI (`yamlist.exe`) that actually converts motion lists
- **[param-labels](https://github.com/ultimate-research/param-labels)** — source of the bundled `Labels.txt` motion list names

Yamlist GUI is a frontend only. All BIN/YML conversion is done by `yamlist.exe` from [ultimate-research/motion_lib](https://github.com/ultimate-research/motion_lib).
