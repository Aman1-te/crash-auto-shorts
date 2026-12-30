"""CRASH is Live: takes new gameplay recordings from Google Drive, cuts the best moments into Shorts
and schedules them on YouTube. Runs on GitHub Actions. No paid service, no Claude needed."""
import base64, datetime as dt, io, json, os, re, subprocess, sys, time
import requests
import video

CHANNEL = 'UCMjhk9MEglUyBI-j2eQv1xg'          # CRASH is Live. Uploads to any other channel are refused.
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
WORK = os.path.abspath(os.environ.get('WORK', 'work'))
GEM = 'https://generativelanguage.googleapis.com/v1beta/'
ROOT, NEW, DONE, BOOK = 'CRASH is Live Shorts', '1 Nayi Recording', '2 Ho Gayi', 'CRASH is Live Shorts'
HEAD = {'Shorts': ['Banne ki date', 'Recording', 'Recording me kahan (sec)', 'Title', 'Video link', 'Theek hai? (ha / na)', 'Status', 'Publish time (IST)', 'Hook'],
        'Recordings': ['Date', 'Recording', 'Kitni Shorts bani', 'Note', 'File ID', 'Koshish'],
        'Settings': ['Setting', 'Value', 'Matlab']}
DEFAULTS = [['Mode', 'Check', 'Check = pehle aap dekhkar "ha" likhoge. Auto = apne aap publish'],
            ['Shorts per din', '1', '1 se 3'],
            ['Ek recording se Shorts', '3', '1 se 5'],
            ['Purani recording hatao (din)', '', 'Khaali = kabhi nahi. 7 likhoge to 7 din baad recording Drive ke Trash me jayegi']]
HOURS = {1: [18], 2: [13, 18], 3: [10, 14, 18]}
MAX_WAITING = 15                               # enough Shorts in stock: new recordings wait
now = lambda: dt.datetime.now(IST)
fmt = lambda t: t.strftime('%d %b %Y, %I:%M %p')
def log(*a): print(*a, flush=True)
class Busy(RuntimeError): 'A service is down or over its free limit: change nothing, the next run tries again.'
cell = lambda r, i: str(r[i]).strip() if len(r) > i else ''

# ---------- Google ----------
def services():
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    c = Credentials(None, refresh_token=os.environ['YT_REFRESH_TOKEN'], token_uri='https://oauth2.googleapis.com/token',
                    client_id=os.environ['YT_CLIENT_ID'], client_secret=os.environ['YT_CLIENT_SECRET'])
    yt, dr, sh = (build(n, v, cache_discovery=False, credentials=c) for n, v in (('youtube', 'v3'), ('drive', 'v3'), ('sheets', 'v4')))
    me = yt.channels().list(part='id,snippet,contentDetails', mine=True).execute(num_retries=5).get('items', [])
    if not me or me[0]['id'] != CHANNEL:
        raise SystemExit('STOP: this login is for "%s", not CRASH is Live. Nothing was changed.' % (me[0]['snippet']['title'] if me else 'no channel'))
    try:                                         # the channel's own picture is the logo on every Short
        os.makedirs(os.path.dirname(video.LOGO), exist_ok=True)
        if not os.path.exists(video.LOGO): open(video.LOGO, 'wb').write(requests.get(me[0]['snippet']['thumbnails']['high']['url'], timeout=30).content)
        video.Image.open(video.LOGO).verify()
    except Exception as x:
        log('no logo this time:', type(x).__name__)
        if os.path.exists(video.LOGO): os.remove(video.LOGO)
    return yt, dr, sh, me[0]['contentDetails']['relatedPlaylists']['uploads']
FOLDER, SHEET = 'application/vnd.google-apps.folder', 'application/vnd.google-apps.spreadsheet'
def ensure(dr, name, mime, parent):
    q = f"name='{name}' and mimeType='{mime}' and trashed=false and '{parent}' in parents and 'me' in owners"
    f = dr.files().list(q=q, fields='files(id)', orderBy='createdTime').execute(num_retries=5)['files']
    return f[0]['id'] if f else dr.files().create(body={'name': name, 'mimeType': mime, 'parents': [parent]}, fields='id').execute(num_retries=5)['id']
class Book:
    def __init__(s, api, id):
        s.v, s.id = api.spreadsheets().values(), id
        have = [x['properties']['title'] for x in api.spreadsheets().get(spreadsheetId=id).execute(num_retries=5)['sheets']]
        miss = [t for t in HEAD if t not in have]
        if miss:
            api.spreadsheets().batchUpdate(spreadsheetId=id, body={'requests': [{'addSheet': {'properties': {'title': t, 'gridProperties': {'frozenRowCount': 1}}}} for t in miss]}).execute(num_retries=5)
            for t in miss: s.put(t, 1, 1, [HEAD[t]] + (DEFAULTS if t == 'Settings' else []))
    def read(s, tab): return s.v.get(spreadsheetId=s.id, range=f'{tab}!A1:Z5000').execute(num_retries=5).get('values', [])
    def put(s, tab, row, col, rows): s.v.update(spreadsheetId=s.id, range=f'{tab}!{chr(64 + col)}{row}', valueInputOption='RAW', body={'values': rows}).execute(num_retries=5)
    def add(s, tab, row): s.v.append(spreadsheetId=s.id, range=f'{tab}!A1', valueInputOption='RAW', insertDataOption='INSERT_ROWS', body={'values': [row]}).execute(num_retries=5)
def settings(rows):
    d = {cell(r, 0).lower(): cell(r, 1) for r in DEFAULTS + rows[1:]}
    num = lambda k, lo, hi, x: min(hi, max(lo, int(d[k]))) if d.get(k, '').isdigit() else x
    return {'auto': d['mode'].lower() == 'auto', 'day': num('shorts per din', 1, 3, 1), 'each': num('ek recording se shorts', 1, 5, 3), 'old': num('purani recording hatao (din)', 1, 365, None)}
def download(dr, f, path):
    from googleapiclient.http import MediaIoBaseDownload
    with open(path, 'wb') as o:
        d, end = MediaIoBaseDownload(o, dr.files().get_media(fileId=f['id']), chunksize=64 << 20), False
        while not end: _, end = d.next_chunk(num_retries=8)
    if os.path.getsize(path) != int(f['size']): raise Busy('the download stopped half way')

# ---------- YouTube ----------
def videos_of(yt, playlist):
    ids, page = [], None
    while len(ids) < 1000:
        r = yt.playlistItems().list(part='contentDetails', playlistId=playlist, maxResults=50, pageToken=page).execute(num_retries=5)
        ids += [x['contentDetails']['videoId'] for x in r['items']]; page = r.get('nextPageToken')
        if not page: break
    out = {}
    for i in range(0, len(ids), 50):
        for v in yt.videos().list(part='snippet,status', id=','.join(ids[i:i + 50])).execute(num_retries=5)['items']:
            t = v['status'].get('publishAt') or v['snippet']['publishedAt']
            out[v['id']] = {'title': v['snippet']['title'], 'privacy': v['status']['privacyStatus'], 'planned': bool(v['status'].get('publishAt')),
                            'time': dt.datetime.fromisoformat(t.replace('Z', '+00:00')).astimezone(IST)}
    return out
def free_slot(taken, per_day, t=None):
    t = t or now()
    for d in range(60):
        for h in HOURS[per_day]:
            s = (t + dt.timedelta(days=d)).replace(hour=h, minute=0, second=0, microsecond=0)
            if s - t > dt.timedelta(hours=1) and all(abs((s - b).total_seconds()) > 7200 for b in taken): return s
utc = lambda t: t.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
def upload(yt, path, m, slot):
    from googleapiclient.http import MediaFileUpload
    st = {'privacyStatus': 'private', 'selfDeclaredMadeForKids': False}
    if slot: st['publishAt'] = utc(slot)
    body = {'snippet': {'title': m['title'], 'description': m['description'], 'tags': m['tags'], 'categoryId': '20', 'defaultLanguage': 'hi', 'defaultAudioLanguage': 'hi'}, 'status': st}
    req = yt.videos().insert(part='snippet,status', body=body, media_body=MediaFileUpload(path, chunksize=8 << 20, resumable=True)); r = None
    while r is None: _, r = req.next_chunk(num_retries=10)
    return r['id']

# ---------- Gemini ----------
_models = None
def models():
    global _models
    if _models is None:
        r = requests.get(GEM + 'models', params={'pageSize': 200}, headers={'x-goog-api-key': os.environ['GEMINI_API_KEY']}, timeout=60)
        if not r.ok: raise Busy(f'Gemini model list: {r.status_code}')
        have = [x['name'].split('/')[-1] for x in r.json().get('models', []) if 'generateContent' in x.get('supportedGenerationMethods', [])]
        ver = lambda n: float(re.search(r'gemini-(\d+(?:\.\d+)?)', n)[1])
        pick = lambda p: sorted([n for n in have if re.fullmatch(p, n)], key=ver, reverse=True)
        _models = pick(r'gemini-[\d.]+-flash')[:5] + pick(r'gemini-[\d.]+-flash-lite')[:2]; log('Gemini models:', _models)
    return _models
def gemini(prompt, clips):
    parts = []
    for i, c in enumerate(clips, 1): parts += [{'text': f'CLIP {i}:'}, {'inline_data': {'mime_type': 'video/mp4', 'data': base64.b64encode(open(c, 'rb').read()).decode()}, 'video_metadata': {'fps': 2}}]
    body = {'contents': [{'role': 'user', 'parts': parts + [{'text': prompt}]}], 'generationConfig': {'temperature': 0.4, 'responseMimeType': 'application/json'}}
    why = ''
    for turn in range(4):
        for m in list(models()):
            try: r = requests.post(f'{GEM}models/{m}:generateContent', json=body, headers={'x-goog-api-key': os.environ['GEMINI_API_KEY']}, timeout=400)
            except requests.RequestException as x: why = type(x).__name__; log('Gemini', m, why); continue
            if r.ok:
                t = ''.join(p.get('text', '') for p in ((r.json().get('candidates') or [{}])[0]).get('content', {}).get('parts', []) if not p.get('thought'))
                try: return json.loads(re.sub(r'^```(?:json)?|```$', '', t.strip()).strip())
                except ValueError: why = m + ': bad JSON'; log('Gemini', why); continue
            quota = ', '.join(sorted(set(re.findall(r'"quotaId": *"([^"]+)"', r.text)))); why = f'{m}: {r.status_code} {quota}'; log('Gemini', why, r.text[:200] if r.status_code == 400 else '')
            if r.status_code == 404 or 'PerDay' in quota: models().remove(m)
        if not models(): break
        time.sleep(40 + 40 * turn)
    raise Busy('Gemini did not answer: ' + why)
def prompt_for(n, titles):
    return f"""These {n} clips are from one BGMI (Battlegrounds Mobile India) gameplay recording of the Hindi YouTube channel "CRASH is Live". Pick the moments that make a good YouTube Short.
Answer with a JSON list, one object per clip, in clip order:
{{"clip": 1, "score": 0-10, "start": seconds, "end": seconds, "peak": seconds, "what": str, "hook": str, "title": str, "summary": str, "tags": [str], "captions": [{{"start": seconds, "end": seconds, "text": str}}]}}
- score: 8+ = clear kill, knock, clutch, funny or surprising moment that a stranger would watch to the end. 5-7 = decent fight. Below 5 = looting, running, menus, lobby, or nothing to see. Be strict.
- start, end: cut so that the action begins within 2 seconds and the clip stops 1 to 2 seconds after the result. 12 to 40 seconds long. "peak" is the most exciting instant. All times count from the start of that clip.
- what: only what is really visible, one sentence in English.
- hook: text for the first 3 seconds, max 32 characters, simple Hinglish in Roman script, makes people wait for the result. No emoji.
- title: max 70 characters, Hinglish in Roman script, contains "BGMI", natural search words, true to the clip. No emoji, no hashtags. Not one of these: {json.dumps(titles[:60], ensure_ascii=False)}
- summary: 2 sentences in Hinglish. tags: 6 to 10.
- captions: what the player really says, in Roman Hinglish, max 34 characters each. If nobody speaks clearly, give 2 to 4 short comments on what is seen at that second. Never two at the same time.
HONESTY: never invent a number of kills, a rank, a player name or a win that the picture does not show. Never write hack, mod, free UC, 100% or guaranteed. No swear words; leave such words out of captions.
If a clip is not BGMI, still judge it by the same rules and name the real game only if you are sure."""
BAD = re.compile(r'\b(hack|hacker|mod apk|free uc|100%|guarantee\w*|aimbot|cheat\w*)', re.I)
def clean(x, n): return ' '.join(re.sub(r'[<>#\U00010000-\U0010ffff\u2600-\u27bf]', '', str(x or '')).split())[:n].strip()
def checked(a, cands, titles):
    """Turns the answer into cuts that are safe to render; drops everything doubtful."""
    out = []
    for x in a if isinstance(a, list) else a.get('clips', []) if isinstance(a, dict) else []:
        try:
            c = cands[int(x['clip']) - 1]; ln = c['end'] - c['start']; s, e, p = (float(x[k]) for k in ('start', 'end', 'peak')); score = float(x['score'])
        except (KeyError, TypeError, ValueError, IndexError): continue
        if int(x['clip']) < 1 or score < 5: continue
        s = min(max(0, s), max(0, ln - 12)); e = min(ln, max(e, s + 12), s + 40); p = min(max(s + 1, p), e - .5)
        t, h = clean(x.get('title'), 80), clean(x.get('hook'), 36)
        if not t or not h or BAD.search(t + ' ' + h): continue
        if 'bgmi' not in t.lower() and len(t) < 70: t = 'BGMI ' + t
        if t.lower() in [q.lower() for q in titles + [o['title'] for o in out]]: t += ' Part 2'
        caps, last = [], 3.2                             # the hook owns the first seconds
        for k in x.get('captions') or []:
            try: a1, b1 = float(k['start']) - s, float(k['end']) - s
            except (KeyError, TypeError, ValueError): continue
            w = clean(k.get('text'), 40); a1 = max(a1, last); b1 = min(max(b1, a1 + 1), a1 + 4, e - s)
            if w and not BAD.search(w) and b1 - a1 >= .6: caps.append({'start': round(a1, 2), 'end': round(b1, 2), 'text': w}); last = b1 + .05
        out.append({'score': score, 'start': c['start'] + s, 'end': c['start'] + e, 'peak': p - s, 'hook': h, 'title': t, 'summary': clean(x.get('summary'), 400), 'what': clean(x.get('what'), 200),
                    'tags': [clean(q, 40) for q in x.get('tags') or [] if clean(q, 40) and not BAD.search(str(q))][:10], 'captions': caps})
    return sorted(out, key=lambda o: -o['score'])
def meta(o):
    d = f"{o['summary']}\n\nCRASH is Live par roz BGMI ke naye clips, tips aur live gameplay Hindi me. Channel ko SUBSCRIBE kar lo.\n\nAap is jagah kya karte? Comment me batao.\n\n#bgmi #shorts #bgmishorts"
    return {'title': f"{o['title']} #bgmi #shorts"[:98], 'description': d, 'tags': list(dict.fromkeys(['bgmi', 'bgmi shorts', 'crash is live', 'bgmi hindi'] + o['tags']))[:14]}

# ---------- the run ----------
YES, NO = {'ha', 'haa', 'haan', 'han', 'yes', 'y', 'ok', 'हाँ', 'हां', 'हा'}, {'na', 'nahi', 'nhi', 'no', 'n', 'नहीं', 'ना'}
def approve(yt, bk, rows, vids, cfg):
    """Schedules what he approved, and notes what has gone live."""
    n = 0
    for i, r in enumerate(rows, 1):
        if i == 1: continue
        id = (re.search(r'(?:shorts/|v=)([\w-]{11})', cell(r, 4)) or [0, ''])[1]; v = vids.get(id); st, a = cell(r, 6), cell(r, 5).lower()
        if st == 'Scheduled' and v and v['privacy'] == 'public': bk.put('Shorts', i, 7, [['Posted']]); r[6] = 'Posted'; n += 1
        elif st == 'Check karo' and v is None: bk.put('Shorts', i, 7, [['Channel par nahi mili']] if vids else [[st]]); r[6] = 'x' if vids else st
        elif st == 'Check karo' and a in NO: bk.put('Shorts', i, 7, [['Nahi dalni (private)']]); r[6] = 'x'; n += 1
        elif st == 'Check karo' and (a in YES or cfg['auto']):
            if v['privacy'] == 'public': bk.put('Shorts', i, 7, [['Posted']]); r[6] = 'Posted'; continue
            t = free_slot([x['time'] for x in vids.values() if x['planned'] or x['privacy'] == 'public'], cfg['day'])
            yt.videos().update(part='status', body={'id': id, 'status': {'privacyStatus': 'private', 'publishAt': utc(t), 'selfDeclaredMadeForKids': False}}).execute(num_retries=5)
            v.update(planned=True, time=t); bk.put('Shorts', i, 7, [['Scheduled', fmt(t)]]); r[6] = 'Scheduled'; log('SCHEDULED', id, fmt(t)); n += 1
    return n
def make(yt, bk, f, src, rows, vids, cfg):
    """All Shorts of one recording. Returns how many it has now, and a note."""
    dur = video.probe(src)['dur']
    if dur < 20: return 0, 'Recording 20 second se chhoti hai'
    mine = [tuple(map(float, cell(r, 2).split('-'))) for r in rows[1:] if cell(r, 1) == f['name'] and re.fullmatch(r'\d+-\d+', cell(r, 2))]   # made before an interrupted run
    if len(mine) >= cfg['each']: return len(mine), ''
    cands = video.candidates(src, dur, 8); log('Moments to look at:', [(round(c['start']), round(c['end'])) for c in cands])
    clips = [video.preview(src, c, f'{WORK}/look{i}.mp4') for i, c in enumerate(cands)]
    titles = [re.sub(r'\s*#\w+', '', v['title']) for v in vids.values()]
    cuts = checked(gemini(prompt_for(len(clips), titles), clips), cands, titles); n = len(mine)
    for o in cuts: log(o['score'], round(o['start']), round(o['end']), o['title'], '|', o['what'])
    for o in cuts:
        if n >= cfg['each']: break
        if any(o['start'] < b and o['end'] > a for a, b in mine): continue
        out = f'{WORK}/short.mp4'; video.render(src, o, out); m = meta(o)
        slot = free_slot([v['time'] for v in vids.values() if v['planned'] or v['privacy'] == 'public'], cfg['day']) if cfg['auto'] else None
        id = upload(yt, out, m, slot); mine.append((o['start'], o['end'])); n += 1
        vids[id] = {'title': m['title'], 'privacy': 'private', 'planned': bool(slot), 'time': slot or now()}
        bk.add('Shorts', [now().strftime('%d %b %Y'), f['name'], f"{o['start']:.0f}-{o['end']:.0f}", m['title'], f'https://www.youtube.com/shorts/{id}', '', 'Scheduled' if slot else 'Check karo', fmt(slot) if slot else '', o['hook']])
        log('UPLOADED', id, m['title'], fmt(slot) if slot else 'waiting for his ha')
    return n, '' if n else 'Isme koi achha action nahi mila'
def main(only_check=False):
    need = ['GEMINI_API_KEY', 'YT_CLIENT_ID', 'YT_CLIENT_SECRET', 'YT_REFRESH_TOKEN']; missing = [k for k in need if not os.environ.get(k)]
    def due(x):
        if os.environ.get('GITHUB_OUTPUT'): open(os.environ['GITHUB_OUTPUT'], 'a').write(f'due={str(bool(x)).lower()}\n')
    if missing: log('Setup baaki hai. Ye GitHub Secrets daalo:', ', '.join(missing)); due(False); return
    yt, dr, sh, pl = services()
    root = ensure(dr, ROOT, FOLDER, 'root'); new, done = ensure(dr, NEW, FOLDER, root), ensure(dr, DONE, FOLDER, root); bk = Book(sh, ensure(dr, BOOK, SHEET, root))
    cfg = settings(bk.read('Settings')); rows, recs = bk.read('Shorts'), bk.read('Recordings'); vids = videos_of(yt, pl)
    if only_check: approve(yt, bk, rows, vids, cfg)
    files = dr.files().list(q=f"'{new}' in parents and trashed=false", orderBy='createdTime', pageSize=100, fields='files(id,name,mimeType,size,createdTime)').execute(num_retries=5)['files']
    tries = {cell(r, 4): (i, int(cell(r, 5) or 0)) for i, r in enumerate(recs, 1) if i > 1}
    todo = [f for f in files if (f['mimeType'].startswith('video/') or re.search(r'\.(mp4|mkv|mov|webm|avi)$', f['name'], re.I)) and int(f.get('size', 0)) and tries.get(f['id'], (0, 0))[1] < 3]
    waiting = sum(cell(r, 6) in ('Check karo', 'Scheduled') for r in rows[1:]); log(f'Mode: {"Auto" if cfg["auto"] else "Check"} | new recordings: {len(todo)} | Shorts in stock: {waiting}')
    if only_check:
        if cfg['old']:
            t = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=cfg['old'])).strftime('%Y-%m-%dT%H:%M:%S')
            for f in dr.files().list(q=f"'{done}' in parents and trashed=false and modifiedTime < '{t}' and mimeType contains 'video/'", fields='files(id,name)').execute(num_retries=5)['files']:
                dr.files().update(fileId=f['id'], body={'trashed': True}).execute(num_retries=5); log('to Trash:', f['name'])
        due(todo and waiting < MAX_WAITING); return
    os.makedirs(WORK, exist_ok=True); began = time.time()
    for f in todo:
        if waiting >= MAX_WAITING or time.time() - began > 75 * 60: break
        row, k = tries.get(f['id'], (0, 0)); src = f'{WORK}/recording'; log('Recording:', f['name'], round(int(f['size']) / 1e6), 'MB')
        def note(n, text, k):
            nonlocal row
            line = [now().strftime('%d %b %Y'), f['name'], str(n), text, f['id'], str(k)]
            if row: bk.put('Recordings', row, 1, [line])
            else: bk.add('Recordings', line); row = next(i for i, r in enumerate(bk.read('Recordings'), 1) if cell(r, 4) == f['id'])
        try:
            download(dr, f, src); n, text = make(yt, bk, f, src, rows, vids, cfg)
        except Busy as e: log('Stopped for now, the next run tries again:', e); note(0, 'Service busy, apne aap dobara try hogi', k); return
        except Exception as e:
            log('failed:', type(e).__name__, str(e)[:800]); note(0, f'Nahi ban payi ({type(e).__name__}), koshish {k + 1} / 3', k + 1); continue
        finally:
            if os.path.exists(src): os.remove(src)
        note(n, text or 'Ho gaya', k); waiting += n; rows = bk.read('Shorts')
        dr.files().update(fileId=f['id'], addParents=done, removeParents=new, body={'modifiedTime': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}, fields='id').execute(num_retries=5)
if __name__ == '__main__': main('check' in sys.argv[1:])
