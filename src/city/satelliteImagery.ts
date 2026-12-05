import * as THREE from 'three';
import { CENTER_LAT, CENTER_LON, M_PER_LAT, M_PER_LON } from '../geo/projection';
import { performanceConfig } from './performanceConfig';

/**
 * SatelliteImagery — streamed satellite/aerial imagery under the whole city.
 *
 * One provider: Esri World Imagery (Vantor Vivid Advanced over Lucknow: 0.31–0.5 m, 2025), via
 * ArcGIS Location Platform with VITE_ARCGIS_KEY (free tier only, pay-as-you-go off). 256 px
 * tiles, native to z19. Without a working key the baked WorldCover ground is shown instead.
 *
 * Tiles are XYZ (Web Mercator) drawn as a quadtree of flat quads at the ground datum, replacing
 * the baked WorldCover ground while on. Nothing is stored beyond the browser's HTTP cache and an
 * in-memory LRU of GPU textures: the provider's terms do not allow baking, offline storage or
 * redistribution, so there is no offline copy and no service worker.
 *
 * Geometry: every tile is a grid whose vertices are placed with the app projection
 * (src/geo/projection.ts) from their exact lon/lat, and whose UVs are the exact Web Mercator
 * position inside the tile, so imagery sits on the same metres as footprints, roads and landmarks.
 *
 * Level of detail: a tile splits when its texels would be magnified on screen, and never past the
 * provider's native zoom (no upscaled requests). A tile is only replaced by its children once all
 * four are decoded and uploaded, so there are never holes, overlaps or a coarse/fine checkerboard.
 *
 * Coverage: full detail inside the detailed city ground (45 km); out to the 264 km regional
 * ground, tiles stop at a coarse zoom, so zooming out never shows a square edge.
 */

export type ImageryProviderId = 'esri';

const ARCGIS_KEY: string | undefined = import.meta.env.VITE_ARCGIS_KEY;
/** Highest zoom with real (not upscaled) detail over Lucknow. */
const NATIVE_MAX_Z = 19;

/**
 * Dev-only evaluation of Esri without a key: `?esriEval` on localhost in `npm run dev` uses the
 * public World Imagery endpoint so the integration can be checked before the ArcGIS key exists.
 * It is compiled out of production builds (import.meta.env.DEV) and never used when a key is set.
 */
const ESRI_EVAL = import.meta.env.DEV && typeof location !== 'undefined'
  && /^(localhost|127\.0\.0\.1)$/.test(location.hostname) && new URLSearchParams(location.search).has('esriEval');

/**
 * Esri free-tier guard. The ArcGIS account runs with pay-as-you-go OFF, so once the monthly free
 * tile allowance is used up Esri removes the basemap privilege and tile requests are refused
 * (HTTP 401/403/498/499, or a JSON error body instead of an image). After a few refusals Esri is
 * blocked for the rest of this page load and the baked ground is shown. Nothing is ever billed.
 */
const ESRI_REFUSALS_TO_BLOCK = 3;
let esriBlocked: string | null = null;
export const esriBlockedReason = (): string | null => esriBlocked;

export const imageryProviderConfigured = (_id: ImageryProviderId = 'esri'): boolean =>
  (!!ARCGIS_KEY || ESRI_EVAL) && !esriBlocked;

const ROOT_Z = 7;
/** Coarsest zoom used outside the detailed city extent. */
const OUTER_MAX_Z = 12;
const GRID = 4;              // segments per tile edge (exact Mercator UVs)
const Y = -0.45;             // the ground datum used by GroundSurface
const DEG = Math.PI / 180;

export interface SatelliteExtent { minX: number; maxX: number; minZ: number; maxZ: number }

interface Tile {
  key: string; z: number; x: number; y: number;
  minX: number; maxX: number; minZ: number; maxZ: number;
  box: THREE.Box3;
  state: 'idle' | 'loading' | 'decoded' | 'ready' | 'empty' | 'error';
  bitmap: ImageBitmap | null;
  mesh: THREE.Mesh | null;
  abort: AbortController | null;
  lastWanted: number;
  lastDrawn: number;
  priority: number;
  retryAt: number;
}

const tileX2lon = (x: number, z: number) => (x / 2 ** z) * 360 - 180;
const tileY2lat = (y: number, z: number) => Math.atan(Math.sinh(Math.PI * (1 - (2 * y) / 2 ** z))) / DEG;
const lon2tileX = (lon: number, z: number) => ((lon + 180) / 360) * 2 ** z;
const lat2tileY = (lat: number, z: number) => {
  const r = lat * DEG;
  return ((1 - Math.log(Math.tan(r) + 1 / Math.cos(r)) / Math.PI) / 2) * 2 ** z;
};
const worldX = (lon: number) => (lon - CENTER_LON) * M_PER_LON;
const worldZ = (lat: number) => -(lat - CENTER_LAT) * M_PER_LAT;
const lonOfX = (x: number) => CENTER_LON + x / M_PER_LON;
const latOfZ = (z: number) => CENTER_LAT - z / M_PER_LAT;

const ESRI_BASE = ARCGIS_KEY
  ? 'https://ibasemaps-api.arcgis.com/arcgis/rest/services/World_Imagery/MapServer'
  : 'https://services.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer';
const esriToken = () => (ARCGIS_KEY ? `token=${encodeURIComponent(ARCGIS_KEY)}` : '');

export class SatelliteImagery {
  public readonly group = new THREE.Group();
  public readonly provider: ImageryProviderId;
  /** Data attribution text for this provider (Esri: the service's live copyrightText). */
  public attribution = '';
  public available = false;

  private tiles = new Map<string, Tile>();
  private roots: Tile[] = [];
  private inner: SatelliteExtent | null = null;
  private outer: SatelliteExtent | null = null;
  private maxZ = 18;
  private minZ = 0;
  private tilePx = 512;
  private material: THREE.MeshBasicMaterial;
  private materials = new Set<THREE.MeshBasicMaterial>();
  private frustum = new THREE.Frustum();
  private projScreen = new THREE.Matrix4();
  private camPos = new THREE.Vector3();
  private drawn: Tile[] = [];
  private inflight = 0;
  private lastSelect = 0;
  private frame = 0;
  private enabled = true;
  private anisotropy = 4;
  private renderer: THREE.WebGLRenderer | null = null;
  private stats = { drawn: 0, cached: 0, loading: 0, maxZoomDrawn: 0, failed: 0, requests: 0 };
  /** Called when full coverage of the city ground is (or stops being) on screen. */
  public onCoverageChange: ((covered: boolean) => void) | null = null;
  /** Called once when the provider stops serving (Esri quota used up or key refused). */
  public onRefused: ((reason: string) => void) | null = null;
  private refusals = 0;
  private covered = false;

  private refuse(reason: string): void {
    if (!this.available) return;
    esriBlocked = reason;
    console.warn(`[Satellite] Esri stopped serving tiles (${reason}); showing the baked ground instead.`);
    this.available = false;
    this.covered = false;
    this.group.visible = false;
    for (const t of this.tiles.values()) t.abort?.abort();
    this.onCoverageChange?.(false);
    this.onRefused?.(reason);
  }

  constructor(provider: ImageryProviderId = 'esri') {
    this.provider = provider;
    this.group.name = `SatelliteImagery:${provider}`;
    this.group.visible = false;
    this.material = new THREE.MeshBasicMaterial({ color: 0xffffff, toneMapped: false, fog: true });
  }

  private get mobile(): boolean { return performanceConfig.isMobile; }

  /**
   * Budgets per device class, stated for 512 px tiles. 256 px tiles carry a quarter of the
   * texels, so they get 4× the cache count and one more zoom level for the same texel density
   * (the mobile cap of z17 @512 px ≈ 0.5 m/px is z18 @256 px).
   */
  private get budget() {
    const b = this.mobile
      ? { cache: 96, concurrency: 4, uploadsPerFrame: 1, sse: 1.45, maxZ: 17 }
      : { cache: 260, concurrency: 8, uploadsPerFrame: 3, sse: 1.0, maxZ: 19 };
    if (this.tilePx === 256) { b.cache *= 4; b.concurrency *= 2; b.uploadsPerFrame *= 2; b.maxZ += 1; }
    return b;
  }

  /** Fetch the provider's metadata. Resolves false when the key is missing or refused. */
  private async initProvider(): Promise<boolean> {
    if (!imageryProviderConfigured()) { console.info('[Satellite] Esri imagery is off (no VITE_ARCGIS_KEY, or refused earlier).'); return false; }
    const res = await fetch(`${ESRI_BASE}?f=json${ARCGIS_KEY ? '&' + esriToken() : ''}`, { credentials: 'omit' });
    const j = res.ok ? await res.json() as { copyrightText?: string; error?: { code: number; message: string } } : null;
    if (!j || j.error) {
      esriBlocked = `metadata ${j?.error?.code ?? res.status}`;
      console.warn(`[Satellite] Esri World Imagery refused (${j?.error?.code ?? res.status}): free allowance used up, or check the ArcGIS key and its referrers.`);
      return false;
    }
    this.attribution = j.copyrightText ?? 'Source: Esri, Vantor, Earthstar Geographics, and the GIS User Community';
    this.tilePx = 256;
    this.minZ = 0;
    this.maxZ = Math.min(NATIVE_MAX_Z, this.budget.maxZ);
    return true;
  }

  private tileUrl(t: Tile): string {
    const tok = esriToken();
    return `${ESRI_BASE}/tile/${t.z}/${t.y}/${t.x}${tok ? '?' + tok : ''}`;
  }

  /**
   * @param inner detailed city ground extent (world metres), imagery at full resolution
   * @param outer regional ground extent, imagery capped at OUTER_MAX_Z
   */
  public async init(inner: SatelliteExtent, outer: SatelliteExtent, renderer: THREE.WebGLRenderer): Promise<boolean> {
    this.inner = inner;
    this.outer = outer;
    this.renderer = renderer;
    this.anisotropy = Math.min(this.mobile ? 2 : 8, renderer.capabilities.getMaxAnisotropy());
    try {
      if (!(await this.initProvider())) return false;
    } catch (e) {
      console.warn(`[Satellite] ${this.provider} metadata failed`, e);
      return false;
    }

    // Root tiles covering the regional extent.
    const z = Math.max(ROOT_Z, this.minZ);
    const x0 = Math.floor(lon2tileX(lonOfX(outer.minX), z)), x1 = Math.floor(lon2tileX(lonOfX(outer.maxX), z));
    const y0 = Math.floor(lat2tileY(latOfZ(outer.minZ), z)), y1 = Math.floor(lat2tileY(latOfZ(outer.maxZ), z));
    for (let x = x0; x <= x1; x++) for (let y = y0; y <= y1; y++) this.roots.push(this.tile(z, x, y));
    this.available = true;
    return true;
  }

  private tile(z: number, x: number, y: number): Tile {
    const key = `${z}/${x}/${y}`;
    let t = this.tiles.get(key);
    if (t) return t;
    const minX = worldX(tileX2lon(x, z)), maxX = worldX(tileX2lon(x + 1, z));
    const minZ = worldZ(tileY2lat(y, z)), maxZ = worldZ(tileY2lat(y + 1, z));
    t = {
      key, z, x, y, minX, maxX, minZ, maxZ,
      box: new THREE.Box3(new THREE.Vector3(minX, Y - 1, minZ), new THREE.Vector3(maxX, Y + 1, maxZ)),
      state: 'idle', bitmap: null, mesh: null, abort: null, lastWanted: 0, lastDrawn: 0, priority: 0, retryAt: 0,
    };
    this.tiles.set(key, t);
    return t;
  }

  private intersects(t: Tile, e: SatelliteExtent): boolean {
    return t.maxX > e.minX && t.minX < e.maxX && t.maxZ > e.minZ && t.minZ < e.maxZ;
  }

  private children(t: Tile): Tile[] {
    const out: Tile[] = [];
    const z = t.z + 1;
    for (let dy = 0; dy < 2; dy++) for (let dx = 0; dx < 2; dx++) {
      const c = this.tile(z, t.x * 2 + dx, t.y * 2 + dy);
      if (this.outer && this.intersects(c, this.outer)) out.push(c);
    }
    return out;
  }

  /** Screen-space test: split when this tile's texels would be magnified. */
  private shouldSplit(t: Tile, pxPerRad: number): boolean {
    const limit = this.inner && this.intersects(t, this.inner) ? this.maxZ : Math.min(this.maxZ, OUTER_MAX_Z);
    if (t.z >= limit) return false;
    const p = this.camPos;
    const dx = Math.max(t.minX - p.x, 0, p.x - t.maxX);
    const dz = Math.max(t.minZ - p.z, 0, p.z - t.maxZ);
    const dy = Math.max(1, p.y - Y);
    const d = Math.sqrt(dx * dx + dy * dy + dz * dz);
    const sizePx = ((t.maxX - t.minX) / d) * pxPerRad;
    return sizePx > this.tilePx * this.budget.sse;
  }

  /**
   * Collect a non-overlapping cover of `t`. Returns false if nothing loaded can cover it yet.
   */
  private visit(t: Tile, cam: THREE.PerspectiveCamera, pxPerRad: number, out: Tile[], now: number): boolean {
    if (!this.frustum.intersectsBox(t.box)) return true;
    t.lastWanted = now;
    if (t.state !== 'empty' && this.shouldSplit(t, pxPerRad)) {
      const kids = this.children(t);
      if (kids.length && !kids.some((k) => k.state === 'empty')) {
        const tmp: Tile[] = [];
        let ok = true;
        for (const k of kids) if (!this.visit(k, cam, pxPerRad, tmp, now)) ok = false;
        if (ok) { for (const k of tmp) out.push(k); return true; }
      }
    }
    this.want(t, cam);
    if (t.state === 'ready') { out.push(t); return true; }
    return false;
  }

  private want(t: Tile, cam: THREE.PerspectiveCamera): void {
    if (t.state !== 'idle' && !(t.state === 'error' && performance.now() > t.retryAt)) return;
    const cx = (t.minX + t.maxX) / 2, cz = (t.minZ + t.maxZ) / 2;
    const d = Math.hypot(cx - cam.position.x, cz - cam.position.z);
    // Coarse levels first, then nearest first.
    t.priority = t.z * 1e6 + d;
    this.queue.push(t);
  }
  private queue: Tile[] = [];

  private pump(): void {
    const b = this.budget;
    if (this.inflight >= b.concurrency || !this.queue.length) { this.queue.length = 0; return; }
    this.queue.sort((a, c) => a.priority - c.priority);
    const seen = new Set<string>();
    for (const t of this.queue) {
      if (this.inflight >= b.concurrency) break;
      if (seen.has(t.key) || (t.state !== 'idle' && t.state !== 'error')) continue;
      seen.add(t.key);
      void this.load(t);
    }
    this.queue.length = 0;
  }

  private async load(t: Tile): Promise<void> {
    t.state = 'loading';
    t.abort = new AbortController();
    this.inflight++;
    this.stats.requests++;
    try {
      const res = await fetch(this.tileUrl(t), { signal: t.abort.signal, credentials: 'omit' });
      if (res.status === 204 || res.status === 404) { t.state = 'empty'; return; }
      // Esri reports auth/quota failures as 401/403/498/499 or as a JSON error with HTTP 200.
      const refused = [401, 403, 498, 499].includes(res.status)
        || (res.ok && /json|text/.test(res.headers.get('content-type') ?? ''));
      if (refused) {
        if (++this.refusals >= ESRI_REFUSALS_TO_BLOCK) this.refuse(`HTTP ${res.status}`);
        throw new Error(`refused ${res.status}`);
      }
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      this.refusals = 0;
      const blob = await res.blob();
      // Decode off the main thread; the GPU upload is rationed in update().
      t.bitmap = await createImageBitmap(blob, { imageOrientation: 'none', premultiplyAlpha: 'none', colorSpaceConversion: 'none' } as ImageBitmapOptions);
      t.state = 'decoded';
    } catch (e) {
      if ((e as Error).name === 'AbortError') { t.state = 'idle'; return; }
      t.state = 'error';
      t.retryAt = performance.now() + 8000;
      this.stats.failed++;
    } finally {
      t.abort = null;
      this.inflight--;
    }
  }

  private buildMesh(t: Tile): THREE.Mesh {
    const n = GRID + 1;
    const pos = new Float32Array(n * n * 3);
    const uv = new Float32Array(n * n * 2);
    const lonA = tileX2lon(t.x, t.z), lonB = tileX2lon(t.x + 1, t.z);
    const latA = tileY2lat(t.y, t.z), latB = tileY2lat(t.y + 1, t.z);
    let i = 0, j = 0;
    for (let r = 0; r < n; r++) {
      // Rows are evenly spaced in latitude (= world z); UV v is the exact Mercator fraction.
      const lat = latA + ((latB - latA) * r) / GRID;
      const v = lat2tileY(lat, t.z) - t.y;
      for (let c = 0; c < n; c++) {
        const lon = lonA + ((lonB - lonA) * c) / GRID;
        pos[i++] = worldX(lon) - t.minX; pos[i++] = 0; pos[i++] = worldZ(lat) - t.minZ;
        uv[j++] = c / GRID; uv[j++] = v;
      }
    }
    const idx: number[] = [];
    for (let r = 0; r < GRID; r++) for (let c = 0; c < GRID; c++) {
      const a = r * n + c, b = a + 1, d = a + n, e = d + 1;
      idx.push(a, d, b, b, d, e);
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    geo.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
    geo.setIndex(idx);
    geo.computeBoundingSphere();

    const tex = new THREE.Texture(t.bitmap!);
    tex.flipY = false;            // ImageBitmap row 0 (north) is v = 0
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.wrapS = tex.wrapT = THREE.ClampToEdgeWrapping;
    tex.anisotropy = this.anisotropy;
    tex.generateMipmaps = true;
    tex.minFilter = THREE.LinearMipmapLinearFilter;
    tex.needsUpdate = true;
    const mat = this.material.clone();
    mat.map = tex;
    this.materials.add(mat);
    const mesh = new THREE.Mesh(geo, mat);
    mesh.position.set(t.minX, Y, t.minZ);
    mesh.matrixAutoUpdate = false;
    mesh.updateMatrix();
    mesh.frustumCulled = true;
    mesh.receiveShadow = false;
    mesh.name = `sat:${t.key}`;
    mesh.visible = false;
    this.group.add(mesh);
    return mesh;
  }

  public update(cam: THREE.PerspectiveCamera): void {
    if (!this.available || !this.enabled) return;
    const now = performance.now();
    this.frame++;

    // Promote decoded tiles to GPU-ready, rationed per frame to avoid upload hitches.
    let uploads = this.budget.uploadsPerFrame;
    if (uploads > 0) {
      for (const t of this.tiles.values()) {
        if (t.state !== 'decoded') continue;
        if (now - t.lastWanted > 1500) { t.bitmap?.close(); t.bitmap = null; t.state = 'idle'; continue; }
        t.mesh = this.buildMesh(t);
        t.bitmap = null; // owned by the texture now
        t.state = 'ready';
        if (--uploads <= 0) break;
      }
    }

    const interval = performanceConfig.isInteracting ? 220 : 120;
    if (now - this.lastSelect < interval && this.frame > 2) return;
    this.lastSelect = now;

    cam.updateMatrixWorld();
    this.projScreen.multiplyMatrices(cam.projectionMatrix, cam.matrixWorldInverse);
    this.frustum.setFromProjectionMatrix(this.projScreen);
    this.camPos.copy(cam.position);
    const viewportH = Math.max(1, this.renderer?.domElement.clientHeight || window.innerHeight);
    const pxPerRad = viewportH / (2 * Math.tan((cam.fov * DEG) / 2));

    // Roots are always kept (they are the fallback for any direction the camera turns).
    for (const r of this.roots) { r.lastWanted = now; this.want(r, cam); }

    const next: Tile[] = [];
    for (const r of this.roots) this.visit(r, cam, pxPerRad, next, now);
    for (const t of this.drawn) if (t.mesh) t.mesh.visible = false;
    let maxZ = 0;
    for (const t of next) { t.mesh!.visible = true; t.lastDrawn = now; if (t.z > maxZ) maxZ = t.z; }
    this.drawn = next;

    // Imagery is shown, and the baked ground hidden, only once every root is ready: from then
    // on any view is fully covered (coarse at worst), so there is never a hole or a coplanar
    // overlap with the baked ground.
    const covered = this.roots.every((r) => r.state === 'ready' || r.state === 'empty');
    if (covered !== this.covered) {
      this.covered = covered;
      this.group.visible = covered && this.enabled;
      this.onCoverageChange?.(covered);
    }

    // Cancel requests that left the view.
    for (const t of this.tiles.values()) {
      if (t.state === 'loading' && t.abort && now - t.lastWanted > 1200) t.abort.abort();
    }
    this.pump();
    this.evict(now);

    let loading = 0, cached = 0;
    for (const t of this.tiles.values()) { if (t.state === 'loading') loading++; else if (t.state === 'ready') cached++; }
    this.stats = { drawn: next.length, cached, loading, maxZoomDrawn: maxZ, failed: this.stats.failed, requests: this.stats.requests };
  }

  /** LRU: drop least recently drawn textures beyond the budget (never roots, never on screen). */
  private evict(now: number): void {
    const ready: Tile[] = [];
    for (const t of this.tiles.values()) if (t.state === 'ready' && t.lastDrawn !== now && t.z > ROOT_Z) ready.push(t);
    const over = ready.length + this.drawn.length - this.budget.cache;
    if (over <= 0) return;
    ready.sort((a, b) => a.lastDrawn - b.lastDrawn);
    for (let i = 0; i < over && i < ready.length; i++) this.release(ready[i]);
  }

  private release(t: Tile): void {
    if (t.mesh) {
      const m = t.mesh.material as THREE.MeshBasicMaterial;
      m.map?.dispose();
      m.dispose();
      this.materials.delete(m);
      t.mesh.geometry.dispose();
      this.group.remove(t.mesh);
      t.mesh = null;
    }
    t.bitmap?.close();
    t.bitmap = null;
    t.state = 'idle';
  }

  public setNightMode(night: boolean): void {
    // Imagery is daylight; at night it becomes a dim, cool base under the lit city.
    const c = night ? new THREE.Color(0.16, 0.17, 0.21) : new THREE.Color(0.94, 0.94, 0.92);
    this.material.color.copy(c);
    for (const m of this.materials) m.color.copy(c);
  }

  public setEnabled(on: boolean): void {
    this.enabled = on;
    this.group.visible = on && this.covered;
    this.onCoverageChange?.(on && this.covered);
    if (on) this.lastSelect = 0;
  }

  public isEnabled(): boolean { return this.enabled && this.available; }
  public isCovering(): boolean { return this.covered; }
  public getStats() { return { provider: this.provider, ...this.stats, maxZoom: this.maxZ }; }

  public dispose(): void {
    for (const t of this.tiles.values()) { t.abort?.abort(); this.release(t); }
    this.tiles.clear();
    this.roots = [];
    this.drawn = [];
    this.material.dispose();
  }
}
