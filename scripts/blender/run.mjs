// run.mjs — launches Blender headless for Lucknow Lens asset work.
//
// Usage:
//   npm run blender -- scripts/blender/check_blender.py
//   npm run blender -- scripts/blender/my_script.py -- --arg value
//
// Blender binary: BLENDER_EXE env var, else the default install at D:\APPS\Blender\blender.exe.
// Everything after the script path is passed to the script after "--".

import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';

const DEFAULT_EXE = 'D:\\APPS\\Blender\\blender.exe';
const exe = process.env.BLENDER_EXE || DEFAULT_EXE;

const [script, ...rest] = process.argv.slice(2);
if (!script) {
  console.error('Usage: npm run blender -- <script.py> [-- args...]');
  process.exit(2);
}
if (!fs.existsSync(exe)) {
  console.error(`Blender not found at ${exe}. Set BLENDER_EXE to blender.exe.`);
  process.exit(1);
}

const scriptPath = path.resolve(script);
const result = spawnSync(
  exe,
  ['--background', '--factory-startup', '--python', scriptPath, '--', ...rest],
  { stdio: 'inherit' },
);
process.exit(result.status ?? 1);
