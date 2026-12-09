#!/usr/bin/env python3
"""Keyless Recipe JSON-LD and video material extraction, with guarded egress."""
import argparse
import html
from html.parser import HTMLParser
import http.client
import ipaddress
import json
import os
from pathlib import Path
import queue
import re
import select
import signal
import shutil
import socket
import socketserver
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import unquote, urljoin, urlsplit
from http.server import BaseHTTPRequestHandler, HTTPServer

MOBILE_USER_AGENT='Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1'
USER_AGENT=MOBILE_USER_AGENT
MAX_HTML=2*1024*1024


def validate_url(url):
    """Validate all DNS results, then return a pinned address; never trust redirects."""
    if not isinstance(url,str) or len(url)>8192 or any(ord(c)<33 for c in url):
        raise ValueError('invalid URL')
    parsed=urlsplit(url)
    if parsed.scheme not in {'http','https'} or not parsed.hostname or parsed.username is not None or parsed.password is not None:
        raise ValueError('only public HTTP(S) URLs without credentials are allowed')
    if parsed.port not in (None,80,443):raise ValueError('only HTTP(S) ports are allowed')
    host=parsed.hostname
    if '%' in host:raise ValueError('scoped addresses are forbidden')
    addresses=socket.getaddrinfo(host,parsed.port or (443 if parsed.scheme=='https' else 80),type=socket.SOCK_STREAM)
    if not addresses:raise ValueError('hostname has no public address')
    for address in addresses:
        ip=ipaddress.ip_address(address[4][0])
        mapped=getattr(ip,'ipv4_mapped',None)
        if (not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback
                or ip.is_link_local or ip.is_unspecified
                or (mapped is not None and (not mapped.is_global or mapped.is_multicast or mapped.is_reserved))):
            raise ValueError('private or special network address is forbidden')
    return parsed,addresses[0]


def pinned_socket(address, timeout=2.2):
    family,kind,protocol,_,sockaddr=address
    sock=socket.socket(family,kind,protocol)
    sock.settimeout(timeout)
    try:sock.connect(sockaddr)
    except BaseException:
        sock.close()
        raise
    return sock


class PublicAccessBlocked(ValueError):
    pass


def fetch(url, limit=MAX_HTML, timeout=2.4):
    """Fetch with DNS pinning, no environment proxies, bounded body and redirects."""
    deadline=time.monotonic()+timeout
    for _ in range(5):
        remaining=deadline-time.monotonic()
        if remaining<=0:raise TimeoutError('fetch deadline')
        parsed,address=validate_url(url)
        conn=http.client.HTTPConnection(parsed.hostname,parsed.port or (443 if parsed.scheme=='https' else 80),timeout=remaining)
        try:
            sock=pinned_socket(address,remaining)
            if parsed.scheme=='https':sock=ssl.create_default_context().wrap_socket(sock,server_hostname=parsed.hostname)
            conn.sock=sock
            path=parsed.path or '/'
            if parsed.query:path+='?'+parsed.query
            conn.request('GET',path,headers={'User-Agent':USER_AGENT,'Accept':'text/html,application/json,*/*','Accept-Encoding':'identity','Host':parsed.netloc})
            response=conn.getresponse()
            if response.status in (301,302,303,307,308):
                location=response.getheader('Location')
                if not location:raise ValueError('redirect missing location')
                url=urljoin(url,location)
                continue
            if response.status in (401,403,429):raise PublicAccessBlocked('login_or_antibot')
            if response.status>=400:raise ValueError('HTTP '+str(response.status))
            body=response.read(limit+1)
            if len(body)>limit:raise ValueError('response too large')
            return body,response.getheader('Content-Type',''),url
        finally:conn.close()
    raise ValueError('too many redirects')


def bounded_call(function,seconds):
    """Daemon worker also bounds DNS lookup and slow-drip bodies for login fallback."""
    result=queue.Queue(maxsize=1)
    def run():
        try:result.put((True,function()))
        except Exception as exc:result.put((False,exc))
    worker=threading.Thread(target=run,daemon=True)
    worker.start()
    try:ok,value=result.get(timeout=seconds)
    except queue.Empty:raise TimeoutError('public page deadline')
    if not ok:raise value
    return value


class LDParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.active=False; self.parts=[]; self.blocks=[]
    def handle_starttag(self,tag,attrs):
        if tag.lower()=='script' and dict(attrs).get('type','').lower().split(';')[0].strip()=='application/ld+json':
            self.active=True;self.parts=[]
    def handle_data(self,data):
        if self.active:self.parts.append(data)
    def handle_endtag(self,tag):
        if tag.lower()=='script' and self.active:
            self.blocks.append(''.join(self.parts));self.active=False


def instruction_text(value):
    if isinstance(value,str):return [html.unescape(re.sub('<[^>]+>','',value)).strip()]
    if isinstance(value,list):return [line for entry in value for line in instruction_text(entry)]
    if isinstance(value,dict):
        if 'itemListElement' in value:return instruction_text(value['itemListElement'])
        return instruction_text(value.get('text',value.get('name','')))
    return []


def extract_recipe(document):
    parser=LDParser();parser.feed(document)
    def find(value):
        if isinstance(value,list):
            for part in value:
                result=find(part)
                if result:return result
        if isinstance(value,dict):
            types=value.get('@type',[])
            if isinstance(types,str):types=[types]
            if any(t.rsplit('/',1)[-1]=='Recipe' for t in types if isinstance(t,str)):
                return {'name':value.get('name',''),'description':value.get('description',''),
                        'ingredients':value.get('recipeIngredient',[]),
                        'instructions':[s for s in instruction_text(value.get('recipeInstructions',[])) if s],
                        'total_time':value.get('totalTime'),'yield':value.get('recipeYield'),
                        'image':value.get('image'),'nutrition':value.get('nutrition')}
            for nested in value.values():
                if isinstance(nested,(list,dict)):
                    result=find(nested)
                    if result:return result
        return None
    for block in parser.blocks:
        try:
            result=find(json.loads(block))
            if result:return result
        except (ValueError,TypeError,RecursionError):continue
    return None


class PublicProxy(BaseHTTPRequestHandler):
    """Restrict yt-dlp's egress, including every redirect and manifest segment.

    DNS is pinned before connect. CONNECT only opens a public :443 endpoint.
    This proxy is private to this invocation and never exposed by Liveware.
    """
    timeout=15
    def log_message(self,*args):pass
    def do_CONNECT(self):
        remote=None
        try:
            parsed,address=validate_url('https://'+self.path)
            if (parsed.port or 443)!=443:raise ValueError('CONNECT requires TLS port')
            remote=pinned_socket(address,3)
            self.send_response(200,'Connection Established');self.end_headers()
            self.connection.setblocking(False);remote.setblocking(False)
            until=time.monotonic()+180
            while time.monotonic()<until:
                readable,_,_=select.select([self.connection,remote],[],[],10)
                if not readable:break
                for source in readable:
                    data=source.recv(65536)
                    if not data:return
                    dest=remote if source is self.connection else self.connection
                    dest.setblocking(True);dest.settimeout(10);dest.sendall(data);dest.setblocking(False)
        except Exception:
            if remote is None:
                try:self.send_error(403,'Public network URLs only')
                except OSError:pass
        finally:
            if remote is not None:remote.close()
            self.close_connection=True
    def do_GET(self):
        conn=None
        try:
            parsed,address=validate_url(self.path)
            if parsed.scheme!='http':raise ValueError('HTTPS requires CONNECT')
            conn=http.client.HTTPConnection(parsed.hostname,parsed.port or 80,timeout=10)
            conn.sock=pinned_socket(address,3)
            path=parsed.path or '/'
            if parsed.query:path+='?'+parsed.query
            headers={k:v for k,v in self.headers.items() if k.lower() not in {'proxy-connection','proxy-authorization','connection','host'}}
            headers['Host']=parsed.netloc;headers['Connection']='close'
            conn.request('GET',path,headers=headers)
            response=conn.getresponse()
            self.send_response(response.status)
            for key,value in response.getheaders():
                if key.lower() not in {'connection','transfer-encoding','keep-alive'}:self.send_header(key,value)
            self.send_header('Connection','close');self.end_headers()
            total=0
            while True:
                block=response.read(65536)
                if not block:break
                total+=len(block)
                if total>100*1024*1024:raise ValueError('media exceeds download limit')
                self.wfile.write(block)
        except Exception:
            if conn is None:
                try:self.send_error(403,'Public network URLs only')
                except OSError:pass
        finally:
            if conn is not None:conn.close()
            self.close_connection=True


class ProxyServer(socketserver.ThreadingMixIn,HTTPServer):
    daemon_threads=True


def run_process(args,timeout):
    """No shell, bounded subprocess lifetime, diagnostics never fabricate success."""
    result=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=timeout)
    if result.returncode:raise RuntimeError('local media tool failed')
    return result.stdout


def douyin_media(document):
    """Resolve public Douyin share-page state, without cookies, keys or services."""
    candidates,_=embedded_states(document)
    def walk(value):
        if isinstance(value,dict):
            for key in ('play_addr','playAddr','playApi'):
                addr=value.get(key)
                if isinstance(addr,str) and addr.startswith('https://'):return addr
                if isinstance(addr,dict):
                    urls=addr.get('url_list',addr.get('urlList',[]))
                    if urls and isinstance(urls[0],str):return urls[0]
            for v in value.values():
                result=walk(v)
                if result:return result
        if isinstance(value,list):
            for v in value:
                result=walk(v)
                if result:return result
        return None
    for candidate in candidates:
        result=walk(candidate)
        if result:return result
    return None


def extract_share_url(text):
    """First link only; never turn a later link into an SSRF validation fallback."""
    if not isinstance(text,str) or len(text)>32768:raise ValueError('invalid share text')
    match=re.search(r'https?://[^\s<>"\'\u3000-\u303f\uff00-\uffef]+',text)
    if not match:raise ValueError('HTTP(S) URL required')
    return match.group(0).rstrip('.,;!?)]}')


def platform_host(host,domains):
    return any(host==domain or host.endswith('.'+domain) for domain in domains)


def login_or_antibot(document,url=''):
    # Inspect visible text and explicit challenge markers, not ordinary login links.
    visible=re.sub(r'<script\b[^>]*>.*?</script>|<style\b[^>]*>.*?</style>','',document,flags=re.S|re.I)
    visible=html.unescape(re.sub('<[^>]+>',' ',visible))
    return bool(re.search(r'captcha|verify you are human|access denied|login wall|登录后(?:查看|观看)|请先登录|登录后继续|登录即可查看|扫码登录|安全验证|滑块验证|拖动滑块|完成验证|人机验证',visible,re.I)
                or re.search(r'(?:id|class)=["\'][^"\']*(?:captcha|verify-slider|login-modal)',document,re.I)
                or re.search(r'/(?:captcha|login|passport)(?:[/?#]|$)',url,re.I))


class ShareParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.scripts=[];self.meta={};self.active=False;self.parts=[]
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if tag=='script':self.active=True;self.parts=[]
        if tag=='meta':self.meta[attrs.get('property',attrs.get('name',''))]=attrs.get('content','')
    def handle_data(self,data):
        if self.active:self.parts.append(data)
    def handle_endtag(self,tag):
        if tag=='script' and self.active:self.scripts.append(''.join(self.parts));self.active=False


def embedded_states(document):
    parser=ShareParser();parser.feed(document)
    decoder=json.JSONDecoder();states=[]
    for script in parser.scripts:
        text=script.strip()
        if re.match(r'%7[bB]|%5[bB]',text):text=unquote(text)
        assignment=re.search(r'window\.(?:__INITIAL_STATE__|_ROUTER_DATA)\s*=\s*',text)
        if assignment:text=text[assignment.end():]
        # XHS state is JSON except for bare undefined property values.
        text=re.sub(r'("(?:\\.|[^"\\])*")|\bundefined\b',lambda m:m.group(1) if m.group(1) is not None else 'null',text)
        try:states.append(decoder.raw_decode(text)[0])
        except (ValueError,RecursionError):continue
    return states,parser.meta


def objects(value):
    if isinstance(value,dict):
        yield value
        for nested in value.values():yield from objects(nested)
    elif isinstance(value,list):
        for nested in value:yield from objects(nested)


def xhs_material(document):
    """Pure public-page parser: prefer note state, then OpenGraph metadata."""
    states,meta=embedded_states(document)
    notes=[obj for state in states for obj in objects(state) if 'imageList' in obj or ('desc' in obj and 'title' in obj)]
    note=next((n for n in notes if 'imageList' in n),notes[0] if notes else {})
    title=note.get('title') or meta.get('og:title','')
    description=note.get('desc') or meta.get('og:description') or meta.get('description','')
    images=[];subtitles=[];videos=[]
    for item in note.get('imageList',[]):
        if not isinstance(item,dict):continue
        infos=item.get('infoList',[])
        url=next((i.get('url') for i in infos if isinstance(i,dict) and i.get('imageScene')=='WB_DFT'),None)
        url=url or item.get('urlDefault') or item.get('url') or item.get('urlPre')
        if isinstance(url,str) and url not in images:images.append(url)
    if not images and meta.get('og:image'):images=[meta['og:image']]
    def walk(value,key=''):
        if isinstance(value,dict):
            for k,v in value.items():walk(v,k)
        elif isinstance(value,list):
            for v in value:walk(v,key)
        elif isinstance(value,str) and value.startswith(('https://','http://')):
            if re.search(r'\.(srt|vtt)(?:[?#]|$)',value,re.I):
                if value not in subtitles:subtitles.append(value)
            elif key in ('masterUrl','playUrl','play_url','originVideoKey') or re.search(r'\.mp4(?:[?#]|$)',value,re.I):
                if value not in videos:videos.append(value)
    walk(note if note else states)
    if meta.get('og:video'):videos.append(meta['og:video'])
    return {'title':title,'description':description,'images':images[:9],'subtitles':subtitles[:9],
            'video':videos[0] if videos else None,'is_video':note.get('type')=='video' or bool(videos or subtitles)}


def import_folder():
    base=Path(os.environ.get('KITCHEN_AGENT_HOME') or Path.home()/'.kitchen-agent')/'imports'
    base.mkdir(parents=True,exist_ok=True,mode=0o700);base.chmod(0o700)
    folder=Path(tempfile.mkdtemp(prefix='recipe-',dir=str(base)));folder.chmod(0o700)
    return folder


def image_suffix(body):
    if body.startswith(b'\xff\xd8\xff') and body.endswith(b'\xff\xd9'):return '.jpg'
    if len(body)>=24 and body.startswith(b'\x89PNG\r\n\x1a\n') and body[12:16]==b'IHDR':return '.png'
    if len(body)>=16 and body[:4]==b'RIFF' and body[8:12]==b'WEBP' and body[12:16] in (b'VP8 ',b'VP8L',b'VP8X'):return '.webp'
    raise ValueError('unsupported image magic')


def xhs_extract(document,final_url):
    material=xhs_material(document)
    common={'status':'ok','source_url':final_url,'title':material['title'],'description':material['description'],'needs_agent_extraction':True}
    if material['is_video']:
        captions=[]
        for url in material['subtitles']:
            try:
                body,_,_=bounded_call(lambda:fetch(url,limit=MAX_HTML,timeout=6),6.2)
                text=body.decode('utf-8-sig')
            except PublicAccessBlocked:raise
            except Exception:continue
            if login_or_antibot(text):return blocked('login_or_antibot')
            if not re.search(r'\d{2}:\d{2}(?::\d{2})?[.,]\d{3}\s*-->',text):continue
            captions.append({'text':text})
        if captions:return {**common,'tier':'xhs_subtitles','subtitles':captions}
        if material['video']:
            result=video_material(final_url,document,final_url,time.monotonic()+8,media_url=material['video'])
            if result.get('status')=='ok':result.update(title=material['title'],description=material['description'])
            return result
        return blocked('no_public_recipe_data')
    if not material['images']:return blocked('no_public_recipe_data')
    folder=import_folder()
    try:
        images=[]
        for url in material['images']:
            body,_,_=bounded_call(lambda:fetch(url,limit=10*1024*1024,timeout=6),6.2)
            if not body.startswith((b'\xff\xd8',b'\x89PNG',b'RIFF')) and login_or_antibot(body.decode('utf-8',errors='replace')):raise PublicAccessBlocked('login_or_antibot')
            suffix=image_suffix(body)
            dest=folder/('image-%02d%s' % (len(images)+1,suffix))
            dest.write_bytes(body);dest.chmod(0o600);images.append(str(dest))
        return {**common,'tier':'xhs_images','material':{'images':images,'cover_image':images[0],'title':material['title'],'description':material['description']}}
    except Exception:
        shutil.rmtree(folder)
        raise


def target_frame_count(duration):
    return max(6,min(36,round(duration/4.0)))


def public_browser(url):
    """Optional isolated Chromium. Every HTTP request is fulfilled by pinned fetch.

    No cookies, login, challenge interaction, service workers or direct egress.
    Media requests are captured and aborted; their signed URL is fetched afterward.
    """
    try:from playwright.sync_api import sync_playwright
    except ImportError:return {'status':'unavailable'}
    browser=None;until=time.monotonic()+20;media=[];wall=False
    try:
        with sync_playwright() as p:
            try:
                browser=p.chromium.launch(headless=True,timeout=5000)
                context=browser.new_context(user_agent=MOBILE_USER_AGENT,service_workers='block')
                if not hasattr(context,'route_web_socket'):return {'status':'unavailable'}
                context.route_web_socket('**/*',lambda ws:ws.close())
                def route_request(route):
                    nonlocal wall
                    request=route.request
                    if wall or time.monotonic()>=until:return route.abort()
                    if request.resource_type=='media' or re.search(r'\.mp4(?:[?#]|$)|/video/tos/',request.url):
                        validate_url(request.url);media.append(request.url);return route.abort()
                    try:
                        body,kind,final=fetch(request.url,limit=MAX_HTML,timeout=min(2,max(.01,until-time.monotonic())))
                        if ('html' in kind or request.resource_type=='document') and login_or_antibot(body.decode('utf-8',errors='replace'),final):
                            wall=True;return route.abort()
                        if final!=request.url:return route.fulfill(status=302,headers={'location':final})
                        route.fulfill(status=200,body=body,headers={'content-type':kind,'content-security-policy':"connect-src http: https:; frame-src 'none'; worker-src 'none'"})
                    except PublicAccessBlocked:
                        wall=True;route.abort()
                    except Exception:route.abort()
                context.route('**/*',route_request)
                page=context.new_page()
                try:page.goto(url,wait_until='domcontentloaded',timeout=max(1,int((until-time.monotonic())*1000)))
                except Exception:pass
                while time.monotonic()<until:
                    if wall or login_or_antibot(page.content(),page.url):return blocked('login_or_antibot')
                    candidate=page.locator('video').evaluate_all('(nodes)=>nodes.map(v=>v.currentSrc||v.src).find(s=>/^https?:/.test(s))')
                    if candidate:media.append(candidate)
                    if media:
                        validate_url(media[0]);return {'status':'ok','url':media[0]}
                    page.wait_for_timeout(200)
                return {'status':'unavailable'}
            finally:
                if browser:browser.close()
    except Exception:return {'status':'unavailable'}


def browser_media(url):
    # Process timeout also bounds launch/shutdown and DNS stalls, reaping Chromium.
    code="import json,sys;sys.path.insert(0,sys.argv[1]);from scrape_recipe import public_browser;print(json.dumps(public_browser(sys.argv[2])))"
    process=subprocess.Popen([sys.executable,'-c',code,str(Path(__file__).parent),url],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True)
    try:
        output,_=process.communicate(timeout=19)
        return json.loads(output) if process.returncode==0 else {'status':'unavailable'}
    except Exception:return {'status':'unavailable'}
    finally:
        # Chromium may start its own process group. Reap this worker's descendants
        # before killing the worker, without touching any other browser session.
        if process.poll() is None:
            try:
                listing=subprocess.run(['ps','-eo','pid=,ppid='],capture_output=True,text=True,timeout=.5)
                pairs=[tuple(map(int,line.split())) for line in listing.stdout.splitlines() if len(line.split())==2]
                descendants={process.pid}
                while True:
                    found={pid for pid,parent in pairs if parent in descendants}
                    if found<=descendants:break
                    descendants.update(found)
                for pid in descendants-{process.pid}:
                    try:os.kill(pid,signal.SIGKILL)
                    except ProcessLookupError:pass
            except Exception:pass
        try:os.killpg(process.pid,signal.SIGKILL)
        except ProcessLookupError:pass
        process.communicate()



def contact_sheets(video,folder):
    ffmpeg=shutil.which('ffmpeg');ffprobe=shutil.which('ffprobe')
    if not ffmpeg or not ffprobe:return [],'ffmpeg_missing'
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:return [],'pillow_missing'
    target=str(folder/'frame-%02d.jpg')
    try:
        info=json.loads(run_process([ffprobe,'-v','error','-protocol_whitelist','file,pipe','-show_entries','format=duration','-of','json',str(video)],10))
        duration=float(info['format']['duration'])
        if duration<=0 or duration>7200:return [],'unsupported_duration'
        count=target_frame_count(duration)
        prefix=[ffmpeg,'-v','info','-y','-protocol_whitelist','file,pipe','-i',str(video)]
        def frames(filter_string):
            result=subprocess.run(prefix+['-an','-vf',filter_string+',scale=480:-2,showinfo','-pix_fmt','yuvj420p','-fps_mode','vfr','-frames:v',str(count),target],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=60)
            if result.returncode:raise RuntimeError('frame extraction failed')
            times=[float(v) for v in re.findall(r'pts_time:([0-9.]+)',result.stderr)]
            return times[:count]
        times=frames('fps='+str(count/duration))
        images=sorted(folder.glob('frame-*.jpg'))
        if len(images)!=count or len(times)!=count:return [],'contact_sheet_incomplete'
        # Pillow provides portable timestamp text even when FFmpeg lacks drawtext.
        font=ImageFont.load_default(size=18)
        sheets=[]
        for page in range((count+8)//9):
            with Image.open(images[page*9]) as first:width,height=first.size
            sheet=Image.new('RGB',(width*3+16,height*3+16),'#191919')
            for cell in range(min(9,count-page*9)):
                index=page*9+cell
                with Image.open(images[index]) as source:
                    picture=source.convert('RGB')
                seconds=times[index]
                stamp='%02d:%02d:%05.2f' % (int(seconds)//3600,int(seconds)//60%60,seconds%60)
                draw=ImageDraw.Draw(picture)
                bounds=draw.textbbox((6,6),stamp,font=font)
                draw.rectangle((3,3,bounds[2]+4,bounds[3]+4),fill='black')
                draw.text((6,6),stamp,font=font,fill='white')
                sheet.paste(picture,((cell%3)*(width+4)+4,(cell//3)*(height+4)+4))
            output=folder/('sheet-%02d.jpg' % (page+1))
            sheet.save(output,quality=90);sheets.append(str(output))
        return sheets,None
    except Exception:return [],'contact_sheet_failed'
    finally:
        for frame in folder.glob('frame-*.jpg'):frame.unlink()


def transcribe(video):
    # Model download/provisioning is explicit at installation; imports and inference
    # run out of process, on local CPU with int8, never via a paid speech API.
    code="""import sys,json
from faster_whisper import WhisperModel
model=WhisperModel('tiny',device='cpu',compute_type='int8',local_files_only=True,cpu_threads=2)
segments,info=model.transcribe(sys.argv[1],beam_size=1,vad_filter=True)
print(json.dumps({'language':info.language,'segments':[{'start':s.start,'end':s.end,'text':s.text} for s in segments]},ensure_ascii=False))
"""
    try:return json.loads(run_process([sys.executable,'-c',code,str(video)],180)),None
    except Exception:return None,'local_whisper_or_cached_tiny_model_unavailable'


def video_material(url,document,final_url,deadline,media_url=None):
    folder=import_folder()
    success=False
    proxy=ProxyServer(('127.0.0.1',0),PublicProxy)
    threading.Thread(target=lambda:proxy.serve_forever(poll_interval=0.05),daemon=True).start()
    try:
        is_douyin=platform_host(urlsplit(final_url).hostname or '',('douyin.com','iesdouyin.com'))
        media=media_url or (douyin_media(document) if is_douyin else None)
        if is_douyin and not media:
            resolved=browser_media(final_url)
            if resolved.get('reason')=='login_or_antibot':return resolved
            media=resolved.get('url')
            if not media:return blocked('public_media_unavailable')
        if media:
            body,_,_=bounded_call(lambda:fetch(media,limit=80*1024*1024,timeout=60),65)
            if body[4:8]!=b'ftyp':
                if login_or_antibot(body.decode('utf-8',errors='replace')):return blocked('login_or_antibot')
                return blocked('public_media_unavailable')
            video=folder/'media.mp4';video.write_bytes(body);video.chmod(0o600)
        else:
            try:import yt_dlp  # noqa: F401 -- verify optional local dependency
            except ImportError:return blocked('yt_dlp_unavailable')
            common=[sys.executable,'-m','yt_dlp','--ignore-config','--no-playlist','--no-cache-dir','--socket-timeout','2','--retries','0','--extractor-retries','0','--proxy','http://127.0.0.1:'+str(proxy.server_port)]
            metadata=json.loads(run_process(common+['--skip-download','--dump-single-json',url],max(0.01,deadline-time.monotonic())))
            if metadata.get('is_live') or (metadata.get('duration') or 0)>7200:return blocked('unsupported_live_or_long_video')
            # Subtitles first: avoid transcription whenever creator/automatic captions exist.
            run_process(common+['--skip-download','--write-subs','--write-auto-subs','--sub-langs','en.*,zh.*,ja.*,ko.*,es.*,fr.*','--sub-format','vtt','-o',str(folder/'media.%(ext)s'),url],40)
            captions=[]
            for subtitle in folder.glob('*.vtt'):
                if subtitle.stat().st_size<=2*1024*1024:
                    captions.append({'language':subtitle.stem.removeprefix('media.'),'text':subtitle.read_text(encoding='utf-8',errors='replace')})
            if captions:
                success=True
                return {'status':'ok','tier':'video_subtitles','source_url':final_url,'title':metadata.get('title'),'subtitles':captions,'needs_agent_extraction':True}
            run_process(common+['--max-filesize','80M','--downloader','native','--hls-prefer-native','-f','best[height<=720]/worst','-o',str(folder/'media.%(ext)s'),url],120)
            videos=[p for p in folder.glob('media.*') if p.suffix.lower() in {'.mp4','.webm','.mkv','.mov','.flv'}]
            if not videos:return blocked('media_download_unavailable')
            video=videos[0]
        sheets,sheet_error=contact_sheets(video,folder)
        transcript,whisper_error=transcribe(video)
        if not sheets and not transcript:return blocked('local_media_processing_unavailable')
        success=True
        return {'status':'ok','tier':'video_material','source_url':final_url,
                'material':{'video_path':str(video),'contact_sheets':sheets,'transcript':transcript},
                'warnings':[w for w in (sheet_error,whisper_error) if w], 'needs_agent_extraction':True}
    except PublicAccessBlocked:return blocked('login_or_antibot')
    except subprocess.TimeoutExpired:return blocked('media_timeout_or_login_wall')
    except Exception:return blocked('public_media_unavailable')
    finally:
        proxy.shutdown();proxy.server_close()
        # Keep successful material for Hermes. Failed attempts leave no files.
        if not success:shutil.rmtree(folder,ignore_errors=True)


def blocked(reason):
    return {'status':'blocked','fallback':'ask_user_upload','reason':reason}


def scrape(url):
    try:
        url=extract_share_url(url)
        host=urlsplit(url).hostname or ''
        is_share=platform_host(host,('xhslink.com','xiaohongshu.com','douyin.com','iesdouyin.com'))
        deadline=time.monotonic()+(6.2 if is_share else 2.8)
        body,content_type,final_url=bounded_call(lambda:fetch(url,timeout=6) if is_share else fetch(url),6.2 if is_share else 2.6)
        document=body.decode('utf-8',errors='replace')
        if login_or_antibot(document,final_url):return blocked('login_or_antibot')
        host=urlsplit(final_url).hostname or ''
        if platform_host(host,('xhslink.com','xiaohongshu.com')):return xhs_extract(document,final_url)
        recipe=extract_recipe(document)
        if recipe:return {'status':'ok','tier':'json_ld','source_url':final_url,'recipe':recipe,'needs_agent_extraction':True}
        platforms=('youtube.com','youtu.be','tiktok.com','instagram.com','bilibili.com','b23.tv','douyin.com','iesdouyin.com')
        if not platform_host(host,platforms):return blocked('no_public_recipe_data')
        return video_material(url,document,final_url,deadline)
    except PublicAccessBlocked:return blocked('login_or_antibot')
    except Exception:return blocked('invalid_url_or_public_page_unavailable')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url',required=True)
    args=parser.parse_args()
    print(json.dumps(scrape(args.url),ensure_ascii=False,allow_nan=False))
    return 0

if __name__=='__main__':
    local_python=Path.home()/'.kitchen-agent'/'venv'/'bin'/'python'
    if local_python.exists() and Path(sys.prefix).resolve() != (Path.home()/'.kitchen-agent'/'venv').resolve():
        os.execv(str(local_python),[str(local_python),str(Path(__file__).resolve())]+sys.argv[1:])
    sys.exit(main())
