"""Public URL text/table/link reader, TLS verified and connected to a validated IP."""
import http.client,ipaddress,json,socket,ssl
from urllib.parse import urlsplit,urljoin
from bs4 import BeautifulSoup

def target(url):
    p=urlsplit(url)
    if p.scheme not in ('https','http') or not p.hostname or p.username or p.password or len(url)>4096:raise ValueError('Use a public http(s) URL without credentials')
    if p.port not in (None,80,443):raise ValueError('Only standard web ports are supported')
    addresses=socket.getaddrinfo(p.hostname,p.port or (443 if p.scheme=='https' else 80),type=socket.SOCK_STREAM)
    ips=list(dict.fromkeys(a[4][0] for a in addresses))
    if not ips or any(not ipaddress.ip_address(ip).is_global for ip in ips):raise ValueError('Local/private/network-management URLs are not read')
    return p,ips[0]

def parse_html(html,url):
    soup=BeautifulSoup(html,'html.parser')
    title=soup.title.get_text(' ',strip=True) if soup.title else url
    offers=[]
    def scan(value):
        if isinstance(value,list):
            for item in value:scan(item)
        elif isinstance(value,dict):
            if value.get('@type') in ('Offer','AggregateOffer') and ('price' in value or 'lowPrice' in value):
                offers.append({'price':str(value.get('price',value.get('lowPrice')))[:80],'currency':str(value.get('priceCurrency',''))[:10],'name':str(value.get('name',''))[:200]})
            for item in value.values():
                if isinstance(item,(dict,list)):scan(item)
    for script in soup.find_all('script',type='application/ld+json')[:30]:
        try:scan(json.loads(script.get_text()))
        except (ValueError,RecursionError):pass
    for tag in soup(['script','style','noscript','template']):tag.decompose()
    paragraphs=[p.get_text(' ',strip=True) for p in soup.select('h1,h2,h3,p,li')][:400]
    links=[];seen=set()
    for a in soup.find_all('a',href=True):
        dest=urljoin(url,a['href'])
        if urlsplit(dest).scheme in ('http','https') and dest not in seen:
            seen.add(dest);links.append({'text':a.get_text(' ',strip=True)[:250],'url':dest})
        if len(links)>=300:break
    tables=[]
    for table in soup.find_all('table')[:20]:
        rows=[[cell.get_text(' ',strip=True)[:1500] for cell in row.find_all(['td','th'])[:30]] for row in table.find_all('tr')[:250]]
        tables.append(rows)
    return {'url':url,'title':title[:300],'paragraphs':paragraphs,'tables':tables,'links':links,'offers':offers[:30],'text':'\n'.join(paragraphs)[:80000]}

def read_url(url,allow_xml=False):
    for _ in range(5):
        p,ip=target(url);port=p.port or (443 if p.scheme=='https' else 80)
        connection=http.client.HTTPConnection(p.hostname,port,timeout=15)
        try:
            sock=socket.create_connection((ip,port),timeout=15)
            if p.scheme=='https':
                import certifi
                context=ssl.create_default_context();context.load_verify_locations(certifi.where())
                sock=context.wrap_socket(sock,server_hostname=p.hostname)
            connection.sock=sock
            path=p.path or '/'
            if p.query:path+='?'+p.query
            connection.request('GET',path,headers={'Host':p.netloc,'User-Agent':'MaxELReader/1.0','Accept':'text/html,text/plain','Accept-Encoding':'identity'})
            response=connection.getresponse()
            if response.status in (301,302,303,307,308):
                location=response.getheader('Location')
                if not location:raise ValueError('Redirect without destination')
                url=urljoin(url,location);continue
            if response.status!=200:raise ValueError('Page returned HTTP '+str(response.status))
            mime=response.getheader('Content-Type','').lower()
            if not any(t in mime for t in ('text/html','text/plain','application/xhtml')) and not (allow_xml and any(t in mime for t in ('text/xml','application/xml','application/rss'))):raise ValueError('Only HTML/text pages supported')
            if response.getheader('Content-Encoding','identity') not in ('identity',''):raise ValueError('Unexpected compressed response')
            raw=response.read(2*1024*1024+1)
            if len(raw)>2*1024*1024:raise ValueError('Page larger than 2MB')
            charset=response.headers.get_content_charset() or 'utf-8'
            if allow_xml:
                import xml.etree.ElementTree as ET
                root=ET.fromstring(raw)
                return [{'title':(x.findtext('title') or '')[:300],'url':x.findtext('link') or '',
                         'snippet':(x.findtext('description') or '')[:1500]} for x in root.findall('.//item')[:8]]
            return parse_html(raw.decode(charset,errors='replace'),url)
        finally:connection.close()
    raise ValueError('Too many redirects')

def search_public(query):
    from urllib.parse import quote_plus
    if not 1<=len(query)<=300:raise ValueError('Search query: 1–300 characters')
    return read_url('https://www.bing.com/search?format=rss&q='+quote_plus(query),allow_xml=True)
