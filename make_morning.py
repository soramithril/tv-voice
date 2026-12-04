#!/usr/bin/env python3
"""
Jake's TV: the 7 AM good-morning, recorded before dawn in his friend's voices.

  1. write today's script the way the TV would (home-tv/assets/web/home.js, briefingText): good morning and the date,
     the weather around 7 AM, his personal Notion tasks and calendar (only if those secrets exist), the Stoic thought of
     the day (the same one the home screen shows), then the hand-off to Good Mythical Morning
  2. cast it (voices.json): a different host every day, shuffled so each voice gets its turn and never twice in a row,
     a second voice for the Stoic quote, and some days a third voice for the hand-off
  3. speak each part with OmniVoice, cloned from the clips in the VOICE_* secrets. The clips never go in this public
     repo; neither does anything said in the recording (logs show only who spoke and how long)
  4. join the parts into one MP3 and lock it with the TV's public key (tv.pub) so only the TV can open it
  5. leave out/briefing.bin and out/briefing.json for the workflow to publish to the "today" release

Testing: DATE=2026-12-25 HOST=wizard QUOTE_VOICE=stoic python make_morning.py   (PLAIN=1 also writes out/plain.mp3,
for local listening only; the workflow never sets it.)
"""
import base64, datetime as dt, json, os, random, re, sys, tempfile, time, urllib.error, urllib.request, zoneinfo
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / 'out'
TZ = zoneinfo.ZoneInfo('America/Toronto')
LAT, LON = 44.46, -79.80                              # home, same as the TV (data.js)
ME = 'Jake'
NOTION_DS = 'd885891b-8fd9-411f-90e6-ae78122e91be'   # Tasks & Ideas, same as the TV
NOTION_DB = '14f250567afb471289b4dfbd6e2d3ae0'
MODEL, MODEL_REV = 'k2-fsa/OmniVoice', '3fc979d1cd72492cd679c5ac2611e0d7ac047ba1'
SR = 24000
FIRST_DAY = dt.date(2026, 12, 1)                      # the host rotation counts days from here

def log(*a): print(*a, flush=True)

# ---------- spoken words ----------
ONES = ('zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen '
        'seventeen eighteen nineteen').split()
TENS = 'twenty thirty forty fifty sixty seventy eighty ninety'.split()
ORDS = ('zeroth first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth '
        'fifteenth sixteenth seventeenth eighteenth nineteenth').split()

def words(n):
    n = int(n)
    if n < 0: return 'minus ' + words(-n)
    if n < 20: return ONES[n]
    if n < 100:
        t, o = divmod(n, 10)
        return TENS[t - 2] + ('' if o == 0 else '-' + ONES[o])
    return str(n)

def ordinal(n):   # 4 -> fourth, 21 -> twenty-first, 30 -> thirtieth
    if n < 20: return ORDS[n]
    t, o = divmod(n, 10)
    return TENS[t - 2] + '-' + ORDS[o] if o else TENS[t - 2][:-1] + 'ieth'

def hour_words(h):
    if h == 0: return 'midnight'
    if h == 12: return 'noon'
    if h < 12: return words(h) + ' in the morning'
    return words(h - 12) + (' in the afternoon' if h < 18 else ' in the evening')

def clock_words(d):
    h, m = d.hour, d.minute
    base = 'noon' if (h == 12 and m == 0) else words(h % 12 or 12)
    if m: base += (' oh ' + words(m) if m < 10 else ' ' + words(m))
    return base + ('' if (h == 12 and m == 0) else (' in the morning' if h < 12 else ' in the afternoon' if h < 18 else ' in the evening'))

def speakable(s):
    """Text a voice can read: plain quotes, no emoji or symbols."""
    s = s.replace('’', "'").replace('‘', "'").replace('“', '"').replace('”', '"').replace('—', ', ').replace('–', ', ')
    s = s.replace('&', ' and ')
    s = re.sub(r"[^\w\s.,;:!?'\"()\-]", ' ', s)
    return re.sub(r'\s+', ' ', s).strip()

# ---------- data ----------
def http(url, body=None, headers=None, timeout=30):
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None,
                                 headers=dict({'User-Agent': 'jakes-tv-voice'}, **(headers or {})), method='POST' if body is not None else 'GET')
    with urllib.request.urlopen(req, timeout=timeout) as r: return r.read()

WX = {0: 'clear', 1: 'mostly clear', 2: 'partly cloudy', 3: 'cloudy', 45: 'foggy', 48: 'foggy', 56: 'freezing drizzle',
      57: 'freezing drizzle', 61: 'light rain', 63: 'rain', 65: 'heavy rain', 66: 'freezing rain', 67: 'freezing rain',
      71: 'light snow', 73: 'snow', 75: 'heavy snow', 77: 'snow grains', 85: 'snow showers', 86: 'snow showers'}

def wx_word(c):   # same words as the TV (data.js, D.wxWord), lower case
    if 51 <= c <= 55: return 'drizzle'
    if 80 <= c <= 82: return 'showers'
    if c >= 95: return 'thunderstorms'
    return WX.get(c, 'cloudy')

def weather_sentence(day):
    """Around 7 AM, when the TV plays it: temperature and sky, feels-like if it's far off, the high, and rain or snow later."""
    u = ('https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s&timezone=America%%2FToronto&forecast_days=3'
         '&hourly=temperature_2m,apparent_temperature,precipitation_probability,weather_code'
         '&daily=temperature_2m_max,temperature_2m_min') % (LAT, LON)
    w = json.loads(http(u))
    h, d = w['hourly'], w['daily']
    i, j = h['time'].index(day.isoformat() + 'T07:00'), d['time'].index(day.isoformat())
    temp, feels, code = round(h['temperature_2m'][i]), round(h['apparent_temperature'][i]), h['weather_code'][i]
    hi = round(d['temperature_2m_max'][j])
    s = "This morning it's %s and %s" % ('%s degree' % words(temp) if abs(temp) == 1 else '%s degrees' % words(temp), wx_word(code))
    if abs(feels - temp) >= 3: s += ', feeling like ' + words(feels)
    s += ', with a high of %s.' % words(hi)
    for k in range(i + 1, min(i + 13, len(h['time']))):          # 8 AM to 7 PM, like the home screen's rain/snow note
        if (h['precipitation_probability'][k] or 0) >= 50:
            c = h['weather_code'][k]
            s += ' %s likely around %s.' % ('Snow' if 71 <= c <= 86 and c not in (80, 81, 82) else 'Rain', hour_words(int(h['time'][k][11:13])))
            break
    return s

def quote_of_day(day):   # the TV's quoteOfDay(): day of the year + year x 7, through the same list
    q = json.load(open(HERE / 'quotes.json', encoding='utf-8'))
    return q[(day.timetuple().tm_yday + day.year * 7) % len(q)]

def notion_tasks(day):
    """His personal open tasks, same filter as the TV (data.js, D.notion). None when there's no NOTION_KEY secret."""
    key = os.environ.get('NOTION_KEY', '').strip()
    if not key: return None
    today = day.isoformat()
    body = {'filter': {'and': [
        {'property': 'Project', 'select': {'equals': 'Personal'}},
        {'property': 'Status', 'select': {'does_not_equal': '✅ Done'}},
        {'property': 'Owner', 'select': {'does_not_equal': 'Claude'}},
        {'or': [{'property': 'Status', 'select': {'equals': '🔨 Doing'}}, {'property': 'Due', 'date': {'on_or_before': today}}]}]},
        'sorts': [{'property': 'Due', 'direction': 'ascending'}], 'page_size': 25}
    H = lambda v: {'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json', 'Notion-Version': v}
    try: r = json.loads(http('https://api.notion.com/v1/data_sources/%s/query' % NOTION_DS, body, H('2025-09-03')))
    except urllib.error.HTTPError as e:
        if e.code not in (400, 404): raise
        r = json.loads(http('https://api.notion.com/v1/databases/%s/query' % NOTION_DB, body, H('2022-06-28')))
    items = []
    for p in r.get('results', []):
        pr = p.get('properties', {})
        due = ((pr.get('Due') or {}).get('date') or {}).get('start') or ''
        st = ((pr.get('Status') or {}).get('select') or {}).get('name') or ''
        name = ''.join(t.get('plain_text', '') for t in (pr.get('Name') or {}).get('title', [])) or 'Untitled'
        items.append({'name': name, 'doing': 'Doing' in st, 'overdue': bool(due) and due[:10] < today, 'due': due})
    items.sort(key=lambda t: (not t['overdue'], not t['doing'], t['due'] or '9'))
    return items

def calendar_events(day):
    """Today's events from his calendar's private iCal link (ICAL_URL secret, the same link the TV uses). None if not set."""
    url = os.environ.get('ICAL_URL', '').strip()
    if not url: return None
    import icalendar, recurring_ical_events
    cal = icalendar.Calendar.from_ical(http(url, timeout=60))
    start = dt.datetime.combine(day, dt.time(0), TZ)
    out = []
    for e in recurring_ical_events.of(cal).between(start, start + dt.timedelta(days=1)):
        if str(e.get('STATUS', '')).upper() == 'CANCELLED': continue
        s = e.get('DTSTART').dt
        all_day = not isinstance(s, dt.datetime)
        when = None if all_day else (s if s.tzinfo else s.replace(tzinfo=TZ)).astimezone(TZ)
        out.append({'title': str(e.get('SUMMARY', 'Busy')), 'at': when})
    out.sort(key=lambda e: (e['at'] is None, e['at'] or start))   # timed events first, all-day ones after
    return out

def plans_sentence(day):
    """Like the TV's D.todaySentence: the calendar first, then personal tasks. Nothing is said if neither is connected."""
    s = []
    try:
        ev = calendar_events(day)
        if ev is not None:
            if not ev: s.append('Nothing on your calendar today.')
            else:
                first = ev[0]
                s.append('You have %s on your calendar today. First up is %s%s.' % (
                    'one thing' if len(ev) == 1 else words(len(ev)) + ' things', speakable(first['title']),
                    '' if first['at'] is None else ' at ' + clock_words(first['at'])))
    except Exception as e: log('calendar skipped:', type(e).__name__)
    try:
        tasks = notion_tasks(day)
        if tasks:
            n = len(tasks)
            s.append(('On your list today: %s.' if n == 1 else words(n).capitalize() + ' personal tasks, starting with %s.') % speakable(tasks[0]['name']))
    except Exception as e: log('notion skipped:', type(e).__name__)
    return ' '.join(s)

# ---------- who says what ----------
def cast(day, voices):
    names = sorted(voices)
    def order(cycle):
        o = names[:]; random.Random('host-%d' % cycle).shuffle(o); return o
    k = (day - FIRST_DAY).days
    cycle, pos = divmod(k, len(names))
    o = order(cycle)
    if len(names) > 1 and o[0] == order(cycle - 1)[-1]: o[0], o[1] = o[1], o[0]   # no voice two days in a row
    host = os.environ.get('HOST') or o[pos]
    rnd = random.Random(day.isoformat())
    others = [n for n in names if n != host]
    quote = os.environ.get('QUOTE_VOICE') or (rnd.choices(others, [voices[n].get('quote_weight', 1) for n in others])[0] if others else host)
    rest = [n for n in names if n not in (host, quote)]
    outro = rnd.choice(rest) if rest and rnd.random() < 0.35 else host                  # some days a third voice hands off
    return host, quote, outro, rnd

def script(day, voices):
    host, qv, outro, rnd = cast(day, voices)
    q = quote_of_day(day)
    hello = rnd.choice(voices[host]['openers']).replace('{me}', ME)
    lead = '%s It\'s %s, %s %s.' % (hello, day.strftime('%A'), day.strftime('%B'), ordinal(day.day))
    try: lead += ' ' + weather_sentence(day)
    except Exception as e: log('weather skipped:', type(e).__name__)
    plans = plans_sentence(day)
    if plans: lead += ' ' + plans
    lead += " Here's your thought for the morning, from %s." % q['by']
    parts = [(host, speakable(lead)), (qv, speakable(q['text'])), (outro, speakable(rnd.choice(voices[outro]['outros'])))]
    return parts, {'host': host, 'quote': qv, 'outro': outro}

# ---------- voices ----------
def voice_refs(names):
    """VOICE_<NAME> secrets: {"text": what the clip says, "ogg": base64 Ogg/Opus of the clip} (made by tools/pack_voice.py)."""
    refs, tmp = {}, Path(tempfile.mkdtemp())
    for n in names:
        raw = os.environ.get('VOICE_' + n.upper(), '').strip()
        if not raw: sys.exit('Missing the VOICE_%s secret (Settings > Secrets and variables > Actions).' % n.upper())
        v = json.loads(raw)
        f = tmp / (n + '.ogg'); f.write_bytes(base64.b64decode(v['ogg']))
        refs[n] = (str(f), v['text'])
    return refs

def speak(parts, refs):
    import numpy as np, torch
    from huggingface_hub import snapshot_download
    from omnivoice import OmniVoice
    torch.set_num_threads(max(1, os.cpu_count() or 1))
    t = time.time()
    model = OmniVoice.from_pretrained(snapshot_download(MODEL, revision=MODEL_REV), device_map='cpu', dtype=torch.float32)
    log('model ready in %ds' % (time.time() - t))
    clips = []
    for who, text in parts:
        t = time.time()
        wav, ref_text = refs[who]
        a = np.asarray(model.generate(text=text, ref_audio=wav, ref_text=ref_text, language='en')[0], dtype=np.float32).squeeze()
        rms = float(np.sqrt(np.mean(a[np.abs(a) > 0.02] ** 2))) if np.any(np.abs(a) > 0.02) else 0.1
        clips.append(a * (0.1 / max(rms, 1e-4)))                                              # same loudness for every voice
        log('  %-7s %4.1fs of audio in %ds' % (who, len(a) / SR, time.time() - t))
    gap = lambda s: np.zeros(int(s * SR), np.float32)
    x = np.concatenate([gap(0.25), clips[0], gap(0.7), clips[1], gap(0.8), clips[2], gap(0.4)])
    return x / max(1.0, float(np.abs(x).max()) / 0.95)

def mp3(x):
    import lameenc, numpy as np
    e = lameenc.Encoder(); e.set_bit_rate(64); e.set_in_sample_rate(SR); e.set_channels(1); e.set_quality(2)
    return bytes(e.encode((np.clip(x, -1, 1) * 32767).astype('<i2').tobytes()) + e.flush())

def lock(data):
    """JTV1 + RSA-OAEP(SHA-256) wrapped AES-256 key + 12-byte nonce + AES-GCM: what Keys.open() on the TV expects."""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    pub = serialization.load_pem_public_key((HERE / 'tv.pub').read_bytes())
    k, nonce = os.urandom(32), os.urandom(12)
    wrapped = pub.encrypt(k, padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None))
    assert len(wrapped) == 256
    return b'JTV1' + wrapped + nonce + AESGCM(k).encrypt(nonce, data, None)

def main():
    day = dt.date.fromisoformat(os.environ['DATE']) if os.environ.get('DATE') else dt.datetime.now(TZ).date()
    if os.environ.get('SKIP_IF_DONE'):
        try:
            have = json.loads(http(os.environ['SKIP_IF_DONE'] + '?t=%d' % time.time())).get('date')
            if have == day.isoformat(): log('already made for', have); return
        except Exception: pass
    voices = json.load(open(HERE / 'voices.json', encoding='utf-8'))['voices']
    parts, who = script(day, voices)
    log('%s: host %s, quote %s, hand-off %s' % (day, who['host'], who['quote'], who['outro']))
    x = speak(parts, voice_refs(sorted({p[0] for p in parts})))
    OUT.mkdir(exist_ok=True)
    m = mp3(x)
    if os.environ.get('PLAIN') == '1': (OUT / 'plain.mp3').write_bytes(m)
    (OUT / 'briefing.bin').write_bytes(lock(m))
    meta = {'date': day.isoformat(), 'locked': True, 'voices': who, 'seconds': round(len(x) / SR, 1),
            'made': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%MZ')}
    (OUT / 'briefing.json').write_text(json.dumps(meta))
    log('done:', json.dumps(meta))

if __name__ == '__main__':
    main()
