# High-resolution imagery for Lucknow: research, MapTiler audit and recommendation

Date: 2026-12-05. Status: **Esri World Imagery is integrated as the primary basemap (approved), with MapTiler as automatic fallback, and tested locally.** It goes live only once an ArcGIS key is set (section 6). Nothing is committed or deployed.
This report supersedes `FREE_SATELLITE_IMAGERY_REPORT.md`; the NDVI and surface-temperature work it described has been removed.

## 1. Bottom line

- **The blur is the MapTiler source, not our renderer.** Over Lucknow, MapTiler `satellite-v2` has real detail up to zoom 17 (512 px tiles, 0.53 m per pixel nominal). Its actual sharpness is softer than that: building blocks blur together. Zoom 18 and above are upscaled copies, and the app already reaches zoom 17.
- **Esri World Imagery is far sharper over all five test locations.** Its imagery is Vantor (formerly Maxar) "Vivid Advanced" at 0.31–0.5 m, captured Feb–Mar 2025. Individual rooftops, cars, rail platforms and the Bara Imambara domes are clearly readable (see the screenshots).
- **No free, openly licensed source** (Sentinel-2, Landsat, OpenAerialMap, Bhuvan, Bhoonidhi) gives rooftop-level imagery of Lucknow that we may legally use. Sentinel-2 (10 m) and Landsat (30 m) are not sharp imagery.
- **Recommendation:** make Esri World Imagery the primary basemap through the **ArcGIS Location Platform** free tier, which allows 2,000,000 basemap tiles a month, then US$0.15 per 1,000. Streamed exactly as MapTiler is now, it needs no download, caching or redistribution. MapTiler stays as the automatic fallback. This needs an ArcGIS Location Platform account and API key, which you would create; nothing is purchased.

## 2. MapTiler audit

**Requests made by the app**
- **Tiles:** `api.maptiler.com/tiles/satellite-v2/{z}/{x}/{y}.jpg`, 512 px.
- **Tileset metadata:** `maxzoom 22`. That is an advertised zoom, not the resolution.
- **App zoom cap:** the app caps zoom at 19 on desktop and 17 on mobile.

**Detail measured at each zoom**

I took the same tile at Hazratganj, Bara Imambara, Charbagh, Gomti and Gomti Nagar at each zoom, and measured its high-frequency detail (variance of the Laplacian; detail fades as this falls):

| zoom | 15 | 16 | 17 | 18 | 19 | 20 |
|---|---|---|---|---|---|---|
| Hazratganj | 1835 | 724 | 124 | 12 | 4 | 2 |
| Gomti Nagar | 1436 | 710 | 138 | 11 | 3 | 2 |
| Charbagh | 1144 | 526 | 152 | 12 | 4 | 2 |

- **Reading the table:** real extra detail typically lowers the figure about 2–3× per zoom step; a plain 2× upscale lowers it about 10×. z15→z16 behaves like real detail and z17→z18 like an upscale, so the native limit is z17. The view in `docs/imagery-comparison/0_maptiler_native_zoom_z16-z19.jpg` agrees: z18 and z19 add no detail over z17.
- **What the app actually draws:** at close views it draws z17 (`maxZoomDrawn: 17` measured at Hazratganj, camera distance 1.4 km), so it already uses MapTiler's best tiles.
- **Rendering settings:**
  - **Texture filtering:** anisotropy 8 on desktop and 2 on mobile, full mipmaps, sRGB textures.
  - **Tile choice:** a tile splits when its texels would be magnified, threshold 1.0 on desktop, so the app is not drawing coarser tiles than it should.
  - **Loading:** caching and progressive loading only swap in a finer level once all four children are ready. That can briefly show a coarser level while loading, but it does not cause the steady-state blur.
- **Conclusion:** the bottleneck is MapTiler's imagery over Lucknow. No rendering change will make it look like Google Earth.

## 3. Sources investigated

| Provider / dataset | Real resolution over Lucknow | Date | Access | Licence and use | Cost | Verdict |
|---|---|---|---|---|---|---|
| **MapTiler satellite-v2** (current) | Native z17 ≈ 0.5 m nominal, soft in practice (measured) | Not published per area | Tile API with key (in use) | Display via API; no offline caching or redistribution | Current plan | Keep as fallback |
| **Esri World Imagery** (Vantor Vivid Advanced) | **0.31 m** WorldView-3 at Hazratganj, Bara Imambara and Charbagh; **0.5 m** WorldView-2 on the Gomti corridor; **0.34 m** Legion at Gomti Nagar. From Esri's own imagery metadata service (release 2026_r02); stated positional accuracy 8.47 m (CE90). | 2 Feb – 29 Mar 2025 | XYZ raster tiles from `ibasemaps-api.arcgis.com` with an ArcGIS Location Platform API key; works with any renderer | Display in apps, including open-source and third-party libraries, with "Powered by Esri" plus the source text. Caching, offline storage and redistribution are not confirmed allowed, so we would not do them. | 2M tiles a month free, then $0.15 per 1,000 | **Recommended primary** |
| Google Map Tiles API, 2D satellite | Not verified visually (needs a key); Google uses similar commercial 30–50 cm imagery in Indian cities | Varies | Session-token tile API | Strict terms: Google logo, no caching, Google's own rules | 100k requests a month free, then about $0.60 per 1,000 (per Google's pricing page) | Possible alternative; more expensive |
| Mapbox Satellite | Not verified for Lucknow (needs a token) | Varies | Raster tile API | Display via API | Free tier, then about $0.15–0.25 per 1,000 (pricing page ambiguous) | Not tested |
| Azure Maps imagery (Bing) | Not verified | Varies | Tile API | Display via API | 1,000 free transactions (15 tiles each = 15,000 tiles) a month | Free tier too small |
| Bhuvan (NRSC/ISRO) | Cartosat high resolution in the viewer | Varies | Viewer and WMS | Single-user licence; no commercial use; viewer not to be scraped | — | Not usable |
| Bhoonidhi (NRSC) Cartosat-2/3 | 0.25–1 m scenes | Archive | Priced orders through NSIL | Per-order licence; web redistribution not granted by default | Paid per scene | Needs a quote and written licence |
| OpenAerialMap | **No images** inside the Lucknow bounding box (API queried) | — | — | CC BY 4.0 | Free | Nothing available |
| Sentinel-2 L2A | 10 m (no buildings) | Nov 2026 composite | Open | Free incl. commercial use, with attribution | Free | Regional context only |
| Landsat 8/9 | 30 m (15 m pan) | — | Open | Public domain | Free | Not suitable |
| Direct commercial (Vantor, Airbus Pléiades Neo, Planet SkySat) | 0.3–0.5 m | Archive or new tasking | Orders delivered as GeoTIFF | Licence per order; web-display rights negotiated | Quote needed for about 2,000 km²; typically far more than an API tier | Not needed now |

The Google, Mapbox and commercial-archive figures are from the providers' pricing pages and are not verified by test. Resolutions marked "not verified" could not be checked without an account.

## 4. Visual comparison (same 220 m square, same scale)

Left: MapTiler at its native z17. Right: Esri World Imagery at z19 (0.27 m per pixel).

| Place | File |
|---|---|
| Hazratganj | `docs/imagery-comparison/1_hazratganj_maptiler-vs-esri.jpg` |
| Bara Imambara | `docs/imagery-comparison/2_bara-imambara_maptiler-vs-esri.jpg` |
| Charbagh Railway Station | `docs/imagery-comparison/3_charbagh_maptiler-vs-esri.jpg` |
| Gomti corridor | `docs/imagery-comparison/4_gomti-corridor_maptiler-vs-esri.jpg` |
| Gomti Nagar (residential) | `docs/imagery-comparison/5_gomti-nagar_maptiler-vs-esri.jpg` |

What Esri shows that MapTiler does not:
- Separate rooftops, with water tanks and solar panels.
- Parked cars and road markings.
- Each platform canopy at Charbagh.
- The three domes and the courtyard paths of Bara Imambara.
- Lanes between houses in Gomti Nagar.

The comparison tiles were only viewed in the browser for evaluation. Nothing was downloaded or stored, apart from the screenshots of the comparison view.

## 5. Recommended implementation (approved 2026-12-05, built as described in section 6)

1. **Provider config:** the existing `SatelliteImagery` streamer gets a provider setting (URL template, tile size, native max zoom, attribution).
   - **Esri:** 256 px tiles, native max z19 (0.27 m per pixel ≈ the 0.31 m source); it will not request anything above that.
   - **MapTiler:** unchanged. The quadtree, Mercator UVs, ground datum and coordinate system all stay the same.
2. **Default and fallback:** Esri is the default when `VITE_ARCGIS_KEY` is set and the service answers. Otherwise the app falls back to MapTiler automatically, and the baked ground remains the last fallback.
3. **Selector** becomes "Esri World Imagery (sharp, default)" / "MapTiler satellite". Sentinel-2 would be removed from the selector, since it never helps here.
4. **Attribution:** "Powered by Esri" plus the live `copyrightText`, bottom-right, while Esri is showing. MapTiler's attribution shows only while MapTiler is.
5. **Alignment:** check against OSM roads and Overture footprints at the five places. Esri states 8.47 m CE90 accuracy, so offsets of a few metres are possible.
6. **Budget:** Esri tiles are 256 px, so the same view takes about 4× as many requests as MapTiler's 512 px tiles. I'd add a per-session request counter so usage against the 2M free tiles can be estimated before any public launch.
7. **Tests:** screenshots at the five places, MapTiler vs Esri at identical camera positions; fps and memory with `scripts/perf_satellite.mjs`; mobile profile.

## 6. Implementation and test results

### What was built

- **`src/city/satelliteImagery.ts`** is one streamer with two providers.
  - **`esri`:**
    - Tiles: `ibasemaps-api.arcgis.com/.../World_Imagery/MapServer/tile/{z}/{y}/{x}?token=VITE_ARCGIS_KEY`, 256 px, native max z19.
    - Attribution: the service's live `copyrightText`.
  - **`maptiler`:** unchanged, except its max zoom is now capped at the measured native z17. It used to request z18–19 tiles that were only upscaled copies, so this costs no detail and saves requests.
  - **Unchanged:** geometry, projection, quadtree, coverage logic and the ground datum.
  - **Budgets for 256 px tiles:** 4× the cache count and one extra zoom level, so the texel density matches the 512 px budgets. Mobile gets z18 for Esri.
  - **Request counter:** a per-session `requests` count, for budgeting against the free tile allowance.
  - **Overlay mode removed:** the Sentinel-2 overlay mode is gone.
- **`src/city/tileStreamer.ts`:**
  - `setImageryProvider(id)` loads the requested provider and falls back to the other if it is unavailable (no key, or key refused).
  - Switching frees the old provider's GPU textures. A newer switch cancels an older one still in progress.
  - The provider actually in use is announced with a `lens:imagery` event.
- **UI:**
  - The Layers panel's "Imagery source" offers "Esri World Imagery, 0.3–0.5 m, 2025; sharpest" (default) and "MapTiler satellite, about 0.5–1 m; softer".
  - `MapApp.tsx` shows "Powered by Esri · Source: Esri, Vantor, Earthstar Geographics, and the GIS User Community" while Esri is on, and MapTiler's logo and attribution only while MapTiler is on.
- **Dev-only evaluation switch.** `?esriEval` on localhost in `npm run dev` uses Esri's public endpoint without a key, so the integration could be tested before the key exists.
  - It is compiled out of production builds (`import.meta.env.DEV`).
  - It is ignored when a key is set.
  - It must not be used for anything beyond local testing.
- **Removed:** the Sentinel-2 tiles (`public/imagery/`). `scripts/py/build_free_imagery.py` (Sentinel-2 only) is kept as a standalone tool and nothing in the app uses it.

### In-app comparison (same camera, roads drawn on top to check alignment)

The files are in `docs/imagery-comparison/in-app/`: `{1_hazratganj, 2_bara-imambara, 3_charbagh, 4_gomti-corridor, 5_gomti-nagar}_{esri,maptiler}.jpg`, plus `6_gomti-nagar_esri_3d-buildings.jpg`.

- **Alignment:** the OSM/Overture road network sits on the Esri streets at all five places. Against MapTiler, features such as the Colvin cricket ground near Bara Imambara shift by only a few metres, within Esri's stated 8.47 m CE90. No correction was needed, and nothing in the coordinate system was changed.
- **Quality:** at the same camera, Esri shows individual roofs, cars, platform canopies and street edges; MapTiler shows soft blocks.
- **Seams:** none seen. Esri's mosaic is one Vantor product over the city (WorldView-3 / WorldView-2 / Legion, Feb–Mar 2025). Colour changes slightly between strips at their boundaries.
- **Fallback:** without a key, the default "Esri" choice silently loads MapTiler with MapTiler's attribution, with no console errors. Failed tile requests in all tests: 0.

### Performance (headless Chrome, RTX 4070 Laptop; `PERF_IMAGERY=1 ESRI_EVAL=1 node scripts/perf_satellite.mjs`)

| View | MapTiler fps | Esri fps | Esri tiles drawn / max zoom | Requests (Esri vs MapTiler) |
|---|---|---|---|---|
| Desktop, old city | 138 | 149 | 86 / z19 | 144 vs 96 |
| Desktop, Hazratganj | 153 | 168 | 120 / z19 | 192 vs 62 |
| Desktop, overview | 240 | 239 | 80 / z16 | 125 vs 58 |
| Phone profile, old city | 78 | 84 | 22 / z18 | 44 vs 30 |
| Phone profile, Hazratganj | 91 | 92 | 25 / z18 | 56 vs 33 |
| Phone profile, overview | 196 | 215 | 21 / z15 | 41 vs 23 |

- **Frame rate:** equal or slightly better with Esri, because its 256 px tiles upload in smaller pieces.
- **Draw calls:** desktop draw calls rise by 50–90, because there are more, smaller tiles.
- **Memory:** JS heap is unchanged within noise. GPU texture memory is lower per tile (256 px against 512 px).
- **Phone run:** the phone profile was re-run after the mobile zoom fix. Both providers were slower in that run (machine noise), but the comparison between them holds.

### Tile budget

- **Per view:** Esri uses about 1.5–3× MapTiler's requests per view, roughly 40–190 per camera position.
- **Per session:** a first load costs about 230 tiles. A typical few-minute session is estimated at 500–1,500 tiles.
- **Free allowance:** 2,000,000 free tiles a month therefore covers roughly 1,300–4,000 sessions. Above that the cost is $0.15 per 1,000 tiles, about $0.08–0.23 per extra session.
- **Measuring real usage:** use `__LENS.satellite().requests` and the ArcGIS dashboard before launch.

## Decision needed

- **Account and key:** create an ArcGIS Location Platform account (free tier) and an API key with only the basemap privilege. Restrict it to `http://localhost:3000` and the production domain(s), and put it in `.env.development.local` as `VITE_ARCGIS_KEY`. I cannot create accounts or handle the key for you.
- **Confirm Esri's terms:** before launch, read the ArcGIS Location Platform agreement (it was not machine-readable) to confirm the commercial-use and attribution terms. The design does not cache or redistribute tiles in any case.

### Remaining limitations

- **Production needs the key.** Esri goes live only after `VITE_ARCGIS_KEY` is set, in `.env.development.local` and in the production build environment, with the key's referrers covering localhost and the live domain. Until then, users get MapTiler.
- **The selector does not show fallback.** If Esri is unavailable, the selector still shows "Esri" selected while MapTiler is on screen. The attribution is correct.
- **Esri terms.** Read the ArcGIS Location Platform agreement before launch. The design streams tiles only: no caching beyond the browser, no offline copy, no redistribution.
- **Imagery age and accuracy.** The Esri imagery is from Feb–Mar 2025, so buildings built since then are missing. Its stated accuracy is 8.47 m CE90, so some places may show offsets of a few metres against OSM geometry.
- **Nadir imagery under 3D buildings.** Tall buildings in the imagery lean slightly, and their roofs are drawn on the ground plane under the 3D buildings.

## Changes made in this round

- **NDVI and surface temperature removed:**
  - from the selector (`LayerControl.tsx`)
  - from the streamer types (`tileStreamer.ts`)
  - from the harness (`CityViewport.tsx`)
  - from the attribution line (`MapApp.tsx`)
  - from the perf script (`scripts/perf_satellite.mjs`)
  - from the pipeline (`scripts/py/build_free_imagery.py`, done by Antigravity and reviewed)
  - their tiles were deleted from `public/imagery/`
- **Selector relabelled honestly:** "MapTiler satellite, about 0.5–1 m" / "Sentinel-2 (regional), 10 m, no building detail".
- **Earlier Sentinel-2 screenshots** moved to `docs/imagery-comparison/sentinel2-2026-12-05/`.
- **Typecheck:** passes.

Sources: Esri imagery metadata service (World_Imagery_Metadata_2026_r02, identify at each location); ArcGIS Location Platform pricing (location.arcgis.com/pricing); Esri attribution guide (developers.arcgis.com/documentation/esri-and-data-attribution/interactive-maps); Google Map Tiles API usage and billing; Mapbox pricing; Azure Maps pricing; NRSC Bhuvan/Bhoonidhi documentation; OpenAerialMap API.

## 7. Update 2026-12-06: Esri only, $0 spend

- **MapTiler removed.** Esri World Imagery is now the only satellite source. The source selector is gone; the Layers panel shows one status line instead.
- **Key:** an ArcGIS Location Platform API key ("Lucknow Lens imagery") with only the Basemap styles privilege. It is restricted to http://localhost:3000 and https://terralyt-six.vercel.app, expires 2027-06-03, and is set as `VITE_ARCGIS_KEY` in `.env.development.local`. ArcGIS Online public accounts cannot issue these keys.
- **Billing:** pay-as-you-go disabled, no card on file. Esri's pricing page lists ibasemaps-api.arcgis.com among the hosts billed as basemap tiles (2M free per month). With pay-as-you-go off, Esri removes access once the free tier is used, until the next billing cycle; nothing is charged.
- **When the free tier runs out:**
  - If the metadata request at load is refused, imagery stays off.
  - After 3 refused tiles (401/403/498/499 or a JSON error body), Esri is blocked for the rest of the visit.
  - In both cases the baked land-cover ground shows, the Esri credit disappears, and the Layers panel says imagery is unavailable.
  - This was tested by forcing 403s in the browser.
- **Free alternatives checked:**
  - OpenAerialMap: 0 images over Lucknow.
  - Bhuvan/Bhoonidhi: the free products are 5 m or coarser (not rooftop level); Cartosat high-resolution data is paid.
  - Nothing free beats Esri.
- **Still to do before deploy:** add `VITE_ARCGIS_KEY` to the production build environment, and renew the key before 2027-06-03.
