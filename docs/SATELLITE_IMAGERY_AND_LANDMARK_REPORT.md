# Satellite imagery and landmark position report (2026-12-05)

Two workstreams:

- Full-city MapTiler satellite imagery under the 3D city.
- An audit and correction of landmark positions that had been moved by hand.

## 1. Satellite imagery

### How it works

- **New module:** `src/city/satelliteImagery.ts` streams MapTiler `satellite-v2` XYZ tiles (256 px, Web Mercator) with the key in `VITE_MAPTILER_KEY`.
- **Alignment:** each tile is a 4×4 grid mesh.
  - Vertices are placed with the app's own projection (`src/geo/projection.ts`).
  - UVs use the exact Mercator fraction, so imagery lines up with roads and footprints to within a few metres.
  - The mesh sits at y = −0.45, under roads, parks, water and buildings.
- **Level of detail:** a quadtree driven by a screen-space test.
  - Root tiles are at zoom 7 and cover the whole regional ground extent.
  - Zoom goes up to 19 on desktop and 17 on phones. Outside the 45 km city extent it is capped at zoom 12.
  - A parent tile stays drawn until all four of its children are ready, so no holes appear while zooming.
- **Loading:**
  - Nearest and coarsest tiles load first.
  - At most 8 downloads at a time on desktop, 4 on phones.
  - At most 3 GPU uploads per frame on desktop, 1 on phones.
  - Requests are aborted when a tile leaves the view.
- **Memory:** an LRU cache holds 260 tiles on desktop and 96 on phones. Textures are disposed on eviction.
- **Storage:** imagery is not stored persistently. The only cache is the browser's normal HTTP cache, in line with MapTiler's terms.
- **Fallback:** the baked ground textures stay in place until every root tile is ready. If the key is missing or refused (HTTP 403), the app keeps the baked ground and logs one warning.
- **Night mode:** imagery is darkened to match.
- **UI:**
  - Layers panel → Base → **Satellite imagery** (on by default).
  - MapTiler logo, "© MapTiler" and "© OpenStreetMap contributors" show bottom-left whenever the layer is on.

### Files

| File | Change |
|---|---|
| `src/city/satelliteImagery.ts` | new: tile quadtree, loader, cache, meshes |
| `src/city/tileStreamer.ts` | owns the imagery layer; init, enable, night palette, dispose |
| `src/city/groundSurface.ts` | `setBakedVisible()` hides the baked ground once imagery covers it |
| `src/components/3d/CityViewport.tsx` | starts the layer; harness hooks `satellite()`, `layers()`, `mark()`, `pick()` for QA |
| `src/components/features/LayerControl.tsx`, `src/MapApp.tsx` | layer toggle and attribution |

### Key and deployment

- The key is origin-restricted in the MapTiler dashboard.
- `localhost:3000` works. Every production domain, such as the Vercel URLs, must be on the key's allowed list, or production falls back to the baked ground.
- `.env*` files are gitignored, and the key is not in any tracked file.

## 2. Landmark corrections

**Method:**

1. List every landmark whose position was overridden by hand: `xz` anchors with `snap: false` and "user pin" notes in `data/overrides/landmarks.json`.
2. Compare all site centres with named OpenStreetMap features: `scripts/py/osm_landmark_audit.py` uses the OSM API around each site.
3. Measure the doubtful ones directly on the satellite imagery, using the harness `pick()` and `mark()` hooks.

**Coordinates:** app metres, x east, z south, origin 26.84997035 N, 80.95005255 E. "Local" positions are in each site's own frame: u along the axis, v toward the gate.

### Corrected

| Landmark | Was | Now | Shift | Evidence |
|---|---|---|---|---|
| Hazratganj chauraha statue | (−361.4, 409.0), user pin 3 | (−363.7, 409.6) | 2.4 m | OSM node 13708183255 (artwork=statue), Overture "Dr Ambedkar Statue" and the plinth on imagery agree within 1 m |
| Bara Imambara compound wall | user-pinned outline | OSM way 212500767 (Naubatkhana Bada Imambara) | west wall 40–50 m east (out of Nimbu Park); north wall 5–9 m north; east court added | wall line checked on imagery against gates, galleries and the Nimbu Park edge |
| Bara Imambara outer gate | local (−5, −262) | (1.9, −271) | 11 m | imagery: gate sits on the north wall, on the axis |
| Bara Imambara second gateway and cross wall | v −161 | v −174 | 13 m | imagery: gateway centre (−1.4, −174.2) |
| Bara Imambara circle court | centre v −236; lawn r 25, ring r 31 | v −224; lawn r 28.5, ring r 35 | 12 m | imagery: centre (0.2, −223.9) |
| Bara Imambara north galleries | v −262..−250 | v −270..−258 | 8 m | back against the north wall at v ≈ −271 |
| Chhota Imambara compound wall | user-pinned outline | OSM way 214212792 | 10–15 m inward on the north-west and south | follows the visible walls on imagery |
| Chhota Imambara gate | v −152..−142 (outside the real wall) | v −136.5..−126.5 | 15.5 m | imagery: gate centre on the wall at v ≈ −131 |
| Chhota Imambara twin tombs | (±30, −96) | (−35, −74), (31, −74) | 22 m | imagery: both white tombs measured |
| Chhota Imambara tank | v −138..−30 | v −107..−30, bridge at v −68.5 | north end 31 m | imagery: channel ends |
| Chhota Imambara mosque | (−62.5, −122.8), user pin 3, outside the wall | (−49, −108) | 20 m | OSM building 1269878459 and imagery (minarets and court) |
| Dilkusha Kothi (moved at the user's request) | (380.8, 2119.1), Wikipedia's 3-decimal point, which is a street junction on imagery | (1482.2, 2380.8), the centre of the roofless ruin (about 37 × 38 m) in the park beside "Cemetery at Dilkusha" | 1,132 m | ruin measured on imagery; a travel-guide coordinate (26.82865 N, 80.96473 E) lies on its north-west corner; Overture "Dilkusha Garden" is 110 m away. Angle is 0 and size 38, so the four small Overture fragments inside the ruin are replaced by the model |
| Satkhanda | snapped onto a neighbouring house (−4392.7, −2756.0) | tower base (−4377.8, −2769.9) | 25 m | tower clearly visible on imagery; the original anchor (−4373, −2772) was 5 m off and the auto-snap moved it |

**What changed and what didn't:**

- **Unchanged:**
  - The main halls of both imambaras, anchored to their Overture footprints, which match the imagery.
  - Every building model's own geometry, orientation and scale: halls, gates, tombs, mosques, galleries.
- **Changed to match the imagery:**
  - Bara's circle-court radii.
  - Chhota's tank length.
  - Chhota's tomb spacing.
- **Removed:**
  - Bara's two "second court" lawns: there is no room for them between the circle and the second gateway.
  - Bara's west gallery: a real building (Overture d808a9c7) stands there and is kept.
- **Bara wall fit:**
  - The wall is left out where the main hall's platform or Rumi Darwaza itself forms the boundary.
  - The cross wall now meets the west perimeter wall.
  - The east grove stays clear of the real east-court buildings.

**How the Bara wall moved relative to the user's outline:**

- Near the hall it is 40–50 m further east, out of Nimbu Park.
- In the north-west, toward Rumi Darwaza, the OSM wall reaches further west than the user's outline.

**Exclusion zones:**

- **Imambaras:** the exclusion is now the overlap of the user's outline and the OSM wall. Real buildings outside the wall show again: 1 at Bara, 3 at Chhota. Real buildings in the Bara east court stay.
- **Satkhanda:** the house it used to hide (Overture dfddaf6f) shows again.

### Files

| File | Change |
|---|---|
| `data/overrides/landmarks.json` | statue and Satkhanda positions. Both imambaras gain `wallPoly` (OSM wall) and `userPoly` (the original pins, kept), and `exclPoly` becomes their overlap |
| `scripts/py/build_landmark_sites.py` | `bound` is now `wallPoly` when present, else `exclPoly` |
| `src/city/landmarkSites.ts` | regenerated |
| `src/city/landmarks.ts` | Bara and Chhota layouts. `polyWall` gets an optional skip test |
| `scripts/py/osm_landmark_audit.py`, `scripts/perf_satellite.mjs` | new QA scripts |

### Checked and left alone

| Landmark | Offset found | Verdict |
|---|---|---|
| Rumi Darwaza | 2.6 m from OSM city_gate | correct |
| Husainabad Clock Tower | 0.1 m | correct |
| Ekana Stadium | 2.1 m | correct |
| Residency | 4.8 m | correct |
| Jama Masjid | 5.3 m | correct |
| Picture Gallery | 8.1 m | correct |
| Safed Baradari | 9.8 m from an OSM point | correct |
| Sadat Ali Khan tomb | 11.5 m from an OSM point | correct |
| Charbagh station | 12 m (centroid of a large station building) | correct |
| Renaissance hotel | 21 m from an OSM point; sits on the hotel tower | correct |
| Vidhan Bhavan | 24–27 m from the vertex average of a 210 m building | anchored to its footprint; correct |
| Taj hotel | 183 m from OSM "Taj Residency" | OSM point is the centroid of the whole hotel grounds; the model sits on the hotel building on imagery; correct |
| JPNIC and annex (user pins) | on the domed hall and the triangular block on imagery | correct |
| Teele Wali Masjid (user pins) | 35 m from an OSM point | the three domes on imagery sit on the user's pins; OSM point is on the courtyard; kept |
| Chhatar Manzil | 24 m from an OSM point | imagery too soft to tell buildings apart; kept on its footprint |

### Needs your confirmation (not changed)

- **La Martinière (Constantia), model at (1020, 1033).**
  - The OSM school point "La Martinière College" is at (1261, 1145).
  - Published coordinates (latitude.to: 26.8390 N, 80.9620 E) give about (1187, 1221).
  - Both are about 250 m south-east of the model. On imagery the model sits on a walled, roofless square.
  - Overture place records are scattered across 1.5 km, so the right building could not be confirmed.
- **Dilkusha Kothi:** resolved. It has been moved (see the table above).

## 3. QA

- **Alignment:**
  - Roads line up with the imagery within a few metres at Hazratganj.
  - OSM footprints of the Bara Imambara hall and Asafi Masjid sit on the imagery.
  - Imagery-measured points (cyan crosses in the harness) land on the rebuilt models: tombs, tank ends, gate, mosque, circle court, both Bara gateways, the statue plinth and Satkhanda.
- **Tile transitions:** no gaps while zooming, because parents stay until their children are ready. No load failures were recorded (`failed: 0`).
- **Errors:** no console errors in the browser pane or in the headless runs.
- **Night mode:** imagery darkens with the scene.
- **Elevated roads and Vidhan Bhavan:** elevated roads near Vidhan Bhavan render normally over the imagery, and the user-pinned Vidhan Bhavan dome is in place.
- **Rumi Darwaza:** the rebuilt Bara wall meets Rumi Darwaza's flank without passing through it.
- **Checks:** `tsc --noEmit` passes and `vite build` passes.
- **Generated data:** `src/city/landmarkSites.ts` regenerated. The diff touches only `bara_imambara`, `chhota_imambara`, `hazratganj_statue` and `satkhanda`.

### Performance

Headless Chrome with the GPU (RTX 4070 laptop), against the dev server:

Run with `node scripts/perf_satellite.mjs`. Each figure is a 4-second measurement after tiles settle. The phone profile is 390×844 at DPR 2.75, with 4× CPU throttling and mobile caps (max zoom 17).

| View | Desktop, imagery on | Desktop, imagery off | Phone, imagery on | Phone, imagery off |
|---|---|---|---|---|
| Old city, oblique | 157 fps, p95 9.3 ms | 168 fps, p95 8.2 ms | 150 fps, p95 11.4 ms | 89 fps, p95 27.5 ms (hiccup) |
| Hazratganj, oblique | 165 fps, p95 9.8 ms | 163 fps, p95 8.8 ms | 134 fps, p95 13.6 ms | 141 fps, p95 10.9 ms |
| City overview | 239 fps, p95 5.0 ms | 240 fps, p95 4.8 ms | 184 fps, p95 10.4 ms | 187 fps, p95 11.7 ms |

- **Cost:** imagery adds 30–40 draw calls on desktop and 7–9 on the phone profile. The frame-time difference is within run-to-run noise.
- **Tiles:** 31–41 imagery tiles are drawn on desktop and 9–11 on the phone profile, with no failed loads and no page errors.
- **Caveat:** the phone profile still renders on the laptop GPU, so it shows CPU cost but not a real phone's GPU cost. A run on a real mid-range phone is still worth doing.
- **Not tested here:** the Directions panel and GPS routing were not exercised. Their files were not changed, and the build and typecheck pass.

## 4. Limitations

- **Imagery resolution:** MapTiler's imagery is sharp in the old city but soft at the Hazratganj crossing and in the cantonment. Positions there are less certain (about ±3–5 m).
- **Tall structures lean in the imagery:** Satkhanda, the domes and towers. Ground features were used for measurement wherever possible.
- **Far-distance data not rebaked:** about five small houses changed exclusion state. The baked HLOD (`public/hlod`), vegetation and lamps were all generated against the old exclusion zones. Close up, the tiles are already correct. From far away those houses stay hidden until `npm run data:city` (or at least `vegetation`, `lamps` and `bake`) is rerun and the data project is redeployed.
- **Production imagery needs two things:**
  - The production domains must be on the MapTiler key's allowed origins.
  - The key must be present at build time. `npm run live` builds locally in production mode, which reads `.env.local` or `.env.production.local` but not `.env.development.local`. Today the key is only in `.env.development.local`, so a local production build would ship without imagery and fall back to the baked ground.
- **Not checked by name against OSM:** the user-pinned gates (Chhota gates 1–2, Teele gate, gate north of Bara, Pudiya Ghat), Husainabad park, the Janeshwar statue, Mushir Zadi tomb and the Residency parts. OSM has no named features for them, so they were left at the user's pins.
