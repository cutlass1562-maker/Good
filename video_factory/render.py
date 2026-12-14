import sys, random, subprocess, math
from PIL import Image, ImageDraw, ImageFont
from pathlib import Path
W,H=540,960
F='/usr/share/fonts/truetype/nanum/NanumSquareRoundB.ttf'
S=[(6,'달에서 점프하면','얼마나 높이 올라갈까?','달에서 점프하면 얼마나 높이 올라갈 수 있을까요?'),(7,'지구에서','30 cm','지구에서 30cm 높이로 뛰는 상황을 생각해 봐요.'),(8,'달의 표면 중력','약 1/6','달의 표면 중력은 지구의 약 6분의 1이에요.'),(8,'같은 수직 이륙 속도라면','약 1.8 m','같은 속도로 위로 뛰어오르면 이론상 약 1.8m 높이까지 올라갈 수 있어요.'),(8,'실제 점프는 다를 수 있어요','우주복 · 몸의 움직임','실제로는 우주복과 몸의 움직임에 따라 높이가 달라져요.'),(5,'중력이 달라지면','점프도 달라져요!','공기 저항을 무시한 이론적 비교예요. 출처: NASA · ESA')]
fonts={n:ImageFont.truetype(F,n) for n in (20,25,28,34,45,56)}
def text(d,y,s,n,c):
    assert fonts[n].getlength(s)<520,s
    d.text((270,y),s,font=fonts[n],fill=c,anchor='mm')
def bg(i):
    im=Image.new('RGB',(W,H));d=ImageDraw.Draw(im);earth=i==1
    a,b=((30,74,112),(155,211,221)) if earth else ((17,24,58),(79,64,117))
    for y in range(H):d.line((0,y,W,y),fill=tuple(int(x+(z-x)*y/H) for x,z in zip(a,b)))
    r=random.Random(16)
    if not earth:
        for _ in range(90):
            x,y=r.randrange(W),r.randrange(700);d.ellipse((x,y,x+3,y+3),fill='#c0c9e8')
        d.ellipse((360,300,480,420),fill='#74bad7');d.polygon([(365,340),(388,320),(426,335),(441,348),(420,362),(428,388),(400,393),(382,369)],fill='#8ed3b4')
    d.ellipse((-260,638,800,1100),fill='#6e9c91' if earth else '#777896');d.ellipse((-190,690,720,1100),fill='#a8cdb0' if earth else '#a4a3bc')
    if not earth:
        for x,y,a,b in [(54,715,45,13),(420,753,72,18),(135,789,35,9)]:d.ellipse((x-a,y-b,x+a,y+b),fill='#74748d')
    d.rounded_rectangle((32,45,508,95),25,fill='#263455');text(d,70,'우주 과학  /  01',25,'#d6e8ff')
    _,a,b,c=S[i];text(d,143,a,34,'white');text(d,205,b,45 if fonts[56].getlength(b)>500 else 56,'#ffe3a3')
    d.rounded_rectangle((28,805,512,918),25,fill='#17213c');lines=[];line=''
    for w in c.split():
        q=(line+' '+w).strip()
        if fonts[28].getlength(q)>440 and line:lines.append(line);line=w
        else:line=q
    lines.append(line);assert len(lines)<=3
    for k,line in enumerate(lines):text(d,861+(k-(len(lines)-1)/2)*34,line,28,'white')
    text(d,940,'NASA · ESA  |  높이 비교, 시간은 연출',20,'white');return im
def astro(d,x,y):
    def e(a,b,c,f,col):d.ellipse((x+a,y+b,x+c,y+f),fill=col)
    def r(a,b,c,f,k,col):d.rounded_rectangle((x+a,y+b,x+c,y+f),k,fill=col)
    r(-55,-114,55,-20,24,'#d8dcea');r(-45,-107,45,-28,22,'#fff9ef');r(-43,-37,-7,0,12,'#e5e6f5');r(7,-37,43,0,12,'#e5e6f5');r(-68,-104,-42,-48,13,'#e8eafa');r(42,-104,68,-48,13,'#e8eafa');r(-20,-76,20,-51,6,'#a8b6e8');e(-52,-196,52,-92,'#b9c6df');e(-47,-192,47,-98,'#fefbf3');e(-38,-181,38,-111,'#33466f');e(-30,-173,32,-118,'#f0c9a9');e(-16,-152,-8,-143,'#27304e');e(8,-152,16,-143,'#27304e');d.arc((x-10,y-150,x+10,y-132),0,180,fill='#824a55',width=2);e(-33,-177,-19,-166,'white')

def render(out):
    p=subprocess.Popen(['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s','540x960','-r','30','-i','-','-vf','scale=1080:1920:flags=bilinear','-c:v','libx264','-preset','ultrafast','-crf','20','-threads','4','-pix_fmt','yuv420p','-movflags','+faststart',str(out)],stdin=subprocess.PIPE)
    for i,(sec,*_) in enumerate(S):
        base=bg(i)
        for f in range(sec*30):
            t=f/30;u=(t%3)/3;arc=4*u*(1-u);im=base.copy();d=ImageDraw.Draw(im);x=240;y=720-int((48 if i==1 else 290 if i==3 else 30)*arc)
            if i in (1,3):
                h=48 if i==1 else 290;d.line((365,720,365,720-h),fill='#ffe3a3',width=4);d.line((353,720-h,377,720-h),fill='#ffe3a3',width=3);d.line((353,720,377,720),fill='#ffe3a3',width=3)
            d.ellipse((x-49,722,x+49,736),fill='#686881');astro(d,x,y);p.stdin.write(im.tobytes())
    p.stdin.close()
    if p.wait():raise RuntimeError('render failed')
if __name__=='__main__':render(Path(sys.argv[1] if len(sys.argv)>1 else 'moon_preview.mp4'))
