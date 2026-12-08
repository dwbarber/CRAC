#!/usr/bin/env python3
"""Generate original low-poly showcase OBJ files and a CPU raycast comparison.
Only numpy and Pillow required. No CRAC register writes or RTL changes.
"""
from pathlib import Path
import math
import numpy as np
from PIL import Image, ImageDraw, ImageFont
HERE = Path(__file__).resolve().parent
TAU=2*math.pi

# The maze is shared by the mesh and the CPU DDA renderer.
MAP = (
    '1111111111',
    '1000000001',
    '1011100101',
    '1000100101',
    '1000000001',
    '1010111001',
    '1010000001',
    '1000010001',
    '1000000001',
    '1111111111',
)

class Mesh:
    def __init__(self): self.vertices=[]; self.faces=[]; self.uvs=[]
    def vertex(self,p): self.vertices.append(tuple(float(x) for x in p)); return len(self.vertices)-1
    def face(self, ids, outward=None, uv=None):
        ids=list(ids)
        if outward is not None:
            a,b,c=np.array([self.vertices[i] for i in ids]);
            if np.dot(np.cross(b-a,c-a),outward)<0:
                ids[1],ids[2]=ids[2],ids[1]
                if uv is not None: uv=[uv[0],uv[2],uv[1]]
        self.faces.append(tuple(ids)); self.uvs.append(uv)
    def quad(self,points,outward,uv=None):
        ids=[self.vertex(p) for p in points]
        for sub in ((0,1,2),(0,2,3)):
            self.face([ids[i] for i in sub],outward,[uv[i] for i in sub] if uv else None)
    def box(self,lo,hi,textured=False):
        x,y,z=lo; X,Y,Z=hi
        for points,n in [([(x,y,z),(x,Y,z),(X,Y,z),(X,y,z)],(0,0,-1)), ([(x,y,Z),(X,y,Z),(X,Y,Z),(x,Y,Z)],(0,0,1)), ([(x,y,z),(x,y,Z),(x,Y,Z),(x,Y,z)],(-1,0,0)), ([(X,y,z),(X,Y,z),(X,Y,Z),(X,y,Z)],(1,0,0)), ([(x,y,z),(X,y,z),(X,y,Z),(x,y,Z)],(0,-1,0)), ([(x,Y,z),(x,Y,Z),(X,Y,Z),(X,Y,z)],(0,1,0))]:
            self.quad(points,n,[(0,0),(0,1),(1,1),(1,0)] if textured else None)
    def tube(self, centers, radii, sides, closed=False, cap=True):
        centers=np.array(centers,float); rings=[]
        for i,c in enumerate(centers):
            a=centers[(i-1)%len(centers)] if closed or i else c
            b=centers[(i+1)%len(centers)] if closed or i<len(centers)-1 else c
            t=b-a; t/=np.linalg.norm(t)
            # Use a constant reference when feasible; knot tangent never parallel to Y.
            ref=np.array([0.,1.,0.]);
            if abs(np.dot(ref,t))>.98: ref=np.array([1.,0.,0.])
            u=np.cross(t,ref); u/=np.linalg.norm(u); v=np.cross(t,u)
            rings.append([self.vertex(c+radii[i]*(math.cos(TAU*j/sides)*u+math.sin(TAU*j/sides)*v)) for j in range(sides)])
        for i in range(len(rings) if closed else len(rings)-1):
            k=(i+1)%len(rings)
            for j in range(sides):
                l=(j+1)%sides
                ids=[rings[i][j],rings[k][j],rings[k][l],rings[i][l]]
                n=np.mean([self.vertices[v] for v in ids],0)-(centers[i]+centers[k])/2
                self.face(ids[:3],n); self.face([ids[0],ids[2],ids[3]],n)
        if cap and not closed:
            for i,n in [(0,centers[0]-centers[1]),(-1,centers[-1]-centers[-2])]:
                c=self.vertex(centers[i]);
                for j in range(sides): self.face([c,rings[i][j],rings[i][(j+1)%sides]],n)
    def lathe(self, profile, sides=16):
        rings=[[self.vertex((r*math.cos(TAU*j/sides),y,r*math.sin(TAU*j/sides))) for j in range(sides)] for y,r in profile]
        for i in range(len(rings)-1):
            for j in range(sides):
                k=(j+1)%sides; ids=[rings[i][j],rings[i+1][j],rings[i+1][k],rings[i][k]]
                dy=profile[i+1][0]-profile[i][0]; dr=profile[i+1][1]-profile[i][1]; theta=TAU*(j+.5)/sides
                n=(dy*math.cos(theta),-dr,dy*math.sin(theta))
                self.face(ids[:3],n); self.face([ids[0],ids[2],ids[3]],n)
        for i,n in [(0,(0,-1,0)),(-1,(0,1,0))]:
            c=self.vertex((0,profile[i][0],0))
            for j in range(sides): self.face([c,rings[i][j],rings[i][(j+1)%sides]],n)
    def write(self,path):
        with path.open('w') as f:
            f.write('# Original CRAC showcase geometry. Y up; triangles; outward winding.\n')
            for p in self.vertices: f.write('v %.7f %.7f %.7f\n'%p)
            textured=any(uv is not None for uv in self.uvs)
            if textured:
                assert all(uv is not None for uv in self.uvs)
                for uv in self.uvs:
                    for p in uv: f.write('vt %.7f %.7f\n'%tuple(p))
            for i,tri in enumerate(self.faces):
                f.write('f '+' '.join(f'{v+1}/{3*i+j+1}' if textured else str(v+1) for j,v in enumerate(tri))+'\n')

def ship():
    m=Mesh()
    m.tube([(0,0,-1.65),(0,0,-.65),(0,0,.8),(0,0,1.25)],[.06,.42,.45,.25],8)
    # Tapered closed triangular wings, each a thin triangular prism.
    for s in (-1,1):
        top=[(s*.25,.04,-.8),(s*1.55,.04,.7),(s*.3,.04,1.0)]
        bot=[(x,-.12,z) for x,y,z in top]
        a=[m.vertex(p) for p in top]; b=[m.vertex(p) for p in bot]
        m.face(a,(0,1,0)); m.face(b,(0,-1,0))
        center=np.mean(top+bot,0)
        for j in range(3):
            k=(j+1)%3; ids=[a[j],b[j],b[k],a[k]]; n=np.mean([m.vertices[v] for v in ids],0)-center
            m.face(ids[:3],n); m.face([ids[0],ids[2],ids[3]],n)
        m.tube([(s*.65,0,.25),(s*.65,0,1.15)],[.17,.22],6)
    m.tube([(0,.29,-.65),(0,.36,-.15),(0,.29,.45)],[.12,.23,.1],8)
    return m

def teapot():
    m=Mesh(); m.lathe([(-.68,.32),(-.58,.65),(-.2,.88),(.2,.85),(.48,.60),(.52,.48),(.62,.48),(.73,.27),(.77,.13),(.88,.13)],12)
    m.tube([(.65,.05,0),(1.02,.22,0),(1.30,.52,0),(1.52,.65,0)],[.24,.19,.13,.12],8)
    # Handle lies in XY, use closed tube segment and stable reference via slight z change.
    points=[(-.68-.67*math.sin(math.pi*i/9), .42-.91*i/9, .025*math.sin(math.pi*i/9)) for i in range(10)]
    m.tube(points,[.13]*len(points),6)
    return m

def knot():
    m=Mesh(); points=[]
    for j in range(32):
        t=TAU*j/32; r=1+.35*math.cos(3*t); points.append((r*math.cos(2*t),.35*math.sin(3*t),r*math.sin(2*t)))
    m.tube(points,[.17]*len(points),6,closed=True,cap=False); return m

def robot():
    m=Mesh()
    for lo,hi in [((-.48,-.32,-.29),(.48,.66,.29)),((-.41,.76,-.34),(.41,1.35,.34)),((-.13,.66,-.13),(.13,.76,.13)),((-.95,.13,-.2),(-.52,.52,.2)),((.52,.13,-.2),(.95,.52,.2)),((-.93,-.54,-.18),(-.58,.13,.18)),((.58,-.54,-.18),(.93,.13,.18)),((-.40,-1.07,-.22),(-.05,-.32,.22)),((.05,-1.07,-.22),(.40,-.32,.22)),((-.44,-1.26,-.43),(-.02,-1.07,.27)),((.02,-1.26,-.43),(.44,-1.07,.27)),((-.30,1.35,-.08),(-.19,1.62,.08)),((-.39,1.57,-.14),(-.10,1.71,.14)),((-.31,.95,-.38),(-.06,1.13,-.34)),((.06,.95,-.38),(.31,1.13,-.34))]: m.box(lo,hi)
    return m

def crate():
    m=Mesh(); m.box((-1,-1,-1),(1,1,1),textured=True); return m

def maze():
    m=Mesh(); h=.72
    for z,row in enumerate(MAP):
        for x,val in enumerate(row):
            if val!='1': continue
            m.quad([(x,h,z),(x+1,h,z),(x+1,h,z+1),(x,h,z+1)],(0,1,0))
            for dx,dz,ps in [(-1,0,[(x,0,z),(x,h,z),(x,h,z+1),(x,0,z+1)]),(1,0,[(x+1,0,z),(x+1,0,z+1),(x+1,h,z+1),(x+1,h,z)]),(0,-1,[(x,0,z),(x+1,0,z),(x+1,h,z),(x,h,z)]),(0,1,[(x,0,z+1),(x,h,z+1),(x+1,h,z+1),(x+1,0,z+1)])]:
                X,Z=x+dx,z+dz
                if not(0<=X<len(row) and 0<=Z<len(MAP)) or MAP[Z][X]!='1': m.quad(ps,(dx,0,dz))
    # Floor plane (top only): the model is intended as a cutaway viewed from above.
    m.quad([(0,-.03,0),(0,-.03,10),(10,-.03,10),(10,-.03,0)],(0,1,0)); return m

MODELS={'starfighter':ship,'teapot':teapot,'torus_knot':knot,'robot':robot,'crate':crate,'dungeon':maze}
RAMPS=[(0,0,0),(85,85,85),(170,170,170),(255,255,255),(85,0,0),(170,0,0),(255,0,0),(255,85,85),(85,85,0),(170,170,0),(255,255,0),(255,255,170),(0,0,85),(0,85,170),(0,170,255),(85,255,255)]

def texture():
    im=Image.new('P',(256,256),9); im.putpalette([c for p in RAMPS for c in p]+[0]*720); d=ImageDraw.Draw(im)
    for i in range(8):
        for j in range(8): d.rectangle((i*32,j*32,i*32+31,j*32+31),fill=9+(i+j)%2)
    for b in (0,12): d.rectangle((b,b,255-b,255-b),outline=11,width=5)
    d.line((18,18,237,237),fill=8,width=16); d.line((18,237,237,18),fill=8,width=16)
    for x in (24,231):
        for y in (24,231): d.ellipse((x-5,y-5,x+5,y+5),fill=3)
    im.save(HERE/'crate.png')

def cast(px,pz,dx,dz):
    """DDA in grid coordinates, returns perpendicular ray parameter and hit side."""
    x,z=int(px),int(pz); ax=abs(1/dx) if dx else float('inf'); az=abs(1/dz) if dz else float('inf')
    sx=1 if dx>0 else -1; sz=1 if dz>0 else -1
    tx=((x+1-px) if sx>0 else (px-x))*ax if dx else float('inf')
    tz=((z+1-pz) if sz>0 else (pz-z))*az if dz else float('inf')
    for _ in range(2*(len(MAP)+len(MAP[0]))):
        if tx<tz: depth=tx; tx+=ax; x+=sx; side=0
        else: depth=tz; tz+=az; z+=sz; side=1
        if not (0<=z<len(MAP) and 0<=x<len(MAP[0])): raise ValueError('maze not enclosed')
        if MAP[z][x]=='1': return depth,side,(x,z)
    raise RuntimeError('no wall hit')

def rayview(angle=.31,w=200,h=150,px=1.5,pz=1.5):
    im=Image.new('P',(w,h),1); im.putpalette([c for p in RAMPS for c in p]+[0]*720); d=ImageDraw.Draw(im)
    d.rectangle((0,0,w-1,h//2-1),fill=0); d.rectangle((0,h//2,w-1,h-1),fill=1)
    hits=[]
    for x in range(w):
        s=(2*(x+.5)/w-1)*.66; dx=math.cos(angle)-s*math.sin(angle); dz=math.sin(angle)+s*math.cos(angle)
        dist,side,_=cast(px,pz,dx,dz); hh=min(h*8,int(h/max(dist,.001)))
        shade=(2 if dist<2.4 else 1 if dist<5 else 0); col=(8 if side else 12)+shade
        d.line((x,max(0,(h-hh)//2),x,min(h-1,(h+hh)//2)),fill=col)
        hits.append((px+dist*dx,pz+dist*dz))
    return im,hits

def font(size):
    for name in ('DejaVuSans.ttf','Arial.ttf'):
        try: return ImageFont.truetype(name,size)
        except OSError: pass
    return ImageFont.load_default()

def comparison():
    im=Image.new('P',(300,174),0); im.putpalette([c for p in RAMPS for c in p]+[0]*720); d=ImageDraw.Draw(im)
    view,hits=rayview(); im.paste(view,(100,19)); d.text((0,0),'MAP / RAYS',font=font(11),fill=3); d.text((100,0),'CPU DDA VIEW',font=font(11),fill=3)
    k=9; ox,oz=3,35
    for z,row in enumerate(MAP):
        for x,v in enumerate(row):
            if v=='1': d.rectangle((ox+x*k,oz+z*k,ox+(x+1)*k-1,oz+(z+1)*k-1),fill=2)
    for x,z in hits[::25]: d.line((ox+1.5*k,oz+1.5*k,ox+x*k,oz+z*k),fill=10,width=1)
    d.ellipse((ox+1.5*k-2,oz+1.5*k-2,ox+1.5*k+2,oz+1.5*k+2),fill=7)
    d.text((1,137),'1 ray / column',font=font(10),fill=3); d.text((1,151),'Host computed',font=font(10),fill=3)
    im.save(HERE/'raycast.png')

def main():
    for name,fn in MODELS.items():
        m=fn(); m.write(HERE/f'{name}.obj'); print(f'{name:12s} {len(m.faces):4d} triangles')
    texture(); comparison()
if __name__=='__main__': main()
