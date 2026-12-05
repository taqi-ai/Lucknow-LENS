"""Compare every landmark site centre with named OpenStreetMap features nearby.
Usage: python -I scripts/py/osm_landmark_audit.py . osm_audit.json  (queries api.openstreetmap.org, ~1 request per site)"""
import json, math, re, sys, time, urllib.request
import xml.etree.ElementTree as ET

ROOT, OUT = sys.argv[1], sys.argv[2]
C_LAT = 26.84997035; C_LON = 80.95005255000001
ML = 111320 * math.cos(math.radians(C_LAT))
to_xz = lambda lo, la: ((lo - C_LON) * ML, -(la - C_LAT) * 111320)
to_ll = lambda x, z: (C_LON + x / ML, C_LAT - z / 111320)

src = open(ROOT + '/src/city/landmarkSites.ts', encoding='utf8').read()
sites = json.loads(re.search(r'LANDMARK_SITES: LandmarkSite\[\] = (\[.*?\]);\n', src, re.S).group(1))

PAT = {
    'rumi_darwaza': r'rumi', 'clock_tower': r'clock|ghanta', 'satkhanda': r'satkhand', 'picture_gallery': r'picture|baradari',
    'jama_masjid': r'jama|jami', 'residency': r'residency', 'chhatar_manzil': r'chhatt?ar|chatt?ar', 'safed_baradari': r'safed|baradari',
    'vidhan_sabha': r'vidhan|legislat', 'charbagh': r'charbagh', 'la_martiniere': r'martini', 'dilkusha': r'dil ?k?h?usha',
    'ambedkar_memorial': r'ambedkar|parivartan', 'taj_hotel': r'\btaj\b|vivanta', 'renaissance': r'renaissance', 'ekana': r'ekana',
    'janeshwar_flag': r'flag|janeshwar', 'dubagga_tv': r'tower|doordarshan|\btv\b', 'teele_wali_masjid': r'teele|tile|tila',
    'dariya_wali_masjid': r'dariya|dariyawali', 'husainabad_park': r'husainabad|hussainabad|park', 'jpnic': r'jayprakash|jai ?prakash|jpnic|convention',
    'jpnic_annex': r'jayprakash|jai ?prakash|jpnic|convention', 'jmp_statue': r'janeshwar|statue', 'sadat_ali_khan_tomb': r'sa+dat|saadat',
    'mushir_zaidi_tomb': r'mushir|khurshid|zadi', 'hazratganj_statue': r'statue|ambedkar|tandon',
    'chhota_gate_1': r'gate|darwaza|phatak', 'chhota_gate_2': r'gate|darwaza|phatak', 'teele_gate_east': r'gate|darwaza|phatak',
    'gate_north_of_bara': r'gate|darwaza|phatak', 'pudiya_ghat_gate': r'gate|darwaza|phatak',
    'bara_imambara': r'imambar|imambad', 'chhota_imambara': r'imambar|imambad',
}
RADIUS = {'ekana': 400, 'charbagh': 350, 'ambedkar_memorial': 450, 'residency': 250, 'janeshwar_flag': 300, 'jpnic': 250}

out = []
for s in sites:
    k = s['key']
    if k not in PAT:
        continue
    cx, cz = s['c']; r = RADIUS.get(k, 160)
    lo0, la0 = to_ll(cx - r, cz + r); lo1, la1 = to_ll(cx + r, cz - r)
    url = f'https://api.openstreetmap.org/api/0.6/map?bbox={lo0:.6f},{la0:.6f},{lo1:.6f},{la1:.6f}'
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'landmark-audit-script/1.0'})
        xml = urllib.request.urlopen(req, timeout=60).read()
    except Exception as e:
        out.append({'key': k, 'error': str(e)}); print(k, 'ERR', e); time.sleep(2); continue
    root = ET.fromstring(xml)
    nodes = {n.get('id'): (float(n.get('lon')), float(n.get('lat'))) for n in root.iter('node')}
    hits = []
    for el in list(root.iter('node')) + list(root.iter('way')):
        tags = {t.get('k'): t.get('v') for t in el.iter('tag')}
        name = ' / '.join(v for kk, v in tags.items() if kk == 'name' or kk.startswith('name:') or kk == 'alt_name' or kk == 'old_name')
        if not name or not re.search(PAT[k], name, re.I):
            continue
        if el.tag == 'node':
            x, z = to_xz(*nodes[el.get('id')])
        else:
            pts = [to_xz(*nodes[nd.get('ref')]) for nd in el.iter('nd') if nd.get('ref') in nodes]
            if not pts: continue
            if len(pts) > 1 and pts[0] == pts[-1]: pts = pts[:-1]
            x = sum(p[0] for p in pts) / len(pts); z = sum(p[1] for p in pts) / len(pts)
        kind = next((f'{t}={tags[t]}' for t in ('historic', 'tourism', 'amenity', 'building', 'man_made', 'leisure', 'barrier', 'railway', 'highway') if t in tags), '')
        hits.append({'type': el.tag, 'id': el.get('id'), 'name': tags.get('name', name)[:60], 'kind': kind, 'x': round(x, 1), 'z': round(z, 1),
                     'd': round(math.hypot(x - cx, z - cz), 1)})
    hits.sort(key=lambda h: h['d'])
    out.append({'key': k, 'name': s['name'], 'c': s['c'], 'hits': hits[:6]})
    print(f"{k:24s} c={s['c']}  " + ('; '.join(f"{h['name'][:28]} [{h['kind']}] {h['type'][0]}{h['id']} d={h['d']}" for h in hits[:3]) or 'no named match'))
    time.sleep(1.2)
json.dump(out, open(OUT, 'w', encoding='utf8'), indent=1)
