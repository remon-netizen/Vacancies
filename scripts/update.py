"""Daily vacancy update.

Searches LinkedIn's public job search for HR strategy / people roles around
The Hague, Rotterdam, Amsterdam and Utrecht, adds new vacancies, reads a
limited number of ads per run (politely, with pauses) to check the Dutch
requirement and salary, and drops vacancies that are closed or too old.
"""
import datetime as dt, html, json, re, sys, time, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
JOBS, ANALYSIS = ROOT / 'jobs.json', ROOT / 'analysis.json'
BASE = 'https://www.linkedin.com/jobs-guest/jobs/api'
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36'
PAUSE = 25           # seconds between requests (LinkedIn only tolerates a slow pace)
SEARCHES_PER_RUN = 64  # all query/location combinations; a run stops early if LinkedIn says slow down
MAX_DETAILS = 40       # ads read per run; the rest wait for the next day
MAX_AGE_DAYS = 60    # drop vacancies posted longer ago than this

QUERIES = ["HR strategy", "strategic HR", "HR business partner", "people strategy", "organizational development",
           "organisational development", "talent management", "strategic workforce planning", "HR advisor",
           "people and culture", "learning and development", "organizational psychologist", "HR policy advisor",
           "employee experience", "change management HR", "HR consultant"]
LOCATIONS = ["The Hague, South Holland, Netherlands", "Amsterdam, North Holland, Netherlands",
             "Utrecht, Utrecht, Netherlands", "Rotterdam, South Holland, Netherlands"]

INC = re.compile(r'hr|human|people|talent|organi[sz]|change|workforce|learning|l&d|culture|leadership|leiderschap|transformation|transformatie|verander|personeel|development|ontwikkel|capital|performance|employee|competentie|consultant', re.I)
EXC = re.compile(r'planner|wfm|capaciteit|rooster|trainer|instructor|onderwijs|real time|forecast|agile|recruit|talent acquisition|process improvement|data services|database|rider|courier|store|delivery|ai coach|data en ai|clinical|resource coördinator|tactisch|operationeel|workday|afas|hcm|employee central|hr-it|hr it|hr tech|data consultant|cloud|implementat|compliance|employee relations|operations|total rewards|payroll|hr services|resource manager|optimisation|workforce management|tenure-track|hr officer|expert officer|in-store|content development|curriculum|learning architect|fsq|^consultant$|^\(senior\) consultant$|^junior consultant$|carwash|teamleider|regisseur|integration', re.I)
INTERN = re.compile(r'\bintern\b|internship|\bstage\b|stagiair|afstudeer|traineeship|\btrainee\b|mastership|werkstudent|working student|student|graduate program|bijbaan', re.I)
NL_TITLE = re.compile(r'adviseur|organisatie|medewerker|\buur\b|zoekt|ontwikkel|personeel|leiderschap|verander|opleid| bij |\bmens\b|hr-|directeur|loondienst|gemeente|zorg|ervaren|coördinator|procesbegeleider|teamleider|vacature|regio\b|programmamanager|competentie|talentmanager|publieke sector|strategie en|integraal|instroom|groep\b|sociaal|onderzoek|datagedreven|leren', re.I)

def area(l):
    for name, rx in [('The Hague area', r'hague|den haag|rijswijk|delft|leiden|zoetermeer|wassenaar|voorburg|leidschendam|nootdorp|westland|noordwijk|sassenheim|koudekerk|pijnacker|randstad'),
                     ('Rotterdam area', r'rotterdam|schiedam|capelle|dordrecht|gouda|europoort|nieuwerkerk|papendrecht|bleiswijk|waddinxveen|klaaswaal|barendrecht|vlaardingen'),
                     ('Amsterdam area', r'amsterdam|schiphol|hoofddorp|amstelveen|haarlem|diemen|westpoort|naarden|bussum|hilversum|almere|aalsmeer|north holland'),
                     ('Utrecht area', r'utrecht|nieuwegein|amersfoort|zeist|houten|maarssen|leusden|bunnik|doorn|woudenberg|bilthoven')]:
        if re.search(rx, l, re.I):
            return name
    return 'Elsewhere'

TAGS = [('Strategy', r'strateg'), ('Org development', r'organi[sz]ational development|organisatieontwikkeling|organisatieontwerp|\bod\b'),
        ('Change & transformation', r'change|transformation|transformatie|verander'), ('Workforce planning', r'workforce'),
        ('Talent & learning', r'talent|learning|l&d|development|ontwikkel'), ('Culture & wellbeing', r'culture|engagement|employee experience|wellbeing|well-being|mental'),
        ('Leadership', r'leadership|leiderschap'), ('Psychology', r'psycholog'), ('HR business partner', r'business partner|hrbp|people partner')]

def fit_score(t, desc, a):
    T, D = t.lower(), desc.lower()
    f = 0
    if re.search(r'strateg|organi[sz]ational development|organisatieontwikkeling|people strategy|workforce planning|future workforce', T): f += 3
    if re.search(r'transformation|transformatie|change|verander|organisatieadviseur|organisational|organization', T): f += 2
    if re.search(r'talent|learning|l&d|development|culture|leadership|leiderschap|performance|experience|partner|hrbp|people', T): f += 1
    if re.search(r'psycholog|mental', T): f += 2
    if len(re.findall('strateg', D)) >= 3: f += 1
    if re.search(r'psycholog|organi[sz]ational development', D): f += 1
    if a == 'The Hague area': f += 1
    return f

NLW = set('de het een en van je jij wij voor met zijn naar ons onze jouw werk bij die dat niet ook wat als heb hebt wordt binnen waar vacature'.split())
ENW = set('the and you we with for our to your are is will of in this role team'.split())
SOFT = re.compile(r'plus|advantage|nice to have|nice-to-have|bonus|prefer|asset|beneficial|desirable|helpful|appreciated|ideally|willing(ness)? to learn|learn(ing)? dutch|welcome|is an added', re.I)
HARD = re.compile(r'fluen|native|required|must|proficien|excellent|good command|strong command|business[- ]level|\bc1\b|\bc2\b|\bb2\b|working knowledge|dutch and english|english and dutch|dutch & english|speak|written and (verbal|spoken)|mastery|essential|mandatory|both|level of dutch|command of', re.I)
LANGW = re.compile(r'language|speak|fluen|native|proficien|command|written|spoken|verbal|level', re.I)

def classify(desc):
    words = re.findall(r'[a-zà-ÿ]+', desc.lower())
    a = sum(w in NLW for w in words); b = sum(w in ENW for w in words)
    if a > b * 1.2 and a > 20:
        return 'nl', 'The vacancy is written in Dutch.'
    t = re.sub(r'\s+', ' ', desc)
    if re.search(r'dutch is not required|no dutch|dutch not required|not need(ed)? dutch|dutch is not a must|dutch is not necessary|dutch is not mandatory', t, re.I):
        return 'en', 'The ad says Dutch is not required.'
    wins = [(t[max(0, m.start()-70):m.start()+70], t[max(0, m.start()-90):m.start()+90].strip()) for m in re.finditer(r'\bdutch\b|nederlands', t, re.I)]
    if not wins:
        return 'en', 'Written in English, with no mention of Dutch.'
    rel = [w for w in wins if LANGW.search(w[0])]
    if not rel:
        return 'en', 'Written in English. "Dutch" only appears as Dutch market or law, not as a language requirement.'
    quote = '… ' + ' … '.join(w[1] for w in rel[:2]) + ' …'
    strict = re.search(r'(fluen|proficien|excellent|native|command)(?:(?!english)[^.]){0,60}\bdutch\b|\bdutch\b[^.]{0,20}\b(is )?(required|mandatory|essential|a must)', t, re.I)
    tail = t[strict.end():strict.end() + 30] if strict else ''
    if strict and not SOFT.search(tail) and not re.match(r'\s*(and/or|/|or)\b', tail, re.I):
        return 'nl', 'Asks for Dutch: ' + quote
    if any(SOFT.search(w[0]) for w in rel):
        return 'maybe', 'Dutch is a plus, not a must: ' + quote
    if any(HARD.search(w[0]) for w in rel):
        if re.search(r'dutch (and|/)or|or german|or french', quote, re.I):
            return 'maybe', 'Dutch or another language: ' + quote
        return 'nl', 'Asks for Dutch: ' + quote
    return 'maybe', 'Mentions Dutch without saying it is required: ' + quote

def num(s, k):
    s = s.replace('.', '').replace(',', '') if re.search(r'\d[.,]\d{3}', s) else s.replace(',', '.')
    v = float(s)
    return v * 1000 if k else v

def salary(desc):
    t = re.sub(r'\s+', ' ', desc)
    rx = re.compile(r'(?:€|eur|euro)\s?(\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d+)?)\s?(k)?\s*(?:-|–|tot|to|and|en)\s*(?:€|eur)?\s?(\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d+)?)\s?(k)?(.{0,40})', re.I)
    for m in rx.finditer(t):
        lo, hi = num(m.group(1), m.group(2) or m.group(4)), num(m.group(3), m.group(4))
        if lo > hi or hi < 1000:
            continue
        ctx = (m.group(5) + ' ' + t[max(0, m.start()-40):m.start()]).lower()
        per = 'year' if (hi > 20000 or re.search(r'year|jaar|annual|annum|p\.a', ctx)) else 'month'
        if per == 'month' and hi > 15000:
            continue
        return f'€{lo:,.0f}–{hi:,.0f} per {per}'.replace(',', '.')
    m = re.search(r'(?:tot|up to|max(?:imaal)?)\s?€\s?(\d{1,3}(?:[.,]\d{3})+)', t, re.I)
    if m:
        hi = num(m.group(1), None)
        if 1500 < hi < 15000:
            return f'up to €{hi:,.0f} per month'.replace(',', '.')
    return ''

LIMITED = {'n': 0}   # consecutive rate-limit answers

def get(url):
    """One polite request. After a rate-limit answer, pause once and retry; give up after several in a row."""
    if LIMITED['n'] >= 1:
        return 429, ''
    for attempt in range(2):
        req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept-Language': 'en-US,en;q=0.9'})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                LIMITED['n'] = 0
                return r.status, r.read().decode('utf-8', 'replace')
        except urllib.error.HTTPError as e:
            if e.code in (429, 999):
                LIMITED['n'] += 1
                if not LIMITED.get('waited'):
                    LIMITED['waited'] = True   # wait once, then give up for today
                    time.sleep(300)
                    LIMITED['n'] = 0
                    continue
                return 429, ''
            return e.code, ''
        except Exception:
            time.sleep(10)
    return 429, ''

def text(h):
    h = re.sub(r'<br\s*/?>|</(p|li|div|h\d)>', '\n', h, flags=re.I)
    return html.unescape(re.sub(r'<[^>]+>', ' ', h))

def search(cursor):
    found = {}
    combos = [(q, loc) for q in QUERIES for loc in LOCATIONS]
    done = 0
    for k in range(SEARCHES_PER_RUN):
        q, loc = combos[(cursor + k) % len(combos)]
        if True:
            url = f"{BASE}/seeMoreJobPostings/search?keywords={urllib.parse.quote(q)}&location={urllib.parse.quote(loc)}&distance=15&f_TPR=r604800&start=0"
            st, body = get(url); time.sleep(PAUSE)
            if st != 429:
                done += 1
            if st != 200:
                print('search', st, q, loc)
                if LIMITED['n']:
                    print('rate limited, stopping search early'); return found, done
                continue
            for li in re.split(r'<li>', body)[1:]:
                m = re.search(r'urn:li:jobPosting:(\d+)', li)
                if not m:
                    continue
                g = lambda rx: html.unescape(re.sub(r'<[^>]+>', '', (re.search(rx, li, re.S) or [None, ''])[1])).strip()
                found[m.group(1)] = dict(id=m.group(1), t=g(r'base-search-card__title[^>]*>(.*?)</h3>'),
                                         c=g(r'base-search-card__subtitle[^>]*>(.*?)</h4>'),
                                         l=g(r'job-search-card__location[^>]*>(.*?)</span>'),
                                         d=(re.search(r'datetime="([\d-]+)"', li) or [None, ''])[1])
    return found, done

def detail(job):
    st, body = get(f"{BASE}/jobPosting/{job['id']}")
    time.sleep(PAUSE)
    if st in (404, 410):
        return 'gone'
    if st != 200:
        return 'error'
    if re.search(r'No longer accepting applications|closed-job', body, re.I):
        return 'gone'
    m = re.search(r'show-more-less-html__markup[^>]*>(.*?)</div>', body, re.S)
    desc = text(m.group(1)) if m else ''
    crit = dict(re.findall(r'description__job-criteria-subheader[^>]*>\s*(.*?)\s*</h3>\s*<span[^>]*>\s*(.*?)\s*</span>', body, re.S))
    comp = re.search(r'compensation__salary[^>]*>(.*?)<', body, re.S)
    return desc, crit, (html.unescape(comp.group(1)).strip() if comp else '')

def main():
    import analysis_rules
    today = dt.date.today().isoformat()
    data = json.loads(JOBS.read_text()) if JOBS.exists() else {'meta': {}, 'jobs': []}
    an = json.loads(ANALYSIS.read_text()) if ANALYSIS.exists() else {}
    jobs = {j['id']: j for j in data['jobs']}
    # drop internships and too-old vacancies
    cutoff = (dt.date.today() - dt.timedelta(days=MAX_AGE_DAYS)).isoformat()
    for id_ in [i for i, j in jobs.items() if INTERN.search(j['t']) or (j.get('d') and j['d'] < cutoff)]:
        jobs.pop(id_); an.pop(id_, None)
    added = 0
    cursor = data['meta'].get('cursor', 0)
    found, done = search(cursor)
    cursor = (cursor + done) % (len(QUERIES) * len(LOCATIONS))
    for id_, j in found.items():
        if id_ in jobs or not j['t'] or not INC.search(j['t']) or EXC.search(j['t']) or INTERN.search(j['t']):
            continue
        a = area(j['l'])
        if a == 'Elsewhere':
            continue
        nl = bool(NL_TITLE.search(j['t']))
        jobs[id_] = dict(id=id_, t=j['t'], c=j['c'], l=j['l'].split(',')[0], d=j['d'], area=a,
                         lang='nl' if nl else 'unk', why='The job title is in Dutch, so the work is in Dutch.' if nl else 'The full ad has not been checked for Dutch yet.',
                         sen='', fit=fit_score(j['t'], '', a), tags=[n for n, rx in TAGS if re.search(rx, j['t'].lower())][:4],
                         u=f'https://www.linkedin.com/jobs/view/{id_}/', added=today)
        added += 1
    # read ads: unchecked first, then the ones checked longest ago (to catch closed vacancies)
    queue = sorted(jobs.values(), key=lambda j: (j.get('chk') is not None, j['lang'] != 'unk', j.get('chk') or ''))
    read = removed = 0
    LIMITED['n'] = 0
    time.sleep(30)
    for j in queue[:MAX_DETAILS]:
        r = detail(j)
        if r == 'error':
            break
        if r == 'gone':
            jobs.pop(j['id']); an.pop(j['id'], None); removed += 1; continue
        desc, crit, comp = r
        j['chk'] = today; read += 1
        if desc:
            if not NL_TITLE.search(j['t']):
                j['lang'], j['why'] = classify(desc)
            j['sal'] = comp or salary(desc)
            j['fit'] = fit_score(j['t'], desc, j['area'])
            j['tags'] = [n for n, rx in TAGS if re.search(rx, (j['t'] + ' ' + desc).lower())][:4]
        sen = crit.get('Seniority level', '')
        j['sen'] = '' if sen == 'Not Applicable' else sen
        if INTERN.search(sen):
            jobs.pop(j['id']); an.pop(j['id'], None); continue
    for j in jobs.values():
        if j['id'] not in an or an[j['id']].get('auto'):
            an[j['id']] = analysis_rules.analyse(j)
    data['jobs'] = sorted(jobs.values(), key=lambda j: j.get('d') or '', reverse=True)
    data['meta'] = dict(updated=today, cursor=cursor, note='Updated several times a day from LinkedIn job search: vacancies posted within about 25 km (15 miles) of The Hague, Rotterdam, Amsterdam and Utrecht. Closed vacancies and ones older than 60 days drop off. The Dutch requirement and salary are read from each ad automatically, so always double-check the ad itself.')
    JOBS.write_text(json.dumps(data, ensure_ascii=False))
    ANALYSIS.write_text(json.dumps(an, ensure_ascii=False))
    print(f'added {added}, read {read}, removed {removed}, total {len(jobs)}')

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).parent))
    main()
