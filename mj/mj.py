"""Michael Jackson fan Shorts, made from start to finish without anyone: fact sheet (Wikipedia) -> script -> fact check -> voice -> drawn video -> scheduled on YouTube.
Only our own drawings, our own music and a computer voice. No clips, photos, songs or lyrics."""
import asyncio, base64, difflib, io, json, os, re, subprocess, sys, time, wave
from datetime import datetime, timedelta, timezone
import numpy as np, requests
CHANNEL = 'UCQoen8zLgt61Cfm0R4b8nMA'
HERE = os.path.dirname(os.path.abspath(__file__)); WORK = os.path.join(HERE, 'work'); STATE = os.path.join(HERE, 'state.json')
SLOTS = [(1, 0), (12, 30), (16, 0)]            # UTC: 6:30 AM, 6 PM and 9:30 PM in India = evening, early and late morning in America
AHEAD = 6                                      # Shorts kept ready in advance (2 days)
GEM = 'https://generativelanguage.googleapis.com/v1beta/'; OFF, SPEED = .2, 1.08
LIST = 'Michael Jackson Stories'
def log(*a): print(*a, flush=True)
def now(): return datetime.now(timezone.utc)
TOPICS = """Thriller (album)|Billie Jean|Beat It|Motown 25: Yesterday, Today, Forever|Michael Jackson's Thriller (music video)|Smooth Criminal|Bad (album)|Bad (Michael Jackson song)|Off the Wall (album)|Don't Stop 'Til You Get Enough|Rock with You|Black or White|Remember the Time|Scream (Michael Jackson and Janet Jackson song)|Man in the Mirror|We Are the World|Super Bowl XXVII halftime show|Dangerous (Michael Jackson album)|Dangerous World Tour|Bad (tour)|HIStory World Tour|Captain EO|Moonwalker|Michael Jackson's Moonwalker|The Wiz (film)|The Jackson 5|I Want You Back|ABC (The Jackson 5 song)|I'll Be There (The Jackson 5 song)|Ben (song)|Got to Be There (song)|The Way You Make Me Feel|Dirty Diana|Human Nature (Michael Jackson song)|Wanna Be Startin' Somethin'|P.Y.T. (Pretty Young Thing)|The Girl Is Mine|Say Say Say|Earth Song|You Are Not Alone|Heal the World|Will You Be There|Jam (song)|In the Closet|Who Is It (Michael Jackson song)|Give In to Me|They Don't Care About Us|Stranger in Moscow|HIStory: Past, Present and Future, Book I|Blood on the Dance Floor: HIStory in the Mix|Michael Jackson's Ghosts|Invincible (Michael Jackson album)|You Rock My World|Butterflies (Michael Jackson song)|Leave Me Alone (Michael Jackson song)|Liberian Girl|Another Part of Me|Speed Demon (song)|I Just Can't Stop Loving You|Victory Tour (The Jacksons tour)|Triumph Tour|Can You Feel It (The Jacksons song)|Shake Your Body (Down to the Ground)|Blame It on the Boogie|26th Annual Grammy Awards|Moonwalk (book)|Moonwalk (dance)|Michael Jackson: 30th Anniversary Celebration|Thriller 25|Love Never Felt So Good|Quincy Jones|Rod Temperton|Artistry of Michael Jackson|List of awards and nominations received by Michael Jackson|Michael Jackson singles discography|Lady in My Life|Somebody's Watching Me|Eaten Alive (song)|Dancing the Dream|Heal the World Foundation|Robot (dance)|Destiny (The Jacksons album)|Triumph (The Jacksons album)|Dancing Machine|Who's Lovin' You|Live at Wembley July 16, 1988|Michael Jackson's This Is It""".split('|')
ROUNDS = 4                                     # different stories from one page
BAD = re.compile(r"\b(abus\w*|alleg\w*|molest\w*|accus\w*|lawsuits?|sued|court|trial|acquit\w*|arrest\w*|police|di(?:ed|es|e|ing)|deaths?|dead|funeral|memorial|overdose|drugs?|propofol|addict\w*|painkillers?|surger\w*|surgical|skin|vitiligo|bleach\w*|rac(?:e|ist|ism)|nose|weight|divorce\w*|wife|wives|child(?:ren)? sexual|sex\w*|predator|scandal\w*|controvers\w*|suicid\w*|hitler|nazi|autopsy|estate)\b", re.I)
SCENES = {'walk': 'legs moonwalking on a glowing floor (dance)', 'question': 'a big question mark', 'oldfilm': 'old black and white film of dancing legs (years before about 1965)', 'tv': 'a retro TV set (a TV show)', 'date': 'a calendar page; also give month, day, year (only year is fine)',
    'mics': 'five microphones (the brothers, a group)', 'mic': 'one microphone (singing, a voice)', 'glove': 'the sparkling glove', 'hat': 'the black hat', 'audience': 'a wall of TVs (many people watching)', 'number': 'one big number counting up; also give value (like "$500,000" or "37" or "65 million") and unit (what is counted, 1-4 words)',
    'world': 'a shining globe', 'vinyl': 'a spinning record (a song or an album)', 'trophy': 'a golden cup (awards)', 'guitar': 'an electric guitar', 'crowd': 'a concert crowd', 'chart': 'rising bars with a star (charts, number one, growing sales)', 'clapper': 'a film clapper board; also give label (1-3 words)',
    'studio': 'sound waves and a mixing desk (recording)', 'piano': 'piano keys with notes (writing music)', 'tour': 'a plane flying round the globe (a tour)', 'heart': 'a beating heart (love, charity)', 'book': 'an open book (writing, a story)'}
# ---------- Gemini ----------
class Busy(Exception): pass
OWN = os.environ.get('MJ_GEMINI_API_KEY', '').strip()      # its own free key; without it the key of CRASH is shared, and then CRASH goes first
H = lambda: {'x-goog-api-key': OWN or os.environ['GEMINI_API_KEY']}
_out = set()                                  # models whose free limit of the day is used up
_names = None
def names():
    global _names
    if _names is None:
        r = requests.get(GEM + 'models', params={'pageSize': 200}, headers=H(), timeout=60)
        if not r.ok: raise Busy(f'model list {r.status_code}')
        _names = [x['name'].split('/')[-1] for x in r.json().get('models', [])]
    return _names
def why(r): return f'{r.status_code} ' + ', '.join(sorted(set(re.findall(r'"quotaId": *"([^"]+)"', r.text))))
_good = None                                  # the model that answered last is asked first
def ask(prompt, heat=.7):
    global _good
    ver = lambda n: float(re.search(r'gemini-([\d.]+)', n)[1])
    ms = sorted([n for n in names() if re.fullmatch(r'gemini-[3-9][\d.]*-flash', n)], key=ver, reverse=True)[:5]
    if not OWN: ms = ms[1:][::-1]              # the newest model stays free for CRASH
    for turn in range(3):
        ms = [m for m in ms if m not in _out]
        if not ms: raise Busy('the free limit of today is used up')
        for m in sorted(ms, key=lambda m: m != _good):
            try: r = requests.post(f'{GEM}models/{m}:generateContent', headers=H(), timeout=100, json={'contents': [{'role': 'user', 'parts': [{'text': prompt}]}], 'generationConfig': {'temperature': heat, 'responseMimeType': 'application/json'}})
            except requests.RequestException as x: log('Gemini', m, type(x).__name__); continue
            if not r.ok:
                log('Gemini', m, why(r))
                if 'PerDay' in r.text or r.status_code == 404: _out.add(m)
                continue
            t = ''.join(p.get('text', '') for p in ((r.json().get('candidates') or [{}])[0]).get('content', {}).get('parts', []) if not p.get('thought'))
            try: a = json.loads(re.sub(r'^```(?:json)?|```$', '', t.strip()).strip()); _good = m; return a
            except ValueError: log('Gemini', m, 'bad JSON')
        time.sleep(45)
    raise Busy('Gemini is busy')
# ---------- the story ----------
def page(title):
    r = requests.get('https://en.wikipedia.org/w/api.php', timeout=60, headers={'User-Agent': 'mj-fan-shorts/1.0 (github.com/Aman1-te)'}, params={'action': 'query', 'prop': 'extracts|info', 'inprop': 'url', 'explaintext': 1, 'redirects': 1, 'titles': title, 'format': 'json', 'formatversion': 2}); r.raise_for_status()
    p = r.json()['query']['pages'][0]; t = re.split(r'\n==+ *(?:References|Notes|Footnotes|Bibliography|External links|See also|Citations|Sources|Track listing|Personnel|Charts|Weekly charts|Certifications)[^\n]*==+', p.get('extract', ''))[0]
    return t[:45000], p.get('fullurl', '')
def problems(e):
    """Everything that can be checked without a second opinion."""
    out = []; sc = e.get('scenes') or []; text = ' '.join(s.get('say', '') for s in sc)
    if not 7 <= len(sc) <= 10: out.append('use 7 to 10 scenes')
    n = len(text.split())
    if not 88 <= n <= 132: out.append(f'the spoken text has {n} words, it must have 95 to 125')
    if len(e.get('title', '')) > 85 or len(e.get('title', '')) < 20: out.append('title must have 20 to 85 characters')
    if 'michael jackson' not in e.get('title', '').lower(): out.append('the title must contain Michael Jackson')
    whole = ' '.join([text, e.get('title', ''), e.get('description', '')] + [f"{s.get('h1')} {s.get('h2')}" for s in sc]); m = BAD.search(whole)
    if m: out.append(f'the word "{m[0]}" touches a subject we never cover; tell another story')
    if re.search(r'[^\x00-\x7F“”‘’–—é]', text): out.append('plain English letters only')
    for i, s in enumerate(sc, 1):
        if s.get('scene') not in SCENES: out.append(f'scene {i}: unknown scene name')
        if not 4 <= len(s.get('say', '').split()) <= 28: out.append(f'scene {i}: say must have 4 to 28 words')
        if len(s.get('h1') or '') > 22: out.append(f'scene {i}: h1 is over 22 characters')
        if len(s.get('h2') or '') > 34: out.append(f'scene {i}: h2 is over 34 characters')
        if s.get('scene') == 'number' and not re.search(r'\d', str(s.get('value', ''))): out.append(f'scene {i}: number needs a value')
        if s.get('scene') == 'date' and not re.search(r'\d{4}', str(s.get('year', ''))): out.append(f'scene {i}: date needs a year')
    ks = [s.get('scene') for s in sc]
    if any(a == b for a, b in zip(ks, ks[1:])) or len(set(ks)) < min(6, len(ks) - 1): out.append('use more different scenes, never the same one twice in a row')
    return out
def story(topic, told):
    src, url = page(topic)
    if len(src) < 1500: log('page too short:', topic); return None
    form = '\n'.join(f'- {k}: {v}' for k, v in SCENES.items()); notes = ''
    for turn in range(5):
        e = ask(f"""You write YouTube Shorts for a Michael Jackson fan page. Viewers are from all over the world, so use simple, natural spoken English.
Below is a FACT SHEET about "{topic}". Find the ONE most surprising, little known or moving true story in it and tell only that, like a friend who loves it.

Rules
- Every fact, name, number, date and claim must be in the FACT SHEET. Add nothing from your own knowledge, guess nothing, exaggerate nothing. If the sheet says "reportedly" or gives one person's word, say so.
- 95 to 125 spoken words in total, 7 to 10 scenes, each with 1 or 2 short sentences.
- The first sentence is a hook of at most 12 words that makes people stop: a surprising fact or contradiction, no "Did you know". Build curiosity, hold the best part for the last third, and end with one short, specific question to the viewer.
- Never: lyrics, quotes of song lines, his death, health, looks, skin, money trouble, family quarrels, romance, court cases, accusations, drugs, politics, religion. Keep it warm and respectful.
- Write years and numbers in digits. No emojis, no hashtags, no stage directions in "say".
- h1: the big headline of the scene, at most 22 characters. h2: a small second line, at most 34 characters, or "". They support what is said, they do not repeat the whole sentence. Both must also be true.
- Pick for each scene the drawing that fits best; use many different ones, never the same one twice in a row:
{form}

Already told, choose something clearly different: {json.dumps(told[-60:])}
{notes}
Answer in JSON only: {{"title": "for YouTube, at most 80 characters, contains Michael Jackson, makes people curious but is true", "description": "2 short sentences", "tags": ["8 to 12 search words"], "scenes": [{{"say": "", "scene": "", "h1": "", "h2": "", "value": "", "unit": "", "month": "", "day": "", "year": "", "label": ""}}]}}

FACT SHEET
{src}""")
        bad = problems(e) if isinstance(e, dict) else ['answer with one JSON object']
        if not bad:
            v = ask(f"""You are a strict fact checker. Compare the SCRIPT with the FACT SHEET. List every claim in the script (spoken text, h1, h2, value, dates, title, description) that the sheet does not clearly support, changes, exaggerates or presents as more certain than the sheet does. Also list anything that is about his death, health, looks, romance, court cases or accusations, and any song lyric. Ordinary linking words, opinions like "amazing", fair short headlines that sum up a supported fact, and the last question are fine. Do not object to style or to a harmless simplification. Answer in JSON only: {{"wrong": ["..."]}}

SCRIPT
{json.dumps({k: e.get(k) for k in ('title', 'description', 'scenes')})}

FACT SHEET
{src}""", 0)
            bad = [str(x) for x in v.get('wrong', ['no answer'])] if isinstance(v, dict) else ['no answer']
        if not bad: e['source'] = url; log('story:', e['title']); return e
        log(f'try {turn + 1}:', ' | '.join(bad)[:600]); notes = 'Your last try is below. An editor refused only these points:\n- ' + '\n- '.join(bad)[:2500] + '\nKeep the same story and everything that was fine. Repair just these points with plain wording taken straight from the FACT SHEET (also in h1, h2 and the title), or drop the claim. Change the story only if an editor note says so.\nLast try: ' + json.dumps(e)[:4000]
    return None
# ---------- the voice ----------
DIRECT = """Read the transcript aloud like a real person telling a friend a story he loves, in a short YouTube video. Natural American English, warm, smooth and relaxed, with a little smile. Never robotic, never like a news reader or an advert, no shouting.
Let the pace move with the story: a confident hook, real curiosity in the questions, easy flow through the history, slower and almost hushed just before the best moment, quiet wonder after it, and a playful last line. Short natural pauses and breaths. The overall pace is lively.
Read only the text below the line TRANSCRIPT.

TRANSCRIPT
"""
_ear = None
def hear(path):
    global _ear
    from faster_whisper import WhisperModel
    _ear = _ear or WhisperModel('small.en', device='cpu', compute_type='int8')
    pcm = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-f', 's16le', '-ac', '1', '-ar', '16000', '-'], capture_output=True, check=True).stdout
    segs, _ = _ear.transcribe(np.frombuffer(pcm, np.int16).astype(np.float32) / 32768, word_timestamps=True)
    return [(w.start, w.end, w.word.strip()) for s in segs for w in s.words]
def align(say, heard):
    """Start and end of every written word, from the words the listener heard. Also how much of the text was heard."""
    norm = lambda s: re.sub(r'[^a-z0-9]', '', s.lower()); toks = [(w, i) for i, s in enumerate(say) for w in s.split()]; A = [norm(w) for w, _ in toks]; B = [norm(w[2]) for w in heard]
    t = [None] * len(A); sm = difflib.SequenceMatcher(None, A, B, autojunk=False)
    for a, b, n in sm.get_matching_blocks():
        for k in range(n): t[a + k] = heard[b + k][:2]
    i = 0
    while i < len(t):                          # words that were written down differently share the time between their neighbours
        if t[i] is None:
            j = i
            while j < len(t) and t[j] is None: j += 1
            a = t[i - 1][1] if i else 0.0; b = t[j][0] if j < len(t) else heard[-1][1]; b = max(b, a + .05); L = [len(w) + 1 for w in A[i:j]]; c = a
            for k in range(i, j): d = (b - a) * L[k - i] / sum(L); t[k] = (c, c + d); c += d
            i = j
        else: i += 1
    return [dict(w=w, s=s, a=a / SPEED + OFF, b=b / SPEED + OFF) for (w, s), (a, b) in zip(toks, t)], sm.ratio()
def speak(say):
    tts = sorted([n for n in names() if 'tts' in n], key=lambda n: ('pro' in n, 'lite' in n, '2.5' not in n, n))[:5]; f = f'{WORK}/voice.wav'; n = len(' '.join(say).split())
    for turn in range(4):
        for m in tts:
            try: r = requests.post(f'{GEM}models/{m}:generateContent', headers=H(), timeout=300, json={'contents': [{'parts': [{'text': DIRECT + '\n\n'.join(say)}]}], 'generationConfig': {'responseModalities': ['AUDIO'], 'speechConfig': {'voiceConfig': {'prebuiltVoiceConfig': {'voiceName': 'Puck'}}}}})
            except requests.RequestException as x: log('voice', m, type(x).__name__); continue
            if not r.ok: log('voice', m, why(r)); continue
            try: d = base64.b64decode(next(p['inlineData']['data'] for p in r.json()['candidates'][0]['content']['parts'] if 'inlineData' in p))
            except Exception as x: log('voice', m, type(x).__name__); continue
            if d[:4] == b'RIFF': open(f, 'wb').write(d)
            else:
                with wave.open(f, 'wb') as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(d)
            h = hear(f)
            if not h: continue
            toks, ok = align(say, h); pace = n / h[-1][1]; log(f'voice {m}: {h[-1][1]:.0f}s, {pace:.2f} words a second, {ok:.2f} heard')
            if ok > .82 and 1.6 < pace < 3.6: return f, toks
        time.sleep(40)
    raise Busy('no good voice now')
# ---------- the picture ----------
def plan(e, toks):
    at = []
    for i in range(len(e['scenes'])): at.append(0 if not i else next(t['a'] for t in toks if t['s'] == i) - .08)
    at = [max(0, a) for a in at]; dur = toks[-1]['b'] + 1.1; caps, g = [], []
    for i, k in enumerate(toks):
        g.append(k); last = i + 1 == len(toks) or toks[i + 1]['s'] != k['s']
        if last or re.search(r'[.?!]["”]?$', k['w']) or k['w'][-1] == ',' and len(g) > 1 or len(g) == 5 or len(' '.join([q['w'] for q in g] + [toks[i + 1]['w']])) > 23: caps.append(g); g = []
    ends = [c[0]['a'] for c in caps[1:]] + [dur - .3]
    return dict(at=at, dur=dur, scenes=e['scenes'], caps=[dict(g=c, end=min(z - .05, c[-1]['b'] + .5)) for c, z in zip(caps, ends)])
async def draw(M):
    from playwright.async_api import async_playwright
    n = int(M['dur'] * 30); cpu = min(4, os.cpu_count() or 2); cut = [n * i // cpu for i in range(cpu + 1)]
    async with async_playwright() as p:
        b = await p.chromium.launch(**({'channel': 'chrome'} if os.environ.get('GITHUB_ACTIONS') else {}))
        async def part(k):
            g = await b.new_page(viewport={'width': 1080, 'height': 1920}); await g.goto('file://' + HERE + '/film.html')
            await g.evaluate("async m=>{m.caps=m.caps.map(c=>{const a=c.g;a.end=c.end;return a});init(m);await document.fonts.load('20px Anton');await document.fonts.load('20px Poppins')}", M)
            q = subprocess.Popen(['ffmpeg', '-y', '-v', 'error', '-f', 'image2pipe', '-c:v', 'mjpeg', '-framerate', '30', '-i', '-', '-vf', 'format=yuv420p', '-c:v', 'libx264', '-crf', '19', '-preset', 'veryfast', f'{WORK}/p{k}.mp4'], stdin=subprocess.PIPE)
            for i in range(cut[k], cut[k + 1]): q.stdin.write(base64.b64decode((await g.evaluate('t=>shot(t)', i / 30))[23:]))
            q.stdin.close()
            if q.wait(): raise RuntimeError('video part failed')
        await asyncio.gather(*(part(k) for k in range(cpu))); await b.close()
    open(f'{WORK}/l.txt', 'w').write(''.join(f"file '{WORK}/p{k}.mp4'\n" for k in range(cpu)))
def music(M, seed, hush=None):
    """Our own little backing track, a new one for each Short."""
    sr = 48000; D = M['dur']; N = int(D * sr) + sr; L, P, X = np.zeros(N), np.zeros(N), np.zeros(N); R = np.random.default_rng(seed)
    def add(b, t, s, g=1.0):
        i = int(t * sr)
        if 0 <= i < N: s = s[:N - i]; b[i:i + len(s)] += s * g
    tt = lambda d: np.arange(int(d * sr)) / sr
    def lp(s, f): q = np.fft.rfftfreq(len(s), 1 / sr); return np.fft.irfft(np.fft.rfft(s) / (1 + (q / f) ** 4) ** .5, len(s))
    def rh(f, d): t = tt(d); return (np.sin(2 * np.pi * f * t + 1.1 * np.exp(-t * 5) * np.sin(2 * np.pi * f * 2 * t)) + .15 * np.exp(-t * 9) * np.sin(2 * np.pi * f * 7 * t)) * np.exp(-t * 1.5) * np.minimum(1, t / .008) * np.minimum(1, (d - t) / .1)
    t = tt(.3); kick = np.sin(2 * np.pi * (48 * t + 6 * (1 - np.exp(-t * 28)))) * np.exp(-t * 13); t = tt(.06); hat = R.standard_normal(len(t)); hat = (hat - lp(hat, 7000)) * np.exp(-t * 70); t = tt(.18); sn = lp(R.standard_normal(len(t)), 4200) * np.exp(-t * 26) + .5 * np.sin(2 * np.pi * 190 * t) * np.exp(-t * 35)
    f = lambda n: 440 * 2 ** ((n - 69) / 12); B = 60 / int(R.integers(88, 106)); key = int(R.integers(-3, 4))
    loop = [[(41, 53, 57, 60, 64, 67), (40, 52, 55, 59, 62, 67), (38, 50, 53, 57, 60, 64), (43, 55, 59, 62, 65, 69)], [(45, 57, 60, 64, 67, 71), (38, 50, 53, 57, 60, 64), (43, 55, 59, 62, 65), (48, 55, 60, 64, 67, 71)], [(36, 52, 55, 60, 64, 67), (45, 57, 60, 64, 67), (41, 53, 57, 60, 64), (43, 55, 59, 62, 67)]][int(R.integers(0, 3))]
    hush = hush or (M['at'][-3] - 2.2, M['at'][-3] - .05); t, b = 0.0, 0
    while t < D + .5:
        bass, *ch = [n + key for n in loop[(b // 4) % 4]]; beat = b % 4; quiet = hush[0] <= t < hush[1]
        if beat % 2 == 0:
            for j, n in enumerate(ch): add(P, t + (B * .5 if beat else 0) + j * .012, rh(f(n), B * 2.2), .06 if beat else .10)
        if not quiet:
            if beat % 2 == 0: add(L, t, kick, .62)
            else: add(L, t, sn, .2)
            if beat == 2: add(L, t + B * .5, kick, .35)
            for h in (0, .5): add(L, t + h * B + (.02 if h else 0), hat, .1 if h else .06)
            d = tt(B * .9); bs = np.tanh(1.6 * np.sin(2 * np.pi * f(bass) * d)) * np.exp(-d * 2.4) * np.minimum(1, (B * .9 - d) / .05)
            if beat == 0: add(L, t, bs, .34)
            if beat == 1: add(L, t + B * .5, bs, .22)
            if beat == 3: add(L, t, bs, .24)
        t += B; b += 1
    for a in M['at'][1:]: n = R.standard_normal(int(.45 * sr)); add(X, a - .22, (lp(n, 3500) - lp(n, 500)) * np.sin(np.pi * np.linspace(0, 1, len(n))) ** 2, .16)
    m = (L + lp(P, 3200))[:int(D * sr)]; m[-sr:] *= np.linspace(1, 0, sr)
    for name, s in (('mus', m / np.abs(m).max() * .8), ('fx', X[:int(D * sr)])):
        with wave.open(f'{WORK}/{name}.wav', 'wb') as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes((np.clip(s, -1, 1) * 32767).astype('<i2').tobytes())
def film(e, voice, toks, seed, hush=None):
    M = plan(e, toks); asyncio.run(draw(M)); music(M, seed, hush); out = f'{WORK}/short.mp4'; D = f"{M['dur']:.2f}"
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'concat', '-safe', '0', '-i', f'{WORK}/l.txt', '-i', voice, '-i', f'{WORK}/mus.wav', '-i', f'{WORK}/fx.wav', '-filter_complex',
        f'[1]aresample=48000,rubberband=tempo={SPEED}:pitch=1,highpass=f=70,adelay={int(OFF * 1000)},loudnorm=I=-15:TP=-1.5,aresample=48000,apad=whole_dur={D},asplit[a][k];[2]volume=0.30[m];[m][k]sidechaincompress=threshold=.04:ratio=3:attack=30:release=350[d];[3]volume=.5[x];[a][d][x]amix=3:normalize=0:duration=longest,alimiter=limit=.89:level=false[o]',
        '-map', '0:v', '-map', '[o]', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', '-t', D, '-movflags', '+faststart', out], check=True)
    log('video:', D, 's,', os.path.getsize(out) // 1024, 'KB'); return out
# ---------- YouTube ----------
def login():
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    yt = build('youtube', 'v3', cache_discovery=False, credentials=Credentials(None, refresh_token=os.environ['MJ_YT_REFRESH_TOKEN'].strip(), token_uri='https://oauth2.googleapis.com/token', client_id=os.environ['YT_CLIENT_ID'].strip(), client_secret=os.environ['YT_CLIENT_SECRET'].strip()))
    me = yt.channels().list(part='id,snippet,contentDetails', mine=True).execute(num_retries=5).get('items', [])
    if not me or me[0]['id'] != CHANNEL: raise SystemExit('STOP: this login is for "%s", not Fan page Michael Jackson. Nothing was changed.' % (me[0]['snippet']['title'] if me else 'no channel'))
    return yt, me[0]['contentDetails']['relatedPlaylists']['uploads']
def recent(yt, up):
    ids = [i['contentDetails']['videoId'] for i in yt.playlistItems().list(part='contentDetails', playlistId=up, maxResults=50).execute(num_retries=5)['items']]
    return {v['id']: v for v in yt.videos().list(part='snippet,status', id=','.join(ids)).execute(num_retries=5)['items']} if ids else {}
def free(taken):
    """The next empty place on the timetable, at least one hour from now."""
    d = now()
    for k in range(40):
        for h, m in SLOTS:
            t = (d + timedelta(days=k)).replace(hour=h, minute=m, second=0, microsecond=0)
            if t > d + timedelta(hours=1) and not any(abs((t - q).total_seconds()) < 5400 for q in taken): return t
def put(yt, e, path, when):
    from googleapiclient.http import MediaFileUpload
    text = e['description'].strip() + '\n\n' + (f"Facts: {e['source']} (Wikipedia, CC BY-SA)\n" if e.get('source') else '') + 'Drawings, music and video are our own. The voice is made with AI.\nThis is a fan page. We are not connected with Michael Jackson, his estate or his record label.\n\n#michaeljackson #kingofpop #shorts'
    st = {'selfDeclaredMadeForKids': False, 'privacyStatus': 'private' if when else 'public'}
    if when: st['publishAt'] = when.strftime('%Y-%m-%dT%H:%M:%SZ')
    tags = [re.sub(r'[<>,"#]', '', str(t))[:40] for t in e.get('tags', [])][:12]
    q = yt.videos().insert(part='snippet,status', body={'snippet': {'title': re.sub(r'[<>]', '', e['title'])[:100], 'description': re.sub(r'[<>]', '', text), 'tags': tags, 'categoryId': '10', 'defaultLanguage': 'en', 'defaultAudioLanguage': 'en'}, 'status': st}, media_body=MediaFileUpload(path, mimetype='video/mp4', chunksize=8 << 20, resumable=True)); r = None
    while r is None: _, r = q.next_chunk(num_retries=10)
    return r['id']
def to_list(yt, st, vids):
    """Shorts that are public now join the playlist."""
    todo = [d for d in st['done'] if not d.get('listed') and vids.get(d['id'], {}).get('status', {}).get('privacyStatus') == 'public']
    if not todo: return
    if not st.get('list'): st['list'] = yt.playlists().insert(part='snippet,status', body={'snippet': {'title': LIST, 'description': 'True stories about the King of Pop: his songs, his shows and the people who made them with him.'}, 'status': {'privacyStatus': 'public'}}).execute(num_retries=3)['id']
    for d in todo:
        try: yt.playlistItems().insert(part='snippet', body={'snippet': {'playlistId': st['list'], 'resourceId': {'kind': 'youtube#video', 'videoId': d['id']}}}).execute(); d['listed'] = True; log('playlist:', d['title'])
        except Exception as x: log('playlist later:', str(x)[:120])
# ---------- one run ----------
def save(st):
    json.dump(st, open(STATE, 'w'), indent=1)
    if not os.environ.get('GITHUB_ACTIONS'): return
    g = lambda *a: subprocess.run(['git', '-C', HERE, *a], capture_output=True, text=True)
    g('config', 'user.name', 'mj-bot'); g('config', 'user.email', 'bot@users.noreply.github.com'); g('add', 'state.json'); g('commit', '-qm', 'MJ Shorts: list updated')
    for i in range(5):
        g('pull', '-q', '--rebase', '--autostash'); r = g('push', '-q')
        if r.returncode == 0: return
        time.sleep(5)
    raise SystemExit('the list could not be saved: ' + r.stderr[-300:])
def pick(st):
    n = {}
    for d in st['done'] + [{'topic': t} for t in st.get('skip', [])]: n[d['topic']] = n.get(d['topic'], 0) + 1
    last = [d['topic'] for d in st['done'][-8:]]
    return [t for _, t in sorted((n.get(t, 0), i) for i, t in enumerate(TOPICS) if n.get(t, 0) < ROUNDS and t not in last) for t in [TOPICS[t]]]
def first():
    """The first film: its voice is already recorded and checked."""
    e = json.load(open(f'{HERE}/first.json')); h = e.pop('heard'); toks, _ = align([s['say'] for s in e['scenes']], h); return e, f'{HERE}/first.wav', toks
def check():
    """Quick look: is there anything to make? (so most runs end after a minute)"""
    st = json.load(open(STATE)); due = not st['done']
    if os.environ.get('MJ_YT_REFRESH_TOKEN'):
        yt, up = login(); vids = recent(yt, up); n = sum(bool(v['status'].get('publishAt')) and v['status']['publishAt'] > now().strftime('%Y-%m-%dT%H:%M:%S') for v in vids.values()); due = due or n < AHEAD; to_list(yt, st, vids); save(st); log('scheduled:', n)
    else: due = os.environ.get('GITHUB_EVENT_NAME') != 'schedule'; log('no YouTube permission yet')
    log('work to do:', due); open(os.environ.get('GITHUB_OUTPUT', '/dev/null'), 'a').write(f'due={str(due).lower()}\n')
def main():
    os.makedirs(WORK, exist_ok=True); st = json.load(open(STATE)) if os.path.exists(STATE) else {'done': []}; live = bool(os.environ.get('MJ_YT_REFRESH_TOKEN')); made = 0
    yt, vids, taken = None, {}, []
    if live:
        yt, up = login(); vids = recent(yt, up); to_list(yt, st, vids)
        taken = [datetime.fromisoformat(v['status']['publishAt'].replace('Z', '+00:00')) for v in vids.values() if v['status'].get('publishAt')]; taken = [t for t in taken if t > now()]; log('scheduled now:', len(taken))
    else: log('no YouTube permission yet: one test film only')
    if (live or '--first' in sys.argv) and not any(d['topic'] == 'FIRST' for d in st['done']):
        e, v, toks = first(); old = [i for i, x in vids.items() if x['snippet']['title'] == e['title']]; p = None
        if not old: p = film(e, v, toks, 3, (37.2, 40.1))
        if live: i = old[0] if old else put(yt, e, p, None); st['done'].append({'topic': 'FIRST', 'title': e['title'], 'id': i, 'time': now().isoformat()[:16]}); save(st); log('published: https://youtu.be/' + i)
        else: return
    while made < (3 if live else 1) and (not live or len(taken) < AHEAD):
        told = [d['title'] for d in st['done']]; e = None
        for t in pick(st)[:4]:
            try: e = story(t, told)
            except requests.RequestException as x: log('Wikipedia:', type(x).__name__); continue
            if e: break
            st.setdefault('skip', []).append(t)
        if not e: log('no story this time'); break
        v, toks = speak([s['say'] for s in e['scenes']]); p = film(e, v, toks, int(time.time()))
        made += 1
        if not live: json.dump(e, open(f'{WORK}/story.json', 'w'), indent=1); return
        when = free(taken); i = put(yt, e, p, when); taken.append(when); st['done'].append({'topic': t, 'title': e['title'], 'id': i, 'time': when.isoformat()[:16]}); save(st); log('scheduled', when, 'https://youtu.be/' + i)
    if live: save(st)
if __name__ == '__main__':
    try: check() if 'check' in sys.argv else main()
    except Busy as x: log('later:', x)
