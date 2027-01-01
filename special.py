"""Extra Shorts next to the daily gameplay ones: a greeting on every festival (7:30 AM) and "3 tips" for BGMI over his own gameplay (Wednesday and Saturday, 3:30 PM).
What they say is in special.json. Pictures and music are made here, nothing is taken from anywhere."""
import datetime as dt, json, math, os, random, re, subprocess, wave
import numpy as np
import video, voice
HERE = os.path.dirname(os.path.abspath(__file__)); DATA = json.load(open(os.path.join(HERE, 'special.json'), encoding='utf-8')); W, H, FPS = 540, 960, 30
def whole(d, name, hi, ro, fx, c1, c2, say=''):
    full = lambda x, rest: x[1:] if x[:1] == '=' else x + rest
    return {'d': d, 'name': name, 'hi': full(hi, ' की शुभकामनाएं'), 'ro': full(ro, ' Ki Shubhkamnayein'), 'fx': fx, 'c': [c1, c2], 'say': say[1:] if say[:1] == '=' else f'दोस्तों, आप सबको {hi} की बहुत बहुत शुभकामनाएं! {say}'.strip()}
DATA['festivals'] = [whole(*f) for f in DATA['festivals']]
def festival_due(names, t):
    """(festival, when) for the next two days, if its Short is not made yet. names: what the sheet already has."""
    for k in range(3):
        day = t + dt.timedelta(days=k); at = day.replace(hour=7, minute=30, second=0, microsecond=0)
        if not dt.timedelta(minutes=45) < at - t < dt.timedelta(hours=48): continue
        f = next((f for f in DATA['festivals'] if f['d'] in (f'{day:%Y-%m-%d}', f'{day:%m-%d}')), None)
        if f and f"Tyohaar: {f['name'].replace('{y}', str(day.year))} {day:%Y}" not in names:
            n = f['name'].replace('{y}', str(day.year)); return {**f, 'name': n, 'mark': f'Tyohaar: {n} {day:%Y}'}, at
    return None
def tip_due(names, taken, t):
    """(tip, when): the next free Wednesday or Saturday within nine days, and a tip that was not used yet (after all of them the oldest comes again)."""
    at = next((a for k in range(10) for a in [(t + dt.timedelta(days=k)).replace(hour=15, minute=30, second=0, microsecond=0)] if a.weekday() in (2, 5) and a - t > dt.timedelta(hours=3) and all(abs((a - b).total_seconds()) > 7200 for b in taken)), None)
    if not at: return None
    used = [n[6:] for n in names if n.startswith('Tips: ')]; x = min(DATA['tips'], key=lambda x: (used.count(x['key']), DATA['tips'].index(x))); return {**x, 'mark': 'Tips: ' + x['key'], 'again': used.count(x['key'])}, at
# ---------- the sound ----------
def track(ref, lines, work, log, least, gap=.35):
    """Says the lines one after the other. Returns (voice or None, start and end of every line, length). Without his sample the lines are only shown."""
    ok = {}
    if ref:
        try: ok = voice.say(ref, [(w, 0, x) for w, x in lines], work, log)
        except Exception as x: log('voice left out:', type(x).__name__, str(x)[:150])
    put, spans, t = [], [], .5
    for i, (_, text) in enumerate(lines):
        d = voice.seconds(ok[i]) if i in ok else max(2.4, len(text) / 15)
        if i in ok: put.append((ok[i], round(t, 2), 1, text, round(d, 2)))
        spans.append((t, t + d)); t += d + gap
    dur = round(max(least, t + .9) * FPS) / FPS; return (voice.mix(put, dur, work)[0] if put else None), spans, dur
def music(dur, seed, path, bright):
    """Our own little tune: bright bells for a festival, a low beat under the tips."""
    sr = 48000; N = int(dur * sr) + sr; out = np.zeros(N); R = np.random.default_rng(abs(hash(str(seed))) % 2 ** 32 if not isinstance(seed, int) else seed); tt = lambda d: np.arange(int(d * sr)) / sr
    def add(t, s, g):
        i = int(t * sr)
        if 0 <= i < N: s = s[:N - i]; out[i:i + len(s)] += s * g
    f = lambda n: 440 * 2 ** ((n - 69) / 12); B = 60 / (100 if bright else 92); key = int(R.integers(-2, 3)); scale = [60, 62, 64, 67, 69, 72, 74, 76, 79] if bright else [57, 60, 62, 64, 67, 69, 72]
    bell = lambda n, d: (np.sin(2 * np.pi * f(n) * tt(d)) + .35 * np.sin(2 * np.pi * f(n) * 2.76 * tt(d)) * np.exp(-tt(d) * 6)) * np.exp(-tt(d) * 3.2)
    drum = lambda lo, d: np.sin(2 * np.pi * (lo * tt(d) + 5 * (1 - np.exp(-tt(d) * 30)))) * np.exp(-tt(d) * 14); R2 = R.integers(0, len(scale), 16); t, b = 0.0, 0
    while t < dur:
        for h in (0, .5):
            n = scale[int(R2[(b * 2 + int(h * 2)) % 16])] + key
            if bright or h == 0: add(t + h * B, bell(n + (12 if bright else 0), 1.1), .16 if bright else .10)
        chord = [(48, 55, 64), (45, 52, 60), (41, 48, 57), (43, 50, 59)][(b // 4) % 4]
        if b % 4 == 0:
            for n in chord: s = np.sin(2 * np.pi * f(n + key) * tt(B * 4)); add(t, s * np.minimum(1, tt(B * 4) / .1) * np.minimum(1, (B * 4 - tt(B * 4)) / .3), .09)
        if b % 2 == 0: add(t, drum(58, .35), .5)
        add(t + .5 * B, drum(150, .14), .16); add(t + .75 * B, drum(190, .1), .1); t += B; b += 1
    s = out[:int(dur * sr)]; s = s / (np.abs(s).max() + 1e-9) * .8
    with wave.open(path, 'wb') as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes((s * 32767).astype('<i2').tobytes())
    return path
def render(inp, ass, sound, tune, dur, out, loud, game=None):
    """Picture + text + music, which gets quieter while the voice speaks."""
    a = [*inp, '-i', tune]; f = [f'[0:v]scale=1080:1920:flags=bicubic,ass={ass}:fontsdir={HERE}/fonts[v]', f'[1:a]aformat=sample_rates=48000:channel_layouts=stereo,volume={loud}[m]']; beds = '[m]'
    if game: f.append(f'[0:a]aformat=sample_rates=48000:channel_layouts=stereo,volume={game}[g]'); beds += '[g]'
    f.append(beds + f'amix=inputs={len(beds) // 3}:normalize=0:duration=longest[bed]')
    if sound: a += ['-i', sound]; f.append('[2:a]aformat=sample_rates=48000:channel_layouts=stereo,asplit[k][s];[bed][k]sidechaincompress=threshold=0.02:ratio=9:attack=15:release=350[b];[b][s]amix=inputs=2:duration=first:normalize=0[x]')
    else: f.append('[bed]anull[x]')
    f.append(f'[x]atrim=0:{dur:.3f},afade=t=out:st={dur - 1:.2f}:d=1,loudnorm=I={-14 if sound or game else -18}:TP=-1.5:LRA=11,aresample=48000[a]')
    return ['ffmpeg', '-y', '-v', 'error'] + [str(x) for x in a] + ['-filter_complex', ';'.join(f), '-map', '[v]', '-map', '[a]', '-t', f'{dur:.3f}', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '160k', '-movflags', '+faststart', out]
# ---------- the text ----------
stamp = lambda t: f'{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}'
ST = lambda n, size, col, edge, thick, al, box=1: f'Style: {n},CrashText,{round(size * 1.3)},{col},{edge},0,{box},{thick},0,{al},70,70,0'
def sheet(path, styles, events):
    o = ['[Script Info]', 'ScriptType: v4.00+', 'PlayResX: 1080', 'PlayResY: 1920', 'WrapStyle: 2', '', '[V4+ Styles]', 'Format: Name,Fontname,Fontsize,PrimaryColour,OutlineColour,Bold,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV', *styles, '', '[Events]', 'Format: Layer,Start,End,Style,Text']
    open(path, 'w', encoding='utf-8').write('\n'.join(o + [f'Dialogue: 2,{stamp(a)},{stamp(b)},{s},{t}' for a, b, s, t in events]) + '\n')
def rows(text, most):
    out = []
    for w in text.split():
        if out and len(out[-1]) + len(w) < most: out[-1] += ' ' + w
        else: out.append(w)
    return out
# ---------- the festival picture ----------
def mandala(size, col):
    from PIL import Image, ImageDraw
    S = size * 2; im = Image.new('RGBA', (S, S)); d = ImageDraw.Draw(im); c = S / 2
    for r, n, a, b in ((.46, 36, .050, .016), (.385, 24, .100, .026), (.275, 16, .110, .030), (.165, 12, .090, .022), (.075, 8, .070, .016)):
        petal = Image.new('RGBA', (S, S)); p = ImageDraw.Draw(petal); y = c - r * S; p.ellipse((c - b * S, y - a * S / 2, c + b * S, y + a * S / 2), outline=col + (255,), width=max(2, S // 240)); p.ellipse((c - b * S * .35, y - a * S * .18, c + b * S * .35, y + a * S * .18), fill=col + (150,))
        for i in range(n): im.alpha_composite(petal.rotate(360 / n * i))
        e = (r + a / 2 + .012) * S; d.ellipse((c - e, c - e, c + e, c + e), outline=col + (170,), width=max(1, S // 400))
    return im.resize((size, size), Image.LANCZOS)
def sprites(fx):
    """Small pictures that fall or fly."""
    from PIL import Image, ImageDraw
    P = {'petals': ['ffb300', 'ff7a00', 'ffd84a', 'ff4f6d'], 'snow': ['ffffff', 'e6f4ff'], 'hearts': ['ff4f7a', 'ff86a8', 'ffffff'], 'tricolour': ['ff9933', 'ffffff', '18a03a'], 'kites': ['ff3b3b', 'ffd400', '29c46a', 'ff7ae0', '39b7ff'], 'colours': ['ff2e88', 'ffd400', '27d36b', '2aa8ff', 'ff7a1a']}.get(fx, ['ffd84a', 'fff1b8']); out = []
    for c in P:
        col = tuple(int(c[i:i + 2], 16) for i in (0, 2, 4)); S = 160; im = Image.new('RGBA', (S, S)); d = ImageDraw.Draw(im)
        if fx == 'petals':                              # a marigold
            for r, n in ((52, 12), (34, 10), (17, 7)):
                for i in range(n): x, y = 80 + r * math.cos(i * 6.283 / n + r), 80 + r * math.sin(i * 6.283 / n + r); d.ellipse((x - 20, y - 20, x + 20, y + 20), fill=tuple(int(v * (.72 + .28 * (1 - r / 60))) for v in col) + (255,), outline=tuple(int(v * .6) for v in col) + (160,), width=2)
            k = 30
        elif fx == 'snow': d.ellipse((50, 50, 110, 110), fill=col + (230,)); k = 16
        elif fx == 'hearts': d.ellipse((25, 30, 85, 90), fill=col + (235,)); d.ellipse((75, 30, 135, 90), fill=col + (235,)); d.polygon([(31, 75), (129, 75), (80, 138)], fill=col + (235,)); k = 36
        elif fx == 'kites': d.polygon([(80, 8), (138, 66), (80, 124), (22, 66)], fill=col + (255,)); d.polygon([(80, 8), (138, 66), (80, 66)], fill=(255, 255, 255, 110)); d.line((80, 8, 80, 124), fill=(40, 20, 20, 255), width=3); d.line((22, 66, 138, 66), fill=(40, 20, 20, 255), width=3); d.polygon([(80, 120), (64, 150), (96, 150)], fill=col + (255,)); k = 84
        else: d.rectangle((55, 30, 105, 130), fill=col + (240,)); k = 18
        out.append(im.resize((k, k), Image.LANCZOS))
    return out
def paint(f, dur, pipe):
    """Draws the moving background frame by frame."""
    import numpy as np; from PIL import Image, ImageDraw
    rnd = random.Random(f['name']); rs = np.random.RandomState(7); fx = f['fx']; rgb = lambda c: np.array([int(c[i:i + 2], 16) for i in (0, 2, 4)], float)
    y, x = np.mgrid[0:H, 0:W]; t = y / H; base = rgb(f['c'][0]) * (1 - t[..., None]) + rgb(f['c'][1]) * t[..., None]; glow = np.exp(-(((x - W / 2) / 260) ** 2 + ((y - H * .42) / 260) ** 2))[..., None]
    base = np.clip(base + glow * (rgb(f['c'][1]) * .55 + 18), 0, 255); disk = mandala(620, (255, 205, 90)); fire = np.zeros((H, W, 3), np.float32); bits = []; puffs = []; sp = sprites(fx)
    turned = lambda im, a: im.rotate(a, resample=Image.BICUBIC)
    count = {'petals': 34, 'snow': 90, 'hearts': 26, 'tricolour': 80, 'kites': 9, 'colours': 40, 'diyas': 0, 'fireworks': 26}[fx]
    fall = [[rnd.uniform(0, W), rnd.uniform(-H, H), rnd.uniform(70, 170), rnd.choice(sp), rnd.uniform(0, 360), rnd.uniform(-90, 90), rnd.uniform(0, 6)] for _ in range(count)]
    shells = [(rnd.uniform(.1, .9) * W, rnd.uniform(.08, .36) * H) for _ in range(99)]; cols = [(255, 210, 90), (255, 90, 120), (110, 220, 255), (150, 255, 140), (220, 140, 255), (255, 255, 255)]
    for n in range(round(dur * FPS)):
        s = n / FPS; img = base.copy()
        if fx == 'colours':                             # clouds of colour powder
            if n % 14 == 0: puffs.append([rnd.uniform(0, W), rnd.choice([rnd.uniform(0, H * .3), rnd.uniform(H * .68, H)]), rgb(rnd.choice(['ff2e88', 'ffd400', '27d36b', '2aa8ff', 'ff7a1a', 'a04aff'])), s])
            for px, py, c, s0 in puffs:
                age = s - s0; r = 60 + 190 * (1 - math.exp(-age * 2)); al = (min(1, age * 5) * max(0, 1 - age / 4) * .8)
                if al > 0: m = (np.exp(-(((x - px) / r) ** 2 + ((y - py) / r) ** 2) * 1.8) * al)[..., None]; img = img * (1 - m) + c * m
            puffs = [p for p in puffs if s - p[3] < 4]
        im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).convert('RGBA')
        m = turned(disk, s * 9); m.putalpha(m.getchannel('A').point(lambda v: int(v * .42))); im.alpha_composite(m.crop((40, 0, 580, 620)), (0, 96))
        for p in fall:
            sway = math.sin(s * 1.3 + p[6])
            if fx == 'kites': px, py, a = (p[0] + s * p[2] * .35 + sway * 30) % (W + 160) - 80, (p[1] % H) * .9 + math.sin(s * 1.7 + p[6]) * 40, 18 * sway
            elif fx == 'hearts': px, py, a = p[0] + sway * 24, H + 60 - (p[1] + s * p[2] * .8) % (H + 120), 12 * sway
            else: px, py, a = p[0] + sway * 26, (p[1] + s * p[2]) % (H + 80) - 40, p[4] + s * p[5]
            k = turned(p[3], round(a / 6) * 6); px, py = int(px), int(py)
            im.paste(k, (px, py), k)
        if fx == 'diyas':
            d = ImageDraw.Draw(im)
            for i in range(5):
                cx, cy = 54 + i * 108, H - 66 - (i % 2) * 34; fl = 1 + .16 * math.sin(s * 11 + i * 2) + .08 * math.sin(s * 23 + i); gl = Image.new('RGBA', (180, 180)); g = ImageDraw.Draw(gl)
                for r in range(88, 8, -8): g.ellipse((90 - r, 90 - r, 90 + r, 90 + r), fill=(255, 170, 50, int(5 + (88 - r) * .32 * fl)))
                gx, gy = cx - 90, cy - 128; im.paste(gl, (gx, gy), gl); d = ImageDraw.Draw(im)
                h = 46 * fl; d.polygon([(cx, cy - 16 - h), (cx + 11, cy - 24), (cx, cy - 10), (cx - 11, cy - 24)], fill=(255, 176, 40, 255)); d.polygon([(cx, cy - 14 - h * .6), (cx + 5, cy - 22), (cx, cy - 13), (cx - 5, cy - 22)], fill=(255, 250, 210, 255))
                d.pieslice((cx - 42, cy - 42, cx + 42, cy + 26), 0, 180, fill=(176, 74, 30, 255)); d.ellipse((cx - 42, cy - 17, cx + 42, cy + 1), fill=(222, 112, 48, 255)); d.ellipse((cx - 33, cy - 13, cx + 33, cy - 3), fill=(92, 34, 12, 255))
        img = np.asarray(im.convert('RGB')).astype(np.float32)
        if fx in ('fireworks', 'diyas', 'tricolour'):
            if n % (13 if fx == 'fireworks' else 24) == 4:
                cx, cy = shells[n // 13 % 99]; c = (np.array(cols[rnd.randrange(6)]) if fx != 'tricolour' else rgb(rnd.choice(['ff9933', 'ffffff', '18c03a']))).astype(float); k = 110; a = rs.uniform(0, 6.283, k); v = rs.uniform(.25, 1, k) ** .5 * rs.uniform(150, 230)
                bits.append([np.full(k, cx), np.full(k, cy), np.cos(a) * v, np.sin(a) * v, c, 0.0])
            fire *= .87
            for b in bits:
                b[5] += 1 / FPS; drag = math.exp(-1.7 / FPS); b[2] *= drag; b[3] = b[3] * drag + 70 / FPS; b[0] = b[0] + b[2] / FPS; b[1] = b[1] + b[3] / FPS; life = max(0, 1 - b[5] / 1.5)
                px, py = b[0].astype(int), b[1].astype(int); ok = (px > 1) & (px < W - 2) & (py > 1) & (py < H - 2)
                for dx, dy, w in ((0, 0, 1), (1, 0, .5), (-1, 0, .5), (0, 1, .5), (0, -1, .5)): np.add.at(fire, (py[ok] + dy, px[ok] + dx), b[4] * w * life * .8)
            bits = [b for b in bits if b[5] < 1.5]; img = img + np.minimum(fire, 255)
        pipe.write(np.clip(img, 0, 255).astype(np.uint8).tobytes())
def make_festival(ref, f, work, out, log):
    sound, _, dur = track(ref, [('intro', f['say']), ('intro', DATA['wish']), ('intro', DATA['bye'])], work, log, 11); ass = f'{work}/f.ass'
    big = rows(f['name'].upper(), 9); size = min(250, int(2050 / max(map(len, big)))); pop = r'{\an5\pos(540,%d)\fscx20\fscy20\t(%d,%d,\fscx108\fscy108)\t(%d,%d,\fscx100\fscy100)}'; ev = []; gap = size * 1.02; top = 800 - gap * (len(big) - 1) / 2
    for i, r in enumerate(big): a = .1 + i * .18; ev.append((a, dur, 'T', pop % (top + i * gap, 0, 260, 260, 380) + r))
    a = .4 + len(big) * .18; hi = f['hi'] if len(f['hi']) < 20 else r'\N'.join(rows(f['hi'], 20)); ev.append((a, dur, 'U', r'{\an8\pos(540,%d)\fad(350,0)}' % (top + gap * (len(big) - 1) + size * .72) + hi))
    ev += [(0, dur, 'N', r'{\an5\pos(540,190)}CRASH is Live'), (0, dur, 'M', r'{\an5\pos(540,290)}ki taraf se')]
    sheet(ass, [ST('T', size, '&H00FFFFFF', '&H00106AE0', 9, 5), ST('U', 92, '&H0000DDFF', '&H00101010', 6, 8), ST('N', 70, '&H00101010', '&H00FFB822', 16, 5, 3), ST('M', 52, '&H00FFFFFF', '&H00101010', 4, 5)], ev)
    p = subprocess.Popen(render(['-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', FPS, '-i', '-'], ass, sound, music(dur, f['mark'], f'{work}/tune.wav', True), dur, out, .5), stdin=subprocess.PIPE); paint(f, dur, p.stdin); p.stdin.close()
    if p.wait(): raise RuntimeError('festival video failed')
    return {'title': f"{f['name']} | {f['ro']} | CRASH is Live"[:95], 'hook': f['name'], 'summary': f"{f['name']}! CRASH is Live ki taraf se aapko aur aapke parivaar ko dher saara pyaar. Apne squad ke saath ye wish share karo.",
            'tags': [f['name'], f['ro'], f['name'] + ' wishes', f['name'] + ' status', f['name'] + ' shorts', f['name'] + ' wishes in hindi'], 'hash': re.sub(r'[^A-Za-z0-9]', '', f['name'])}
# ---------- the tips picture ----------
def make_tips(ref, t, src, work, out, log):
    """Three tips over a quiet stretch of his own recording."""
    lines = [('build', t['say'])] + [('build', x[1]) for x in t['tips']] + [('intro', DATA['tips_bye'])]; sound, spans, dur = track(ref, lines, work, log, 15); i = video.probe(src)
    if i['dur'] < dur + 4: return None
    a = 2 + random.Random(t['key'] + os.path.basename(src)).uniform(.1, .9) * (i['dur'] - dur - 4); raw = f'{work}/tipbase.mp4'; video.base(src, a, dur, raw); ass = f'{work}/t.ass'
    ev = [(0, spans[0][1] + .2, 'L', r'{\an5\pos(540,1300)\fscx70\fscy70\t(0,200,\fscx100\fscy100)}' + r'\N'.join(rows(t['hook'].upper(), 18))), (0, spans[0][1] + .2, 'H', r'{\an5\pos(540,310)}BGMI TIPS')]
    for n, (line, _) in enumerate(t['tips']): b, e = spans[n + 1][0] - .1, spans[n + 2][0] - .15; ev += [(b, e, 'H', r'{\an5\pos(540,310)}' + f'TIP {n + 1}'), (b, e, 'L', r'{\an5\pos(540,1300)\fad(150,0)}' + r'\N'.join(rows(line, 21)))]
    ev += [(spans[-1][0] - .1, dur, 'H', r'{\an5\pos(540,310)}SUBSCRIBE'), (spans[-1][0] - .1, dur, 'L', r'{\an5\pos(540,1300)}Aapki best tip\Nkaun si hai?')]
    sheet(ass, [ST('H', 92, '&H00101010', '&H001AE1FF', 18, 5, 3), ST('L', 82, '&H00FFFFFF', '&H30101010', 20, 5, 3)], ev)
    subprocess.run(render(['-i', raw], ass, sound, music(dur, t['key'], f'{work}/tune.wav', False), dur, out, .22 if sound else .4, .35), check=True)
    return {'title': t['title'] + (f" (Part {t['again'] + 1})" if t['again'] else ''), 'hook': t['hook'], 'summary': 'Is Short me 3 aasan BGMI tips hain: ' + ' '.join(f'{n}. {x[0]}.' for n, x in enumerate(t['tips'], 1)) + ' Gameplay CRASH is Live ka hai.', 'tags': ['bgmi tips', 'bgmi tips and tricks', 'bgmi tips hindi', 'bgmi tricks', 'bgmi beginner tips', 'bgmi pro tips', t['hook'].lower()], 'hash': 'bgmitips'}
