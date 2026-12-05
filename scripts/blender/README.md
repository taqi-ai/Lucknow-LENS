# Blender in Lucknow Lens

Blender 5.3.0 is installed at `D:\APPS\Blender\blender.exe` and is used headless (no GUI) for asset work: building and checking 3D models, and exporting them (for example GLB) for the app.

## Check the install

```powershell
npm run blender:check
```

Expected output starts with `BLENDER_OK 5.3.0`.

## Run a script

```powershell
npm run blender -- scripts/blender/your_script.py -- --optional args
```

Arguments after the second `--` are passed to the script (read them from `sys.argv` after `--`).

## Notes

- Override the binary with the `BLENDER_EXE` environment variable if Blender is installed elsewhere.
- Scripts run with `--factory-startup`, so no user add-ons or preferences affect the output.
- Keep scratch output in `D:\CLAUDE TEMP\lucknow-lens\`. Only commit finished assets.
