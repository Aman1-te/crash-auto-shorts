"""The owner's own voice on the Shorts. The sample is an audio file with "awaaz" in its name in the CRASH folder of his Drive; it is read at every run and never stored in this public repo.
main.py plans and places the lines; `voice.py speak` makes the sound with Chatterbox in its own environment."""
import difflib, json, os, random, re, subprocess, sys
import numpy as np
RATE = 24000; ENV = os.path.expanduser('~/tts'); PY = ENV + '/bin/python'; HERE = os.path.dirname(os.path.abspath(__file__))
STYLE = {       # (feeling, pace, freedom) for every kind of line: too much feeling makes the copy of a voice sound like a machine
 'A': {'intro': (.42, .5, .7), 'build': (.45, .5, .7), 'kill': (.5, .5, .7), 'end': (.42, .5, .7)},
 'B': {'intro': (.5, .45, .75), 'build': (.55, .45, .75), 'kill': (.65, .42, .75), 'end': (.5, .45, .75)}}
MOOD = STYLE[os.environ.get('VOICE_STYLE') or 'B']; TAKES = 3
LINES = {
 'calm': ['अरे भाई साहब, ये तो देखो!', 'रुको भाई, पूरा देखना, मज़ा आ जाएगा!', 'ओ भाई, क्या मस्त लग रहा है यार!', 'भाई, ये वाला सीन मिस मत करना!', 'अरे यार, ये देखकर तो मज़ा आ गया!'],
 'intro': ['अरे भाई साहब, ये वाला फ़ाइट तो देखो!', 'चलो भाई, देखते हैं अब क्या होता है!', 'अरे यार, इस मैच में तो गज़ब हो गया!', 'रुको रुको, असली मज़ा तो अब आएगा!', 'भाई, ये वाला सीन मिस मत करना!', 'अच्छा सुनो, अब देखना क्या हुआ!'],
 'build': ['और तभी, सामने से एनिमी आ गया!', 'अरे रुको रुको, कोई आ रहा है!', 'अरे, ये देखो, एक और आ गया!', 'ओ भाई, सामने कोई है!', 'अब देखो, अब आएगा मज़ा!', 'आजा बेटा, आजा, आजा!', 'लो भाई, ये भी लड़ने आ गया!', 'मैंने कहा, बेटा, अब तू गया!'],
 'kill': ['और मैंने, वहीं टपका दिया!', 'अरे, इसको भी टपका दिया!', 'गया! ये भी गया!', 'खत्म! टाटा, बाय बाय!', 'ये लो, एक और!', 'अरे वाह भाई, क्या मारा!', 'बोला था ना, मत आ सामने!', 'अरे, उसको समझ ही नहीं आया!', 'अरे भाई, एक सेकंड में खत्म!', 'लो, इसका भी टिकट कट गया!', 'हो गया, इसका भी काम हो गया!', 'देखा? ऐसे मारते हैं भाई!'],
 'end': ['कैसा लगा भाई? कमेंट में बताना!', 'मज़ा आया तो लाइक कर देना भाई!', 'ऐसे और क्लिप चाहिए? सब्सक्राइब कर लो भाई!', 'आप होते तो क्या करते? कमेंट में बताओ!', 'दोस्त को भेजो ये वाला क्लिप भाई!']}
def speak(job):
    import torch, soundfile as sf
    load = torch.load; torch.load = lambda *a, **k: load(*a, **{**k, 'map_location': 'cpu'})
    from chatterbox.mtl_tts import ChatterboxMultilingualTTS
    j = json.load(open(job, encoding='utf-8')); m = ChatterboxMultilingualTTS.from_pretrained(device=torch.device('cpu')); m.prepare_conditionals(j['ref'], exaggeration=.5); near = {}
    def face(x, sr):                                # how a voice sounds, as numbers
        import librosa
        v = m.ve.embeds_from_wavs([librosa.resample(x, orig_sr=sr, target_sr=16000)], sample_rate=16000); v = np.asarray(v).reshape(-1); return v / (np.linalg.norm(v) + 1e-9)
    try: me = face(sf.read(j['ref'], dtype='float32')[0], RATE)
    except Exception as x: me = None; print('no comparison:', type(x).__name__, str(x)[:120], file=sys.stderr)
    for path, text, seed, (feel, pace, free) in j['lines']:
        torch.manual_seed(seed); a = m.generate(text, language_id='hi', exaggeration=feel, cfg_weight=pace, temperature=free).squeeze().cpu().numpy(); sf.write(path, a, m.sr)
        if me is not None:
            try: near[path] = float(me @ face(a.astype('float32'), m.sr))
            except Exception: pass
    json.dump(near, open(job + '.near', 'w'))
def script(at, dur, seed, used=()):
    """[(what, second it belongs to, text)] in spoken order. Lines of the last Shorts are not taken again while others are left."""
    rnd = random.Random(seed); said, out = [], []
    def take(what, first=False):
        bag = [x for x in LINES[what] if not first or not re.search('भी|एक और', x)]      # "one more" makes no sense at the first kill
        left = [x for x in bag if x not in used and x not in said] or [x for x in bag if x not in said] or bag; x = rnd.choice(left); said.append(x); return x
    if not at: return [('intro', None, take('calm')), ('end', dur * .6, take('end'))], said      # no sure kill (or a crate opening): nothing is said about a fight
    for k, t in enumerate(at):
        gap = t - (at[k - 1] if k else 0); after = (at[k + 1] if k + 1 < len(at) else dur) - t
        if k == 0 and gap > 3: out.append(('intro', None, take('intro')))
        if gap > (5.8 if k == 0 else 6): out.append(('build', t, take('build', k == 0)))
        if after > 2.2: out.append(('kill', t, take('kill', k == 0)))
    if dur - at[-1] > 3.5: out.append(('end', at[-1], take('end')))
    return out, said
def place(items, at, dur):
    """(path, start, tempo, text, length) of every line. A line that has no room is left out."""
    out, cur = [], .2
    for (what, t, text), path, d in items:
        later = min([x for x in at if t is not None and x > t + .1], default=dur + .2)
        if what == 'intro': a, end = cur, (at[0] - .2 if at else dur * .6)
        elif what == 'build': a, end = max(cur + .15, t - .5 - d), t + .1
        else: a, end = max(cur + .1, t + .25), later - .35
        tempo = min(1.1, max(1, d / max(.1, end - a)))
        if d / tempo > end - a + .05: continue
        out.append((path, round(a, 2), round(tempo, 3), text, round(d / tempo, 2))); cur = a + d / tempo
    return out
def seconds(path): return float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', path], capture_output=True, text=True, check=True).stdout)
_model = None
def listen(path):
    """[(from, to, word)] of the speech in a file."""
    global _model
    from faster_whisper import WhisperModel
    _model = _model or WhisperModel(os.environ.get('WHISPER', 'large-v3-turbo'), device='cpu', compute_type='int8')
    pcm = subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-i', path, '-map', '0:a:0', '-ac', '1', '-ar', '16000', '-f', 's16le', '-'], capture_output=True, check=True).stdout
    segs, _ = _model.transcribe(np.frombuffer(pcm, np.int16).astype(np.float32) / 32768, language='hi', word_timestamps=True, vad_filter=True, condition_on_previous_text=False, beam_size=2)
    return [(w.start, w.end, w.word.strip()) for s in segs if s.avg_logprob > -0.9 and s.no_speech_prob < 0.6 and s.compression_ratio < 2.4 for w in s.words if w.word.strip()]
def clear(path, text):
    """How close the words heard are to the words written, 0 to 1."""
    d = seconds(path)
    if not .5 < d < len(text) / 13 * 2.2 + 1: return 0
    f = lambda s: re.sub(r'[^\u0900-\u0963]', '', s); return difflib.SequenceMatcher(None, f(''.join(w[2] for w in listen(path))), f(text)).ratio()
def ready():
    if os.path.exists(PY): return
    subprocess.run([sys.executable, '-m', 'venv', ENV], check=True); pip = [PY, '-m', 'pip', 'install', '-q']
    subprocess.run(pip + ['torch==2.6.0', 'torchaudio==2.6.0', '--index-url', 'https://download.pytorch.org/whl/cpu'], check=True); subprocess.run(pip + ['chatterbox-tts==0.1.7', 'setuptools<81', 'soundfile'], check=True)
def say(ref, lines, work, log):
    """Makes the sound of [(what, second, text)], several takes of each, and keeps the take that is clear and closest to his voice. Returns {line number: file}."""
    ready(); d = f'{work}/voice'; os.makedirs(d, exist_ok=True); ok = {}
    for turn in range(2):                               # a line without a clear take gets a second round
        todo = [i for i in range(len(lines)) if i not in ok]
        if not todo: break
        job = f'{d}/job{turn}.json'; json.dump({'ref': ref, 'lines': [(f'{d}/{i}-{turn}{t}.wav', lines[i][2], 7 + turn * 100 + t * 1000 + i, MOOD[lines[i][0]]) for i in todo for t in range(TAKES)]}, open(job, 'w', encoding='utf-8'))
        r = subprocess.run([PY, os.path.join(HERE, 'voice.py'), 'speak', job], capture_output=True, text=True, timeout=3600)
        if r.returncode: log('voice tool:', r.stderr.strip().splitlines()[-1][:200] if r.stderr.strip() else r.returncode); break
        near = json.load(open(job + '.near')) if os.path.exists(job + '.near') else {}
        for i in todo:
            best = (0, None)
            for t in range(TAKES):
                raw, q = f'{d}/{i}-{turn}{t}.wav', f'{d}/{i}-{turn}{t}c.wav'
                # silence off both ends, soft edges, light levelling and a touch of room, so the lines sit in the game sound
                subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', raw, '-af', 'silenceremove=1:0:-46dB,afade=t=in:d=0.02,areverse,silenceremove=1:0:-46dB,afade=t=in:d=0.05,areverse,highpass=f=70,acompressor=threshold=-20dB:ratio=1.8:attack=15:release=180,aecho=0.95:0.5:19|31:0.06|0.04,loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000', '-ac', '1', q], check=True)
                c = clear(q, lines[i][2])
                if c > .55 and min(c, .85) + near.get(raw, 0) > best[0]: best = (min(c, .85) + near.get(raw, 0), q)
            if best[1]: ok[i] = best[1]; log(f'line {i}: best of {TAKES}, {best[0]:.2f}')
    return ok
def mix(put, dur, work):
    """One track from [(file, start, tempo, text, length)], and its words with their times."""
    args, f = [], []
    for n, (p, a, tempo, _, _) in enumerate(put): args += ['-i', p]; f.append(f'[{n}:a]atempo={tempo},adelay={int(a * 1000)}:all=1[v{n}]')
    out = f'{work}/voice.wav'; subprocess.run(['ffmpeg', '-y', '-v', 'error', *args, '-filter_complex', ';'.join(f) + ';' + ''.join(f'[v{n}]' for n in range(len(put))) + f'amix=inputs={len(put)}:normalize=0:dropout_transition=0,apad,atrim=0:{dur:.3f}[a]', '-map', '[a]', '-ar', '48000', out], check=True)
    words = []
    for _, a, _, line, d_ in put:
        ws = line.split(); total = sum(len(w) + 1 for w in ws); x = a
        for w in ws: y = x + d_ * (len(w) + 1) / total; words.append((x, y, w)); x = y
    return out, words
def make(ref, at, dur, seed, work, log, used=()):
    """Returns (voice track, words for the captions, lines used), or None."""
    lines, said = script(at, dur, seed, used); ok = say(ref, lines, work, log)
    put = place([(lines[i], ok[i], seconds(ok[i])) for i in sorted(ok)], at, dur); log(f'voice: {len(lines)} lines, {len(ok)} clear, {len(put)} placed')
    return (*mix(put, dur, work), said) if put else None
if __name__ == '__main__' and sys.argv[1:2] == ['speak']: speak(sys.argv[2])
