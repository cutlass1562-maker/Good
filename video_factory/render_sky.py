"""Original sky-scattering diagrams; reuse the pilot's illustration and video settings."""
import json, math, random, subprocess, sys, tempfile, os
from pathlib import Path
from functools import lru_cache
from PIL import Image, ImageDraw, ImageFont
from render import astro, F
W,H=540,960
scenes=json.loads(Path(__file__).with_name("sky_short.json").read_text(encoding="utf-8"))["scenes"]
@lru_cache(maxsize=32)
def font(n): return ImageFont.truetype(F,n)
def centered(d,y,s,n,color,limit=470):
    while font(n).getlength(s)>limit and n>18: n-=1
    d.text((270,y),s,font=font(n),fill=color,anchor="mm")
def wrap(s,n,maxw=438):
    lines=[]; line=""
    for word in s.split():
        test=(line+" "+word).strip()
        if line and font(n).getlength(test)>maxw: lines.append(line);line=word
        else: line=test
    return lines+[line]
def arrow(d,a,b,col,width=4):
    d.line((*a,*b),fill=col,width=width)
    theta=math.atan2(b[1]-a[1],b[0]-a[0])
    d.polygon([b,(b[0]-13*math.cos(theta-.5),b[1]-13*math.sin(theta-.5)),(b[0]-13*math.cos(theta+.5),b[1]-13*math.sin(theta+.5))],fill=col)
@lru_cache(maxsize=2)
def background(earth):
    im=Image.new("RGB",(W,H),"#0b122c");d=ImageDraw.Draw(im)
    top,bot=((32,83,151),(139,205,245)) if earth else ((8,12,28),(15,22,42))
    for y in range(H):d.line((0,y,W,y),fill=tuple(int(a+(b-a)*y/H) for a,b in zip(top,bot)))
    return im

def frame(i,t):
    s=scenes[i]; earth=i in (1,2); im=background(earth).copy();d=ImageDraw.Draw(im)
    d.rounded_rectangle((28,38,512,88),24,fill="#243756");centered(d,63,"귀여운 우주과학  /  02",23,"#e1efff")
    centered(d,136,s["heading"],35,"white");centered(d,196,s["highlight"],47,"#ffe1a0")
    if i in (0,3,4,5):
        d.ellipse((353,280,443,370),fill="#fff0b1")
        for k in range(12):
            a=k*math.pi/6;d.line((398+52*math.cos(a),325+52*math.sin(a),398+63*math.cos(a),325+63*math.sin(a)),fill="#ffe7a2",width=3)
        d.ellipse((-190,590,750,1080),fill="#9796a9")
        d.ellipse((-170,647,730,1080),fill="#c2c1d0")
        for x,y,r in [(62,700,32),(400,742,48),(148,757,24)]:
            d.ellipse((x-r,y-9,x+r,y+9),fill="#88899c")
        if i==3:
            for k in range(3): arrow(d,(367-30*k,381),(210-50*k,595),"#ffe5ab",4)
            centered(d,525,"빛이 거의 흩어지지 않아요",25,"white")
        astro(d,240,560)
        if i==4:
            d.ellipse((54,708,207,727),fill="#606477")
    else:
        d.rounded_rectangle((45,268,495,740),28,fill="#204c84",outline="#bce3ff",width=2)
        d.ellipse((80,310,154,384),fill="#fff2b6")
        for k in range(3):arrow(d,(160,326+21*k),(275,449+5*k),"#fff0bd",4)
        r=random.Random(8)
        for k in range(22):
            x,y=r.randrange(175,465),r.randrange(405,535);d.ellipse((x-4,y-4,x+4,y+4),fill="#bdd7ed")
        d.ellipse((262,437,290,465),fill="#f2f7ff")
        for k in range(7):
            a=k*2*math.pi/7+.35;length=83+18*math.sin(t*3+k)
            arrow(d,(276,451),(276+length*math.cos(a),451+length*math.sin(a)),"#74caff",5)
        if i==2:arrow(d,(291,461),(445,520),"#ff9479",4)
        centered(d,550,"공기 분자와 빛의 산란",27,"white")
        centered(d,580,"원리를 단순화한 그림",20,"#d5e8ff")
    d.rounded_rectangle((26,610,450,735),25,fill="#17213c")
    for size in range(25,17,-1):
        lines=wrap(s["text"],size,390)
        if len(lines)<=3 and all(font(size).getlength(line)<=390 for line in lines): break
    else: raise ValueError("Caption exceeds safe area in scene %d" % (i+1))
    for k,line in enumerate(lines):d.text((238,672+(k-(len(lines)-1)/2)*31),line,font=font(size),fill="white",anchor="mm")
    d.text((238,755),"NASA · Royal Observatory | 개념 그림",font=font(17),fill="white",anchor="mm")
    return im
def render_sky(out):
    out = Path(out)
    with tempfile.TemporaryDirectory(prefix=".sky-render-", dir=out.parent) as work:
        candidate = Path(work) / "candidate.mp4"
        _render_sky(candidate)
        os.replace(candidate, out)

def _render_sky(out):
    p=subprocess.Popen(["ffmpeg","-v","error","-y","-f","rawvideo","-pix_fmt","rgb24","-s","540x960","-r","30","-i","-","-vf","scale=1080:1920:flags=bilinear","-c:v","libx264","-preset","ultrafast","-crf","20","-threads","4","-pix_fmt","yuv420p","-movflags","+faststart",str(out)],stdin=subprocess.PIPE)
    try:
        for i,s in enumerate(scenes):
            # Only Earth scattering scenes depend on time; reuse exact RGB bytes elsewhere.
            static = frame(i,0).tobytes() if i not in (1,2) else None
            for f in range(s["seconds"]*30):
                p.stdin.write(static if static is not None else frame(i,f/30).tobytes())
        p.stdin.close()
        if p.wait():raise RuntimeError("render failed")
    except BaseException:
        if p.poll() is None:
            p.kill()
        try:
            p.stdin.close()
        except OSError:
            pass
        p.wait()
        raise
if __name__=="__main__":render_sky(sys.argv[1])
