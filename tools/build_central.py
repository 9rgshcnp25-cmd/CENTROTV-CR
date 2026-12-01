"""Build a shared live catalog; never publish an empty or failed refresh."""
import argparse, concurrent.futures, hashlib, json, re, unicodedata, urllib.request
from pathlib import Path
from datetime import datetime, timezone
ROOT=Path(__file__).resolve().parents[1]
COUNTRIES=dict(zip('cr gt sv hn ni pa bz mx es co ar cl pe ec uy py ve do us fr de bo pr'.split(),'Costa Rica|Guatemala|El Salvador|Honduras|Nicaragua|Panamá|Belice|México|España|Colombia|Argentina|Chile|Perú|Ecuador|Uruguay|Paraguay|Venezuela|República Dominicana|Estados Unidos|Francia|Alemania|Bolivia|Puerto Rico'.split('|')))
SOURCES=[(f'iptv-{c}',f'https://iptv-org.github.io/iptv/countries/{c}.m3u','TV',COUNTRIES[c]) for c in 'cr gt sv hn ni pa bz mx co ar cl pe ec uy py ve do bo pr es'.split()]+[('iptv-es','https://iptv-org.github.io/iptv/languages/spa.m3u','TV','Internacional'),('teleonline','https://teleonline.github.io/listas/tv.m3u8','TV','Internacional'),('atlas','https://broadcastatlas.com/official.m3u','TV','Internacional'),('tdt-tv','https://www.tdtchannels.com/lists/tv.json','TV','Internacional'),('tdt-radio','https://www.tdtchannels.com/lists/radio.json','Radio','Internacional')]+[(f'radio-{c}',f'https://de1.api.radio-browser.info/json/stations/bycountrycodeexact/{c.upper()}?hidebroken=true&limit=500&order=votes&reverse=true','Radio',COUNTRIES[c]) for c in 'cr gt sv hn ni pa bz mx co es'.split()]
SOURCES += [('m3ucl-ar', 'https://m3u.cl/lista/AR.m3u', 'TV', 'Argentina'), ('m3ucl-cl', 'https://m3u.cl/lista/CL.m3u', 'TV', 'Chile'), ('free-tv', 'https://raw.githubusercontent.com/Free-TV/IPTV/master/playlist.m3u8', 'TV', 'Internacional'), ('nexus', 'https://dearbulut.github.io/iptv/playlists/best.m3u', 'TV', 'Internacional')]
# Separate keys for country Spain and Spanish language.
SOURCES=[('iptv-language-spa' if '/languages/' in s[1] else s[0],*s[1:]) for s in SOURCES]
def norm(s):return ''.join(c for c in unicodedata.normalize('NFD',s.lower()) if not unicodedata.combining(c))
def valid(url):return bool(re.match(r'https?://[^/]+',url)) and not re.search(r'://(?:[^/]*\.)?(?:youtube(?:-nocookie)?\.com|youtu\.be)(?:/|$)',url,re.I)
def row(name,url,kind,country,logo='',epg='',category=''):
    name=str(name or '').strip();url=str(url or '').strip(); epg=str(epg or '')
    if not name or not valid(url) or re.search(r'\b(hbo|cinemax|sky sports|fox premium|star premium|movistar plus|disney channel|adult swim)\b|geo[ -]?(blocked|bloqueado)',name,re.I):return None
    if '.' in epg:country=COUNTRIES.get(epg.split('@')[0].split('.')[-1].lower(),country)
    if re.search(r'trivision|teletica|repretel|quince ucr|sinart|extrema tv|rmrc',norm(name)):country='Costa Rica'
    if country=='Spain':country='España'
    if kind=='TV' and (re.search(r'\b(radio|radios|audio)\b',str(category),re.I) or re.search(r'\.(mp3|aac|ogg|opus|flac|m4a)(\?|$)',url,re.I)):kind='Radio'
    return dict(name=name,url=url,type=kind,country=country,logo=str(logo or ''),epg=epg,category=str(category or ''))
def parse(text,kind,country):
    out=[]
    def add(*args):
        r=row(*args)
        if r:out.append(r)
    if text.lstrip().startswith('['):
        for r in json.loads(text):add(r.get('name'),r.get('url_resolved') or r.get('url'),'Radio',country,r.get('favicon'),' ',r.get('tags'))
    elif text.lstrip().startswith('{'):
        for co in json.loads(text).get('countries',[]):
            for group in co.get('ambits',[]):
                for c in group.get('channels',[]):
                    if set(c.get('extra_info') or [])&{'GEO','NOEM','EXTA'}:continue
                    for o in c.get('options',[]):
                        if o.get('geo2') is None and '[' not in str(o.get('url','')) and o.get('format') in ['m3u8','mp3','aac','ogg','opus','flac','mp4','m3u','stream']:add(c.get('name'),o.get('url'),kind,co.get('name',country),c.get('logo'),c.get('epg_id'),group.get('name'))
    else:
        info=None
        for line in text.splitlines():
            line=line.strip()
            if line.startswith('#EXTINF:'):
                a=dict(re.findall(r'([\w-]+)="([^"]*)"',line));m=re.search(r',(?=[^"]*$)',line);info=(line[m.end():] if m else '',a)
            elif line and not line.startswith('#') and info:
                n,a=info;add(n,line,'Radio' if a.get('radio')=='true' else kind,country,a.get('tvg-logo'),a.get('tvg-id'),a.get('group-title'));info=None
    return out

def identity(r):
    n=norm(r['name']);n=re.sub(r'\s*\[(?:not 24/7|test)\]|\s*\(test\)|\s*\((?:\d{3,4}p|[248]k|f?hd|sd)\)|\s+\b(?:fhd|uhd|hd|sd|\d{3,4}p|[248]k)\b(?=\s*(?:\[|$))','',n).strip()
    if r['type']=='TV' and r['country']=='Costa Rica':
        if re.fullmatch(r'teletica(?: (?:canal )?7)?(?: costa rica| \(costa rica\))?',n):n='teletica 7'
        m=re.fullmatch(r'(?:repretel(?: canal)? |canal )(2|4|6|11)(?: \(costa rica\))?',n)
        if m:n='repretel '+m[1]
        for number,brand in [(7,'teletica'),(13,'sinart'),(14,'tvn')]:
            if re.fullmatch(fr'(?:{brand}(?: canal)? |canal ){number}(?: \(costa rica\))?',n):n=f'{brand} {number}'
    return 'RMRC' if n=='rmrc radio' else '|'.join([r['type'],r['country'],n])
def build(rows,previous=()):
    old={r['url']:r['id'] for r in previous};byurl={}
    for r in rows:
        if r is None:continue
        u=r['url'];prior=byurl.get(u)
        if prior is None or (prior['country']=='Internacional' and r['country']!='Internacional'):byurl[u]=r
    groups={}
    for r in byurl.values():groups.setdefault(identity(r),[]).append(r)
    result=[];used=set()
    for k,items in sorted(groups.items()):
        ids=sorted({old[x['url']] for x in items if x['url'] in old}-used);sid='RMRC' if k=='RMRC' else (ids[0] if ids else hashlib.sha256(k.encode()).hexdigest()[:24]);used.add(sid)
        canonical=items[0];name=canonical['name'];name=re.sub(r'\s*\[(?:not 24/7|test)\]|\s*\(test\)|\s*\((?:\d{3,4}p|[248]k|f?hd|sd)\)','',name,flags=re.I).strip()
        if canonical['country']=='Costa Rica' and re.fullmatch(r'(?:repretel|teletica|sinart|tvn) \d+',k.split('|')[-1]):name=k.split('|')[-1].title().replace('Sinart','SINART').replace('Tvn','TVN')
        for r in sorted(items,key=lambda r:r['url']):result.append(dict(r,id=sid,name=name,country=canonical['country'],type=canonical['type'],logo=next((x['logo'] for x in items if x['logo']),''),category=canonical['category'],epg=canonical['epg']))
    return result
SEED=[row('AMOR ETERNO JEREMÍAS 31:3','https://https.nvradios.com/radio/9300/radio.mp3','Radio','Argentina','https://i.postimg.cc/CwBpQfw9/Captura-de-pantalla-2026-11-30-174954.png','','Radio Cristiana'),row('RMRC Radio','https://stream-176.zeno.fm/kkm1fxheplqvv','Radio','Costa Rica'),row('Quince UCR','https://wowza.ucr.ac.cr/quinceucr/_definst_/quinceucr.stream/playlist.m3u8','TV','Costa Rica','','QuinceUCR.cr'),row('France 24 Español · TV','https://live.france24.com/hls/live/2037220/F24_ES_HI_HLS/master_5000.m3u8','TV','Francia'),row('DW Español · TV','https://dwamdstream104.akamaized.net/hls/live/2015530/dwstream104/stream04/streamPlaylist.m3u8','TV','Alemania'),row('RTVE 24 Horas','https://ztnr.rtve.es/ztnr/1694255.m3u8','TV','España'),row('Señal Colombia','https://streaming.rtvc.gov.co/TV_Senal_Colombia_live/smil:live.smil/playlist.m3u8','TV','Colombia')]
def fetch(s):
    key,url,kind,country=s
    try:
        with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'CENTROTV-CR catalog/1.0'}),timeout=20) as r: raw=r.read(15000001)
        if len(raw)>15000000:raise ValueError('demasiado grande')
        rows=parse(raw.decode('utf-8-sig'),kind,country)
        if not rows:raise ValueError('sin registros')
        return key,rows,None
    except Exception as e:return key,None,str(e)
def merge_catalog(previous, reviewed, stored):
    # A successful provider refresh is not evidence that omitted stations are permanently gone.
    # Keep previous URLs as alternatives, with current metadata preferred on matching URLs.
    return build([*SEED,*reviewed,*[r for key in sorted(stored) for r in stored[key]],*previous],previous)

def main():
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=ROOT);a=p.parse_args();out=a.root/'webapp'/'live_catalog.json';cache=a.root/'tools'/'central_sources.json';previous=json.loads(out.read_text())['items'] if out.exists() else [];stored=json.loads(cache.read_text()) if cache.exists() else {};errors={};success=0
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        for k,rows,error in ex.map(fetch,SOURCES):
            if error:errors[k]=error
            else:stored[k]=rows;success+=1
    if not success:raise SystemExit('Ninguna fuente respondió: se conserva catálogo anterior.')
    approved=a.root/'tools'/'approved_public_channels.json'
    reviewed=[]
    if approved.exists():
        for r in json.loads(approved.read_text(encoding='utf-8-sig')):
            if r.get('type') in ('TV','Radio'):
                x=row(r.get('name'),r.get('url'),r['type'],r.get('country','Internacional'),r.get('logo'),r.get('epg'),r.get('category'))
                if x:reviewed.append(x)
    items=merge_catalog(previous, reviewed, stored)
    if len(items)<100 or previous and len(items)<len(previous)*.8:raise SystemExit('Catálogo incompleto: no se publica.')
    doc=dict(schema=1,revision=hashlib.sha256(json.dumps(items,ensure_ascii=False,sort_keys=True).encode()).hexdigest(),generated=datetime.now(timezone.utc).isoformat(),failedSources=sorted(errors),items=items)
    for path,data in [(cache,stored),(out,doc)]:
        tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(data,ensure_ascii=False,separators=(',',':')),encoding='utf-8');tmp.replace(path)
    print(f'{len(items)} señales, {len(set(x["id"] for x in items))} estaciones, {success} fuentes actualizadas, {len(errors)} fallidas')
if __name__=='__main__':main()
