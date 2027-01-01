"""Finds loud, busy moments in a recording and renders them as 1080x1920 Shorts."""
import json, os, subprocess
import numpy as np
from PIL import Image, ImageDraw, ImageFont
HERE = os.path.dirname(os.path.abspath(__file__)); FONT = os.path.join(HERE, 'assets', 'Baloo2.ttf'); LOGO = os.path.join(HERE, 'assets', 'logo.png')
W, H = 1080, 1920; GAME = 1080                    # the game fills a square in the middle; the crosshair stays in the centre
def run(*a):
    r = subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', *map(str, a)], capture_output=True, text=True)
    if r.returncode: raise RuntimeError('ffmpeg: ' + r.stderr[-600:])
def probe(p):
    r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration:stream=codec_type,width,height:stream_side_data=rotation', '-of', 'json', p], capture_output=True, text=True)
    d = json.loads(r.stdout or '{}'); v = next((s for s in d.get('streams', []) if s['codec_type'] == 'video'), None)
    if not v: raise RuntimeError('no picture in this file')
    w, h = v['width'], v['height']; rot = next((abs(int(x['rotation'])) for x in v.get('side_data_list', []) if 'rotation' in x), 0)
    return {'dur': float(d['format']['duration']), 'w': h if rot % 180 else w, 'h': w if rot % 180 else h, 'audio': any(s['codec_type'] == 'audio' for s in d['streams'])}
def energy(src, dur):
    """One number per 0.1 second: how many sharp sounds (shots, blasts) and how loud."""
    n = int(dur * 10) + 1
    if not probe(src)['audio']: return np.zeros(n)
    p = subprocess.Popen(['ffmpeg', '-v', 'error', '-i', src, '-vn', '-ac', '1', '-ar', '16000', '-af', 'highpass=f=900', '-f', 's16le', '-'], stdout=subprocess.PIPE); e = []
    while True:
        b = p.stdout.read(160 * 2 * 6000)          # 10 ms steps, one minute at a time, so a long recording fits in memory
        if not b: break
        x = np.frombuffer(b[:len(b) // 320 * 320], np.int16).astype(np.float32).reshape(-1, 160); e.append(np.sqrt((x ** 2).mean(1) + 1))
    p.wait(); e = np.concatenate(e) if e else np.ones(10); l = np.log(e); hit = np.maximum(0, np.diff(l, prepend=l[0]) - .5) * (e > np.percentile(e, 60))
    m = len(l) // 10; l, hit = l[:m * 10].reshape(m, 10).mean(1), hit[:m * 10].reshape(m, 10).sum(1)
    z = lambda v: (v - np.median(v)) / (v.std() + 1e-6)
    s = np.clip(z(hit), 0, 6) + .5 * np.clip(z(l), 0, 4); return np.pad(s, (0, max(0, n - m)))[:n]
def candidates(src, dur, k, size=45.):
    if dur <= size + 5: return [{'start': 0., 'end': dur}]
    s = np.convolve(energy(src, dur), np.ones(150) / 150, 'same'); s = s + np.linspace(0, 1e-6, len(s)); out = []
    while len(out) < k and s.max() > 0:
        c = int(s.argmax()) / 10; a = min(max(0., c - size * .6), dur - size)       # the build-up before the noise matters
        if s[int(c * 10)] < .02 and out: break
        out.append({'start': round(a, 1), 'end': round(a + size, 1)}); s[max(0, int((c - 32) * 10)):int((c + 32) * 10)] = -1
    if len(out) < 3: out = [{'start': round(t, 1), 'end': round(t + size, 1)} for t in np.linspace(0, dur - size, min(k, max(1, int(dur // size))))]    # silent recording: spread over all of it
    return sorted(out, key=lambda c: c['start'])
def preview(src, c, out):
    run('-ss', c['start'], '-i', src, '-t', c['end'] - c['start'], '-vf', 'scale=-2:360,fps=6', '-c:v', 'libx264', '-preset', 'veryfast', '-b:v', '230k', '-maxrate', '260k', '-bufsize', '500k', '-pix_fmt', 'yuv420p', '-ac', '1', '-ar', '16000', '-c:a', 'aac', '-b:a', '32k', '-map', '0:v:0', '-map', '0:a:0?', out)
    return out
def font(size):
    f = ImageFont.truetype(FONT, size)
    try: f.set_variation_by_axes([800])
    except OSError: pass
    return f
def text(s, path, size, fill, width=960, box=None, rows=2):
    """A line or two of fat outlined text as a transparent picture."""
    while True:
        f = font(size); lines, cur = [], ''
        for w in s.split():
            if cur and f.getlength(cur + ' ' + w) > width: lines.append(cur); cur = w
            else: cur = (cur + ' ' + w).strip()
        lines.append(cur)
        if len(lines) <= rows and max(map(f.getlength, lines)) <= width or size < 40: break
        size -= 4
    lh = int(size * 1.08); im = Image.new('RGBA', (W, lh * len(lines) + 60)); d = ImageDraw.Draw(im)
    for i, l in enumerate(lines):
        y = 30 + i * lh + lh // 2; w = f.getlength(l)
        if box: d.rounded_rectangle([(W - w) / 2 - 30, y - lh / 2 - 2, (W + w) / 2 + 30, y + lh / 2 + 2], 22, fill=box)
        d.text((W / 2, y + size * .06), l, font=f, fill=fill, anchor='mm', stroke_width=0 if box else max(6, size // 11), stroke_fill='black')
    im.save(path); return im.height
def frame(path):
    """What stays on screen: logo and name on top, a thin strip below."""
    im = Image.new('RGBA', (W, H)); d = ImageDraw.Draw(im); y = (H - GAME) // 2
    d.rectangle([0, y - 8, W, y], fill='#22B8FF'); d.rectangle([0, y + GAME, W, y + GAME + 8], fill='#22B8FF')
    if os.path.exists(LOGO):
        g = Image.open(LOGO).convert('RGBA').resize((104, 104)); m = Image.new('L', (104, 104)); ImageDraw.Draw(m).ellipse([0, 0, 103, 103], fill=255); im.paste(g, (W // 2 - 238, 92), m)
    d.text((W // 2 - 116, 146), 'CRASH IS LIVE', font=font(56), fill='white', anchor='lm', stroke_width=5, stroke_fill='black')
    im.save(path)
def subtitles(words, path, y):
    """The spoken words, four at a time under the game, with the word being said in yellow."""
    st = lambda t: f'{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}'; groups = []
    for w in words:
        if groups and len(groups[-1]) < 4 and w[0] - groups[-1][-1][1] < .7: groups[-1].append(w)
        else: groups.append([w])
    o = [f'[Script Info]\nScriptType: v4.00+\nPlayResX: {W}\nPlayResY: {H}\nWrapStyle: 0\n\n[V4+ Styles]\nFormat: Name,Fontname,Fontsize,PrimaryColour,OutlineColour,Bold,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV\nStyle: C,Baloo 2,104,&H00FFFFFF,&H00101010,1,1,6,1,8,70,70,{y}\n\n[Events]\nFormat: Layer,Start,End,Style,Text']
    for n, g in enumerate(groups):
        stop = groups[n + 1][0][0] if n + 1 < len(groups) else 1e9
        for j, w in enumerate(g):
            e = g[j + 1][0] if j + 1 < len(g) else min(w[1] + .35, stop)
            if e > w[0]: o.append(f"Dialogue: 0,{st(w[0])},{st(e)},C," + ' '.join('{\\c&H1AE1FF&}' + x[2] + '{\\c&HFFFFFF&}' if q == j else x[2] for q, x in enumerate(g)))
    open(path, 'w', encoding='utf-8').write('\n'.join(o) + '\n')
def render(src, o, out, voice=None):
    """o: start, end, peak (seconds inside the cut), hook, captions. voice: (sound file, words), which then are the captions."""
    i = probe(src); T = o['end'] - o['start']; tmp = os.path.dirname(out); top = (H - GAME) // 2; frame(f'{tmp}/frame.png')
    if i['w'] > i['h']:                             # a wide recording: square cut from the middle, a quick zoom at the peak
        z = f"(1+0.16*between(t\\,{o['peak']:.2f}\\,{o['peak'] + 1.6:.2f})*min(1\\,(t-{o['peak']:.2f})*6))"
        game = f"[a]crop='min(iw,ih)':ih,scale=w='2*trunc({GAME}*{z}/2)':h='2*trunc({GAME}*{z}/2)':eval=frame:flags=bicubic,crop={GAME}:{GAME}[g]"
        game_y = top
    else: game = f'[a]scale={W}:{H}:force_original_aspect_ratio=decrease[g]'; game_y = '(H-h)/2'
    hh = text(o['hook'].upper(), f'{tmp}/hook.png', 104, '#FFE11A'); ins = ['-ss', f"{o['start']:.2f}", '-t', f'{T:.2f}', '-i', src, '-i', f'{tmp}/frame.png', '-i', f'{tmp}/hook.png']
    fc = f"[0:v:0]setpts=PTS-STARTPTS,fps=30,split[a][b];[b]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,gblur=sigma=14,eq=brightness=-0.16:saturation=1.25,scale={W}:{H}[bg];{game};[bg][g]overlay=(W-w)/2:{game_y}[v0];[v0][1:v]overlay=0:0[v1];[v1][2:v]overlay=0:{top - hh // 2 - 90}:enable='lt(t,3.1)'[v2]"; v = 'v2'
    for n, c in enumerate([] if voice else o['captions']):
        p = f'{tmp}/cap{n}.png'; text(c['text'], p, 76, 'white', rows=2); ins += ['-i', p]
        fc += f";[{v}][{n + 3}:v]overlay=0:{top + GAME + 30}:enable='between(t,{c['start']},{c['end']})'[c{n}]"; v = f'c{n}'
    if voice: subtitles(voice[1], f'{tmp}/voice.ass', top + GAME + 30); fc += f";[{v}]ass={tmp}/voice.ass:fontsdir={os.path.dirname(FONT)}[vs]"; v = 'vs'
    fc += f";[{v}]format=yuv420p[vo]"
    # a soft own-made thump at the peak; no music, so no copyright claim from it
    thump = f"aevalsrc='0.55*sin(2*PI*(52+70*exp(-t*16))*t)*exp(-t*7)':d=0.8:s=48000,adelay={int(o['peak'] * 1000)}:all=1,aformat=channel_layouts=stereo[th]"
    game_a = f'[0:a:0]asetpts=PTS-STARTPTS,aresample=48000:async=1,aformat=channel_layouts=stereo,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[ga]' if i['audio'] else f'anullsrc=r=48000:cl=stereo:d={T:.2f}[ga]'
    if voice:                                       # the game gets quieter while he speaks
        ins += ['-i', voice[0]]; k = sum(x == '-i' for x in ins) - 1
        game_a += f';[ga]volume=0.6[gq];[{k}:a]aresample=48000,aformat=channel_layouts=stereo,asplit[k1][k2];[gq][k1]sidechaincompress=threshold=0.02:ratio=9:attack=15:release=350[gd];[gd][k2]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[gv]'
    fc += f';{thump};{game_a};[{"gv" if voice else "ga"}][th]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95,afade=t=out:st={T - .3:.2f}:d=0.3[ao]'
    run(*ins, '-filter_complex', fc, '-map', '[vo]', '-map', '[ao]', '-t', f'{T:.2f}', '-r', 30, '-c:v', 'libx264', '-preset', 'veryfast', '-crf', 20, '-c:a', 'aac', '-b:a', '160k', '-movflags', '+faststart', out)
    p = probe(out)
    if abs(p['dur'] - T) > 1 or (p['w'], p['h']) != (W, H): raise RuntimeError(f'the Short came out wrong: {p}')
def base(src, a, T, out):
    """A stretch of a recording in the channel's frame, without any text: the background of a tips Short."""
    i = probe(src); tmp = os.path.dirname(out); top = (H - GAME) // 2; frame(f'{tmp}/frame.png')
    if i['w'] > i['h']: game, y = f"[a]crop='min(iw,ih)':ih,scale={GAME}:{GAME}:flags=bicubic[g]", top
    else: game, y = f'[a]scale={W}:{H}:force_original_aspect_ratio=decrease[g]', '(H-h)/2'
    fc = f"[0:v:0]setpts=PTS-STARTPTS,fps=30,split[a][b];[b]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,gblur=sigma=14,eq=brightness=-0.16:saturation=1.25,scale={W}:{H}[bg];{game};[bg][g]overlay=(W-w)/2:{y}[v0];[v0][1:v]overlay=0:0,format=yuv420p[vo]"
    snd = ['-map', '0:a:0'] if i['audio'] else ['-f', 'lavfi', '-t', f'{T:.2f}', '-i', 'anullsrc=r=48000:cl=stereo']
    pre = ['-ss', f'{a:.2f}', '-t', f'{T:.2f}', '-i', src, '-i', f'{tmp}/frame.png']
    if i['audio']: run(*pre, '-filter_complex', fc, '-map', '[vo]', *snd, '-t', f'{T:.2f}', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', 18, '-c:a', 'aac', out)
    else: run(*pre, *snd, '-filter_complex', fc, '-map', '[vo]', '-map', '2:a', '-t', f'{T:.2f}', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', 18, '-c:a', 'aac', out)
def kill_mix(src, kills, out, limit=50.):
    """All sure kills of a recording one after the other, each with the seconds that lead to it. Returns (second of every kill, length)."""
    dur = probe(src)['dur']; seg = []
    for k in sorted(kills):
        a, b = max(0, k - 3.2), min(dur, k + 1.5)
        if seg and a <= seg[-1][1] + .4: seg[-1][1] = b; seg[-1][2].append(k)
        else: seg.append([a, b, [k]])
    while sum(b - a for a, b, _ in seg) > limit and len(seg) > 1: seg.pop(0)      # the last fights are the best ones
    audio = probe(src)['audio']; at, t, parts = [], 0., []
    for n, (a, b, ks) in enumerate(seg):
        p = f'{os.path.dirname(out)}/mix{n}.mp4'; parts.append(p)
        run('-ss', f'{a:.2f}', '-t', f'{b - a:.2f}', '-i', src, '-map', '0:v:0', *(['-map', '0:a:0'] if audio else []), '-vf', 'fps=30,format=yuv420p', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', 16, '-c:a', 'aac', '-ar', 48000, '-ac', 2, p)
        at += [round(t + k - a, 2) for k in ks]; t += probe(p)['dur']
    open(out + '.txt', 'w').write(''.join(f"file '{p}'\n" for p in parts)); run('-f', 'concat', '-safe', 0, '-i', out + '.txt', '-c', 'copy', out)
    return at, probe(out)['dur']
