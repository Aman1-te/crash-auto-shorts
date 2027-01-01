"""CRASH is Live: takes new gameplay recordings from Google Drive, cuts the best moments into Shorts
and schedules them on YouTube. Runs on GitHub Actions. No paid service, no Claude needed."""
import base64, datetime as dt, io, json, os, re, subprocess, sys, time
import requests
import special, video, voice

CHANNEL = 'UCMjhk9MEglUyBI-j2eQv1xg'          # CRASH is Live. Uploads to any other channel are refused.
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
WORK = os.path.abspath(os.environ.get('WORK', 'work'))
GEM = 'https://generativelanguage.googleapis.com/v1beta/'
ROOT, NEW, DONE, BOOK = 'CRASH is Live Shorts', '1 Nayi Recording', '2 Ho Gayi', 'CRASH is Live Shorts'
HEAD = {'Shorts': ['Banne ki date', 'Recording', 'Recording me kahan (sec)', 'Title', 'Video link', 'Theek hai? (ha / na)', 'Status', 'Publish time (IST)', 'Hook'],
        'Recordings': ['Date', 'Recording', 'Kitni Shorts bani', 'Note', 'File ID', 'Koshish'],
        'Settings': ['Setting', 'Value', 'Matlab'],
        'Channel': ['Upload date', 'Title', 'Length (sec)', 'Views', 'Likes', 'Comments', 'Public / Private', 'Link']}
DEFAULTS = [['Mode', 'Auto', 'Auto = apne aap schedule (rokna ho to Shorts tab me "na" likho). Check = pehle aap "ha" likhoge'],
            ['Shorts per din', '4', '1 se 4 (4 = subah 10, dopahar 1, shaam 6, raat 9)'],
            ['Awaaz', 'ha', 'ha = aapki awaaz me commentary (Drive ke CRASH folder me "awaaz" naam ki file chahiye). na = band'],
            ['Ek recording se Shorts', '3', '1 se 5'],
            ['Purani recording hatao (din)', '1', 'Khaali = kabhi nahi. 1 = kaam hone ke 1 din baad recording Drive ke Trash me jayegi (30 din tak wapas aa sakti hai)'],
            ['Tyohaar wish', 'ha', 'ha = har tyohaar par subah 7:30 ek wish Short. na = band'],
            ['Tips Shorts', 'ha', 'ha = Budh aur Shanivaar 3:30 PM par ek "3 tips" Short aapki recording par. na = band'],
            ['Kills mix', 'ha', 'ha = recording me 4 ya zyada pakke kills ho to ek Short me sab kills ek saath. na = band']]
HOURS = {1: [18], 2: [13, 18], 3: [13, 18, 21], 4: [10, 13, 18, 21]}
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
def show_settings(bk, rows):
    """Settings that came later are added below his own ones; his values stay."""
    have = {cell(r, 0).lower() for r in rows}
    for d in DEFAULTS:
        if d[0].lower() not in have: bk.add('Settings', d); log('new setting in the sheet:', d[0])
def settings(rows):
    d = {cell(r, 0).lower(): cell(r, 1) for r in DEFAULTS + rows[1:]}
    num = lambda k, lo, hi, x: min(hi, max(lo, int(d[k]))) if d.get(k, '').isdigit() else x
    return {'auto': d['mode'].lower() == 'auto', 'voice': d.get('awaaz', '').lower() not in NO, 'wish': d['tyohaar wish'].lower() not in NO, 'tips': d['tips shorts'].lower() not in NO, 'mix': d['kills mix'].lower() not in NO, 'day': num('shorts per din', 1, 4, 4), 'each': num('ek recording se shorts', 1, 5, 3), 'old': num('purani recording hatao (din)', 1, 365, None)}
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
        for v in yt.videos().list(part='snippet,status,statistics,contentDetails', id=','.join(ids[i:i + 50])).execute(num_retries=5)['items']:
            t = v['status'].get('publishAt') or v['snippet']['publishedAt']
            out[v['id']] = {'title': v['snippet']['title'], 'privacy': v['status']['privacyStatus'], 'planned': bool(v['status'].get('publishAt')), 'stats': v.get('statistics', {}), 'len': v.get('contentDetails', {}).get('duration', ''),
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

def channel_tab(bk, vids):
    """Once a day: every video of the channel with its numbers."""
    top = 'Upload date (' + now().strftime('%d %b') + ' ko update)'
    if cell((bk.read('Channel') or [[]])[0], 0) == top: return
    def sec(t): m = re.fullmatch(r'P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?', t); return sum(int(x or 0) * k for x, k in zip(m.groups(), (86400, 3600, 60, 1))) if m else 0
    rows = [[v['time'].strftime('%Y-%m-%d'), v['title'], sec(v['len'])] + [int(v['stats'].get(k, 0)) for k in ('viewCount', 'likeCount', 'commentCount')] + ['Scheduled' if v['planned'] else v['privacy'].title(), 'https://youtu.be/' + i] for i, v in sorted(vids.items(), key=lambda x: x[1]['time'], reverse=True)]
    bk.put('Channel', 1, 1, [[top] + HEAD['Channel'][1:]] + rows); log('Channel tab:', len(rows), 'videos')
LISTS = [('BGMI Kills and Gameplay Shorts', r'kill|maar|dher|fight|rush|tdm|clutch|jeet|knock|m24|shot'), ('BGMI Settings and Sensitivity', r'sensi|setting|gyro|recoil|joystick|fps'), ('BGMI Tips and Tricks', r'kaise kare|trick|tips|landing|jiggle')]
def to_lists(yt, ids, vids):
    """A Short that has gone live joins the playlists that fit its title; a missing playlist is made."""
    have, page = {}, None
    while True:
        r = yt.playlists().list(part='snippet', mine=True, maxResults=50, pageToken=page).execute(num_retries=5); have.update({p['snippet']['title']: p['id'] for p in r['items']}); page = r.get('nextPageToken')
        if not page: break
    for name, words in LISTS:
        want = [i for i in ids if re.search(words, vids[i]['title'].lower())]; inside, page = set(), None
        while want and name in have:
            r = yt.playlistItems().list(part='contentDetails', playlistId=have[name], maxResults=50, pageToken=page).execute(num_retries=5); inside |= {x['contentDetails']['videoId'] for x in r['items']}; page = r.get('nextPageToken')
            if not page: break
        for i in want:
            if i in inside: continue
            if name not in have: have[name] = yt.playlists().insert(part='snippet,status', body={'snippet': {'title': name, 'description': 'CRASH is Live ke BGMI Shorts.'}, 'status': {'privacyStatus': 'public'}}).execute(num_retries=5)['id']
            yt.playlistItems().insert(part='snippet', body={'snippet': {'playlistId': have[name], 'resourceId': {'kind': 'youtube#video', 'videoId': i}}}).execute(); log('playlist:', name, i)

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
def gemini(prompt, clips, lite=False):
    """The small lite models guess too much about video: only for a recording that has waited half a day."""
    parts = []
    for i, c in enumerate(clips, 1): parts += [{'text': f'CLIP {i}:'}, {'inline_data': {'mime_type': 'video/mp4', 'data': base64.b64encode(open(c, 'rb').read()).decode()}, 'video_metadata': {'fps': 2}}]
    body = {'contents': [{'role': 'user', 'parts': parts + [{'text': prompt}]}], 'generationConfig': {'temperature': 0.4, 'responseMimeType': 'application/json'}}
    why = ''
    for turn in range(4):
        for m in [m for m in models() if lite or 'lite' not in m]:
            try: r = requests.post(f'{GEM}models/{m}:generateContent', json=body, headers={'x-goog-api-key': os.environ['GEMINI_API_KEY']}, timeout=300)
            except requests.RequestException as x: why = type(x).__name__; log('Gemini', m, why); continue
            if r.ok:
                t = ''.join(p.get('text', '') for p in ((r.json().get('candidates') or [{}])[0]).get('content', {}).get('parts', []) if not p.get('thought'))
                try: return json.loads(re.sub(r'^```(?:json)?|```$', '', t.strip()).strip())
                except ValueError: why = m + ': bad JSON'; log('Gemini', why); continue
            quota = ', '.join(sorted(set(re.findall(r'"quotaId": *"([^"]+)"', r.text)))); why = f'{m}: {r.status_code} {quota}'; log('Gemini', why, r.text[:200] if r.status_code == 400 else '')
            if r.status_code == 404 or 'PerDay' in quota: models().remove(m)
        if not any(lite or 'lite' not in m for m in models()): break
        time.sleep(40 + 40 * turn)
    raise Busy('Gemini did not answer: ' + why)
def prompt_for(n, titles, name):
    return f"""These {n} clips are from one BGMI (Battlegrounds Mobile India) gameplay recording of the Hindi YouTube channel "CRASH is Live". Pick the moments that make a good YouTube Short.
The player named the recording: "{name}". Use what it says (mode, weapon, challenge) in titles if the picture agrees.
Answer with a JSON list, one object per clip, in clip order:
{{"clip": 1, "score": 0-10, "start": seconds, "end": seconds, "peak": seconds, "what": str, "result_text": str, "hook": str, "title": str, "summary": str, "tags": [str], "kills": [seconds], "captions": [{{"start": seconds, "end": seconds, "text": str}}]}}
- score: 8+ = clear kill, knock, clutch, funny or surprising moment that a stranger would watch to the end. 5-7 = decent fight. Below 5 = looting, running, menus, lobby, or nothing to see. Be strict.
- start, end: cut so that the action begins within 2 seconds and the clip stops 1 to 2 seconds after the result. 12 to 40 seconds long. "peak" is the most exciting instant. All times count from the start of that clip.
- what: only what is really visible, one sentence in English: weapon, place, who is knocked, how the score on top changes.
- result_text: the exact words on screen that show the match or round was won, such as WINNER or VICTORY. Empty if no such words appear; then never say anything about winning, victory, a squad wipe or a clutch.
- hook: text for the first 3 seconds, max 32 characters, simple Hinglish in Roman script, makes people wait for the result. No emoji.
- title: 30 to 70 characters, a natural HINGLISH sentence in Roman script (Hindi words such as kaise, ne, ko, kiya, gaya, se, me), never plain English, contains "BGMI", names the weapon or the situation, true to the clip. Style: "BGMI M24 Se Do Bande Ek Saath Kaise Maare", "Ghar Ke Peeche Chhupa Tha Enemy, BGMI TDM". No emoji, no hashtags. Not one of these: {json.dumps(titles[:60], ensure_ascii=False)}
- summary: 2 sentences in Hinglish. tags: 6 to 10.
- kills: every second at which the PLAYER's own kill or knock is confirmed on the screen (kill banner, or the score of the player's side goes up right after the player's shot). Only sure ones, else an empty list.
- Prefer the stretch with the most kills by the player.
- captions: what the player really says, in Roman Hinglish, max 34 characters each. If nobody speaks clearly, give 2 to 4 short comments on what is seen at that second. Never two at the same time.
HONESTY: never invent a number of kills, a rank, a player name or a win that the picture does not show. Never write hack, mod, free UC, 100% or guaranteed. No swear words; leave such words out of captions.
If a clip is not BGMI, still judge it by the same rules and name the real game only if you are sure."""
HINDI = re.compile(r'\b(ka|ki|ke|ko|ne|se|me|mein|par|pe|hai|ho|tha|the|thi|kiya|kaise|kya|kyu|gaya|gaye|gayi|diya|liya|maara|maare|mara|mila|aaya|aaye|ek|do|teen|bhi|hi|nahi|jab|phir|wala|wale|karo|dekho)\b', re.I)
WON = re.compile(r'\b(victory|jeet\w*|win|won|winner|squad wipe|wipe|clutch|ace|chicken dinner|champion)\b', re.I)
def verify_prompt(items):
    return f"""These {len(items)} clips are finished YouTube Shorts from a BGMI recording, and below is the text written for them. Watch each clip and compare every line with the picture.
{json.dumps(items, ensure_ascii=False)}
Answer with the same JSON list, same fields, same order. Rewrite each hook, title, summary and caption that says something the clip does not show at that second (kills, knocks, winning, enemy numbers, weapon), and remove a caption when nothing true and interesting can be said. Correct "kills": the seconds at which the player's own kill or knock is confirmed on the screen, only sure ones. Leave correct lines unchanged. Keep simple Hinglish in Roman script, no emoji, the same length limits (hook 32, title 70, caption 34 characters), and "BGMI" in the title. result_text only if those words really stand on the screen."""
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
        won = bool(clean(x.get('result_text'), 60))
        if not t or not h or BAD.search(t + ' ' + h): continue
        if not HINDI.search(t) or not won and WON.search(t + ' ' + h): log('left out, title or hook not good:', t, '|', h); continue
        if 'bgmi' not in t.lower() and len(t) < 70: t = 'BGMI ' + t
        if t.lower() in [q.lower() for q in titles + [o['title'] for o in out]]: t += ' Part 2'
        caps, last = [], 3.2                             # the hook owns the first seconds
        for k in x.get('captions') or []:
            try: a1, b1 = float(k['start']) - s, float(k['end']) - s
            except (KeyError, TypeError, ValueError): continue
            w = clean(k.get('text'), 40); a1 = max(a1, last); b1 = min(max(b1, a1 + 1), a1 + 4, e - s)
            if w and not BAD.search(w) and (won or not WON.search(w)) and b1 - a1 >= .6: caps.append({'start': round(a1, 2), 'end': round(b1, 2), 'text': w}); last = b1 + .05
        ks = []
        for k in sorted(float(z) - s for z in x.get('kills') or [] if isinstance(z, (int, float))):
            if .3 < k < e - s - .3 and (not ks or k - ks[-1] > .8): ks.append(round(k, 2))
        out.append({'score': score, 'kills': ks[:9], 'start': c['start'] + s, 'end': c['start'] + e, 'peak': p - s, 'hook': h, 'title': t, 'summary': clean(x.get('summary'), 400) if won or not WON.search(str(x.get('summary'))) else '', 'result_text': clean(x.get('result_text'), 60), 'what': clean(x.get('what'), 200),
                    'tags': [clean(q, 40) for q in x.get('tags') or [] if clean(q, 40) and not BAD.search(str(q))][:10], 'captions': caps})
    return sorted(out, key=lambda o: -o['score'])
POOL = ['bgmi', 'bgmi shorts', 'crash is live', 'bgmi hindi', 'bgmi gameplay', 'battlegrounds mobile india', 'bgmi india', 'bgmi highlights', 'bgmi clips', 'bgmi new video', 'bgmi gameplay hindi', 'bgmi shorts video', 'mobile gaming india', 'gaming shorts', 'bgmi short video', 'gaming shorts hindi', 'bgmi gamer', 'indian gamer']
ONLY = [(r'kill|knock|maar|dher', ['bgmi kills', 'bgmi kill montage', 'bgmi best kills']), (r'tdm', ['bgmi tdm', 'tdm gameplay', 'bgmi tdm kills']), (r'm24', ['m24 bgmi', 'm24 headshot']), (r'awm', ['awm bgmi', 'awm kills']), (r'sniper|sniping|m24|awm|kar98', ['bgmi sniper', 'bgmi sniping']), (r'm416', ['m416 bgmi', 'm416 spray']), (r'akm', ['akm bgmi', 'akm spray']), (r'headshot', ['bgmi headshot', 'bgmi headshot tips']), (r'1v1|1 v 1', ['bgmi 1v1']), (r'1v4|clutch', ['bgmi clutch', 'bgmi 1v4 clutch']),
        (r'squad', ['bgmi squad', 'bgmi solo vs squad']), (r'erangel', ['erangel bgmi']), (r'livik', ['livik bgmi']), (r'sensi|setting|gyro', ['bgmi sensitivity', 'bgmi best sensitivity', 'bgmi settings']), (r'tip|trick', ['bgmi tips', 'bgmi tips and tricks', 'bgmi tricks hindi']), (r'grenade', ['bgmi grenade tips']), (r'live', ['bgmi live', 'bgmi live stream'])]
def fill(own, text, pool=POOL, limit=480):
    """The writer's tags first, then common searches that fit the text, up to YouTube's limit of 500 characters."""
    out, size = [], 0
    for t in pool[:4] + own + [x for p, xs in ONLY if re.search(p, text.lower()) for x in xs] + pool[4:]:
        t = clean(re.sub(r'[",]', ' ', str(t)), 50).lower(); n = len(t) + (2 if ' ' in t else 0) + 1
        if len(t) > 1 and t not in out and size + n <= limit and not BAD.search(t): out.append(t); size += n
    return out
def meta(o):
    d = f"{o['summary']}\n\nCRASH is Live par roz BGMI ke naye clips, tips aur live gameplay Hindi me. Channel ko SUBSCRIBE kar lo.\n\nAap is jagah kya karte? Comment me batao.\n\n#bgmi #shorts #bgmishorts"
    return {'title': f"{o['title']} #bgmi #shorts"[:98], 'description': d, 'tags': fill(o['tags'], o['title'] + ' ' + o['summary'])}

# ---------- the run ----------
YES, NO = {'ha', 'haa', 'haan', 'han', 'yes', 'y', 'ok', 'हाँ', 'हां', 'हा'}, {'na', 'nahi', 'nhi', 'no', 'n', 'नहीं', 'ना'}
def pack(yt, bk, rows, vids, cfg):
    """Moves scheduled Shorts forward into empty slots, after a change of "Shorts per din" or a "na". Times he chose himself in Studio are not touched."""
    mine = sorted((vids[i]['time'], n, i) for n, r in enumerate(rows, 1) for i in [cell(r, 4)[-11:]] if n > 1 and cell(r, 6) == 'Scheduled' and i in vids and vids[i]['planned'])
    for old, n, i in mine:
        if old.minute or old.hour not in {h for x in HOURS.values() for h in x} or old - now() < dt.timedelta(hours=1): continue
        t = free_slot([v['time'] for k, v in vids.items() if k != i and (v['planned'] or v['privacy'] == 'public')], cfg['day'])
        if not t or t >= old: continue
        yt.videos().update(part='status', body={'id': i, 'status': {'privacyStatus': 'private', 'publishAt': utc(t), 'selfDeclaredMadeForKids': False}}).execute(num_retries=5)
        vids[i]['time'] = t; bk.put('Shorts', n, 8, [[fmt(t)]]); log('MOVED', i, fmt(old), '->', fmt(t))
def approve(yt, bk, rows, vids, cfg):
    """Schedules what he approved, and notes what has gone live."""
    n = 0
    for i, r in enumerate(rows, 1):
        if i == 1: continue
        id = (re.search(r'(?:shorts/|v=)([\w-]{11})', cell(r, 4)) or [0, ''])[1]; v = vids.get(id); st, a = cell(r, 6), cell(r, 5).lower()
        if st == 'Scheduled' and v and v['privacy'] == 'public': bk.put('Shorts', i, 7, [['Posted']]); r[6] = 'Posted'; n += 1
        elif st == 'Scheduled' and v and a in NO:                     # he stops one that was scheduled by itself
            yt.videos().update(part='status', body={'id': id, 'status': {'privacyStatus': 'private', 'selfDeclaredMadeForKids': False}}).execute(num_retries=5)
            v.update(planned=False); bk.put('Shorts', i, 7, [['Nahi dalni (private)', '']]); r[6] = 'x'; n += 1
        elif st == 'Check karo' and v is None: bk.put('Shorts', i, 7, [['Channel par nahi mili']] if vids else [[st]]); r[6] = 'x' if vids else st
        elif st == 'Check karo' and (v['planned'] or v['privacy'] == 'public'):      # he did it himself in Studio: his time stays
            r[6] = 'Scheduled' if v['planned'] else 'Posted'; bk.put('Shorts', i, 7, [[r[6], fmt(v['time'])]]); n += 1
        elif st == 'Check karo' and a in NO: bk.put('Shorts', i, 7, [['Nahi dalni (private)']]); r[6] = 'x'; n += 1
        elif st == 'Check karo' and (a in YES or cfg['auto']):
            if v['privacy'] == 'public': bk.put('Shorts', i, 7, [['Posted']]); r[6] = 'Posted'; continue
            t = free_slot([x['time'] for x in vids.values() if x['planned'] or x['privacy'] == 'public'], cfg['day'])
            yt.videos().update(part='status', body={'id': id, 'status': {'privacyStatus': 'private', 'publishAt': utc(t), 'selfDeclaredMadeForKids': False}}).execute(num_retries=5)
            v.update(planned=True, time=t); bk.put('Shorts', i, 7, [['Scheduled', fmt(t)]]); r[6] = 'Scheduled'; log('SCHEDULED', id, fmt(t)); n += 1
    live = [i for i in (cell(r, 4)[-11:] for r in rows[1:] if cell(r, 6) == 'Posted') if i in vids and vids[i]['time'] > now() - dt.timedelta(days=3)]      # looked at again for three days, so a hiccup mends itself
    if live:
        try: to_lists(yt, live, vids)
        except Exception as x: log('playlists not updated:', type(x).__name__, str(x)[:200])      # never stops a Short
    return n
def commentary(o, src, ref, seed, used):
    """His voice for one Short, or None: no sample, he already speaks in the recording, or the voice tool failed."""
    if not ref: return None
    try:
        T = o['end'] - o['start']; own = f'{WORK}/own.wav'
        if video.probe(src)['audio']:
            video.run('-ss', o['start'], '-t', T, '-i', src, '-vn', '-ac', 1, '-ar', 16000, own)
            if sum(b - a for a, b, _ in voice.listen(own)) > .15 * T: log('voice left out: he speaks himself'); return None
        return voice.make(ref, o['kills'], T, seed, WORK, log, used)
    except Exception as x: log('voice left out:', type(x).__name__, str(x)[:200]); return None
def sample(dr, root):
    """The voice sample from Drive, as a clean 25 second file."""
    fs = [f for f in dr.files().list(q=f"'{root}' in parents and trashed=false", pageSize=100, fields='files(id,name,mimeType,size)').execute(num_retries=5)['files'] if re.search('awaaz|awaz|voice', f['name'].lower()) and f['mimeType'].split('/')[0] in ('audio', 'video')]
    if not fs: log('voice: no "awaaz" file in the CRASH folder, Shorts are made without it'); return None
    try: download(dr, fs[0], f'{WORK}/sample.bin'); video.run('-i', f'{WORK}/sample.bin', '-vn', '-ac', 1, '-ar', voice.RATE, '-af', 'highpass=f=70,silenceremove=start_periods=1:start_threshold=-42dB:stop_periods=-1:stop_duration=0.28:stop_threshold=-40dB,loudnorm=I=-18:LRA=11', '-t', 25, f'{WORK}/sample.wav'); log('sample starts at', voice.liveliest_first(f'{WORK}/sample.wav')); return f'{WORK}/sample.wav'
    except Exception as x: log('voice sample not usable:', type(x).__name__); return None
SAID = []                                          # lines of the last Shorts of this run
MIX = ['BGMI Ke {n} Kills Ek Saath, Aakhri Wala Dekho', 'Ek Hi Recording Me {n} Kills, BGMI Kills Mix', '{n} Enemy Aaye Aur {n} Hi Gaye, BGMI Kills', 'BGMI Me {n} Kills Ek Ke Baad Ek', 'Ginte Jao, Pure {n} Kills Hai, BGMI']
def publish(yt, bk, vids, m, out, slot, name, where, hook):
    """Uploads one Short and writes it in the sheet."""
    id = upload(yt, out, m, slot); vids[id] = {'title': m['title'], 'privacy': 'private', 'planned': bool(slot), 'time': slot or now()}
    bk.add('Shorts', [now().strftime('%d %b %Y'), name, where, m['title'], f'https://www.youtube.com/shorts/{id}', '', 'Scheduled' if slot else 'Check karo', fmt(slot) if slot else '', hook])
    log('UPLOADED', id, m['title'], fmt(slot) if slot else 'waiting for his ha')
busy_times = lambda vids: [v['time'] for v in vids.values() if v['planned'] or v['privacy'] == 'public']
def kill_short(yt, bk, f, src, cuts, vids, cfg, ref):
    """One Short with all sure kills of the recording. Returns 1 if it was made. A problem here never stops the other Shorts."""
    ks = []
    for k in sorted(o['start'] + k for o in cuts for k in o['kills']):
        if not ks or k - ks[-1] > .8: ks.append(k)
    if len(ks) < 4: log('kills mix: only', len(ks), 'sure kills'); return 0
    try:
        mix, out = f'{WORK}/mix.mp4', f'{WORK}/short.mp4'; at, T = video.kill_mix(src, ks, mix); n = len(at)
        if n < 4: return 0
        old = [v['title'].lower() for v in vids.values()]; t = next((x for x in (x.format(n=n) for x in MIX) if not any(q.startswith(x.lower()) for q in old)), MIX[0].format(n=n) + ' Part ' + str(len(old)))
        o = {'start': 0, 'end': T, 'peak': min(at[-1], T - .5), 'kills': at, 'hook': f'{n} kills ek saath!', 'title': t, 'summary': f'Is recording ke {n} kills ek hi Short me, ek ke baad ek. Aakhri wala zaroor dekhna.', 'tags': ['bgmi kills', 'bgmi kill montage', 'bgmi all kills'], 'captions': [{'start': a, 'end': min(a + 1.4, T), 'text': f'Kill {i}'} for i, a in enumerate(at, 1) if a > 3.2 and (i == n or at[i] - a > 1.4)]}
        said = commentary(o, mix, ref, f['id'] + '-mix', SAID); SAID[:] = (SAID + (said[2] if said else []))[-24:]; video.render(mix, o, out, said and said[:2])
    except Exception as x: log('kills mix left out:', type(x).__name__, str(x)[:300]); return 0
    publish(yt, bk, vids, meta(o), out, free_slot(busy_times(vids), cfg['day']) if cfg['auto'] else None, f['name'], 'sab kills', o['hook']); return 1
def names(rows): return [cell(r, 1) for r in rows[1:]]
def extra_meta(x):
    return {'title': f"{x['title']} #shorts"[:98], 'description': f"{x['summary']}\n\nCRASH is Live par roz BGMI ke naye clips, tips aur live gameplay Hindi me. Channel ko SUBSCRIBE kar lo.\n\n#{x['hash']} #crashislive #shorts", 'tags': fill(x['tags'], x['title'] if x['hash'] == 'bgmitips' else '', POOL if x['hash'] == 'bgmitips' else ['crash is live', 'festival wishes', 'wishes shorts', 'festival status'])}
def greet(yt, bk, rows, vids, ref):
    """The Short for a festival in the next two days."""
    job = special.festival_due(names(rows), now())
    if not job: return
    out = f'{WORK}/special.mp4'
    try: x = special.make_festival(ref, job[0], WORK, out, log)
    except Exception as e: log('festival Short not made:', type(e).__name__, str(e)[:300]); return
    publish(yt, bk, vids, extra_meta(x), out, job[1], job[0]['mark'], '', x['hook'])
def teach(yt, bk, rows, vids, src, ref):
    """A tips Short over this recording, if the next Wednesday or Saturday has none."""
    try:
        job = special.tip_due(names(rows), busy_times(vids), now()); out = f'{WORK}/special.mp4'; x = job and special.make_tips(ref, job[0], src, WORK, out, log)
    except Exception as e: log('tips Short not made:', type(e).__name__, str(e)[:300]); return
    if x: publish(yt, bk, vids, extra_meta(x), out, job[1], job[0]['mark'], '', x['hook'])
def make(yt, bk, f, src, rows, vids, cfg, ref=None):
    """All Shorts of one recording. Returns how many it has now, and a note."""
    dur = video.probe(src)['dur']
    if dur < 20: return 0, 'Recording 20 second se chhoti hai'
    mine = [tuple(map(float, cell(r, 2).split('-'))) for r in rows[1:] if cell(r, 1) == f['name'] and re.fullmatch(r'\d+-\d+', cell(r, 2))]   # made before an interrupted run
    if len(mine) + any(cell(r, 1) == f['name'] and cell(r, 2) == 'sab kills' for r in rows[1:]) >= cfg['each']: return cfg['each'], ''
    cands = video.candidates(src, dur, 8); log('Moments to look at:', [(round(c['start']), round(c['end'])) for c in cands])
    clips = [video.preview(src, c, f'{WORK}/look{i}.mp4') for i, c in enumerate(cands)]
    titles = [re.sub(r'\s*#\w+', '', v['title']) for v in vids.values()]
    lite = f.get('createdTime', '9') < (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=12)).strftime('%Y-%m-%dT%H:%M:%S')
    ask = prompt_for(len(clips), titles, clean(os.path.splitext(f['name'])[0], 90)); n = len(mine); a = gemini(ask, clips, lite); cuts = checked(a, cands, titles)
    if not cuts and any(float(x.get('score') or 0) >= 5 for x in a if isinstance(x, dict)):
        cuts = checked(gemini(ask + '\nYour last titles were refused: they were plain English or spoke of winning without WINNER on the screen. Write real Hinglish.', clips, lite), cands, titles)
    cuts = [o for o in cuts if not any(o['start'] < b and o['end'] > a1 for a1, b in mine)][:cfg['each'] - n + 1]
    if cuts:                                         # a second look: is every written line really in the picture?
        seen = [video.preview(src, o, f'{WORK}/cut{i}.mp4') for i, o in enumerate(cuts)]
        items = [{'clip': i, **{k: o[k] for k in ('hook', 'title', 'summary', 'result_text', 'kills', 'captions')}} for i, o in enumerate(cuts, 1)]; b = gemini(verify_prompt(items), seen, lite); fixed = []
        for x in b if isinstance(b, list) else []:
            i = x.get('clip') if isinstance(x, dict) else None
            if not isinstance(i, int) or not 1 <= i <= len(cuts): continue
            o = cuts[i - 1]; q = checked([{**x, 'score': o['score'], 'start': 0, 'end': o['end'] - o['start'], 'peak': o['peak'], 'tags': o['tags'], 'what': o['what']}], cuts, titles + [z['title'] for z in fixed])
            fixed += q
        if not fixed: raise RuntimeError('no text survived the second look')
        cuts = fixed
    mixed = any(cell(r, 1) == f['name'] and cell(r, 2) == 'sab kills' for r in rows[1:]); n += mixed
    if cfg['mix'] and not mixed and n < cfg['each']: n += kill_short(yt, bk, f, src, cuts, vids, cfg, ref)
    for o in cuts: log(o['score'], round(o['start']), round(o['end']), o['title'], '|', o['what'])
    for o in cuts:
        if n >= cfg['each']: break
        if any(o['start'] < b and o['end'] > a for a, b in mine): continue
        out = f'{WORK}/short.mp4'; said = commentary(o, src, ref, f"{f['id']}-{o['start']:.0f}", SAID); SAID[:] = (SAID + (said[2] if said else []))[-24:]; video.render(src, o, out, said and said[:2]); m = meta(o)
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
    if only_check:
        show_settings(bk, bk.read('Settings'))
        approve(yt, bk, rows, vids, cfg); pack(yt, bk, rows, vids, cfg)
        try: channel_tab(bk, vids)
        except Exception as x: log('Channel tab not updated:', type(x).__name__, str(x)[:150])
    files = dr.files().list(q=f"'{new}' in parents and trashed=false", orderBy='createdTime', pageSize=100, fields='files(id,name,mimeType,size,createdTime)').execute(num_retries=5)['files']
    tries = {cell(r, 4): (i, int(cell(r, 5) or 0)) for i, r in enumerate(recs, 1) if i > 1}
    todo = [f for f in files if (f['mimeType'].startswith('video/') or re.search(r'\.(mp4|mkv|mov|webm|avi)$', f['name'], re.I)) and int(f.get('size', 0)) and tries.get(f['id'], (0, 0))[1] < 3]
    waiting = sum(cell(r, 6) in ('Check karo', 'Scheduled') for r in rows[1:]); log(f'Mode: {"Auto" if cfg["auto"] else "Check"} | new recordings: {len(todo)} | Shorts in stock: {waiting}')
    if only_check:
        if cfg['old']:
            t = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=cfg['old'])).strftime('%Y-%m-%dT%H:%M:%S')
            for f in dr.files().list(q=f"'{done}' in parents and trashed=false and modifiedTime < '{t}' and mimeType contains 'video/'", fields='files(id,name)').execute(num_retries=5)['files']:
                dr.files().update(fileId=f['id'], body={'trashed': True}).execute(num_retries=5); log('to Trash:', f['name'])
        due(todo and waiting < MAX_WAITING or cfg['auto'] and cfg['wish'] and special.festival_due(names(rows), now())); return
    os.makedirs(WORK, exist_ok=True); began = time.time(); party = cfg['auto'] and cfg['wish'] and special.festival_due(names(rows), now()); ref = sample(dr, root) if cfg['voice'] and (todo or party) else None
    if party: greet(yt, bk, rows, vids, ref)
    for f in todo:
        if waiting >= MAX_WAITING or time.time() - began > 75 * 60: break
        row, k = tries.get(f['id'], (0, 0)); src = f'{WORK}/recording'; log('Recording:', f['name'], round(int(f['size']) / 1e6), 'MB')
        def note(n, text, k):
            nonlocal row
            line = [now().strftime('%d %b %Y'), f['name'], str(n), text, f['id'], str(k)]
            if row: bk.put('Recordings', row, 1, [line])
            else: bk.add('Recordings', line); row = next(i for i, r in enumerate(bk.read('Recordings'), 1) if cell(r, 4) == f['id'])
        try:
            download(dr, f, src); n, text = make(yt, bk, f, src, rows, vids, cfg, ref)
            if cfg['auto'] and cfg['tips'] and n: teach(yt, bk, bk.read('Shorts'), vids, src, ref)
        except Busy as e: log('Stopped for now, the next run tries again:', e); note(0, 'Service busy, apne aap dobara try hogi', k); return
        except Exception as e:
            log('failed:', type(e).__name__, str(e)[:800]); note(0, f'Nahi ban payi ({type(e).__name__}), koshish {k + 1} / 3', k + 1); continue
        finally:
            if os.path.exists(src): os.remove(src)
        note(n, text or 'Ho gaya', k); waiting += n; rows = bk.read('Shorts')
        dr.files().update(fileId=f['id'], addParents=done, removeParents=new, body={'modifiedTime': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}, fields='id').execute(num_retries=5)
if __name__ == '__main__': main('check' in sys.argv[1:])
