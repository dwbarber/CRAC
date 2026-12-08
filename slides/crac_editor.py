#!/usr/bin/env python3
"""Local visual editor for CRAC's existing deck.toml. No serial or RTL changes."""
import argparse
import base64
import contextlib
import copy
import hashlib
import io
import json
import math
import os
import re
import secrets
import subprocess
import sys
import tempfile
import threading
import webbrowser
from collections import defaultdict
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np
from PIL import Image
import tomlkit
import crac_slides as crac

HERE = Path(__file__).resolve().parent


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def normalize(data, path):
    """Exactly the runtime defaults of crac_slides.load_deck; do not persist them."""
    deck = copy.deepcopy(data)
    deck.setdefault('deck', {})
    deck['_dir'] = path.parent
    for i, s in enumerate(deck['slide']):
        s.setdefault('kind', 'demo' if 'demo' in s else 'static')
        s['hybrid'] = bool(s.get('model3d') and s['kind'] in ('title', 'static'))
        for k, v in dict(id=f's{i+1:02d}', title='', bullets=[], secs=60, presenter='', notes='', keys={}).items():
            s.setdefault(k, v)
    return deck


def valid_box(b):
    return (isinstance(b, list) and len(b) == 4 and all(type(v) is int for v in b)
            and b[0] >= 0 and b[1] >= 0 and b[2] >= 1 and b[3] >= 1
            and b[0]+b[2] <= 320 and b[1]+b[3] <= 240)


def validate(data):
    if not isinstance(data, dict) or not isinstance(data.get('deck'), dict):
        raise ValueError('Expected deck settings and slide array.')
    slides = data.get('slide')
    if not isinstance(slides, list) or not slides:
        raise ValueError('Keep at least one slide.')
    limit = data['deck'].get('limit_secs', 900)
    if type(limit) is not int or limit < 1:
        raise ValueError('Talk limit must be a positive integer.')
    pdf=data['deck'].get('pdf_name','CRAC_slides.pdf')
    if not isinstance(pdf,str) or not re.fullmatch(r'[^/\\]+\.pdf',pdf,re.I): raise ValueError('PDF name must be a filename ending in .pdf.')
    seen = set()
    copies = 0
    for i, s in enumerate(slides):
        if not isinstance(s, dict): raise ValueError(f'Slide {i+1}: expected an object.')
        sid = s.get('id', f's{i+1:02d}')
        if not isinstance(sid, str) or not re.fullmatch(r'[A-Za-z0-9_-]+', sid) or sid in seen:
            raise ValueError(f'Slide {i+1}: use a unique ID with letters, digits, hyphens or underscores.')
        seen.add(sid)
        def require(ok, msg):
            if not ok: raise ValueError(f'{sid}: {msg}')
        kind = s.get('kind', 'demo' if 'demo' in s else 'static')
        require(kind in ('static', 'title', 'demo'), 'invalid kind')
        require(type(s.get('secs', 60)) is int and s.get('secs', 60) >= 0, 'seconds must be a nonnegative integer')
        for k in ('title','section','presenter','notes','subtitle','hero','image','chip_image','pdf_image'):
            require(k not in s or isinstance(s[k], str), f'{k} must be text')
        for k in ('bullets','lines'):
            require(k not in s or (isinstance(s[k], list) and all(isinstance(v,str) for v in s[k])), f'{k} must be an array of strings')
        require('table' not in s or (isinstance(s['table'], list) and len(s['table']) > 0 and all(isinstance(r,list) and len(r)>0 and all(isinstance(c,(str,int,float,bool)) for c in r) for r in s['table'])), 'table must contain nonempty rows of cells')
        require('keys' not in s or (isinstance(s['keys'],dict) and all(isinstance(k,str) and isinstance(v,str) for k,v in s['keys'].items())), 'keys must be a mapping of strings')
        require('layout' not in s or s['layout'] in ('split','stack'), 'invalid layout')
        require('split' not in s or (type(s['split']) in (int,float) and .15 <= s['split'] <= .85), 'split must be 0.15–0.85')
        require('box' not in s or valid_box(s['box']), 'image box must fit 320×240')
        require(not (kind == 'demo' and s.get('model3d')), 'demo and model3d cannot coexist')
        require(kind != 'demo' or isinstance(s.get('demo'),dict), 'demo settings are required')
        require(kind == 'demo' or 'demo' not in s, 'remove demo settings or select demo mode')
        for k in ('model3d','demo'):
            if k not in s: continue
            m = s[k]
            require(isinstance(m,dict) and (k != 'model3d' or bool(m)), f'{k} must be a settings object')
            for a in ('model','scene','tex','color','shader','palette'):
                require(a not in m or isinstance(m[a],str), f'{k}.{a} must be text')
            require('box' not in m or valid_box(m['box']), 'model box must fit 320×240')
            for a in ('spin','rot'):
                if a == 'spin' and k == 'demo' and isinstance(m.get(a),bool): continue
                require(a not in m or (isinstance(m[a],list) and len(m[a])==2 and all(type(v) is int for v in m[a])), f'{k}.{a} needs two integers')
            require('size' not in m or (type(m['size']) in (int,float) and 0 < m['size'] <= 320), 'model size must be >0 and <=320')
            require('pdf_frame' not in m or (type(m['pdf_frame']) is int and 0 <= m['pdf_frame'] <= 255), 'pdf_frame must be 0–255')
        for obj in (s, s.get('demo',{})):
            if 'palette6' in obj:
                p=obj['palette6']; require(isinstance(p,list) and len(p)==16 and all(type(v) is int and 0<=v<=63 for v in p), 'palette6 needs 16 integers from 0–63')
            if 'ramps' in obj:
                p=obj['ramps']; require(isinstance(p,list) and len(p)==4 and all(isinstance(v,str) and v in crac.RAMPS for v in p), 'ramps needs four known ramp names')
        copies += 0 if kind=='demo' else 2 if s.get('model3d') else 1
    if copies > 96:
        raise ValueError('Too many framebuffer copies for the reserved PSRAM region (96 maximum).')


def report(data, path):
    deck = normalize(data,path); total=0; per=defaultdict(int); issues=[]; copies=0
    for i,s in enumerate(deck['slide']):
        total+=s['secs']; per[s['presenter'] or '(unassigned)']+=s['secs']; msgs=[]
        copies += 0 if s['kind']=='demo' else 2 if s['hybrid'] else 1
        if 'TODO' in json.dumps(s,ensure_ascii=False): msgs.append('TODO remains')
        for k in ('image','chip_image','pdf_image'):
            if s.get(k) and not crac.asset(deck,s[k]).is_file(): msgs.append(f'Missing {k}: {s[k]}')
        for k in ('model3d','demo'):
            m=s.get(k,{})
            for a in ('model','tex'):
                v=m.get(a,'')
                if v and (a=='tex' or Path(v).suffix.lower() in ('.obj','.stl','.blend')) and not crac.asset(deck,v).is_file(): msgs.append(f'Missing {a}: {v}')
        if s['hybrid'] and any(s.get(k) for k in ('table','bars','image')) and s['kind']!='title': msgs.append('Hybrid renderer ignores image/table/bars; use static mode or chip_image.')
        if s['kind']=='demo': msgs.append('Board displays full-screen live scene, not PDF text.')
        if msgs: issues.append({'index':i,'messages':msgs})
    return dict(total=total,limit=deck['deck'].get('limit_secs',900),presenters=dict(per),issues=issues,copies=copies)


def item(v):
    if isinstance(v,dict):
        obj=tomlkit.inline_table()
        for k,x in v.items(): obj[k]=item(x)
        return obj
    if isinstance(v,list):
        obj=tomlkit.array()
        for x in v: obj.append(item(x))
        return obj
    return tomlkit.item(v)


def update_table(table, values):
    for k in list(table.keys()):
        if k not in values: del table[k]
    for k,v in values.items():
        if k in table and table.unwrap()[k]==v: continue
        table[k]=item(v)


def serialize(raw, data, source_ids):
    doc=tomlkit.parse(raw.decode('utf-8'))
    original=doc.unwrap()
    if original.get('deck',{})==data['deck'] and original.get('slide')==data['slide']: return raw
    update_table(doc['deck'],data['deck']) if 'deck' in doc else doc.add('deck',tomlkit.table())
    if doc['deck'].unwrap()!=data['deck']: update_table(doc['deck'],data['deck'])
    old={s.get('id',f's{i+1:02d}'):s for i,s in enumerate(doc['slide'])}
    if len(source_ids)!=len(data['slide']) or len([x for x in source_ids if x is not None])!=len(set(x for x in source_ids if x is not None)):
        raise ValueError('Invalid source slide identities.')
    if source_ids==list(old):
        for s,origin in zip(data['slide'],source_ids): update_table(old[origin],s)
    else:
        a=tomlkit.aot()
        for s,origin in zip(data['slide'],source_ids):
            t=old.get(origin) if origin is not None else None
            if t is None: t=tomlkit.table()
            update_table(t,s); a.append(t)
        doc['slide']=a
    out=tomlkit.dumps(doc).encode('utf-8')
    parsed=tomlkit.parse(out.decode()).unwrap()
    if parsed['slide']!=data['slide'] or parsed['deck']!=data['deck']:
        raise ValueError('TOML round-trip mismatch; nothing saved.')
    return out


def preview(data,path,i,golden=False,hires=False,rgb444=False,frame=None):
    validate(data)
    deck=normalize(data,path); s=deck['slide'][i]; fonts=crac.find_fonts(deck)
    messages=[]; box=None; idx=None; pal=None; exact=False
    bits=4 if rgb444 else 2
    if s['hybrid']:
        xy=crac.model_box(s); box=[int(xy[0]),int(xy[1]),int(xy[2]-xy[0]),int(xy[3]-xy[1])]
        codes=crac.slide_palette(s)
        if s.get('chip_image'): idx,pal=crac.edited_index(deck,s,2,fixed=codes)
        else: idx,pal=crac.to_index(crac.draw_slide(deck,fonts,i),2,fixed=codes)
        x,y,w,h=box
        if (idx[y:y+h,x:x+w]!=0).any(): messages.append('Text or non-background pixels in live model box: backdrop can erase them.')
        rgb=crac.index_to_rgb(idx,pal)
        if golden:
            try:
                buf=io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rgb,_=crac.hybrid_render(deck,fonts,i,frame=int(frame if frame is not None else s['model3d'].get('pdf_frame',20)))
                messages.extend(buf.getvalue().splitlines()); exact=True
            except Exception as e: messages.append(f'Golden model unavailable: {e}')
        else: messages.append('Base framebuffer only; enable golden model to render live geometry.')
        im=Image.fromarray(rgb)
        if hires and not s.get('chip_image'):
            im=crac.draw_slide(deck,fonts,i,4,True,2,rgb if exact else None).im
    elif s['kind']=='demo':
        if not hires:
            im=Image.new('RGB',(320,240)); messages.append('Full-screen demo on hardware; PDF text is not displayed on the board.')
            if golden:
                try:
                    with tempfile.TemporaryDirectory() as d:
                        out=Path(d)/'preview.png'
                        still=crac.golden_still(deck,s,out)
                        if still is None: raise RuntimeError('repo golden model/render_model unavailable')
                        im=Image.open(still).convert('RGB').resize((320,240),Image.Resampling.NEAREST)
                    messages.append('Demo golden still (initial scene, not a live board capture).')
                except Exception as e: messages.append(str(e))
        else:
            still=crac.asset(deck,s['pdf_image']) if s.get('pdf_image') else None
            if golden and still is None:
                with tempfile.TemporaryDirectory() as d:
                    still=crac.golden_still(deck,s,Path(d)/'preview.png')
                    im=crac.draw_slide(deck,fonts,i,4,True,bits,still).im
            else: im=crac.draw_slide(deck,fonts,i,4,True,bits,still).im
    else:
        buf=io.StringIO()
        with contextlib.redirect_stdout(buf):
            idx,pal=crac.chip_index(deck,fonts,i,bits)
            im=crac.draw_slide(deck,fonts,i,4,True,bits).im if hires and not s.get('chip_image') else Image.fromarray(crac.index_to_rgb(idx,pal))
        messages.extend(buf.getvalue().splitlines())
    if s['kind']=='demo' and not hires and not golden:
        from PIL import ImageDraw
        ImageDraw.Draw(im).text((12,110),'LIVE DEMO — enable golden preview',fill='white')
    out=io.BytesIO(); im.save(out,format='PNG')
    return dict(png='data:image/png;base64,'+base64.b64encode(out.getvalue()).decode(),box=box,palette=pal,messages=messages,report=report(data,path))


def model_catalog(deck_path):
    """Return golden-model thumbnails, triangle counts, and texture info for the Model Browser."""
    import crac_models
    cache_dir = deck_path.parent / 'out' / 'model-thumbs'
    cache_dir.mkdir(parents=True, exist_ok=True)
    specs = [
        ('starfighter', 'Starfighter', 'showcase/starfighter.obj', None, 'blue', True, 'showcase', 'Low-poly ship, flat shading'),
        ('teapot', 'Teapot', 'showcase/teapot.obj', None, 'gold', False, 'showcase', 'Curved surfaces, Gouraud'),
        ('torus_knot', 'Torus knot', 'showcase/torus_knot.obj', None, 'red', False, 'showcase', 'Self-occluding Z-buffer'),
        ('robot', 'Low-poly robot', 'showcase/robot.obj', None, 'blue', True, 'showcase', 'Hard-edge rigid mesh'),
        ('crate', 'Textured crate', 'showcase/crate.obj', 'showcase/crate.png', 'gold', False, 'showcase', '256x256 4bpp UV texture'),
        ('dungeon', '3D dungeon', 'showcase/dungeon.obj', None, 'gold', True, 'showcase', '10x10 maze cutaway'),
        ('text_crac', 'CRAC 3D logo', 'text:CRAC', None, 'gold', True, 'builtin', 'Extruded 3D block text'),
        ('chip', 'ASIC QFP chip', 'chip', None, 'blue', True, 'builtin', 'TSMC 180nm package'),
        ('die', 'Silicon die', 'die', None, 'gold', True, 'builtin', 'Pad ring + GPU blocks'),
        ('croc', 'Croc mascot', 'croc', None, 'gold', True, 'builtin', 'Stylized low-poly croc'),
        ('pcb', 'Basys 3 PCB', 'pcb', None, 'blue', True, 'builtin', 'FPGA + QSPI Pmod board'),
        ('psram', 'QSPI PSRAM', 'psram', None, 'blue', True, 'builtin', 'APS6404L SOIC-8 package'),
        ('torus', 'Torus', 'torus', None, 'blue', False, 'builtin', 'Classic procedural torus'),
        ('suzanne', 'Suzanne (repo)', 'suzanne', None, 'red', False, 'repo', 'Blender monkey (968 tris)'),
    ]
    dummy_deck = {'deck': {}, '_dir': deck_path.parent, '_path': deck_path, 'slide': []}
    fonts = crac.find_fonts(dummy_deck)
    items = []
    for mid, label, mspec, tex, color, flat, cat, desc in specs:
        try:
            v, t, _, _ = crac._load_model_mesh(dummy_deck, mspec, want_uv=bool(tex))
            ntri = int(len(t))
        except Exception:
            continue
        thumb_file = cache_dir / f'{mid}.png'
        if not thumb_file.is_file():
            try:
                tmp_slide = {
                    'id': f'thumb_{mid}', 'kind': 'static', 'hybrid': True, 'title': '', 'bullets': [],
                    'secs': 10, 'presenter': '', 'notes': '', 'keys': {},
                    'model3d': {'model': mspec, 'color': color, 'flat': flat, 'size': 48,
                                'rot': [28, 32], 'spin': [0, 0], 'box': [96, 56, 128, 128],
                                **({'tex': tex} if tex else {})},
                }
                d_tmp = {**dummy_deck, 'slide': [tmp_slide]}
                rgb, _ = crac.hybrid_render(d_tmp, fonts, 0, frame=0)
                Image.fromarray(rgb[56:184, 96:224]).save(thumb_file)
            except Exception:
                pass
        thumb_b64 = ('data:image/png;base64,' + base64.b64encode(thumb_file.read_bytes()).decode()) if thumb_file.is_file() else ''
        items.append(dict(
            id=mid, name=label, model=mspec, tex=tex or '', color=color, flat=flat,
            tris=ntri, category=cat, desc=desc, thumb=thumb_b64,
        ))
    return {'models': items}


class Editor:
    def __init__(self,path):
        self.path=path.resolve(); self.lock=threading.RLock(); self.token=secrets.token_urlsafe(24)
    def load(self):
        raw=self.path.read_bytes(); d=tomlkit.parse(raw.decode('utf-8')).unwrap()
        d.setdefault('deck',{}); validate(d)
        return dict(data=d, revision=digest(raw), source_ids=[s.get('id',f's{i+1:02d}') for i,s in enumerate(d['slide'])],report=report(d,self.path))
    def save(self,p):
        with self.lock:
            raw=self.path.read_bytes()
            if digest(raw)!=p['revision']: raise ValueError('deck.toml changed on disk. Reload before saving; unsaved edits are still in your browser.')
            data=p['data']; validate(data); out=serialize(raw,data,p['source_ids'])
            if out!=raw:
                folder=self.path.parent/'out'/'editor-backups'; folder.mkdir(parents=True,exist_ok=True)
                backup=folder/(self.path.stem+'-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.toml'); backup.write_bytes(raw)
                with tempfile.NamedTemporaryFile(dir=self.path.parent,delete=False) as f: f.write(out); tmp=Path(f.name)
                try: os.chmod(tmp,self.path.stat().st_mode & 0o777); os.replace(tmp,self.path)
                finally: tmp.unlink(missing_ok=True)
            return self.load()
    def upload(self,p):
        name=Path(p['name']).name
        if not name or Path(name).suffix.lower() not in ('.png','.jpg','.jpeg','.webp','.bmp','.obj','.bin'): raise ValueError('Use PNG/JPEG/WebP/BMP, OBJ, or BIN assets.')
        name=re.sub(r'[^A-Za-z0-9_.-]','_',name)
        raw=base64.b64decode(p['base64'],validate=True)
        if len(raw)>20*1024*1024: raise ValueError('Asset exceeds 20 MiB.')
        folder=self.path.parent/'assets'/'incoming'; folder.mkdir(parents=True,exist_ok=True)
        with self.lock:
            dest=folder/name
            n=2
            while dest.exists(): dest=folder/f'{Path(name).stem}-{n}{Path(name).suffix}'; n+=1
            dest.write_bytes(raw)
        return {'path':dest.relative_to(self.path.parent).as_posix()}
    def command(self,p):
        cmd=p['cmd']
        if cmd not in ('check','build'): raise ValueError('Only check/build are available in the editor.')
        argv=[sys.executable,str(HERE/'crac_slides.py'),cmd,str(self.path)]
        if cmd=='build':
            if p.get('rgb444'): argv.append('--rgb444')
            if p.get('pdf_pixel'): argv.append('--pdf-pixel')
        with self.lock:
            if digest(self.path.read_bytes())!=p['revision']: raise ValueError('Save/reload the current deck before building.')
            r=subprocess.run(argv,cwd=HERE.parent,capture_output=True,text=True,timeout=180)
        return dict(output=r.stdout+r.stderr,code=r.returncode)


def main():
    ap=argparse.ArgumentParser(description=__doc__); ap.add_argument('deck',nargs='?',type=Path,default=HERE/'deck.toml'); ap.add_argument('--port',type=int,default=8765); ap.add_argument('--no-browser',action='store_true'); args=ap.parse_args()
    app=Editor(args.deck); app.load()
    class Handler(BaseHTTPRequestHandler):
        def send(self,status,body,typ='application/json'):
            self.send_response(status); self.send_header('Content-Type',typ); self.send_header('Content-Length',str(len(body))); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.end_headers(); self.wfile.write(body)
        def js(self,obj,status=200): self.send(status,json.dumps(obj,ensure_ascii=False).encode())
        def do_GET(self):
            if self.headers.get('Host')!=f'127.0.0.1:{server.server_port}': return self.js({'error':'Invalid host'},403)
            route=urlsplit(self.path).path
            if route=='/': self.send(200,(HERE/'crac_editor.html').read_text().replace('__CRAC_TOKEN__',app.token).encode(),'text/html; charset=utf-8')
            elif route=='/api/load':
                try: self.js(app.load())
                except Exception as e: self.js({'error':str(e)},400)
            elif route=='/api/models':
                try:
                    with app.lock: self.js(model_catalog(app.path))
                except Exception as e: self.js({'error':str(e)},400)
            else: self.js({'error':'Not found'},404)
        def do_POST(self):
            if self.headers.get('Host')!=f'127.0.0.1:{server.server_port}' or self.headers.get('X-CRAC-Token')!=app.token: return self.js({'error':'Forbidden'},403)
            try:
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=30*1024*1024: raise ValueError('Invalid request size')
                p=json.loads(self.rfile.read(n)); route=urlsplit(self.path).path
                if route=='/api/save': out=app.save(p)
                elif route=='/api/preview':
                    with app.lock: out=preview(p['data'],app.path,int(p['index']),p.get('golden',False),p.get('hires',False),p.get('rgb444',False),p.get('frame'))
                elif route=='/api/upload': out=app.upload(p)
                elif route=='/api/command': out=app.command(p)
                else: return self.js({'error':'Not found'},404)
                self.js(out)
            except Exception as e: self.js({'error':str(e)},400)
        def log_message(self,*args): pass
    server=ThreadingHTTPServer(('127.0.0.1',args.port),Handler); url=f'http://127.0.0.1:{server.server_port}/'; print(f'CRAC editor: {url}\nDeck: {app.path}\nCtrl+C to stop.',flush=True)
    if not args.no_browser: webbrowser.open(url)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()

if __name__=='__main__': main()
