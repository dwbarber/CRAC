#!/usr/bin/env python3
"""Add showcase slides to a COPY of an existing deck, preserving the original.
Examples:
  python3 slides/showcase_add.py --list
  python3 slides/showcase_add.py --add dungeon raycast --output slides/deck_showcase.toml
  python3 slides/showcase_add.py --geometry starfighter --output slides/deck_showcase.toml
"""
import argparse, copy, sys, tomllib
from pathlib import Path
HERE=Path(__file__).resolve().parent

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--deck',type=Path,default=HERE/'deck.toml')
    p.add_argument('--output',type=Path,default=HERE/'deck_showcase.toml')
    p.add_argument('--list',action='store_true')
    p.add_argument('--add',nargs='+',default=[])
    p.add_argument('--geometry',help='Replace the geometry slide model without changing its duration or text')
    p.add_argument('--presenter',default='Ryan')
    p.add_argument('--allow-overrun',action='store_true')
    a=p.parse_args()
    with (HERE/'showcase_gallery.toml').open('rb') as f: gallery=tomllib.load(f)
    entries={s['id'].removeprefix('showcase_'):s for s in gallery['slide']}
    if a.list:
        for k,s in entries.items(): print(f"{k:13s} {s['secs']:2d}s  {s['title']}")
        return
    if not a.add and not a.geometry: p.error('choose --add or --geometry (or --list)')
    if any(k not in entries for k in a.add+[a.geometry] if k is not None): p.error('unknown showcase ID; run --list')
    if a.deck.resolve().parent!=HERE or a.output.resolve().parent!=HERE: p.error('input and output decks must be in slides/ so asset paths remain valid')
    if a.output.exists(): p.error(f'{a.output} already exists; choose a new filename')
    try: import tomlkit
    except ImportError: p.error('install tomlkit: python3 -m pip install tomlkit')
    doc=tomlkit.parse(a.deck.read_text()); src=tomlkit.parse((HERE/'showcase_gallery.toml').read_text())
    gallery_items={s['id'].removeprefix('showcase_'):s for s in src['slide']}
    if a.geometry:
        target=next((s for s in doc['slide'] if s['id']=='geometry'),None)
        if target is None or 'model3d' not in entries[a.geometry]: p.error('geometry slide or live model missing')
        m=copy.deepcopy(gallery_items[a.geometry]['model3d']); m.pop('box',None); m['size']=40
        target['model3d']=m
    index=next((i for i,s in enumerate(doc['slide']) if s['id']=='summary'),len(doc['slide']))
    ids={s['id'] for s in doc['slide']}
    for k in a.add:
        s=copy.deepcopy(gallery_items[k]); s['presenter']=a.presenter
        if s['id'] in ids: p.error(f'duplicate slide {s["id"]}')
        ids.add(s['id']); doc['slide'].insert(index,s); index+=1
    total=sum(s.get('secs',60) for s in doc['slide']); limit=doc['deck'].get('limit_secs',900)
    if total>limit and not a.allow_overrun: p.error(f'{total}s exceeds {limit}s; shorten the deck or use --allow-overrun')
    doc['deck']['pdf_name']='CRAC_slides_showcase.pdf'
    with a.output.open('x') as f: f.write(tomlkit.dumps(doc))
    print(f'{a.output}: {total//60}:{total%60:02d} planned, {limit-total}s remaining. Original deck unchanged.')
if __name__=='__main__': main()
