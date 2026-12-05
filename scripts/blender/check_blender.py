"""check_blender.py — confirms Blender runs headless and reports its environment.

Run with: npm run blender -- scripts/blender/check_blender.py
"""

import sys

import bpy

print("BLENDER_OK", bpy.app.version_string)
print("python", sys.version.split()[0])
print("scene objects at startup:", len(bpy.context.scene.objects))
