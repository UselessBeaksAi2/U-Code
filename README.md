<img src="favicon.ico" alt="U-Code icon" width="72" height="72">

# U-Code

U-Code is a coding agent that runs in your terminal. It reads and changes files in your project. After a build, it tests its own work and starts test and security subagents.

## Download

The Download can be found on our [site](https://code.useless.best).

<details>
<summary><b>Windows</b>: <code>U-Code.exe</code></summary>

1. Download [U-Code.exe](https://code.useless.best). You can keep it in your Downloads folder.
2. Open a terminal in your project folder.
3. Run the file with its full path. For example:

```powershell
C:\Users\you\Downloads\U-Code.exe
```

If Windows shows a SmartScreen warning, select **More info** and then **Run anyway**. The file is not signed.
</details>

<details>
<summary><b>macOS and Linux</b>: <code>U-Code</code></summary>

This one file runs on macOS and Linux. It needs Python 3.10 or newer.

1. Download [U-Code](https://code.useless.best). You can keep it in your Downloads folder.
2. Make the file runnable one time:

```bash
chmod +x ~/Downloads/U-Code
```

3. Open a terminal in your project folder and run the file with its full path:

```bash
~/Downloads/U-Code
```
</details>

## Start

1. Type `/onboarding` and follow the steps. Pick a provider and add your API key.
2. Go to your project folder with `/cd <path>`, or start U-Code in that folder.
3. Type what you want to build.

Type `/help` to see all commands. Type `/exit` to leave.

<details>
<summary><b>Useful commands</b></summary>

| Command | What it does |
| --- | --- |
| `/onboarding` | Add an AI provider and an API key |
| `/polish` | Test and improve the last build (`/polish now` runs it at once) |
| `/preview` | Open the website in your browser (`/preview shots` opens the screenshots) |
| `/buildmode` | Switch between plan mode and build mode |
| `/undo` | Undo the last file changes |
| `/sessions` | List, open, or delete saved sessions |
| `/help` | Show every command |

</details>

<details>
<summary><b>Build the files yourself</b></summary>

`build.py` makes the files in `dist/`.

```bash
python build.py
```

- On Windows, this builds `dist/U-Code.exe` and `dist/U-Code`. Install PyInstaller first on Windows: `python -m pip install pyinstaller`.
- On macOS and Linux, this builds `dist/U-Code`.
- `dist/U-Code` is one file with Python code and the app files. It runs on macOS and Linux when Python 3.10 or newer is installed.
- `favicon.ico` is the app icon. The Windows build puts it on `U-Code.exe`, and the file is also inside `dist/U-Code`.

</details>

## License

U-Code is free software under the GNU GPL v3.0 or later.
