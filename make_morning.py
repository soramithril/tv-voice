#!/usr/bin/env python3
"""
Jake's TV: the 7 AM good-morning, recorded before dawn in his friend's voices.

  1. write today's script the way the TV would (home-tv/assets/web/home.js, briefingText): good morning and the date,
     the weather around 7 AM, his personal Notion tasks and calendar (only if those secrets exist), a word from the
     coach about his training (from the Fitness log in Notion, if the integration can see it), the Stoic thought of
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
FIT_LOG = ('42c61edd-b078-8140-886f-000bc63b1adf', '42c61eddb0788136a729ff7fc36e428d')       # Fitness > Fitness log
FIT_TARGETS = ('42c61edd-b078-8127-b79d-000b49be4c76', '42c61eddb078815ca868cb4fa1e97a47')   # Fitness > Fitness targets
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

def int_words(n):   # 202 -> two hundred and two, 9400 -> nine thousand four hundred
    n = int(n)
    if n < 0: return 'minus ' + int_words(-n)
    if n < 100: return words(n)
    if n < 1000:
        h, r = divmod(n, 100)
        return ONES[h] + ' hundred' + (' and ' + words(r) if r else '')
    if n < 1000000:
        t, r = divmod(n, 1000)
        return int_words(t) + ' thousand' + (' ' + int_words(r) if r else '')
    return str(n)

def num_words(x):   # 202.6 -> two hundred and two point six, 4.0 -> four
    x = round(float(x), 1)
    whole, tenth = divmod(int(round(abs(x) * 10)), 10)
    return ('minus ' if x < 0 else '') + int_words(whole) + (' point ' + ONES[tenth] if tenth else '')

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

SNOW = lambda c: 71 <= c <= 86 and c not in (80, 81, 82)
WET = lambda c: 51 <= c <= 67 or 80 <= c <= 82 or c >= 95

def weather(day):
    """Around 7 AM, when the TV plays it. Returns the words ("four degrees and cloudy, feeling like one, with a high of
    nine. Rain likely around three in the afternoon.") and what kind of day it is, for the hosts to react to."""
    u = ('https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s&timezone=America%%2FToronto&forecast_days=3'
         '&hourly=temperature_2m,apparent_temperature,precipitation_probability,weather_code'
         '&daily=temperature_2m_max,temperature_2m_min') % (LAT, LON)
    for wait in (5, 15, 30, None):   # GitHub's runners sometimes can't reach it on the first try (Dec 4: URLError)
        try: w = json.loads(http(u)); break
        except Exception as e:
            if wait is None: raise
            log('weather: %s, trying again in %ds' % (type(e).__name__, wait)); time.sleep(wait)
    h, d = w['hourly'], w['daily']
    i, j = h['time'].index(day.isoformat() + 'T07:00'), d['time'].index(day.isoformat())
    temp, feels, code = round(h['temperature_2m'][i]), round(h['apparent_temperature'][i]), h['weather_code'][i]
    hi = round(d['temperature_2m_max'][j])
    s = '%s and %s' % ('%s degree' % words(temp) if abs(temp) == 1 else '%s degrees' % words(temp), wx_word(code))
    if abs(feels - temp) >= 3: s += ', feeling like ' + words(feels)
    s += ', with a high of %s.' % words(hi)
    later = None
    for k in range(i + 1, min(i + 13, len(h['time']))):          # 8 AM to 7 PM, like the home screen's rain/snow note
        if (h['precipitation_probability'][k] or 0) >= 50:
            later = h['weather_code'][k]
            s += ' %s likely around %s.' % ('Snow' if SNOW(later) else 'Rain', hour_words(int(h['time'][k][11:13])))
            break
    kind = ('snow' if SNOW(code) or (later is not None and SNOW(later)) else 'rain' if WET(code) or later is not None
            else 'cold' if feels <= -8 else 'nice' if code <= 2 and hi >= 8 else 'other')
    return s, kind

def quote_of_day(day):   # the TV's quoteOfDay(): day of the year + year x 7, through the same list
    q = json.load(open(HERE / 'quotes.json', encoding='utf-8'))
    return q[(day.timetuple().tm_yday + day.year * 7) % len(q)]

def notion_query(key, ds, db, body):
    H = lambda v: {'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json', 'Notion-Version': v}
    try: return json.loads(http('https://api.notion.com/v1/data_sources/%s/query' % ds, body, H('2025-09-03')))
    except urllib.error.HTTPError as e:
        if e.code not in (400, 404): raise
        return json.loads(http('https://api.notion.com/v1/databases/%s/query' % db, body, H('2022-06-28')))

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
    r = notion_query(key, NOTION_DS, NOTION_DB, body)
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

# ---------- fitness ----------
MOVES = {'Run': 'ran', 'Walk': 'walked', 'Ride': 'rode', 'Hike': 'hiked'}   # Fitness log "Type" -> what he did

def _prop(pr, name):
    v = pr.get(name) or {}
    t = v.get('type')
    if t == 'number': return v.get('number')
    if t == 'select': return (v.get('select') or {}).get('name')
    if t == 'date': return ((v.get('date') or {}).get('start') or '')[:10] or None
    if t in ('title', 'rich_text'): return ''.join(x.get('plain_text', '') for x in v.get(t, [])).strip()
    return None

def fitness_data(day):
    """The last 30 days of the Fitness log and the Fitness targets, from Notion (Command Center > Fitness). None when
    there's no NOTION_KEY. Claude fills the log: weigh-ins and lifts Jake mentions, Strava runs and walks, steps."""
    key = os.environ.get('NOTION_KEY', '').strip()
    if not key: return None
    since = (day - dt.timedelta(days=30)).isoformat()
    r = notion_query(key, FIT_LOG[0], FIT_LOG[1], {'filter': {'property': 'Date', 'date': {'on_or_after': since}},
                                                   'sorts': [{'property': 'Date', 'direction': 'ascending'}], 'page_size': 100})
    rows = []
    for p in r.get('results', []):
        pr = p.get('properties', {})
        d = _prop(pr, 'Date')
        if not d or d > day.isoformat(): continue
        rows.append({'date': dt.date.fromisoformat(d), 'type': _prop(pr, 'Type') or '', 'lb': _prop(pr, 'Weight lb'),
                     'km': _prop(pr, 'Distance km'), 'min': _prop(pr, 'Minutes'), 'steps': _prop(pr, 'Steps')})
    targets = {}
    for p in notion_query(key, FIT_TARGETS[0], FIT_TARGETS[1], {'page_size': 50}).get('results', []):
        pr = p.get('properties', {})
        targets[(_prop(pr, 'Name') or '').lower()] = {'value': _prop(pr, 'Value'), 'date': _prop(pr, 'Date'), 'notes': _prop(pr, 'Notes') or ''}
    return rows, targets

def day_words(d, day):   # "yesterday", "on Friday", "nine days ago"
    n = (day - d).days
    return 'today' if n <= 0 else 'yesterday' if n == 1 else 'on ' + d.strftime('%A') if n < 7 else words(n) + ' days ago'

def fitness_sentence(day, data):
    """What the coach says: yesterday's run or walk and the streak, steps, the last lift, the last weigh-in and its
    trend, the protein target and the days left in the cut. Only the parts the log has; nothing at all if it's empty."""
    if not data: return ''
    rows, targets = data
    yest, s = day - dt.timedelta(days=1), []
    active = {r['date'] for r in rows if r['type'] in MOVES or r['type'] in ('Lift', 'Other')}
    did = []
    for kind, verb in MOVES.items():
        mine = [r for r in rows if r['date'] == yest and r['type'] == kind]
        if not mine: continue
        km = round(sum(r['km'] or 0 for r in mine), 1)
        did.append('%s %s %s' % (verb, num_words(km), 'kilometre' if km == 1 else 'kilometres') if km else 'got a %s in' % kind.lower())
    if did:
        s.append('Yesterday you %s.' % ' and '.join(did))
        streak = 0
        while yest - dt.timedelta(days=streak) in active: streak += 1
        if streak >= 2: s.append("That's %s days in a row." % words(streak))
    steps = [r['steps'] for r in rows if r['date'] == yest and r['type'] == 'Steps' and r['steps']]
    if steps:
        n, goal = int(round(max(steps), -2)), (targets.get('steps') or {}).get('value')
        s.append('%s steps yesterday%s.' % (int_words(n).capitalize(), '' if not goal else
                 ', past your %s' % int_words(goal) if n >= goal else ', out of your %s' % int_words(goal)))
    lifts = [r['date'] for r in rows if r['type'] == 'Lift']
    if lifts and lifts[-1] < day:
        n = (day - lifts[-1]).days
        s.append('You lifted yesterday.' if n == 1 else 'Your last lift was %s days ago.' % words(n))
    w = [r for r in rows if r['type'] == 'Weigh-in' and r['lb']]
    if w:
        last = w[-1]
        t = 'Your last weigh-in, %s, was %s pounds' % (day_words(last['date'], day), num_words(last['lb']))
        before = [r for r in w if r['date'] < last['date'] and (last['date'] - r['date']).days <= 14]
        if before:
            diff = round(last['lb'] - before[0]['lb'], 1)
            since = 'yesterday' if before[0]['date'] == yest else before[0]['date'].strftime('%A') if (day - before[0]['date']).days < 7 else before[0]['date'].strftime('%B ') + ordinal(before[0]['date'].day)
            t += (', holding steady since %s' % since if abs(diff) < 0.2 else
                  ', %s %s since %s' % ('down' if diff < 0 else 'up', num_words(abs(diff)), since))
        s.append(t + '.')
    protein = (targets.get('protein') or {}).get('value')
    if protein: s.append('Protein target today, %s grams.' % int_words(protein))
    cut = (targets.get('cut ends') or {}).get('date')
    if cut:
        left = (dt.date.fromisoformat(cut) - day).days
        if left > 0: s.append('%s %s left in the cut.' % (words(left).capitalize() if left < 100 else str(left), 'day' if left == 1 else 'days'))
        elif left == 0: s.append("Today is the last day of the cut.")
    note = targets.get('coach note') or {}                    # one line Claude writes for a given day, e.g. "calves need
    if note.get('date') == day.isoformat() and note.get('notes'):   # one more easy day: walk, don't run"
        s.append(note['notes'] if note['notes'][-1] in '.!?' else note['notes'] + '.')
    return ' '.join(s)

def fitness_text(day):
    try: return fitness_sentence(day, fitness_data(day))
    except Exception as e: log('fitness skipped:', type(e).__name__); return ''

# ---------- who says what ----------
def rotation(names, day, salt):
    """Each name gets one turn per cycle of len(names) days, in a shuffled order, never twice in a row."""
    names = sorted(names)
    if len(names) <= 2: return names[(day - FIRST_DAY).days % len(names)]   # two of them just take turns
    def order(cycle):
        o = names[:]; random.Random('%s-%d' % (salt, cycle)).shuffle(o); return o
    cycle, pos = divmod((day - FIRST_DAY).days, len(names))
    o = order(cycle)
    if len(names) > 1 and o[0] == order(cycle - 1)[-1]: o[0], o[1] = o[1], o[0]
    return o[pos]

def in_breaths(text, limit=200):
    """A long speech as a few shorter ones, split between sentences: the voice model is steadier on short lines."""
    parts = []
    for sentence in re.split(r'(?<=[.!?])\s+', text.strip()):
        if parts and len(parts[-1]) + len(sentence) < limit: parts[-1] += ' ' + sentence
        else: parts.append(sentence)
    return parts

def script(day, cfg):
    """The two hosts chat like a little morning show about Jake's day; a third voice reads the Stoic quote.
    Lead says hello, the other gives the weather, lead reacts (and asks what's on), the other runs through the
    plans, the coach reports on his training (when the Fitness log has something), the quote reader reads the
    thought of the day, and whichever host didn't introduce the quote hands off to GMM."""
    lines_of, hosts = cfg['voices'], cfg['hosts']
    lead = os.environ.get('HOST') or rotation(hosts, day, 'lead')
    other = [h for h in hosts if h != lead][0]
    qv = os.environ.get('QUOTE_VOICE') or rotation(cfg['quote_readers'], day, 'quote')
    rnd = random.Random(day.isoformat())
    say = lambda who, part, **kw: rnd.choice(lines_of[who][part]).format(me=ME, **kw)
    q = quote_of_day(day)
    date = '%s, %s %s' % (day.strftime('%A'), day.strftime('%B'), ordinal(day.day))
    try: wx, kind = weather(day)
    except Exception as e: log('weather skipped:', type(e).__name__); wx, kind = None, None
    plans = os.environ.get('PLANS_TEXT') or plans_sentence(day)
    coach = cfg.get('fitness_voice')
    fit = (os.environ.get('FITNESS_TEXT') or fitness_text(day)) if coach and lines_of.get(coach, {}).get('fitness') else ''
    # Each host follows what he says with a saying of his own (voices.json, "asides"): its own short line, so the voice
    # stays steady. None is used twice in a day. Before a hand-over (the question, the coach, the quote, GMM) it comes first.
    pool = {h: rnd.sample(lines_of[h].get('asides', []), len(lines_of[h].get('asides', []))) for h in hosts}
    aside = lambda who: [(who, pool[who].pop().format(me=ME))] if pool.get(who) else []
    lines = [(lead, say(lead, 'hello', date=date))] + aside(lead)
    lines.append((other, say(other, 'weather', wx=wx) if wx else say(other, 'no_weather')))
    lines += aside(other)
    react = (rnd.choice(lines_of[lead]['react'][kind]).format(me=ME) + ' ') if kind else ''
    if plans:
        if react: lines.append((lead, react.strip()))
        lines += aside(lead)
        lines.append((lead, say(lead, 'ask_plans')))
        lines.append((other, say(other, 'plans', plans=plans)))
        nxt, said = other, ''
    else:
        nxt, said = lead, ''
        if react: lines.append((lead, react.strip()))
    if fit:   # the host hands to the coach, and the other host brings in the quote afterwards
        lines += aside(nxt)
        lines.append((nxt, said + say(nxt, 'to_coach')))
        lines += [(coach, part) for part in in_breaths(say(coach, 'fitness', fit=fit))]
        nxt, said = (other if nxt == lead else lead), ''
    lines += aside(nxt)
    lines.append((nxt, said + say(nxt, 'to_quote', by=q['by'])))
    last = other if nxt == lead else lead
    lines.append((qv, q['text']))
    lines += aside(last)
    lines.append((last, say(last, 'handoff')))
    return [(w, speakable(t)) for w, t in lines], {'lead': lead, 'other': other, 'quote': qv, 'weather': bool(wx)}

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

LINE_LUFS, SHOW_LUFS, CEILING = -18.0, -14.0, 0.89   # every line equally loud; the whole show about as loud as YouTube

def loudness_to(a, target):
    import numpy as np, pyloudnorm
    l = pyloudnorm.Meter(SR).integrated_loudness(a.astype(np.float64))
    return a * (10 ** ((target - l) / 20)) if np.isfinite(l) else a

def limit(x, ceiling=CEILING, release=0.08):
    """Peak limiter: turns down just the loudest moments so the show can be loud without clipping."""
    import numpy as np
    from scipy.ndimage import maximum_filter1d
    env = maximum_filter1d(np.abs(x), size=2 * int(0.005 * SR) + 1)          # 5 ms look-ahead
    want = np.minimum(1.0, ceiling / np.maximum(env, 1e-9))
    a, g, cur = np.exp(-1.0 / (release * SR)), np.empty_like(want), 1.0
    for i, w in enumerate(want):
        cur = w if w < cur else a * cur + (1 - a) * w
        g[i] = cur
    return np.clip(x * g, -ceiling, ceiling)

def speak(lines, refs, quote_voice):
    import numpy as np, torch
    from huggingface_hub import snapshot_download
    from omnivoice import OmniVoice
    torch.set_num_threads(max(1, os.cpu_count() or 1))
    t = time.time()
    model = OmniVoice.from_pretrained(snapshot_download(MODEL, revision=MODEL_REV), device_map='cpu', dtype=torch.float32)
    prompts = {n: model.create_voice_clone_prompt(ref_audio=w, ref_text=txt) for n, (w, txt) in refs.items()}
    log('model ready in %ds' % (time.time() - t))
    gap = lambda s: np.zeros(int(s * SR), np.float32)
    parts, prev = [gap(0.25)], None
    for i, (who, text) in enumerate(lines):
        t = time.time()
        a = np.asarray(model.generate(text=text, voice_clone_prompt=prompts[who], language='en')[0], dtype=np.float32).squeeze()
        log('  %-7s %4.1fs of audio in %ds' % (who, len(a) / SR, time.time() - t))
        if i: parts.append(gap(0.7 if quote_voice in (who, prev) else 0.35))   # a beat before and after the quote
        parts.append(loudness_to(a, LINE_LUFS))
        prev = who
    x = np.concatenate(parts + [gap(0.4)])
    return limit(loudness_to(x, SHOW_LUFS))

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
    # Which morning is this for? GitHub often starts the 3:23 AM job many hours late: by Dec 12 it was running around
    # 8 PM the evening before, stamped that evening's date, and the TV threw every recording away as "yesterday's".
    # So a run from noon onward is for TOMORROW morning (its date, weather and plans); before noon, for today.
    now = dt.datetime.now(TZ)
    day = dt.date.fromisoformat(os.environ['DATE']) if os.environ.get('DATE') else now.date() + dt.timedelta(days=1 if now.hour >= 12 else 0)
    if os.environ.get('SKIP_IF_DONE'):   # the backup run: only if today's is missing, or was made without the weather
        try:
            have = json.loads(http(os.environ['SKIP_IF_DONE'] + '?t=%d' % time.time()))
            if have.get('date') == day.isoformat() and have.get('voices', {}).get('weather', True):
                log('already made for', have['date']); return
        except Exception: pass
    if os.environ.get('CHECK') == '1':   # the "check" workflow: can the Notion integration see the Fitness log? No recording,
        try:                             # and nothing from the log is printed (the logs are public), only how much is there
            d = fitness_data(day)
            log('fitness: no NOTION_KEY' if d is None else 'fitness: readable, %d rows, %d targets, %s to say' % (
                len(d[0]), len(d[1]), 'something' if fitness_sentence(day, d) else 'nothing'))
        except urllib.error.HTTPError as e: log('fitness: not readable (HTTP %d): %s' % (e.code, 'the NOTION_KEY secret was refused' if e.code == 401 else 'share the Fitness page with the TV integration in Notion'))
        except Exception as e: log('fitness: not readable (%s)' % type(e).__name__)
        return
    cfg = json.load(open(HERE / 'voices.json', encoding='utf-8'))
    lines, who = script(day, cfg)
    log('%s: %s leads with %s, %s reads the quote, %d lines' % (day, who['lead'], who['other'], who['quote'], len(lines)))
    if os.environ.get('SHOW_SCRIPT') == '1':   # local testing only: never set in the workflow (the logs are public)
        for w, t in lines: log('   %s: %s' % (w, t))
    x = speak(lines, voice_refs(sorted({w for w, _ in lines})), who['quote'])
    OUT.mkdir(exist_ok=True)
    m = mp3(x)
    if os.environ.get('PLAIN') == '1': (OUT / os.environ.get('PLAIN_NAME', 'plain.mp3')).write_bytes(m)
    (OUT / 'briefing.bin').write_bytes(lock(m))
    meta = {'date': day.isoformat(), 'locked': True, 'voices': who, 'seconds': round(len(x) / SR, 1),
            'made': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%MZ')}
    (OUT / 'briefing.json').write_text(json.dumps(meta))
    log('done:', json.dumps(meta))

if __name__ == '__main__':
    main()
